from __future__ import annotations

import logging
import threading
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.ai.provider import LLMError, LLMProvider
from app.ai.summaries import (
    SUMMARY_SYSTEM_PROMPT,
    SummaryLLMOutput,
    build_deterministic_summary,
    serialize_summary_prompt,
    validate_summary_output,
)
from app.cricket import calculate_run_rate, format_overs
from app.db.models import (
    Delivery,
    Innings,
    InningsSummary,
    Match,
    MatchCycle,
    OverSummary,
    Player,
    Team,
)
from app.schemas.summaries import InningsSummaryListResponse, InningsSummaryResponse
from app.services.events import to_utc_iso
from app.services.match_queries import begin_repeatable_read_ro
from app.services.match_service import MatchNotFoundError, _reconstruct_active_innings

logger = logging.getLogger(__name__)

_lock_guard = threading.Lock()
_innings_locks: dict[UUID, threading.Lock] = {}


def _get_innings_lock(innings_id: UUID) -> threading.Lock:
    with _lock_guard:
        lk = _innings_locks.get(innings_id)
        if lk is None:
            lk = threading.Lock()
            _innings_locks[innings_id] = lk
        return lk


class SummaryInningsNotFoundError(LookupError):
    """Raised when the requested match cycle or innings does not exist (HTTP 404)."""


class SummaryInningsNotCompleteError(RuntimeError):
    """Raised when requesting summary generation for an in-progress innings (HTTP 409)."""


def _phase_ranges(overs_per_innings: int) -> list[tuple[str, int, int]]:
    if overs_per_innings <= 2:
        if overs_per_innings == 1:
            return [("powerplay", 1, 1)]
        return [("powerplay", 1, 1), ("death", 2, 2)]
    pp_end = min(6, max(1, round(overs_per_innings * 0.3)))
    mid_end = min(overs_per_innings - 1, max(pp_end, round(overs_per_innings * 0.75)))
    phases: list[tuple[str, int, int]] = [("powerplay", 1, pp_end)]
    if mid_end > pp_end:
        phases.append(("middle", pp_end + 1, mid_end))
    if overs_per_innings > mid_end:
        phases.append(("death", mid_end + 1, overs_per_innings))
    return phases


def _compute_partnerships_and_fow(
    deliveries: list[Delivery],
    player_names: dict[UUID, str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    partnerships: list[dict[str, Any]] = []
    fow: list[dict[str, Any]] = []
    cur_runs = 0
    cur_balls = 0
    cur_pair: list[str] = []
    wkt_no = 0

    for d in deliveries:
        pair = sorted(
            [
                player_names.get(d.batter_id, "Unknown"),
                player_names.get(d.non_striker_id, "Unknown"),
            ]
        )
        if not cur_pair:
            cur_pair = pair
        cur_runs += d.total_runs
        if d.is_legal:
            cur_balls += 1
        if d.is_wicket:
            wkt_no += 1
            fow.append(
                {
                    "wicketNo": wkt_no,
                    "batter": player_names.get(d.dismissed_player_id or d.batter_id, "Unknown"),
                    "bowler": player_names.get(d.bowler_id, "Unknown"),
                    "dismissalType": d.dismissal_type,
                    "runs": d.post_runs,
                    "over": format_overs(d.post_legal_balls),
                }
            )
            partnerships.append(
                {
                    "wicketNo": wkt_no,
                    "batters": cur_pair,
                    "runs": cur_runs,
                    "balls": cur_balls,
                    "unbroken": False,
                }
            )
            cur_runs = 0
            cur_balls = 0
            cur_pair = []

    if cur_pair and (cur_runs > 0 or cur_balls > 0):
        partnerships.append(
            {
                "wicketNo": wkt_no + 1,
                "batters": cur_pair,
                "runs": cur_runs,
                "balls": cur_balls,
                "unbroken": True,
            }
        )
    return partnerships, fow


def _compute_maidens_by_bowler(deliveries: list[Delivery]) -> dict[UUID, int]:
    over_stats: dict[tuple[UUID, int], list[int]] = {}  # [legal_balls, bowler_runs]
    for d in deliveries:
        key = (d.bowler_id, d.over_no)
        entry = over_stats.setdefault(key, [0, 0])
        if d.is_legal:
            entry[0] += 1
        # Charge bowler for batter runs + wides/no-balls (extra_type in ('wide','no_ball'))
        bowler_charge = d.runs_batter + (
            d.runs_extras if d.extra_type in ("wide", "no_ball") else 0
        )
        entry[1] += bowler_charge
    maidens: dict[UUID, int] = {}
    for (bowler_id, _over_no), (legal_balls, runs) in over_stats.items():
        if legal_balls == 6 and runs == 0:
            maidens[bowler_id] = maidens.get(bowler_id, 0) + 1
    return maidens


def _detect_turning_points(
    *,
    over_rows: list[OverSummary],
    partnerships: list[dict[str, Any]],
    fow: list[dict[str, Any]],
    player_names: dict[UUID, str],
) -> list[dict[str, Any]]:
    tps: list[dict[str, Any]] = []

    multi_wkt_overs = [o for o in over_rows if o.wickets >= 2]
    if multi_wkt_overs:
        best = max(multi_wkt_overs, key=lambda o: (o.wickets, -o.runs_total))
        bw_name = player_names.get(best.bowler_id, "Unknown")
        tps.append(
            {
                "kind": "multi_wicket_over",
                "over": best.over_no,
                "description": (
                    f"Over {best.over_no}: {bw_name} claimed {best.wickets} wickets "
                    f"for {best.runs_total} runs."
                ),
            }
        )

    if over_rows:
        big_over = max(over_rows, key=lambda o: (o.runs_total, -o.over_no))
        if big_over.runs_total >= 10:
            tps.append(
                {
                    "kind": "high_scoring_over",
                    "over": big_over.over_no,
                    "description": (
                        f"Over {big_over.over_no} yielded {big_over.runs_total} runs "
                        f"(highest-scoring over of the innings)."
                    ),
                }
            )

    if partnerships:
        best_p = max(partnerships, key=lambda p: p["runs"])
        if best_p["runs"] >= 15:
            names = " and ".join(best_p["batters"])
            tps.append(
                {
                    "kind": "key_partnership",
                    "runs": best_p["runs"],
                    "description": (
                        f"{names} put together {best_p['runs']} runs off {best_p['balls']} balls."
                    ),
                }
            )

    if len(fow) >= 2 and not multi_wkt_overs:
        # Highlight first breakthrough when no multi-wicket over occurred.
        first = fow[0]
        tps.append(
            {
                "kind": "first_breakthrough",
                "over": first["over"],
                "description": (
                    f"First breakthrough at {first['runs']}/{first['wicketNo']} "
                    f"({first['over']} overs): {first['batter']} dismissed by {first['bowler']}."
                ),
            }
        )
    return tps[:4]


def build_innings_evidence_packet(
    db: Session,
    *,
    match_id: str,
    innings_no: int,
    cycle_number: int | None = None,
) -> tuple[UUID, int, dict[str, Any], set[str], InningsSummary | None]:
    """Read-only REPEATABLE READ snapshot returning authoritative innings evidence."""
    begin_repeatable_read_ro(db)
    try:
        match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
        if match is None:
            raise MatchNotFoundError(f"Match '{match_id}' not found.")

        if cycle_number is not None:
            cycle = db.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == match.id, MatchCycle.cycle_number == cycle_number
                )
            ).scalar_one_or_none()
        else:
            cycle = db.execute(
                select(MatchCycle)
                .where(MatchCycle.match_id == match.id)
                .order_by(MatchCycle.cycle_number.desc())
                .limit(1)
            ).scalar_one_or_none()
        if cycle is None:
            raise SummaryInningsNotFoundError("Match cycle not found.")

        inn = db.execute(
            select(Innings).where(Innings.cycle_id == cycle.id, Innings.innings_no == innings_no)
        ).scalar_one_or_none()
        if inn is None:
            raise SummaryInningsNotFoundError(f"Innings {innings_no} not found.")
        if inn.status != "completed":
            raise SummaryInningsNotCompleteError(
                f"Innings {innings_no} is still in progress; summary is available after completion."
            )

        existing = db.execute(
            select(InningsSummary).where(InningsSummary.innings_id == inn.id)
        ).scalar_one_or_none()

        team_ids = [match.team_a_id, match.team_b_id]
        teams = {
            t.id: t for t in db.execute(select(Team).where(Team.id.in_(team_ids))).scalars().all()
        }
        players = (
            db.execute(
                select(Player)
                .where(Player.team_id.in_(team_ids))
                .order_by(Player.team_id.asc(), Player.batting_order.asc())
            )
            .scalars()
            .all()
        )
        players_by_team: dict[UUID, list[Player]] = {match.team_a_id: [], match.team_b_id: []}
        player_names: dict[UUID, str] = {}
        player_orders: dict[str, int] = {}
        allowed_names: set[str] = {t.name for t in teams.values()} | {
            t.short_code for t in teams.values()
        }
        for p in players:
            players_by_team[p.team_id].append(p)
            player_names[p.id] = p.name
            player_orders[str(p.id)] = p.batting_order
            allowed_names.add(p.name)

        state, _rng = _reconstruct_active_innings(
            db,
            match=match,
            cycle=cycle,
            innings=inn,
            batting_players=players_by_team[inn.batting_team_id],
            bowling_players=players_by_team[inn.bowling_team_id],
        )
        deliveries = (
            db.execute(
                select(Delivery)
                .where(Delivery.innings_id == inn.id)
                .order_by(Delivery.delivery_index.asc())
            )
            .scalars()
            .all()
        )
        over_rows = (
            db.execute(
                select(OverSummary)
                .where(OverSummary.innings_id == inn.id)
                .order_by(OverSummary.over_no.asc())
            )
            .scalars()
            .all()
        )

        extras_total = sum(d.runs_extras for d in deliveries)
        fours_total = sum(1 for d in deliveries if d.runs_batter == 4)
        sixes_total = sum(1 for d in deliveries if d.runs_batter == 6)

        batting_rows = [
            {
                "name": player_names[UUID(bs.player_id)],
                "battingOrder": player_orders[bs.player_id],
                "runs": bs.runs,
                "balls": bs.balls_faced,
                "fours": bs.fours,
                "sixes": bs.sixes,
                "strikeRate": bs.strike_rate,
                "isOut": bs.is_out,
                "dismissalType": bs.dismissal_type.value if bs.dismissal_type else None,
            }
            for bs in state.batter_stats
            if bs.balls_faced > 0 or bs.runs > 0 or bs.is_out
        ]
        top_batters = sorted(batting_rows, key=lambda r: (-r["runs"], r["balls"], r["name"]))[:3]
        lower_order = [r for r in batting_rows if r["battingOrder"] >= 6 and r["runs"] >= 10]

        maidens_map = _compute_maidens_by_bowler(list(deliveries))
        bowling_rows = [
            {
                "name": player_names[UUID(bw.player_id)],
                "legalBalls": bw.legal_deliveries,
                "overs": bw.overs,
                "maidens": maidens_map.get(UUID(bw.player_id), 0),
                "runsConceded": bw.runs_conceded,
                "wickets": bw.wickets,
                "economy": (
                    round((bw.runs_conceded * 6.0) / bw.legal_deliveries, 2)
                    if bw.legal_deliveries > 0
                    else 0.0
                ),
            }
            for bw in state.bowler_stats
            if bw.legal_deliveries > 0 or bw.runs_conceded > 0 or bw.wickets > 0
        ]
        best_bowlers = sorted(
            bowling_rows, key=lambda r: (-r["wickets"], r["runsConceded"], r["name"])
        )[:3]

        partnerships, fow = _compute_partnerships_and_fow(list(deliveries), player_names)
        highest_partnership = (
            max(partnerships, key=lambda p: (p["runs"], -p["balls"])) if partnerships else None
        )

        # Phase-by-phase progression (scaled cleanly to overs_per_innings)
        over_by_over = [
            {
                "over": ov.over_no,
                "bowler": player_names.get(ov.bowler_id, "Unknown"),
                "runs": ov.runs_total,
                "wickets": ov.wickets,
                "legalBalls": ov.legal_balls,
            }
            for ov in over_rows
        ]
        phases: dict[str, dict[str, Any]] = {}
        for phase_name, start_ov, end_ov in _phase_ranges(match.overs_per_innings):
            p_rows = [o for o in over_rows if start_ov <= o.over_no <= end_ov]
            p_runs = sum(o.runs_total for o in p_rows)
            p_wkts = sum(o.wickets for o in p_rows)
            p_legal = sum(o.legal_balls for o in p_rows)
            phases[phase_name] = {
                "oversRange": f"{start_ov}-{end_ov}",
                "runs": p_runs,
                "wickets": p_wkts,
                "legalBalls": p_legal,
                "runRate": calculate_run_rate(p_runs, p_legal),
            }

        turning_points = _detect_turning_points(
            over_rows=list(over_rows),
            partnerships=partnerships,
            fow=fow,
            player_names=player_names,
        )

        result_summary = cycle.result_summary if inn.innings_no == 2 else None
        evidence: dict[str, Any] = {
            "overview": {
                "matchId": match.id,
                "cycle": cycle.cycle_number,
                "inningsNo": inn.innings_no,
                "battingTeam": teams[inn.batting_team_id].name,
                "bowlingTeam": teams[inn.bowling_team_id].name,
                "totalRuns": inn.total_runs,
                "wickets": inn.wickets,
                "legalDeliveries": inn.legal_deliveries,
                "overs": format_overs(inn.legal_deliveries),
                "runRate": calculate_run_rate(inn.total_runs, inn.legal_deliveries),
                "extras": extras_total,
                "fours": fours_total,
                "sixes": sixes_total,
                "target": inn.target_runs,
                "resultSummary": result_summary,
            },
            "battingAnalysis": {
                "topPerformers": top_batters,
                "lowerOrderContributions": lower_order,
                "allBatters": batting_rows,
                "partnerships": partnerships,
                "highestPartnership": highest_partnership,
            },
            "bowlingAnalysis": {
                "bestPerformers": best_bowlers,
                "allBowlers": bowling_rows,
            },
            "progression": {
                "phases": phases,
                "overByOver": over_by_over,
                "fallOfWickets": fow,
            },
            "turningPoints": turning_points,
        }
        return inn.id, cycle.cycle_number, evidence, allowed_names, existing
    finally:
        # Close RO snapshot strictly before any LLM HTTP call.
        db.commit()


def _compose_response(
    *,
    match_id: str,
    cycle_number: int,
    innings_no: int,
    innings_id: UUID,
    evidence: dict[str, Any],
    summary_row: InningsSummary,
    assessment: str,
    cached: bool,
    fallback_reason: str | None,
) -> InningsSummaryResponse:
    return InningsSummaryResponse(
        matchId=match_id,
        cycle=cycle_number,
        inningsNo=innings_no,
        inningsId=str(innings_id),
        highlights=list(summary_row.highlights),
        source=summary_row.source,  # type: ignore[arg-type]
        model=summary_row.model,
        cached=cached,
        fallbackReason=fallback_reason,
        createdAt=to_utc_iso(summary_row.created_at),
        overview=evidence["overview"],
        battingAnalysis=evidence["battingAnalysis"],
        bowlingAnalysis=evidence["bowlingAnalysis"],
        progression=evidence["progression"],
        turningPoints=evidence["turningPoints"],
        assessment=assessment,
    )


def get_persisted_innings_summary(
    db: Session,
    *,
    match_id: str,
    innings_no: int,
    cycle_number: int | None = None,
) -> InningsSummaryResponse:
    """Pure read-only lookup of a persisted innings summary (404 if not generated yet)."""
    innings_id, cycle_no, evidence, _names, existing = build_innings_evidence_packet(
        db, match_id=match_id, innings_no=innings_no, cycle_number=cycle_number
    )
    if existing is None:
        raise SummaryInningsNotFoundError(f"Summary for innings {innings_no} not yet generated.")
    _h, assessment = build_deterministic_summary(evidence)
    return _compose_response(
        match_id=match_id,
        cycle_number=cycle_no,
        innings_no=innings_no,
        innings_id=innings_id,
        evidence=evidence,
        summary_row=existing,
        assessment=assessment,
        cached=True,
        fallback_reason=None,
    )


def list_match_summaries(db: Session, *, match_id: str) -> InningsSummaryListResponse:
    """Return all persisted innings summaries for the latest cycle of a match."""
    begin_repeatable_read_ro(db)
    try:
        match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
        if match is None:
            raise MatchNotFoundError(f"Match '{match_id}' not found.")

        rows = db.execute(
            select(InningsSummary, Innings.innings_no, MatchCycle.cycle_number)
            .join(Innings, Innings.id == InningsSummary.innings_id)
            .join(MatchCycle, MatchCycle.id == Innings.cycle_id)
            .where(MatchCycle.match_id == match.id)
            .order_by(MatchCycle.cycle_number.desc(), Innings.innings_no.asc())
            .limit(4)
        ).all()
    finally:
        db.commit()

    results: list[InningsSummaryResponse] = []
    for _summary_row, inn_no, cyc_no in rows:
        results.append(
            get_persisted_innings_summary(
                db, match_id=match_id, innings_no=inn_no, cycle_number=cyc_no
            )
        )
    return InningsSummaryListResponse(matchId=match_id, summaries=results)


def generate_or_get_innings_summary(
    db: Session,
    *,
    match_id: str,
    innings_no: int,
    provider: LLMProvider,
    cycle_number: int | None = None,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> InningsSummaryResponse:
    """Idempotently generate & persist an innings summary (no duplicate LLM calls)."""
    innings_id, cycle_no, evidence, allowed_names, existing = build_innings_evidence_packet(
        db, match_id=match_id, innings_no=innings_no, cycle_number=cycle_number
    )
    det_highlights, det_assessment = build_deterministic_summary(evidence)

    if existing is not None:
        return _compose_response(
            match_id=match_id,
            cycle_number=cycle_no,
            innings_no=innings_no,
            innings_id=innings_id,
            evidence=evidence,
            summary_row=existing,
            assessment=det_assessment,
            cached=True,
            fallback_reason=None,
        )

    # In-process lock prevents concurrent requests for the same innings issuing duplicate LLM calls.
    with _get_innings_lock(innings_id):
        # Double-check after acquiring lock.
        existing = db.execute(
            select(InningsSummary).where(InningsSummary.innings_id == innings_id)
        ).scalar_one_or_none()
        if existing is not None:
            return _compose_response(
                match_id=match_id,
                cycle_number=cycle_no,
                innings_no=innings_no,
                innings_id=innings_id,
                evidence=evidence,
                summary_row=existing,
                assessment=det_assessment,
                cached=True,
                fallback_reason=None,
            )

        # Call LLM outside any DB transaction/lock.
        highlights = det_highlights
        assessment = det_assessment
        source = "template"
        model: str | None = None
        fallback_reason: str | None = None

        try:
            res = provider.generate_structured(
                system_prompt=SUMMARY_SYSTEM_PROMPT,
                user_prompt=serialize_summary_prompt(evidence),
                schema=SummaryLLMOutput,
                timeout_seconds=timeout_seconds,
                max_retries=max_retries,
            )
            ok, reason = validate_summary_output(
                res.parsed.highlights,
                res.parsed.assessment,
                evidence,
                allowed_names=allowed_names,
            )
            if ok:
                highlights = [h.strip() for h in res.parsed.highlights]
                assessment = res.parsed.assessment.strip()
                source = "ai"
                model = res.model[:80]
                logger.info(
                    "Innings summary generated (match_id=%s, cycle=%d, innings=%d, "
                    "provider=%s, model=%s, latency_ms=%.2f, total_tokens=%s)",
                    match_id,
                    cycle_no,
                    innings_no,
                    res.provider,
                    res.model,
                    res.usage.latency_ms,
                    res.usage.total_tokens,
                )
            else:
                fallback_reason = f"validation_failed:{reason}"
                logger.warning(
                    "Rejected hallucinated innings summary; using deterministic fallback "
                    "(match_id=%s, cycle=%d, innings=%d, reason=%s)",
                    match_id,
                    cycle_no,
                    innings_no,
                    reason,
                )
        except LLMError as exc:
            fallback_reason = f"provider_unavailable:{exc.__class__.__name__}"
            logger.warning(
                "Innings summary LLM unavailable; using deterministic fallback "
                "(match_id=%s, cycle=%d, innings=%d, error=%s)",
                match_id,
                cycle_no,
                innings_no,
                exc.__class__.__name__,
            )
        except Exception as exc:
            fallback_reason = f"provider_error:{exc.__class__.__name__}"
            logger.error(
                "Unexpected innings summary error; using deterministic fallback "
                "(match_id=%s, error=%s)",
                match_id,
                exc.__class__.__name__,
            )

        # Cross-process idempotent persist (UNIQUE(innings_id)).
        db.execute(
            pg_insert(InningsSummary)
            .values(
                innings_id=innings_id,
                highlights=highlights,
                source=source,
                model=model,
            )
            .on_conflict_do_nothing(index_elements=["innings_id"])
        )
        db.commit()

        saved = db.execute(
            select(InningsSummary).where(InningsSummary.innings_id == innings_id)
        ).scalar_one()

        return _compose_response(
            match_id=match_id,
            cycle_number=cycle_no,
            innings_no=innings_no,
            innings_id=innings_id,
            evidence=evidence,
            summary_row=saved,
            assessment=assessment,
            cached=False,
            fallback_reason=fallback_reason,
        )

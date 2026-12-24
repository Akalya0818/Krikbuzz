from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.ask import (
    ASK_SYSTEM_PROMPT,
    AskLLMOutput,
    build_ask_user_prompt,
    validate_ask_answer,
)
from app.ai.provider import LLMError, LLMProvider
from app.cricket import calculate_run_rate, format_overs
from app.db.models import Delivery, Innings, Match, MatchCycle, OverSummary, Player, Team
from app.schemas.ask import AskResponse
from app.services.match_queries import begin_repeatable_read_ro
from app.services.match_service import MatchNotFoundError, _reconstruct_active_innings

logger = logging.getLogger(__name__)

_UNVERIFIED_MSG = (
    "I could not verify an accurate answer from the current match data. "
    "Please rephrase your question or check the live scoreboard."
)
_UNAVAILABLE_MSG = "That information is not available in the current match records."


class AskUnavailableError(RuntimeError):
    """Raised when the LLM provider fails or times out (HTTP 503)."""


def _compute_partnership_and_fow(
    deliveries: list[Delivery],
    player_names: dict[UUID, str],
) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    if not deliveries:
        return None, []

    fow: list[dict[str, Any]] = []
    partnership_runs = 0
    partnership_balls = 0
    wkt_no = 0
    for d in deliveries:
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
            partnership_runs = 0
            partnership_balls = 0
        else:
            partnership_runs += d.total_runs
            if d.is_legal:
                partnership_balls += 1

    last_d = deliveries[-1]
    partnership = {
        "batters": [
            player_names.get(last_d.batter_id, "Unknown"),
            player_names.get(last_d.non_striker_id, "Unknown"),
        ],
        "runs": partnership_runs,
        "balls": partnership_balls,
    }
    return partnership, fow


def build_match_evidence_packet(
    db: Session,
    match_id: str,
) -> tuple[dict[str, Any], set[str]]:
    """Build a bounded, verified evidence packet from ONE read-only REPEATABLE READ snapshot."""
    begin_repeatable_read_ro(db)
    try:
        match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
        if match is None:
            raise MatchNotFoundError(f"Match '{match_id}' not found.")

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
        allowed_names: set[str] = {t.name for t in teams.values()} | {
            t.short_code for t in teams.values()
        }
        for p in players:
            players_by_team[p.team_id].append(p)
            player_names[p.id] = p.name
            allowed_names.add(p.name)

        active_cycle = db.execute(
            select(MatchCycle).where(MatchCycle.match_id == match.id, MatchCycle.status == "active")
        ).scalar_one_or_none()

        latest_completed = (
            db.execute(
                select(MatchCycle)
                .where(MatchCycle.match_id == match.id, MatchCycle.status == "completed")
                .order_by(MatchCycle.cycle_number.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        latest_summary: dict[str, Any] | None = None
        if latest_completed is not None:
            latest_summary = {
                "cycle": latest_completed.cycle_number,
                "winner": (
                    teams[latest_completed.winner_team_id].name
                    if latest_completed.winner_team_id is not None
                    else None
                ),
                "resultSummary": latest_completed.result_summary,
            }

        innings_list: list[dict[str, Any]] = []
        recent_deliveries: list[dict[str, Any]] = []
        current_score: dict[str, Any] | None = None
        current_partnership: dict[str, Any] | None = None
        active_innings_no: int | None = None
        top_batter: dict[str, Any] | None = None
        top_bowler: dict[str, Any] | None = None

        if active_cycle is not None:
            cycle_innings = (
                db.execute(
                    select(Innings)
                    .where(Innings.cycle_id == active_cycle.id)
                    .order_by(Innings.innings_no.asc())
                )
                .scalars()
                .all()
            )
            for inn in cycle_innings:
                state, _rng = _reconstruct_active_innings(
                    db,
                    match=match,
                    cycle=active_cycle,
                    innings=inn,
                    batting_players=players_by_team[inn.batting_team_id],
                    bowling_players=players_by_team[inn.bowling_team_id],
                )
                inn_deliveries = (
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
                        .order_by(OverSummary.over_no.desc())
                        .limit(6)
                    )
                    .scalars()
                    .all()
                )
                partnership, fow = _compute_partnership_and_fow(list(inn_deliveries), player_names)

                batting_sc = [
                    {
                        "name": player_names[UUID(bs.player_id)],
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
                batting_sc.sort(key=lambda r: (-r["runs"], r["balls"], r["name"]))

                bowling_sc = [
                    {
                        "name": player_names[UUID(bw.player_id)],
                        "legalBalls": bw.legal_deliveries,
                        "overs": bw.overs,
                        "runsConceded": bw.runs_conceded,
                        "wickets": bw.wickets,
                    }
                    for bw in state.bowler_stats
                    if bw.legal_deliveries > 0 or bw.runs_conceded > 0 or bw.wickets > 0
                ]
                bowling_sc.sort(key=lambda r: (-r["wickets"], r["runsConceded"], r["name"]))

                inn_rr = calculate_run_rate(inn.total_runs, inn.legal_deliveries)
                runs_remaining: int | None = None
                balls_remaining: int | None = None
                required_rr: float | None = None
                if inn.target_runs is not None:
                    runs_remaining = max(0, inn.target_runs - inn.total_runs)
                    balls_remaining = max(0, match.overs_per_innings * 6 - inn.legal_deliveries)
                    required_rr = (
                        round((runs_remaining * 6.0) / balls_remaining, 2)
                        if balls_remaining > 0 and runs_remaining > 0
                        else 0.0
                    )

                inn_dict: dict[str, Any] = {
                    "inningsNo": inn.innings_no,
                    "status": inn.status,
                    "battingTeam": teams[inn.batting_team_id].name,
                    "bowlingTeam": teams[inn.bowling_team_id].name,
                    "totalRuns": inn.total_runs,
                    "wickets": inn.wickets,
                    "legalDeliveries": inn.legal_deliveries,
                    "overs": format_overs(inn.legal_deliveries),
                    "runRate": inn_rr,
                    "target": inn.target_runs,
                    "runsRemaining": runs_remaining,
                    "ballsRemaining": balls_remaining,
                    "requiredRunRate": required_rr,
                    "battingScorecard": batting_sc,
                    "bowlingScorecard": bowling_sc,
                    "fallOfWickets": fow,
                    "recentOvers": [
                        {
                            "over": ov.over_no,
                            "bowler": player_names.get(ov.bowler_id, "Unknown"),
                            "runs": ov.runs_total,
                            "wickets": ov.wickets,
                            "legalBalls": ov.legal_balls,
                            "isComplete": ov.is_complete,
                        }
                        for ov in reversed(over_rows)
                    ],
                }
                innings_list.append(inn_dict)

                if inn.status == "in_progress":
                    active_innings_no = inn.innings_no
                    current_partnership = partnership
                    top_batter = batting_sc[0] if batting_sc else None
                    top_bowler = bowling_sc[0] if bowling_sc else None
                    current_score = {
                        "innings": inn.innings_no,
                        "battingTeam": teams[inn.batting_team_id].name,
                        "bowlingTeam": teams[inn.bowling_team_id].name,
                        "runs": inn.total_runs,
                        "wickets": inn.wickets,
                        "overs": format_overs(inn.legal_deliveries),
                        "runRate": inn_rr,
                        "target": inn.target_runs,
                        "runsRemaining": runs_remaining,
                        "ballsRemaining": balls_remaining,
                        "requiredRunRate": required_rr,
                        "striker": player_names.get(UUID(state.striker_id))
                        if state.striker_id
                        else None,
                        "nonStriker": player_names.get(UUID(state.non_striker_id))
                        if state.non_striker_id
                        else None,
                        "currentBowler": player_names.get(UUID(state.current_bowler_id))
                        if state.current_bowler_id
                        else None,
                    }

                for d in inn_deliveries[-12:]:
                    recent_deliveries.append(
                        {
                            "seq": d.seq,
                            "innings": inn.innings_no,
                            "over": d.over_no,
                            "ballInOver": d.ball_in_over,
                            "totalRuns": d.total_runs,
                            "extraType": d.extra_type,
                            "isWicket": d.is_wicket,
                            "batter": player_names.get(d.batter_id, "Unknown"),
                            "bowler": player_names.get(d.bowler_id, "Unknown"),
                        }
                    )

        recent_deliveries = sorted(recent_deliveries, key=lambda r: r["seq"])[-12:]
        evidence: dict[str, Any] = {
            "matchId": match.id,
            "title": match.title,
            "status": match.status,
            "oversPerInnings": match.overs_per_innings,
            "lastSeq": max(int(match.next_seq) - 1, 0),
            "cycle": active_cycle.cycle_number if active_cycle else None,
            "activeInningsNo": active_innings_no,
            "currentScore": current_score,
            "partnership": current_partnership,
            "topBatter": top_batter,
            "topBowler": top_bowler,
            "innings": innings_list,
            "recentDeliveries": recent_deliveries,
            "latestCompletedCycle": latest_summary,
        }
        return evidence, allowed_names
    finally:
        # End the read-only snapshot BEFORE any external LLM call.
        db.commit()


def answer_match_question(
    db: Session,
    *,
    match_id: str,
    question: str,
    provider: LLMProvider,
    timeout_seconds: float | None = None,
    max_retries: int | None = None,
) -> AskResponse:
    """Retrieve verified evidence (short RO tx), invoke LLM outside tx, validate output."""
    evidence, allowed_names = build_match_evidence_packet(db, match_id)

    try:
        result = provider.generate_structured(
            system_prompt=ASK_SYSTEM_PROMPT,
            user_prompt=build_ask_user_prompt(question, evidence),
            schema=AskLLMOutput,
            timeout_seconds=timeout_seconds,
            max_retries=max_retries,
        )
    except LLMError as exc:
        logger.warning(
            "Ask the Match failed (match_id=%s, provider=%s, error_type=%s)",
            match_id,
            provider.name,
            exc.__class__.__name__,
        )
        raise AskUnavailableError(
            "Match Q&A is temporarily unavailable. Please try again."
        ) from exc
    except Exception as exc:
        logger.error(
            "Unexpected Ask the Match error (match_id=%s, error_type=%s)",
            match_id,
            exc.__class__.__name__,
        )
        raise AskUnavailableError(
            "Match Q&A is temporarily unavailable. Please try again."
        ) from exc

    parsed = result.parsed
    logger.info(
        "Ask the Match answered (match_id=%s, provider=%s, model=%s, supported=%s, "
        "latency_ms=%.2f, total_tokens=%s)",
        match_id,
        result.provider,
        result.model,
        parsed.supported,
        result.usage.latency_ms,
        result.usage.total_tokens,
    )

    if not parsed.supported:
        return AskResponse(
            answer=parsed.answer or _UNAVAILABLE_MSG,
            verified=True,
            supported=False,
            evidence=evidence,
        )

    ok, reason = validate_ask_answer(parsed.answer, evidence, allowed_names=allowed_names)
    if not ok:
        logger.warning(
            "Rejected unverified Ask the Match answer (match_id=%s, reason=%s)",
            match_id,
            reason,
        )
        return AskResponse(
            answer=_UNVERIFIED_MSG,
            verified=False,
            supported=True,
            evidence=evidence,
        )

    return AskResponse(
        answer=parsed.answer.strip(),
        verified=True,
        supported=True,
        evidence=evidence,
    )

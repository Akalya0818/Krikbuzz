from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.cricket import calculate_run_rate, format_overs
from app.db.models import (
    AICommentary,
    Delivery,
    Innings,
    Match,
    MatchCycle,
    Player,
    Team,
)
from app.schemas.matches import (
    BallEvent,
    BatterScorecardRow,
    BowlerScorecardRow,
    CycleResultSummary,
    InningsDetail,
    MatchDetailResponse,
    MatchesListResponse,
    MatchListItem,
    ScoreboardSnapshot,
    TeamSummary,
)
from app.services.events import build_canonical_ball_event, to_utc_iso
from app.services.match_service import MatchNotFoundError, _reconstruct_active_innings

REPLAY_CHUNK_SIZE = 250


def begin_repeatable_read_ro(db: Session) -> None:
    """Start a read-only REPEATABLE READ MVCC snapshot (zero write locks)."""
    db.rollback()
    db.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))


def _team_summary(team: Team) -> TeamSummary:
    return TeamSummary(id=str(team.id), name=team.name, shortCode=team.short_code)


def _last_seq_from_match(match: Match) -> int:
    # next_seq is unambiguously "next sequence to allocate", initialized to 1.
    return max(int(match.next_seq) - 1, 0)


def _build_ball_event_from_row(
    *,
    delivery: Delivery,
    commentary_source: str | None,
    commentary_text: str | None,
    cycle_numbers: dict[UUID, int],
    innings_meta: dict[UUID, tuple[int, UUID, UUID, int | None]],
    team_codes: dict[UUID, str],
    player_names: dict[UUID, str],
) -> dict[str, Any]:
    innings_no, bat_team_id, bowl_team_id, target_runs = innings_meta[delivery.innings_id]
    commentary: dict[str, str] | None = None
    if commentary_source is not None and commentary_text is not None:
        commentary = {"source": commentary_source, "text": commentary_text}

    return build_canonical_ball_event(
        seq=delivery.seq,
        match_id=delivery.match_id,
        cycle_number=cycle_numbers[delivery.cycle_id],
        innings_no=innings_no,
        over_no=delivery.over_no,
        ball_in_over=delivery.ball_in_over,
        delivery_index=delivery.delivery_index,
        is_legal=delivery.is_legal,
        extra_type=delivery.extra_type,
        runs_batter=delivery.runs_batter,
        runs_extras=delivery.runs_extras,
        total_runs=delivery.total_runs,
        is_wicket=delivery.is_wicket,
        dismissal_type=delivery.dismissal_type,
        batter_id=str(delivery.batter_id),
        batter_name=player_names[delivery.batter_id],
        non_striker_id=str(delivery.non_striker_id),
        non_striker_name=player_names[delivery.non_striker_id],
        bowler_id=str(delivery.bowler_id),
        bowler_name=player_names[delivery.bowler_id],
        batting_team_code=team_codes[bat_team_id],
        bowling_team_code=team_codes[bowl_team_id],
        post_runs=delivery.post_runs,
        post_wickets=delivery.post_wickets,
        post_legal_balls=delivery.post_legal_balls,
        overs_display=format_overs(delivery.post_legal_balls),
        run_rate=calculate_run_rate(delivery.post_runs, delivery.post_legal_balls),
        target_runs=target_runs,
        commentary=commentary,
        created_at=delivery.created_at,
    )


def list_matches_snapshot(db: Session) -> MatchesListResponse:
    """Return all matches with scoreboard/lastSeq from ONE consistent MVCC snapshot."""
    begin_repeatable_read_ro(db)
    try:
        matches = db.execute(select(Match).order_by(Match.id.asc())).scalars().all()
        if not matches:
            return MatchesListResponse(matches=[])

        team_ids = {t for m in matches for t in (m.team_a_id, m.team_b_id)}
        teams = {
            t.id: t for t in db.execute(select(Team).where(Team.id.in_(team_ids))).scalars().all()
        }

        match_ids = [m.id for m in matches]
        active_cycles = {
            c.match_id: c
            for c in db.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id.in_(match_ids),
                    MatchCycle.status == "active",
                )
            )
            .scalars()
            .all()
        }
        cycle_ids = [c.id for c in active_cycles.values()]
        active_innings: dict[UUID, Innings] = {}
        if cycle_ids:
            for inn in (
                db.execute(
                    select(Innings).where(
                        Innings.cycle_id.in_(cycle_ids),
                        Innings.status == "in_progress",
                    )
                )
                .scalars()
                .all()
            ):
                active_innings[inn.cycle_id] = inn

        items: list[MatchListItem] = []
        for match in matches:
            cycle = active_cycles.get(match.id)
            inn = active_innings.get(cycle.id) if cycle else None
            scoreboard: ScoreboardSnapshot | None = None
            bat_code: str | None = None
            bowl_code: str | None = None
            if inn is not None:
                bat_code = teams[inn.batting_team_id].short_code
                bowl_code = teams[inn.bowling_team_id].short_code
                scoreboard = ScoreboardSnapshot(
                    runs=inn.total_runs,
                    wickets=inn.wickets,
                    legalDeliveries=inn.legal_deliveries,
                    overs=format_overs(inn.legal_deliveries),
                    runRate=calculate_run_rate(inn.total_runs, inn.legal_deliveries),
                    target=inn.target_runs,
                )
            items.append(
                MatchListItem(
                    id=match.id,
                    title=match.title,
                    status=match.status,
                    oversPerInnings=match.overs_per_innings,
                    teamA=_team_summary(teams[match.team_a_id]),
                    teamB=_team_summary(teams[match.team_b_id]),
                    cycle=cycle.cycle_number if cycle else None,
                    innings=inn.innings_no if inn else None,
                    lastSeq=_last_seq_from_match(match),
                    battingTeam=bat_code,
                    bowlingTeam=bowl_code,
                    scoreboard=scoreboard,
                )
            )
        return MatchesListResponse(matches=items)
    finally:
        db.commit()


def get_match_detail_snapshot(db: Session, match_id: str) -> MatchDetailResponse:
    """Return full match detail & deterministic scorecards from ONE MVCC snapshot."""
    begin_repeatable_read_ro(db)
    try:
        match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
        if match is None:
            raise MatchNotFoundError(f"Match '{match_id}' not found.")

        teams = {
            t.id: t
            for t in db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
            .scalars()
            .all()
        }
        team_codes = {tid: t.short_code for tid, t in teams.items()}

        players = (
            db.execute(
                select(Player)
                .where(Player.team_id.in_([match.team_a_id, match.team_b_id]))
                .order_by(Player.team_id.asc(), Player.batting_order.asc())
            )
            .scalars()
            .all()
        )
        players_by_team: dict[UUID, list[Player]] = {match.team_a_id: [], match.team_b_id: []}
        player_names: dict[UUID, str] = {}
        player_orders: dict[str, int] = {}
        for p in players:
            players_by_team[p.team_id].append(p)
            player_names[p.id] = p.name
            player_orders[str(p.id)] = p.batting_order

        active_cycle = db.execute(
            select(MatchCycle).where(
                MatchCycle.match_id == match.id,
                MatchCycle.status == "active",
            )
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
        latest_summary: CycleResultSummary | None = None
        if latest_completed is not None:
            winner_team = (
                _team_summary(teams[latest_completed.winner_team_id])
                if latest_completed.winner_team_id is not None
                else None
            )
            latest_summary = CycleResultSummary(
                cycle=latest_completed.cycle_number,
                winnerTeam=winner_team,
                resultSummary=latest_completed.result_summary,
                endedAt=to_utc_iso(latest_completed.ended_at)
                if latest_completed.ended_at
                else None,
            )

        innings_details: list[InningsDetail] = []
        active_innings_no: int | None = None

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
            cycle_numbers = {active_cycle.id: active_cycle.cycle_number}
            innings_meta = {
                inn.id: (inn.innings_no, inn.batting_team_id, inn.bowling_team_id, inn.target_runs)
                for inn in cycle_innings
            }

            for inn in cycle_innings:
                if inn.status == "in_progress":
                    active_innings_no = inn.innings_no

                bat_players = players_by_team[inn.batting_team_id]
                bowl_players = players_by_team[inn.bowling_team_id]
                state, _ = _reconstruct_active_innings(
                    db,
                    match=match,
                    cycle=active_cycle,
                    innings=inn,
                    batting_players=bat_players,
                    bowling_players=bowl_players,
                )

                batting_rows = [
                    BatterScorecardRow(
                        playerId=bs.player_id,
                        name=player_names[UUID(bs.player_id)],
                        battingOrder=player_orders[bs.player_id],
                        runs=bs.runs,
                        balls=bs.balls_faced,
                        fours=bs.fours,
                        sixes=bs.sixes,
                        strikeRate=bs.strike_rate,
                        isOut=bs.is_out,
                        dismissalType=bs.dismissal_type.value if bs.dismissal_type else None,
                    )
                    for bs in state.batter_stats
                ]

                bowling_rows = [
                    BowlerScorecardRow(
                        playerId=bw.player_id,
                        name=player_names[UUID(bw.player_id)],
                        legalBalls=bw.legal_deliveries,
                        overs=bw.overs,
                        runsConceded=bw.runs_conceded,
                        wickets=bw.wickets,
                    )
                    for bw in state.bowler_stats
                    if bw.legal_deliveries > 0 or bw.runs_conceded > 0 or bw.wickets > 0
                ]

                # Current over includes ALL deliveries (legal + illegal) belonging to that over.
                current_over_no = (
                    (inn.legal_deliveries // 6) + 1
                    if inn.status == "in_progress"
                    else max(((inn.legal_deliveries - 1) // 6) + 1, 1)
                )
                over_rows = db.execute(
                    select(Delivery, AICommentary.source, AICommentary.text)
                    .outerjoin(AICommentary, AICommentary.delivery_id == Delivery.id)
                    .where(
                        Delivery.innings_id == inn.id,
                        Delivery.over_no == current_over_no,
                    )
                    .order_by(Delivery.delivery_index.asc())
                ).all()
                over_events = [
                    BallEvent.model_validate(
                        _build_ball_event_from_row(
                            delivery=d,
                            commentary_source=c_src,
                            commentary_text=c_txt,
                            cycle_numbers=cycle_numbers,
                            innings_meta=innings_meta,
                            team_codes=team_codes,
                            player_names=player_names,
                        )
                    )
                    for d, c_src, c_txt in over_rows
                ]

                innings_details.append(
                    InningsDetail(
                        inningsNo=inn.innings_no,
                        status=inn.status,
                        battingTeam=_team_summary(teams[inn.batting_team_id]),
                        bowlingTeam=_team_summary(teams[inn.bowling_team_id]),
                        totalRuns=inn.total_runs,
                        wickets=inn.wickets,
                        legalDeliveries=inn.legal_deliveries,
                        overs=format_overs(inn.legal_deliveries),
                        runRate=calculate_run_rate(inn.total_runs, inn.legal_deliveries),
                        target=inn.target_runs,
                        strikerId=state.striker_id if inn.status == "in_progress" else None,
                        nonStrikerId=state.non_striker_id if inn.status == "in_progress" else None,
                        currentBowlerId=(
                            state.current_bowler_id if inn.status == "in_progress" else None
                        ),
                        battingScorecard=batting_rows,
                        bowlingScorecard=bowling_rows,
                        currentOverDeliveries=over_events,
                    )
                )

        return MatchDetailResponse(
            id=match.id,
            title=match.title,
            status=match.status,
            oversPerInnings=match.overs_per_innings,
            teamA=_team_summary(teams[match.team_a_id]),
            teamB=_team_summary(teams[match.team_b_id]),
            lastSeq=_last_seq_from_match(match),
            cycle=active_cycle.cycle_number if active_cycle else None,
            activeInningsNo=active_innings_no,
            innings=innings_details,
            latestCompletedCycle=latest_summary,
        )
    finally:
        db.commit()


@dataclass(frozen=True, slots=True)
class ReplayContext:
    match_id: str
    since: int
    high_water_mark: int
    cycle_numbers: dict[UUID, int]
    innings_meta: dict[UUID, tuple[int, UUID, UUID, int | None]]
    team_codes: dict[UUID, str]
    player_names: dict[UUID, str]


def prepare_replay_context(db: Session, match_id: str, since: int) -> ReplayContext | None:
    """Open REPEATABLE READ RO snapshot, validate match, capture HWM, and bulk-load lookups.

    Returns None if since >= high_water_mark (caller returns {"balls":[]} immediately).
    Caller owns closing db on the streaming path.
    """
    begin_repeatable_read_ro(db)
    match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
    if match is None:
        db.rollback()
        raise MatchNotFoundError(f"Match '{match_id}' not found.")

    # Backward index scan on uq_deliveries_match_seq -> O(log N), zero write locks.
    hwm = int(
        db.execute(
            select(func.coalesce(func.max(Delivery.seq), 0)).where(Delivery.match_id == match_id)
        ).scalar_one()
    )
    if since >= hwm:
        db.commit()
        return None

    # Bulk-load compact lookup dictionaries ONCE per request (zero N+1 queries).
    teams = (
        db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
        .scalars()
        .all()
    )
    team_codes = {t.id: t.short_code for t in teams}
    players = (
        db.execute(select(Player).where(Player.team_id.in_([match.team_a_id, match.team_b_id])))
        .scalars()
        .all()
    )
    player_names = {p.id: p.name for p in players}

    cycles = db.execute(select(MatchCycle).where(MatchCycle.match_id == match_id)).scalars().all()
    cycle_numbers = {c.id: c.cycle_number for c in cycles}
    cycle_ids = list(cycle_numbers.keys())

    innings_meta: dict[UUID, tuple[int, UUID, UUID, int | None]] = {}
    if cycle_ids:
        for inn in db.execute(select(Innings).where(Innings.cycle_id.in_(cycle_ids))).scalars():
            innings_meta[inn.id] = (
                inn.innings_no,
                inn.batting_team_id,
                inn.bowling_team_id,
                inn.target_runs,
            )

    return ReplayContext(
        match_id=match_id,
        since=since,
        high_water_mark=hwm,
        cycle_numbers=cycle_numbers,
        innings_meta=innings_meta,
        team_codes=team_codes,
        player_names=player_names,
    )


def stream_replay_json(
    db: Session,
    ctx: ReplayContext,
    *,
    chunk_size: int = REPLAY_CHUNK_SIZE,
) -> Iterator[bytes]:
    """Stream exact JSON '{"balls":[...]}' in bounded keyset chunks up to ctx.high_water_mark."""
    cursor = ctx.since
    first = True
    try:
        yield b'{"balls":['
        while True:
            rows = db.execute(
                select(Delivery, AICommentary.source, AICommentary.text)
                .outerjoin(AICommentary, AICommentary.delivery_id == Delivery.id)
                .where(
                    Delivery.match_id == ctx.match_id,
                    Delivery.seq > cursor,
                    Delivery.seq <= ctx.high_water_mark,
                )
                .order_by(Delivery.seq.asc())
                .limit(chunk_size)
            ).all()
            if not rows:
                break

            buf: list[str] = []
            for delivery, c_src, c_txt in rows:
                event = _build_ball_event_from_row(
                    delivery=delivery,
                    commentary_source=c_src,
                    commentary_text=c_txt,
                    cycle_numbers=ctx.cycle_numbers,
                    innings_meta=ctx.innings_meta,
                    team_codes=ctx.team_codes,
                    player_names=ctx.player_names,
                )
                validated = BallEvent.model_validate(event).model_dump()
                prefix = "" if first else ","
                buf.append(prefix + json.dumps(validated, separators=(",", ":")))
                first = False
                cursor = delivery.seq

            yield "".join(buf).encode("utf-8")
        yield b"]}"
    finally:
        # Always end snapshot cleanly & release DB connection on completion or client disconnect.
        try:
            db.commit()
        finally:
            db.close()

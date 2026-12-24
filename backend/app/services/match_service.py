from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cricket import (
    BallOutcome,
    DeliveryEvent,
    DeliveryGenerator,
    DismissalType,
    InningsState,
    apply_delivery,
    calculate_run_rate,
    create_initial_innings_state,
    format_overs,
)
from app.db.models import (
    AICommentary,
    Delivery,
    Innings,
    Match,
    MatchCycle,
    OverSummary,
    Player,
    Team,
    WSOutbox,
)
from app.services.events import build_canonical_ball_event
from app.services.match_seed import derive_cycle_seed, derive_innings_seed
from app.services.predictions import (
    settle_completed_over_in_tx,
    void_remaining_predictions_in_tx,
)

logger = logging.getLogger(__name__)


class MatchNotFoundError(LookupError):
    """Raised when the requested match ID does not exist."""


class CorruptMatchStateError(RuntimeError):
    """Raised when database match/cycle/innings hierarchy violates invariants."""


def _delivery_row_to_event(row: Delivery) -> DeliveryEvent:
    """Reconstruct a pure M04 DeliveryEvent from a persisted Delivery row."""
    wides = row.runs_extras if row.extra_type == "wide" else 0
    no_balls = 1 if row.extra_type == "no_ball" else 0
    byes = row.runs_extras if row.extra_type == "bye" else 0
    leg_byes = row.runs_extras if row.extra_type == "leg_bye" else 0
    is_boundary = row.extra_type not in ("wide", "bye", "leg_bye") and row.runs_batter in (4, 6)

    if row.extra_type == "wide":
        completed_running_runs = wides - 1
    elif row.extra_type == "bye":
        completed_running_runs = byes
    elif row.extra_type == "leg_bye":
        completed_running_runs = leg_byes
    else:
        completed_running_runs = 0 if is_boundary else row.runs_batter

    return DeliveryEvent(
        bowler_id=str(row.bowler_id),
        runs_batter=row.runs_batter,
        wides=wides,
        no_balls=no_balls,
        byes=byes,
        leg_byes=leg_byes,
        completed_running_runs=completed_running_runs,
        is_boundary=is_boundary,
        is_wicket=row.is_wicket,
        dismissal_type=DismissalType(row.dismissal_type) if row.dismissal_type else None,
        dismissed_player_id=str(row.dismissed_player_id) if row.dismissed_player_id else None,
    )


def _format_template_commentary(
    *,
    outcome: BallOutcome,
    batter_name: str,
    bowler_name: str,
    dismissed_name: str | None,
) -> str:
    """Deterministic factual template commentary (NEVER labeled as AI-generated)."""
    label = (
        f"{outcome.over_no - 1}.{outcome.ball_in_over}"
        if outcome.ball_in_over is not None
        else f"Ov {outcome.over_no} (extra)"
    )
    if outcome.is_wicket:
        reason = outcome.dismissal_type.value.replace("_", " ") if outcome.dismissal_type else "out"
        out_who = dismissed_name or batter_name
        return f"{label}: WICKET! {out_who} {reason} ({bowler_name} bowling)."
    if outcome.extra_type == "wide":
        return f"{label}: Wide ball from {bowler_name}, {outcome.total_runs} extra run(s)."
    if outcome.extra_type == "no_ball":
        return f"{label}: No-ball from {bowler_name}, {outcome.total_runs} run(s) added."
    if outcome.extra_type == "bye":
        return f"{label}: {outcome.runs_extras} bye(s), {batter_name} faces {bowler_name}."
    if outcome.extra_type == "leg_bye":
        return f"{label}: {outcome.runs_extras} leg-bye(s), {batter_name} faces {bowler_name}."
    if outcome.runs_batter == 6:
        return f"{label}: SIX! {batter_name} launches {bowler_name} over the boundary."
    if outcome.runs_batter == 4:
        return f"{label}: FOUR! {batter_name} finds the rope off {bowler_name}."
    if outcome.runs_batter == 0:
        return f"{label}: Dot ball, {bowler_name} keeps {batter_name} quiet."
    return f"{label}: {outcome.runs_batter} run(s), {batter_name} off {bowler_name}."


def _verify_active_hierarchy(
    match: Match,
    cycle: MatchCycle,
    innings: Innings,
) -> None:
    if cycle.match_id != match.id:
        raise CorruptMatchStateError("Cycle does not belong to match.")
    if innings.cycle_id != cycle.id:
        raise CorruptMatchStateError("Innings does not belong to active cycle.")
    if cycle.status != "active":
        raise CorruptMatchStateError("Cycle is not active.")
    if innings.status != "in_progress":
        raise CorruptMatchStateError("Innings is not in_progress.")


def _reconstruct_active_innings(
    db: Session,
    *,
    match: Match,
    cycle: MatchCycle,
    innings: Innings,
    batting_players: list[Player],
    bowling_players: list[Player],
) -> tuple[InningsState, dict[str, Any] | None]:
    """Bounded recovery: loads ONLY the active innings's deliveries (O(balls in innings))."""
    batting_order = tuple(str(p.id) for p in batting_players)
    bowling_squad = tuple(str(p.id) for p in bowling_players)
    bowler_candidates = [
        str(p.id) for p in bowling_players if p.player_role in ("bowler", "all_rounder")
    ] or list(bowling_squad[-5:])

    state = create_initial_innings_state(
        innings_no=innings.innings_no,  # type: ignore[arg-type]
        overs_per_innings=match.overs_per_innings,
        batting_order=batting_order,
        bowling_squad=tuple(bowler_candidates),
        opening_bowler_id=bowler_candidates[0],
        target_runs=innings.target_runs,
    )

    rows = (
        db.execute(
            select(Delivery)
            .where(Delivery.innings_id == innings.id)
            .order_by(Delivery.delivery_index.asc())
        )
        .scalars()
        .all()
    )

    last_rng_state: dict[str, Any] | None = None
    for row in rows:
        if row.match_id != match.id or row.cycle_id != cycle.id or row.innings_id != innings.id:
            raise CorruptMatchStateError(
                f"Delivery seq={row.seq} violates match/cycle/innings hierarchy."
            )
        event = _delivery_row_to_event(row)
        outcome = apply_delivery(state, event)
        state = outcome.state
        if (
            state.total_runs != row.post_runs
            or state.wickets != row.post_wickets
            or state.legal_deliveries != row.post_legal_balls
        ):
            raise CorruptMatchStateError(
                f"Reconstructed state diverges from committed delivery seq={row.seq}."
            )
        last_rng_state = row.rng_state

    if (
        state.total_runs != innings.total_runs
        or state.wickets != innings.wickets
        or state.legal_deliveries != innings.legal_deliveries
    ):
        raise CorruptMatchStateError("Reconstructed innings state diverges from innings totals.")

    return state, last_rng_state


def verify_delivery_hierarchy(
    db: Session,
    *,
    match_id: str,
    cycle_id: UUID,
    innings_id: UUID,
) -> tuple[Match, MatchCycle, Innings]:
    """Verify match_id, cycle_id, and innings_id belong to the same active hierarchy."""
    match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
    if match is None:
        raise MatchNotFoundError(f"Match '{match_id}' not found.")
    cycle = db.execute(select(MatchCycle).where(MatchCycle.id == cycle_id)).scalar_one_or_none()
    innings = db.execute(select(Innings).where(Innings.id == innings_id)).scalar_one_or_none()
    if cycle is None or innings is None:
        raise CorruptMatchStateError("Referenced cycle or innings does not exist.")
    _verify_active_hierarchy(match, cycle, innings)
    return match, cycle, innings


def advance_match_delivery(
    db: Session,
    match_id: str,
    *,
    base_seed: int = 20261221,
    event_override: DeliveryEvent | None = None,
) -> dict[str, Any]:
    """Advance a match by exactly one delivery inside ONE atomic DB transaction.

    Shared by both the background simulator and admin POST /api/matches/{id}/simulate.
    Never publishes directly to WebSockets from inside the transaction.
    """
    try:
        # 1. Lock match row first (serializes simulator + concurrent admin requests).
        match = db.execute(
            select(Match).where(Match.id == match_id).with_for_update()
        ).scalar_one_or_none()
        if match is None:
            raise MatchNotFoundError(f"Match '{match_id}' not found.")

        # 2. Load the unique active cycle (DB partial unique guarantees <= 1).
        active_cycles = (
            db.execute(
                select(MatchCycle)
                .where(MatchCycle.match_id == match.id, MatchCycle.status == "active")
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if len(active_cycles) != 1:
            raise CorruptMatchStateError(
                f"Expected exactly 1 active cycle for '{match.id}', found {len(active_cycles)}."
            )
        cycle = active_cycles[0]

        # 3. Lock the single in_progress innings within that active cycle.
        active_innings_rows = (
            db.execute(
                select(Innings)
                .where(Innings.cycle_id == cycle.id, Innings.status == "in_progress")
                .with_for_update()
            )
            .scalars()
            .all()
        )
        if len(active_innings_rows) != 1:
            raise CorruptMatchStateError(
                f"Expected exactly 1 in_progress innings in cycle {cycle.id}, "
                f"found {len(active_innings_rows)}."
            )
        innings = active_innings_rows[0]
        _verify_active_hierarchy(match, cycle, innings)

        # 4. Load rosters (fixed 11 + 11 = 22 rows).
        batting_players = (
            db.execute(
                select(Player)
                .where(Player.team_id == innings.batting_team_id)
                .order_by(Player.batting_order.asc())
            )
            .scalars()
            .all()
        )
        bowling_players = (
            db.execute(
                select(Player)
                .where(Player.team_id == innings.bowling_team_id)
                .order_by(Player.batting_order.asc())
            )
            .scalars()
            .all()
        )
        player_names = {str(p.id): p.name for p in (*batting_players, *bowling_players)}

        team_rows = (
            db.execute(select(Team).where(Team.id.in_([match.team_a_id, match.team_b_id])))
            .scalars()
            .all()
        )
        team_codes = {t.id: t.short_code for t in team_rows}
        team_names = {t.id: t.name for t in team_rows}

        # 5. Reconstruct ONLY the active innings state + last committed RNG state.
        state, last_rng_state = _reconstruct_active_innings(
            db,
            match=match,
            cycle=cycle,
            innings=innings,
            batting_players=list(batting_players),
            bowling_players=list(bowling_players),
        )

        # 6. Build isolated RNG from committed DB state (rollback never leaks RNG state).
        gen = DeliveryGenerator(seed=derive_innings_seed(cycle.seed, innings.innings_no))
        if last_rng_state is not None:
            gen.set_state(last_rng_state)

        event = event_override if event_override is not None else gen.next_delivery(state)
        post_rng_state = gen.get_state()

        # 7. Apply pure deterministic M04 rules.
        outcome = apply_delivery(state, event)

        # 8. Allocate monotonic match sequence (next_seq = NEXT sequence to allocate).
        if match.next_seq < 1:
            raise CorruptMatchStateError("matches.next_seq must be >= 1 before allocation.")
        seq = match.next_seq
        match.next_seq = seq + 1

        # 9. Persist Delivery (denormalized keys guaranteed by _verify_active_hierarchy).
        delivery = Delivery(
            match_id=match.id,
            seq=seq,
            cycle_id=cycle.id,
            innings_id=innings.id,
            delivery_index=outcome.delivery_index,
            over_no=outcome.over_no,
            ball_in_over=outcome.ball_in_over,
            is_legal=outcome.is_legal,
            extra_type=outcome.extra_type,
            runs_batter=outcome.runs_batter,
            runs_extras=outcome.runs_extras,
            total_runs=outcome.total_runs,
            is_wicket=outcome.is_wicket,
            dismissal_type=outcome.dismissal_type.value if outcome.dismissal_type else None,
            batter_id=UUID(outcome.striker_id),
            non_striker_id=UUID(outcome.non_striker_id),
            bowler_id=UUID(outcome.bowler_id),
            dismissed_player_id=(
                UUID(outcome.dismissed_player_id) if outcome.dismissed_player_id else None
            ),
            post_runs=outcome.state.total_runs,
            post_wickets=outcome.state.wickets,
            post_legal_balls=outcome.state.legal_deliveries,
            rng_state=post_rng_state,
        )
        db.add(delivery)
        db.flush()

        # 10. Update authoritative innings totals.
        innings.total_runs = outcome.state.total_runs
        innings.wickets = outcome.state.wickets
        innings.legal_deliveries = outcome.state.legal_deliveries

        # 11. Create or update OverSummary (does NOT settle predictions — M08).
        over_summary = db.execute(
            select(OverSummary)
            .where(OverSummary.innings_id == innings.id, OverSummary.over_no == outcome.over_no)
            .with_for_update()
        ).scalar_one_or_none()
        if over_summary is None:
            over_summary = OverSummary(
                innings_id=innings.id,
                over_no=outcome.over_no,
                bowler_id=UUID(outcome.bowler_id),
                runs_total=outcome.total_runs,
                wickets=1 if outcome.is_wicket else 0,
                legal_balls=1 if outcome.is_legal else 0,
                is_complete=outcome.over_completed,
            )
            db.add(over_summary)
        else:
            over_summary.runs_total += outcome.total_runs
            over_summary.wickets += 1 if outcome.is_wicket else 0
            over_summary.legal_balls += 1 if outcome.is_legal else 0
            over_summary.is_complete = over_summary.legal_balls == 6

        # 12. Insert exactly one factual template commentary row (updated to 'ai' in M11).
        template_text = _format_template_commentary(
            outcome=outcome,
            batter_name=player_names[outcome.striker_id],
            bowler_name=player_names[outcome.bowler_id],
            dismissed_name=(
                player_names[outcome.dismissed_player_id] if outcome.dismissed_player_id else None
            ),
        )
        db.add(
            AICommentary(
                delivery_id=delivery.id,
                match_id=match.id,
                seq=seq,
                text=template_text,
                source="template",
                model=None,
            )
        )

        # 13. Settle completed over FIRST, then handle innings/cycle transition + voiding.
        now_utc = datetime.now(UTC)
        transition: str | None = None
        cycle_result: str | None = None
        settled_predictions = 0
        voided_predictions = 0

        if outcome.over_completed:
            db.flush()
            settled_predictions = settle_completed_over_in_tx(
                db,
                match_id=match.id,
                cycle_number=cycle.cycle_number,
                innings=innings,
                over_summary=over_summary,
                triggering_seq=seq,
                now_utc=now_utc,
            )

        if outcome.innings_completed:
            # Any predictions left pending are partial-over or future undelivered overs -> void.
            voided_predictions = void_remaining_predictions_in_tx(db, innings_id=innings.id)
            innings.status = "completed"
            innings.completed_at = now_utc

            if innings.innings_no == 1:
                transition = "innings_2_started"
                next_innings = Innings(
                    cycle_id=cycle.id,
                    innings_no=2,
                    batting_team_id=innings.bowling_team_id,
                    bowling_team_id=innings.batting_team_id,
                    target_runs=outcome.state.total_runs + 1,
                    status="in_progress",
                )
                db.add(next_innings)
                db.flush()
            else:
                transition = "cycle_rolled_over"
                inn1 = db.execute(
                    select(Innings).where(Innings.cycle_id == cycle.id, Innings.innings_no == 1)
                ).scalar_one()
                inn1_total = inn1.total_runs
                inn2_total = outcome.state.total_runs

                if inn2_total > inn1_total:
                    winner_id = innings.batting_team_id
                    wickets_left = 10 - outcome.state.wickets
                    cycle_result = f"{team_names[winner_id]} won by {wickets_left} wicket(s)"
                elif inn1_total > inn2_total:
                    winner_id = inn1.batting_team_id
                    margin = inn1_total - inn2_total
                    cycle_result = f"{team_names[winner_id]} won by {margin} run(s)"
                else:
                    winner_id = None
                    cycle_result = f"Match tied ({inn1_total} each)"

                cycle.status = "completed"
                cycle.ended_at = now_utc
                cycle.winner_team_id = winner_id
                cycle.result_summary = cycle_result
                db.flush()

                next_cycle_no = cycle.cycle_number + 1
                next_cycle = MatchCycle(
                    match_id=match.id,
                    cycle_number=next_cycle_no,
                    seed=derive_cycle_seed(base_seed, next_cycle_no),
                    status="active",
                )
                db.add(next_cycle)
                db.flush()

                # Alternate who bats first on each new cycle.
                bat_first = match.team_b_id if next_cycle_no % 2 == 0 else match.team_a_id
                bowl_first = match.team_a_id if bat_first == match.team_b_id else match.team_b_id
                db.add(
                    Innings(
                        cycle_id=next_cycle.id,
                        innings_no=1,
                        batting_team_id=bat_first,
                        bowling_team_id=bowl_first,
                        status="in_progress",
                    )
                )
                db.flush()

        # 14. Build canonical ball event payload & write transactional ws_outbox row.
        payload = build_canonical_ball_event(
            seq=seq,
            match_id=match.id,
            cycle_number=cycle.cycle_number,
            innings_no=innings.innings_no,
            over_no=outcome.over_no,
            ball_in_over=outcome.ball_in_over,
            delivery_index=outcome.delivery_index,
            is_legal=outcome.is_legal,
            extra_type=outcome.extra_type,
            runs_batter=outcome.runs_batter,
            runs_extras=outcome.runs_extras,
            total_runs=outcome.total_runs,
            is_wicket=outcome.is_wicket,
            dismissal_type=outcome.dismissal_type.value if outcome.dismissal_type else None,
            batter_id=outcome.striker_id,
            batter_name=player_names[outcome.striker_id],
            non_striker_id=outcome.non_striker_id,
            non_striker_name=player_names[outcome.non_striker_id],
            bowler_id=outcome.bowler_id,
            bowler_name=player_names[outcome.bowler_id],
            batting_team_code=team_codes[innings.batting_team_id],
            bowling_team_code=team_codes[innings.bowling_team_id],
            post_runs=outcome.state.total_runs,
            post_wickets=outcome.state.wickets,
            post_legal_balls=outcome.state.legal_deliveries,
            overs_display=format_overs(outcome.state.legal_deliveries),
            run_rate=calculate_run_rate(outcome.state.total_runs, outcome.state.legal_deliveries),
            target_runs=innings.target_runs,
            commentary={"source": "template", "text": template_text},
            transition=transition,
            cycle_result=cycle_result,
            created_at=delivery.created_at if delivery.created_at else now_utc,
        )

        db.add(
            WSOutbox(
                match_id=match.id,
                idempotency_key=f"ball:{match.id}:{seq}",
                seq=seq,
                event_type="ball",
                payload=payload,
            )
        )

        db.commit()
        if settled_predictions or voided_predictions:
            logger.info(
                "Prediction lifecycle updated (match_id=%s, seq=%d, settled=%d, voided=%d)",
                match.id,
                seq,
                settled_predictions,
                voided_predictions,
            )
        return payload
    except Exception:
        db.rollback()
        raise

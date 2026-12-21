from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Literal

CompletionReason = Literal["overs_complete", "all_out", "target_reached"]


class DismissalType(StrEnum):
    BOWLED = "bowled"
    CAUGHT = "caught"
    LBW = "lbw"
    RUN_OUT = "run_out"
    STUMPED = "stumped"
    HIT_WICKET = "hit_wicket"


_BOWLER_CREDITABLE_DISMISSALS: frozenset[DismissalType] = frozenset(
    {
        DismissalType.BOWLED,
        DismissalType.CAUGHT,
        DismissalType.LBW,
        DismissalType.STUMPED,
        DismissalType.HIT_WICKET,
    }
)


class InvalidDeliveryError(ValueError):
    """Raised when a delivery event or innings state violates supported scoring rules."""


def is_bowler_creditable(dismissal_type: DismissalType) -> bool:
    return dismissal_type in _BOWLER_CREDITABLE_DISMISSALS


def format_overs(legal_deliveries: int) -> str:
    """Format completed overs and legal balls as 'O.B' (e.g., 26 -> '4.2')."""
    if legal_deliveries < 0:
        raise InvalidDeliveryError("legal_deliveries must be non-negative.")
    completed_overs, balls = divmod(legal_deliveries, 6)
    return f"{completed_overs}.{balls}"


def calculate_run_rate(total_runs: int, legal_deliveries: int) -> float:
    """Return runs per over rounded deterministically to 2 decimal places (0.0 at 0 balls)."""
    if total_runs < 0 or legal_deliveries < 0:
        raise InvalidDeliveryError("total_runs and legal_deliveries must be non-negative.")
    if legal_deliveries == 0:
        return 0.0
    return round((total_runs * 6) / legal_deliveries, 2)


def calculate_strike_rate(runs: int, balls_faced: int) -> float:
    """Return runs per 100 balls rounded deterministically to 2 decimal places (0.0 at 0 balls)."""
    if runs < 0 or balls_faced < 0:
        raise InvalidDeliveryError("runs and balls_faced must be non-negative.")
    if balls_faced == 0:
        return 0.0
    return round((runs * 100) / balls_faced, 2)


@dataclass(frozen=True, slots=True)
class BatterStats:
    player_id: str
    runs: int = 0
    balls_faced: int = 0
    fours: int = 0
    sixes: int = 0
    is_out: bool = False
    dismissal_type: DismissalType | None = None

    @property
    def strike_rate(self) -> float:
        return calculate_strike_rate(self.runs, self.balls_faced)


@dataclass(frozen=True, slots=True)
class BowlerStats:
    player_id: str
    legal_deliveries: int = 0
    runs_conceded: int = 0
    wickets: int = 0

    @property
    def overs(self) -> str:
        return format_overs(self.legal_deliveries)


@dataclass(frozen=True, slots=True)
class InningsState:
    innings_no: Literal[1, 2]
    overs_per_innings: int
    batting_order: tuple[str, ...]
    bowling_squad: tuple[str, ...]
    striker_id: str
    non_striker_id: str
    current_bowler_id: str
    next_batter_index: int
    target_runs: int | None = None
    total_runs: int = 0
    wickets: int = 0
    legal_deliveries: int = 0
    delivery_index: int = 0
    batter_stats: tuple[BatterStats, ...] = ()
    bowler_stats: tuple[BowlerStats, ...] = ()
    is_complete: bool = False
    completion_reason: CompletionReason | None = None

    @property
    def formatted_overs(self) -> str:
        return format_overs(self.legal_deliveries)

    @property
    def run_rate(self) -> float:
        return calculate_run_rate(self.total_runs, self.legal_deliveries)

    @property
    def max_wickets(self) -> int:
        return len(self.batting_order) - 1

    def get_batter(self, player_id: str) -> BatterStats:
        for b in self.batter_stats:
            if b.player_id == player_id:
                return b
        raise InvalidDeliveryError(f"Unknown batter player_id: {player_id}")

    def get_bowler(self, player_id: str) -> BowlerStats:
        for b in self.bowler_stats:
            if b.player_id == player_id:
                return b
        raise InvalidDeliveryError(f"Unknown bowler player_id: {player_id}")


@dataclass(frozen=True, slots=True)
class DeliveryEvent:
    """Explicit scoring components for one delivery in the supported rules subset."""

    bowler_id: str
    runs_batter: int = 0
    wides: int = 0
    no_balls: int = 0
    byes: int = 0
    leg_byes: int = 0
    completed_running_runs: int = 0
    is_boundary: bool = False
    is_wicket: bool = False
    dismissal_type: DismissalType | None = None
    dismissed_player_id: str | None = None


@dataclass(frozen=True, slots=True)
class BallOutcome:
    """Immutable result produced by apply_delivery."""

    state: InningsState
    delivery_index: int
    over_no: int
    ball_in_over: int | None
    is_legal: bool
    extra_type: Literal["wide", "no_ball", "bye", "leg_bye"] | None
    runs_batter: int
    runs_extras: int
    total_runs: int
    bowler_runs_conceded: int
    batter_ball_faced: bool
    striker_id: str
    non_striker_id: str
    bowler_id: str
    is_wicket: bool
    dismissal_type: DismissalType | None
    dismissed_player_id: str | None
    bowler_wicket_credited: bool
    over_completed: bool
    strike_rotated: bool
    innings_completed: bool
    completion_reason: CompletionReason | None


def create_initial_innings_state(
    *,
    innings_no: Literal[1, 2],
    overs_per_innings: int,
    batting_order: tuple[str, ...],
    bowling_squad: tuple[str, ...],
    opening_bowler_id: str,
    target_runs: int | None = None,
) -> InningsState:
    if innings_no not in (1, 2):
        raise InvalidDeliveryError("innings_no must be 1 or 2.")
    if overs_per_innings < 1 or overs_per_innings > 50:
        raise InvalidDeliveryError("overs_per_innings must be between 1 and 50.")
    if len(batting_order) < 2 or len(set(batting_order)) != len(batting_order):
        raise InvalidDeliveryError("batting_order must have at least 2 unique player IDs.")
    if len(bowling_squad) < 1 or len(set(bowling_squad)) != len(bowling_squad):
        raise InvalidDeliveryError("bowling_squad must have unique player IDs.")
    if set(batting_order) & set(bowling_squad):
        raise InvalidDeliveryError("Players cannot appear in both batting and bowling squads.")
    if opening_bowler_id not in bowling_squad:
        raise InvalidDeliveryError("opening_bowler_id must belong to bowling_squad.")
    if innings_no == 1 and target_runs is not None:
        raise InvalidDeliveryError("target_runs must be None for the first innings.")
    if innings_no == 2 and target_runs is not None and target_runs < 1:
        raise InvalidDeliveryError("target_runs must be >= 1 when supplied.")

    return InningsState(
        innings_no=innings_no,
        overs_per_innings=overs_per_innings,
        batting_order=tuple(batting_order),
        bowling_squad=tuple(bowling_squad),
        striker_id=batting_order[0],
        non_striker_id=batting_order[1],
        current_bowler_id=opening_bowler_id,
        next_batter_index=2,
        target_runs=target_runs,
        batter_stats=tuple(BatterStats(player_id=pid) for pid in batting_order),
        bowler_stats=tuple(BowlerStats(player_id=pid) for pid in bowling_squad),
    )


def _validate_event(
    state: InningsState, event: DeliveryEvent
) -> tuple[bool, Literal["wide", "no_ball", "bye", "leg_bye"] | None]:
    if state.is_complete:
        raise InvalidDeliveryError("Cannot apply delivery to a completed innings.")
    if state.innings_no == 1 and state.target_runs is not None:
        raise InvalidDeliveryError("First innings cannot carry a target_runs value.")

    if event.bowler_id not in state.bowling_squad:
        raise InvalidDeliveryError(f"Invalid bowler_id: {event.bowler_id}")
    if state.legal_deliveries % 6 != 0 and event.bowler_id != state.current_bowler_id:
        raise InvalidDeliveryError("Bowler cannot change mid-over.")

    if state.striker_id == state.non_striker_id:
        raise InvalidDeliveryError("Striker and non-striker must be distinct.")
    striker = state.get_batter(state.striker_id)
    non_striker = state.get_batter(state.non_striker_id)
    if striker.is_out or non_striker.is_out:
        raise InvalidDeliveryError("Dismissed batter cannot return to bat.")

    for name, val in (
        ("runs_batter", event.runs_batter),
        ("wides", event.wides),
        ("no_balls", event.no_balls),
        ("byes", event.byes),
        ("leg_byes", event.leg_byes),
        ("completed_running_runs", event.completed_running_runs),
    ):
        if val < 0:
            raise InvalidDeliveryError(f"{name} must be non-negative.")

    if event.runs_batter > 6:
        raise InvalidDeliveryError("runs_batter > 6 (overthrows) is not supported.")
    if event.no_balls > 1:
        raise InvalidDeliveryError("no_balls must be 0 or 1.")

    extra_flags = [
        ("wide", event.wides > 0),
        ("no_ball", event.no_balls > 0),
        ("bye", event.byes > 0),
        ("leg_bye", event.leg_byes > 0),
    ]
    active_extras = [label for label, present in extra_flags if present]
    if len(active_extras) > 1:
        raise InvalidDeliveryError(
            f"Combined extras {active_extras} are not supported in this rules subset."
        )

    extra_type: Literal["wide", "no_ball", "bye", "leg_bye"] | None = (
        active_extras[0] if active_extras else None  # type: ignore[assignment]
    )

    if extra_type == "wide":
        if event.runs_batter != 0:
            raise InvalidDeliveryError("Wide delivery cannot include runs_batter.")
        if event.is_boundary:
            raise InvalidDeliveryError("Boundary wides are not supported in this rules subset.")
        if event.completed_running_runs != event.wides - 1:
            raise InvalidDeliveryError("For wides, completed_running_runs must equal wides - 1.")
        is_legal = False
    elif extra_type == "no_ball":
        if event.is_boundary:
            if event.runs_batter not in (4, 6) or event.completed_running_runs != 0:
                raise InvalidDeliveryError(
                    "Boundary no-ball requires runs_batter in (4, 6) and completed_running_runs=0."
                )
        elif event.completed_running_runs != event.runs_batter:
            raise InvalidDeliveryError(
                "For non-boundary no-ball, completed_running_runs must equal runs_batter."
            )
        is_legal = False
    elif extra_type == "bye":
        if event.runs_batter != 0 or event.is_boundary:
            raise InvalidDeliveryError(
                "Byes cannot include runs_batter or boundary flag in this rules subset."
            )
        if event.completed_running_runs != event.byes:
            raise InvalidDeliveryError("For byes, completed_running_runs must equal byes.")
        is_legal = True
    elif extra_type == "leg_bye":
        if event.runs_batter != 0 or event.is_boundary:
            raise InvalidDeliveryError(
                "Leg-byes cannot include runs_batter or boundary flag in this rules subset."
            )
        if event.completed_running_runs != event.leg_byes:
            raise InvalidDeliveryError("For leg-byes, completed_running_runs must equal leg_byes.")
        is_legal = True
    else:
        if event.is_boundary:
            if event.runs_batter not in (4, 6) or event.completed_running_runs != 0:
                raise InvalidDeliveryError(
                    "Boundary delivery requires runs_batter in (4, 6) and completed_running_runs=0."
                )
        elif event.completed_running_runs != event.runs_batter:
            raise InvalidDeliveryError(
                "For non-boundary delivery, completed_running_runs must equal runs_batter."
            )
        is_legal = True

    if event.is_wicket:
        if event.dismissal_type is None or event.dismissed_player_id is None:
            raise InvalidDeliveryError("Wicket requires dismissal_type and dismissed_player_id.")
        if event.dismissed_player_id not in (state.striker_id, state.non_striker_id):
            raise InvalidDeliveryError("dismissed_player_id must be one of the active batters.")

        if extra_type == "no_ball" and event.dismissal_type != DismissalType.RUN_OUT:
            raise InvalidDeliveryError(
                f"Dismissal '{event.dismissal_type}' is invalid off a no-ball."
            )
        if extra_type == "wide" and event.dismissal_type not in (
            DismissalType.STUMPED,
            DismissalType.RUN_OUT,
        ):
            raise InvalidDeliveryError(f"Dismissal '{event.dismissal_type}' is invalid off a wide.")
        if extra_type in ("bye", "leg_bye") and event.dismissal_type != DismissalType.RUN_OUT:
            raise InvalidDeliveryError(
                f"Dismissal '{event.dismissal_type}' is invalid off {extra_type}."
            )

        if event.dismissal_type != DismissalType.RUN_OUT:
            if event.dismissed_player_id != state.striker_id:
                raise InvalidDeliveryError("Only striker can be dismissed except on a run-out.")
            if event.completed_running_runs != 0:
                raise InvalidDeliveryError(
                    "Non-run-out wicket with completed_running_runs > 0 is not supported."
                )
            if event.runs_batter != 0 or event.is_boundary:
                raise InvalidDeliveryError("Non-run-out wicket cannot also score batter runs.")
        elif event.is_boundary:
            raise InvalidDeliveryError("Run-out cannot occur on a boundary.")
    else:
        if event.dismissal_type is not None or event.dismissed_player_id is not None:
            raise InvalidDeliveryError(
                "Non-wicket delivery must not set dismissal_type or dismissed_player_id."
            )

    return is_legal, extra_type


def apply_delivery(state: InningsState, event: DeliveryEvent) -> BallOutcome:
    """Apply one delivery deterministically, returning a NEW deeply immutable state."""
    is_legal, extra_type = _validate_event(state, event)

    runs_extras = event.wides + event.no_balls + event.byes + event.leg_byes
    total_runs = event.runs_batter + runs_extras

    # Balls faced increments for legal deliveries ONLY (never wides or no-balls).
    batter_ball_faced = is_legal

    # Bowler concedes batter runs, wides, and no-ball penalty + runs; NEVER byes/leg-byes.
    bowler_runs_conceded = event.runs_batter + event.wides + event.no_balls

    # Over & ball numbering: illegal deliveries keep ball_in_over=None.
    over_no = (state.legal_deliveries // 6) + 1
    ball_in_over = ((state.legal_deliveries % 6) + 1) if is_legal else None
    new_legal_deliveries = state.legal_deliveries + (1 if is_legal else 0)
    new_delivery_index = state.delivery_index + 1
    over_completed = is_legal and (new_legal_deliveries % 6 == 0)

    # Update batter statistics defensively via tuple reconstruction.
    is_four = event.is_boundary and event.runs_batter == 4
    is_six = event.is_boundary and event.runs_batter == 6
    new_batter_stats: list[BatterStats] = []
    for bs in state.batter_stats:
        updated = bs
        if bs.player_id == state.striker_id:
            updated = replace(
                updated,
                runs=updated.runs + event.runs_batter,
                balls_faced=updated.balls_faced + (1 if batter_ball_faced else 0),
                fours=updated.fours + (1 if is_four else 0),
                sixes=updated.sixes + (1 if is_six else 0),
            )
        if event.is_wicket and bs.player_id == event.dismissed_player_id:
            updated = replace(updated, is_out=True, dismissal_type=event.dismissal_type)
        new_batter_stats.append(updated)

    # Update bowler statistics.
    bowler_wicket_credited = (
        event.is_wicket
        and event.dismissal_type is not None
        and is_bowler_creditable(event.dismissal_type)
    )
    new_bowler_stats: list[BowlerStats] = []
    for bw in state.bowler_stats:
        if bw.player_id == event.bowler_id:
            new_bowler_stats.append(
                replace(
                    bw,
                    legal_deliveries=bw.legal_deliveries + (1 if is_legal else 0),
                    runs_conceded=bw.runs_conceded + bowler_runs_conceded,
                    wickets=bw.wickets + (1 if bowler_wicket_credited else 0),
                )
            )
        else:
            new_bowler_stats.append(bw)

    # Strike rotation uses physically completed running runs, NEVER total_runs % 2.
    striker_id = state.striker_id
    non_striker_id = state.non_striker_id
    swapped_from_runs = event.completed_running_runs % 2 == 1
    if swapped_from_runs:
        striker_id, non_striker_id = non_striker_id, striker_id

    # Wicket replacement (modern caught rule: incoming batter faces next delivery
    # unless the completed over swaps ends afterward).
    new_wickets = state.wickets + (1 if event.is_wicket else 0)
    new_next_batter_index = state.next_batter_index
    if event.is_wicket and new_wickets < state.max_wickets:
        incoming_id = state.batting_order[new_next_batter_index]
        new_next_batter_index += 1
        if event.dismissal_type == DismissalType.CAUGHT:
            striker_id = incoming_id
        elif striker_id == event.dismissed_player_id:
            striker_id = incoming_id
        else:
            non_striker_id = incoming_id

    # End-of-over swap (applies even if runs on 6th legal ball already swapped ends).
    if over_completed:
        striker_id, non_striker_id = non_striker_id, striker_id

    strike_rotated = striker_id != state.striker_id
    new_total_runs = state.total_runs + total_runs

    # Innings completion (precedence: target_reached > all_out > overs_complete).
    completion_reason: CompletionReason | None = None
    if (
        state.innings_no == 2
        and state.target_runs is not None
        and new_total_runs >= state.target_runs
    ):
        completion_reason = "target_reached"
    elif new_wickets >= state.max_wickets:
        completion_reason = "all_out"
    elif new_legal_deliveries >= state.overs_per_innings * 6:
        completion_reason = "overs_complete"

    innings_completed = completion_reason is not None

    new_state = InningsState(
        innings_no=state.innings_no,
        overs_per_innings=state.overs_per_innings,
        batting_order=state.batting_order,
        bowling_squad=state.bowling_squad,
        striker_id=striker_id,
        non_striker_id=non_striker_id,
        current_bowler_id=event.bowler_id,
        next_batter_index=new_next_batter_index,
        target_runs=state.target_runs,
        total_runs=new_total_runs,
        wickets=new_wickets,
        legal_deliveries=new_legal_deliveries,
        delivery_index=new_delivery_index,
        batter_stats=tuple(new_batter_stats),
        bowler_stats=tuple(new_bowler_stats),
        is_complete=innings_completed,
        completion_reason=completion_reason,
    )

    return BallOutcome(
        state=new_state,
        delivery_index=new_delivery_index,
        over_no=over_no,
        ball_in_over=ball_in_over,
        is_legal=is_legal,
        extra_type=extra_type,
        runs_batter=event.runs_batter,
        runs_extras=runs_extras,
        total_runs=total_runs,
        bowler_runs_conceded=bowler_runs_conceded,
        batter_ball_faced=batter_ball_faced,
        striker_id=state.striker_id,
        non_striker_id=state.non_striker_id,
        bowler_id=event.bowler_id,
        is_wicket=event.is_wicket,
        dismissal_type=event.dismissal_type,
        dismissed_player_id=event.dismissed_player_id,
        bowler_wicket_credited=bowler_wicket_credited,
        over_completed=over_completed,
        strike_rotated=strike_rotated,
        innings_completed=innings_completed,
        completion_reason=completion_reason,
    )

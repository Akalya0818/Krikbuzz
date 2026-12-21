from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def to_utc_iso(dt: datetime) -> str:
    """Format a datetime consistently as timezone-aware UTC ISO-8601."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC).isoformat()
    return dt.astimezone(UTC).isoformat()


def build_canonical_ball_event(
    *,
    seq: int,
    match_id: str,
    cycle_number: int,
    innings_no: int,
    over_no: int,
    ball_in_over: int | None,
    delivery_index: int,
    is_legal: bool,
    extra_type: str | None,
    runs_batter: int,
    runs_extras: int,
    total_runs: int,
    is_wicket: bool,
    dismissal_type: str | None,
    batter_id: str,
    batter_name: str,
    non_striker_id: str,
    non_striker_name: str,
    bowler_id: str,
    bowler_name: str,
    batting_team_code: str,
    bowling_team_code: str,
    post_runs: int,
    post_wickets: int,
    post_legal_balls: int,
    overs_display: str,
    run_rate: float,
    target_runs: int | None,
    commentary: dict[str, str] | None,
    created_at: datetime,
    transition: str | None = None,
    cycle_result: str | None = None,
) -> dict[str, Any]:
    """Single canonical ball event projection shared by M05 outbox, M06 replay, and M07 WS."""
    return {
        "type": "ball",
        "v": 1,
        "seq": int(seq),
        "matchId": match_id,
        "cycle": int(cycle_number),
        "innings": int(innings_no),
        "over": int(over_no),
        "ballInOver": None if ball_in_over is None else int(ball_in_over),
        "deliveryIndex": int(delivery_index),
        "isLegal": bool(is_legal),
        "extraType": extra_type,
        "runsBatter": int(runs_batter),
        "runsExtras": int(runs_extras),
        "totalRuns": int(total_runs),
        "isWicket": bool(is_wicket),
        "dismissalType": dismissal_type,
        "batterId": batter_id,
        "batter": batter_name,
        "nonStrikerId": non_striker_id,
        "nonStriker": non_striker_name,
        "bowlerId": bowler_id,
        "bowler": bowler_name,
        "battingTeam": batting_team_code,
        "bowlingTeam": bowling_team_code,
        "scoreboard": {
            "runs": int(post_runs),
            "wickets": int(post_wickets),
            "legalDeliveries": int(post_legal_balls),
            "overs": overs_display,
            "runRate": float(run_rate),
            "target": None if target_runs is None else int(target_runs),
        },
        "commentary": commentary,
        "transition": transition,
        "cycleResult": cycle_result,
        "createdAt": to_utc_iso(created_at),
    }

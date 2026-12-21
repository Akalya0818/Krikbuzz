from __future__ import annotations

import hashlib
import logging

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db.models import Innings, Match, MatchCycle, Player, Team

logger = logging.getLogger(__name__)

# Fixed 64-bit PostgreSQL transaction-level advisory lock key for idempotent seeding.
_SEED_ADVISORY_LOCK_KEY = 202612210004

# Original fictional franchises & rosters (zero proprietary names/likenesses).
_TEAM_A_NAME = "Deccan Strikers"
_TEAM_A_CODE = "DCS"
_TEAM_A_PLAYERS: tuple[tuple[int, str, str], ...] = (
    (1, "Aarav Kulkarni", "batter"),
    (2, "Devansh Nair", "wicketkeeper"),
    (3, "Rohan Deshmukh", "batter"),
    (4, "Kabir Malhotra", "all_rounder"),
    (5, "Vikramaditya Rao", "batter"),
    (6, "Siddharth Menon", "all_rounder"),
    (7, "Pranav Joshi", "all_rounder"),
    (8, "Harshvardhan Gill", "bowler"),
    (9, "Nikhil Subramanian", "bowler"),
    (10, "Ishaan Chatterjee", "bowler"),
    (11, "Tarun Bansal", "bowler"),
)

_TEAM_B_NAME = "Coastal Falcons"
_TEAM_B_CODE = "CSF"
_TEAM_B_PLAYERS: tuple[tuple[int, str, str], ...] = (
    (1, "Karan Verma", "batter"),
    (2, "Aditya Shetty", "batter"),
    (3, "Manav Kapoor", "wicketkeeper"),
    (4, "Raghav Iyer", "all_rounder"),
    (5, "Arjun Sengupta", "batter"),
    (6, "Yashwant Pawar", "all_rounder"),
    (7, "Samarth Bhatia", "all_rounder"),
    (8, "Deepak Krishnan", "bowler"),
    (9, "Ritesh Kulkarni", "bowler"),
    (10, "Suhail Mirza", "bowler"),
    (11, "Gaurav Tiwari", "bowler"),
)


def derive_cycle_seed(base_seed: int, cycle_number: int) -> int:
    """Derive a deterministic, distinct positive 63-bit seed per match cycle."""
    digest = hashlib.blake2b(f"{base_seed}:cycle:{cycle_number}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") & ((1 << 63) - 1)


def derive_innings_seed(cycle_seed: int, innings_no: int) -> int:
    """Derive a deterministic, distinct positive 63-bit seed per innings."""
    digest = hashlib.blake2b(f"{cycle_seed}:innings:{innings_no}".encode(), digest_size=8).digest()
    return int.from_bytes(digest, "big") & ((1 << 63) - 1)


def _ensure_team_and_players(
    db: Session,
    *,
    name: str,
    short_code: str,
    roster: tuple[tuple[int, str, str], ...],
) -> Team:
    team = db.execute(select(Team).where(Team.short_code == short_code)).scalar_one_or_none()
    if team is None:
        team = Team(name=name, short_code=short_code)
        db.add(team)
        db.flush()

    existing_orders = {
        p.batting_order
        for p in db.execute(select(Player).where(Player.team_id == team.id)).scalars().all()
    }
    for batting_order, player_name, role in roster:
        if batting_order not in existing_orders:
            db.add(
                Player(
                    team_id=team.id,
                    name=player_name,
                    player_role=role,
                    batting_order=batting_order,
                )
            )
    db.flush()
    return team


def ensure_demo_match_seeded(
    db: Session,
    *,
    match_id: str = "demo",
    overs_per_innings: int = 6,
    base_seed: int = 20261221,
) -> Match:
    """Idempotently seed teams, 22 players, match, active cycle & innings 1.

    Uses a PostgreSQL transaction-level advisory lock so concurrent startup across
    multiple instances serializes safely with zero duplicate rows.
    """
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _SEED_ADVISORY_LOCK_KEY})

    team_a = _ensure_team_and_players(
        db, name=_TEAM_A_NAME, short_code=_TEAM_A_CODE, roster=_TEAM_A_PLAYERS
    )
    team_b = _ensure_team_and_players(
        db, name=_TEAM_B_NAME, short_code=_TEAM_B_CODE, roster=_TEAM_B_PLAYERS
    )

    match = db.execute(select(Match).where(Match.id == match_id)).scalar_one_or_none()
    if match is None:
        # next_seq means "next sequence number to allocate", initialized strictly to 1.
        match = Match(
            id=match_id,
            title=f"{_TEAM_A_NAME} vs {_TEAM_B_NAME}",
            team_a_id=team_a.id,
            team_b_id=team_b.id,
            overs_per_innings=overs_per_innings,
            status="live",
            next_seq=1,
        )
        db.add(match)
        db.flush()

    active_cycle = db.execute(
        select(MatchCycle).where(MatchCycle.match_id == match.id, MatchCycle.status == "active")
    ).scalar_one_or_none()
    if active_cycle is None:
        max_cycle_no = db.execute(
            select(text("COALESCE(MAX(cycle_number), 0)"))
            .select_from(MatchCycle)
            .where(MatchCycle.match_id == match.id)
        ).scalar_one()
        next_cycle_no = int(max_cycle_no) + 1
        active_cycle = MatchCycle(
            match_id=match.id,
            cycle_number=next_cycle_no,
            seed=derive_cycle_seed(base_seed, next_cycle_no),
            status="active",
        )
        db.add(active_cycle)
        db.flush()

    active_innings = db.execute(
        select(Innings).where(
            Innings.cycle_id == active_cycle.id,
            Innings.status == "in_progress",
        )
    ).scalar_one_or_none()
    if active_innings is None:
        existing_inns = (
            db.execute(select(Innings).where(Innings.cycle_id == active_cycle.id)).scalars().all()
        )
        if not existing_inns:
            active_innings = Innings(
                cycle_id=active_cycle.id,
                innings_no=1,
                batting_team_id=match.team_a_id,
                bowling_team_id=match.team_b_id,
                status="in_progress",
            )
            db.add(active_innings)
            db.flush()
        else:
            raise RuntimeError(
                f"Corrupt match state for '{match.id}': active cycle {active_cycle.id} "
                "has innings rows but none in_progress."
            )

    db.commit()
    db.refresh(match)
    logger.info(
        "Demo match seed ready (match_id=%s, next_seq=%d, cycle=%d)",
        match.id,
        match.next_seq,
        active_cycle.cycle_number,
    )
    return match

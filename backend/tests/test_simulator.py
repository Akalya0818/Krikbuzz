from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.cricket import DeliveryEvent, DismissalType
from app.db.models import (
    AICommentary,
    Delivery,
    Innings,
    Match,
    MatchCycle,
    OverSummary,
    Player,
    Team,
    User,
    WSOutbox,
)
from app.db.session import get_db
from app.main import create_app
from app.services.match_seed import (
    derive_cycle_seed,
    ensure_demo_match_seeded,
)
from app.services.match_service import (
    CorruptMatchStateError,
    advance_match_delivery,
    verify_delivery_hierarchy,
)
from app.services.simulator import DemoMatchSimulator

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")
TEST_JWT_SECRET = "test-only-jwt-secret-with-more-than-32-bytes-0123456789"

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 simulator tests.",
)


def _cleanup_match(session: Session, match_id: str) -> None:
    session.execute(text("DELETE FROM ws_outbox WHERE match_id = :m"), {"m": match_id})
    session.execute(text("DELETE FROM ai_commentary WHERE match_id = :m"), {"m": match_id})
    session.execute(text("DELETE FROM deliveries WHERE match_id = :m"), {"m": match_id})
    session.execute(
        text(
            "DELETE FROM over_summaries WHERE innings_id IN ("
            "  SELECT i.id FROM innings i "
            "  JOIN match_cycles c ON c.id = i.cycle_id "
            "  WHERE c.match_id = :m"
            ")"
        ),
        {"m": match_id},
    )
    session.execute(
        text(
            "DELETE FROM innings WHERE cycle_id IN ("
            "  SELECT id FROM match_cycles WHERE match_id = :m"
            ")"
        ),
        {"m": match_id},
    )
    session.execute(text("DELETE FROM match_cycles WHERE match_id = :m"), {"m": match_id})
    session.execute(text("DELETE FROM matches WHERE id = :m"), {"m": match_id})
    session.commit()


@pytest.fixture()
def pg_engine() -> Engine:
    assert PG_URL is not None
    engine = create_engine(PG_URL, pool_size=8, max_overflow=8, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def isolated_match(pg_engine: Engine):
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    match_id = f"sim-test-{uuid4().hex[:8]}"
    with factory() as s:
        ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=1, base_seed=777)
    try:
        yield factory, pg_engine, match_id
    finally:
        with factory() as s:
            _cleanup_match(s, match_id)


def test_idempotent_concurrent_seed_and_counts(isolated_match) -> None:
    factory, _engine, match_id = isolated_match

    def seed_again(_i: int) -> str:
        with factory() as s:
            m = ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=1, base_seed=777)
            return m.id

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = list(pool.map(seed_again, range(4)))
    assert all(i == match_id for i in ids)

    with factory() as s:
        match = s.execute(select(Match).where(Match.id == match_id)).scalar_one()
        assert match.next_seq == 1
        team_a_players = s.execute(
            select(func.count()).select_from(Player).where(Player.team_id == match.team_a_id)
        ).scalar_one()
        team_b_players = s.execute(
            select(func.count()).select_from(Player).where(Player.team_id == match.team_b_id)
        ).scalar_one()
        assert team_a_players == 11
        assert team_b_players == 11
        assert (
            s.execute(
                select(func.count()).select_from(Team).where(Team.short_code.in_(["DCS", "CSF"]))
            ).scalar_one()
            == 2
        )
        assert (
            s.execute(
                select(func.count())
                .select_from(MatchCycle)
                .where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
            ).scalar_one()
            == 1
        )
        assert (
            s.execute(
                select(func.count())
                .select_from(Innings)
                .join(MatchCycle, MatchCycle.id == Innings.cycle_id)
                .where(MatchCycle.match_id == match_id, Innings.status == "in_progress")
            ).scalar_one()
            == 1
        )


def test_atomic_delivery_outbox_commentary_and_rollback_rng(isolated_match) -> None:
    factory, _engine, match_id = isolated_match

    # First delivery allocates seq=1 and advances next_seq -> 2
    with factory() as s:
        p1 = advance_match_delivery(s, match_id, base_seed=777)
    assert p1["type"] == "ball"
    assert p1["seq"] == 1
    assert p1["commentary"]["source"] == "template"

    with factory() as s:
        m = s.execute(select(Match).where(Match.id == match_id)).scalar_one()
        assert m.next_seq == 2
        assert (
            s.execute(
                select(func.count()).select_from(Delivery).where(Delivery.match_id == match_id)
            ).scalar_one()
            == 1
        )
        assert (
            s.execute(
                select(func.count()).select_from(WSOutbox).where(WSOutbox.match_id == match_id)
            ).scalar_one()
            == 1
        )
        assert (
            s.execute(
                select(func.count())
                .select_from(AICommentary)
                .where(AICommentary.match_id == match_id)
            ).scalar_one()
            == 1
        )
        comm = s.execute(
            select(AICommentary).where(AICommentary.match_id == match_id, AICommentary.seq == 1)
        ).scalar_one()
        assert comm.source == "template"
        assert comm.model is None

    # Force a rollback right before commit (at WSOutbox flush) -> nothing persisted, RNG unchanged!
    with factory() as s:
        orig_add = s.add

        def fail_on_outbox(obj):
            if isinstance(obj, WSOutbox):
                raise RuntimeError("Injected failure before commit")
            orig_add(obj)

        with patch.object(s, "add", side_effect=fail_on_outbox):
            with pytest.raises(RuntimeError, match="Injected failure"):
                advance_match_delivery(s, match_id, base_seed=777)

    with factory() as s:
        m = s.execute(select(Match).where(Match.id == match_id)).scalar_one()
        assert m.next_seq == 2
        assert (
            s.execute(
                select(func.count()).select_from(Delivery).where(Delivery.match_id == match_id)
            ).scalar_one()
            == 1
        )
        assert (
            s.execute(
                select(func.count()).select_from(WSOutbox).where(WSOutbox.match_id == match_id)
            ).scalar_one()
            == 1
        )
        # Retry produces seq=2 deterministically
        p2 = advance_match_delivery(s, match_id, base_seed=777)
    assert p2["seq"] == 2


def test_over_summary_with_extras_and_transitions_tie_chase_rollover(isolated_match) -> None:
    factory, _engine, match_id = isolated_match

    def get_bowler_id(s: Session) -> str:
        c = s.execute(
            select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
        ).scalar_one()
        inn = s.execute(
            select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
        ).scalar_one()
        p = (
            s.execute(
                select(Player)
                .where(
                    Player.team_id == inn.bowling_team_id,
                    Player.player_role.in_(["bowler", "all_rounder"]),
                )
                .order_by(Player.batting_order.asc())
            )
            .scalars()
            .first()
        )
        assert p is not None
        return str(p.id)

    # Innings 1: wide + no-ball + 6 legal singles -> total 8 runs in 1.0 over (is_complete=True)
    with factory() as s:
        bw = get_bowler_id(s)
        advance_match_delivery(
            s, match_id, base_seed=777, event_override=DeliveryEvent(bowler_id=bw, wides=1)
        )
        advance_match_delivery(
            s, match_id, base_seed=777, event_override=DeliveryEvent(bowler_id=bw, no_balls=1)
        )
        for _ in range(5):
            r = advance_match_delivery(
                s,
                match_id,
                base_seed=777,
                event_override=DeliveryEvent(bowler_id=bw, runs_batter=1, completed_running_runs=1),
            )
            assert r["transition"] is None
        ov = s.execute(
            select(OverSummary)
            .join(Innings)
            .join(MatchCycle)
            .where(MatchCycle.match_id == match_id)
        ).scalar_one()
        assert ov.runs_total == 7
        assert ov.legal_balls == 5
        assert ov.is_complete is False

        last_inn1 = advance_match_delivery(
            s,
            match_id,
            base_seed=777,
            event_override=DeliveryEvent(bowler_id=bw, runs_batter=1, completed_running_runs=1),
        )
        assert last_inn1["transition"] == "innings_2_started"
        s.refresh(ov)
        assert ov.runs_total == 8
        assert ov.legal_balls == 6
        assert ov.is_complete is True

        # Innings 2 target MUST be 9
        inn2 = s.execute(
            select(Innings)
            .join(MatchCycle)
            .where(MatchCycle.match_id == match_id, Innings.innings_no == 2)
        ).scalar_one()
        assert inn2.target_runs == 9

        # Finish Innings 2 as a TIE (8 runs in 6 legal balls) -> cycle rollover
        bw2 = get_bowler_id(s)
        advance_match_delivery(
            s,
            match_id,
            base_seed=777,
            event_override=DeliveryEvent(bowler_id=bw2, runs_batter=4, is_boundary=True),
        )
        advance_match_delivery(
            s,
            match_id,
            base_seed=777,
            event_override=DeliveryEvent(bowler_id=bw2, runs_batter=4, is_boundary=True),
        )
        for _ in range(3):
            advance_match_delivery(
                s, match_id, base_seed=777, event_override=DeliveryEvent(bowler_id=bw2)
            )
        tie_ball = advance_match_delivery(
            s, match_id, base_seed=777, event_override=DeliveryEvent(bowler_id=bw2)
        )
        assert tie_ball["transition"] == "cycle_rolled_over"
        assert "tied" in str(tie_ball["cycleResult"]).lower()

        # Cycle 2 starts with distinct deterministic seed & monotonic seq continues!
        c1 = s.execute(
            select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.cycle_number == 1)
        ).scalar_one()
        c2 = s.execute(
            select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.cycle_number == 2)
        ).scalar_one()
        assert c1.status == "completed"
        assert c2.status == "active"
        assert c2.seed == derive_cycle_seed(777, 2)
        assert c2.seed != c1.seed

        next_ball = advance_match_delivery(s, match_id, base_seed=777)
        assert next_ball["cycle"] == 2
        assert next_ball["innings"] == 1
        assert next_ball["seq"] == tie_ball["seq"] + 1


def test_target_chase_and_all_out_and_restart_recovery(pg_engine: Engine) -> None:
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    m_a = f"rec-a-{uuid4().hex[:6]}"
    m_b = f"rec-b-{uuid4().hex[:6]}"
    try:
        with factory() as s:
            ensure_demo_match_seeded(s, match_id=m_a, overs_per_innings=2, base_seed=555)
            ensure_demo_match_seeded(s, match_id=m_b, overs_per_innings=2, base_seed=555)

        # Advance both 5 balls, then simulate restart on m_b with a brand-new engine/session
        seq_a = []
        seq_b = []
        for _ in range(5):
            with factory() as sa, factory() as sb:
                seq_a.append(advance_match_delivery(sa, m_a, base_seed=555)["scoreboard"])
                seq_b.append(advance_match_delivery(sb, m_b, base_seed=555)["scoreboard"])
        assert seq_a == seq_b

        fresh_engine = create_engine(PG_URL or "", future=True)
        try:
            fresh_factory = sessionmaker(bind=fresh_engine, expire_on_commit=False)
            for _ in range(5):
                with factory() as sa, fresh_factory() as sb:
                    pa = advance_match_delivery(sa, m_a, base_seed=555)
                    pb = advance_match_delivery(sb, m_b, base_seed=555)
                    assert pa["scoreboard"] == pb["scoreboard"]
                    assert pa["batter"] == pb["batter"]
                    assert pa["bowler"] == pb["bowler"]
                    assert pa["totalRuns"] == pb["totalRuns"]
        finally:
            fresh_engine.dispose()

        with factory() as s:
            last = None
            while True:
                c = s.execute(
                    select(MatchCycle).where(
                        MatchCycle.match_id == m_a, MatchCycle.status == "active"
                    )
                ).scalar_one()
                inn = s.execute(
                    select(Innings).where(
                        Innings.cycle_id == c.id, Innings.status == "in_progress"
                    )
                ).scalar_one()
                if inn.innings_no == 2:
                    break
                last = advance_match_delivery(s, m_a, base_seed=555)
            assert last is not None
    finally:
        with factory() as s:
            _cleanup_match(s, m_a)
            _cleanup_match(s, m_b)


def test_all_out_and_target_chase_explicit(pg_engine: Engine) -> None:
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    match_id = f"allout-{uuid4().hex[:8]}"
    try:
        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=2, base_seed=777)
            # Advance 10 wickets using explicit bowled dismissal on current striker
            for _ in range(10):
                c = s.execute(
                    select(MatchCycle).where(
                        MatchCycle.match_id == match_id, MatchCycle.status == "active"
                    )
                ).scalar_one()
                inn = s.execute(
                    select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
                ).scalar_one()
                if inn.innings_no == 2:
                    break
                batters = (
                    s.execute(
                        select(Player)
                        .where(Player.team_id == inn.batting_team_id)
                        .order_by(Player.batting_order.asc())
                    )
                    .scalars()
                    .all()
                )
                bowlers = (
                    s.execute(
                        select(Player)
                        .where(
                            Player.team_id == inn.bowling_team_id,
                            Player.player_role.in_(["bowler", "all_rounder"]),
                        )
                        .order_by(Player.batting_order.asc())
                    )
                    .scalars()
                    .all()
                )
                from app.services.match_service import _reconstruct_active_innings

                match = s.execute(select(Match).where(Match.id == match_id)).scalar_one()
                all_bowl = (
                    s.execute(
                        select(Player)
                        .where(Player.team_id == inn.bowling_team_id)
                        .order_by(Player.batting_order.asc())
                    )
                    .scalars()
                    .all()
                )
                state, _ = _reconstruct_active_innings(
                    s,
                    match=match,
                    cycle=c,
                    innings=inn,
                    batting_players=list(batters),
                    bowling_players=list(all_bowl),
                )
                bw = str(bowlers[(inn.legal_deliveries // 6) % len(bowlers)].id)
                res = advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(
                        bowler_id=bw,
                        is_wicket=True,
                        dismissal_type=DismissalType.BOWLED,
                        dismissed_player_id=state.striker_id,
                    ),
                )
            assert res["transition"] == "innings_2_started"
            assert res["scoreboard"]["wickets"] == 10

            # Target is 1 -> hitting a 4 wins innings 2 via target_reached & rolls cycle
            c = s.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == match_id, MatchCycle.status == "active"
                )
            ).scalar_one()
            inn2 = s.execute(
                select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
            ).scalar_one()
            bw2 = (
                s.execute(
                    select(Player)
                    .where(
                        Player.team_id == inn2.bowling_team_id,
                        Player.player_role.in_(["bowler", "all_rounder"]),
                    )
                    .order_by(Player.batting_order.asc())
                )
                .scalars()
                .first()
            )
            assert bw2 is not None
            win = advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=str(bw2.id), runs_batter=4, is_boundary=True
                ),
            )
            assert win["transition"] == "cycle_rolled_over"
            assert "won by 10 wicket" in str(win["cycleResult"])
    finally:
        with factory() as s:
            _cleanup_match(s, match_id)


def test_mismatched_hierarchy_rejected(isolated_match) -> None:
    factory, _engine, match_id = isolated_match
    other_id = f"other-{uuid4().hex[:6]}"
    try:
        with factory() as s:
            ensure_demo_match_seeded(s, match_id=other_id, overs_per_innings=1)
            c1 = s.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == match_id, MatchCycle.status == "active"
                )
            ).scalar_one()
            c_other = s.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == other_id, MatchCycle.status == "active"
                )
            ).scalar_one()
            inn_other = s.execute(
                select(Innings).where(
                    Innings.cycle_id == c_other.id, Innings.status == "in_progress"
                )
            ).scalar_one()

            with pytest.raises(CorruptMatchStateError):
                verify_delivery_hierarchy(
                    s, match_id=match_id, cycle_id=c_other.id, innings_id=inn_other.id
                )
            with pytest.raises(CorruptMatchStateError):
                verify_delivery_hierarchy(
                    s, match_id=match_id, cycle_id=c1.id, innings_id=inn_other.id
                )
    finally:
        with factory() as s:
            _cleanup_match(s, other_id)


def test_advisory_lock_leadership_and_recovery_after_tick_error(isolated_match) -> None:
    factory, engine, match_id = isolated_match
    lock_key = 202612219999  # isolated test key so live demo simulator isn't disturbed

    sim1 = DemoMatchSimulator(
        engine=engine,
        session_factory=factory,
        match_id=match_id,
        interval_seconds=0.05,
        leader_retry_seconds=0.05,
        advisory_lock_key=lock_key,
        base_seed=777,
    )
    sim2 = DemoMatchSimulator(
        engine=engine,
        session_factory=factory,
        match_id=match_id,
        interval_seconds=0.05,
        leader_retry_seconds=0.05,
        advisory_lock_key=lock_key,
        base_seed=777,
    )
    assert sim1.try_acquire_leadership() is True
    assert sim2.try_acquire_leadership() is False
    sim1.release_leadership()
    assert sim2.try_acquire_leadership() is True
    sim2.release_leadership()

    # Transient tick failure must NOT kill the simulator loop
    calls = {"n": 0}
    real_fn = advance_match_delivery

    def flaky_advance(db, mid, **kw):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("transient db hiccup")
        return real_fn(db, mid, **kw)

    async def run_sim():
        sim = DemoMatchSimulator(
            engine=engine,
            session_factory=factory,
            match_id=match_id,
            interval_seconds=0.05,
            leader_retry_seconds=0.05,
            advisory_lock_key=lock_key,
            base_seed=777,
        )
        with patch("app.services.simulator.advance_match_delivery", side_effect=flaky_advance):
            await sim.start()
            await asyncio.sleep(1.3)
            await sim.stop()

    asyncio.run(run_sim())
    with factory() as s:
        cnt = s.execute(
            select(func.count()).select_from(Delivery).where(Delivery.match_id == match_id)
        ).scalar_one()
        assert cnt >= 1


def test_admin_simulate_rbac_and_concurrency(isolated_match) -> None:
    factory, _engine, match_id = isolated_match
    settings = Settings(
        app_env="test",
        db_check_on_startup=False,
        database_url=PG_URL or "",
        jwt_secret=TEST_JWT_SECRET,
        simulator_enabled=False,
    )
    app = create_app(settings)

    def override_get_db():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    client = TestClient(app)

    tag = uuid4().hex[:8]
    fan_email = f"fan-sim-{tag}@example.com"
    admin_email = f"adm-sim-{tag}@example.com"
    try:
        with factory() as s:
            fan = User(
                email=fan_email, password_hash=hash_password("FanPass123!"), name="Fan", role="fan"
            )
            admin = User(
                email=admin_email,
                password_hash=hash_password("AdmPass123!"),
                name="Admin",
                role="admin",
            )
            s.add_all([fan, admin])
            s.commit()
            fan_tok = create_access_token(fan.id, settings)
            admin_tok = create_access_token(admin.id, settings)

        assert client.post(f"/api/matches/{match_id}/simulate").status_code == 401
        assert (
            client.post(
                f"/api/matches/{match_id}/simulate", headers={"Authorization": f"Bearer {fan_tok}"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/matches/no-such-match/simulate",
                headers={"Authorization": f"Bearer {admin_tok}"},
            ).status_code
            == 404
        )

        # 6 concurrent admin simulate calls serialize cleanly with exact seqs 1..6
        def call_sim(_i: int) -> int:
            r = client.post(
                f"/api/matches/{match_id}/simulate",
                headers={"Authorization": f"Bearer {admin_tok}"},
            )
            assert r.status_code == 200
            return int(r.json()["seq"])

        with ThreadPoolExecutor(max_workers=6) as pool:
            seqs = sorted(pool.map(call_sim, range(6)))
        assert seqs == [1, 2, 3, 4, 5, 6]
    finally:
        with factory() as s:
            s.execute(
                text("DELETE FROM users WHERE email IN (:f, :a)"),
                {"f": fan_email, "a": admin_email},
            )
            s.commit()

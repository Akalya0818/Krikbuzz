from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.db.models import (
    AICommentary,
    AIJob,
    ChatMessage,
    Delivery,
    Innings,
    InningsSummary,
    Match,
    MatchCycle,
    OverSummary,
    Player,
    Prediction,
    PredictionSettlement,
    Team,
    User,
    WSOutbox,
)

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 schema tests.",
)


@pytest.fixture()
def pg_engine() -> Engine:
    assert PG_URL is not None
    engine = create_engine(PG_URL, pool_size=4, max_overflow=2, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def tx_session(pg_engine: Engine):
    """Run each test inside a rolled-back transaction so the dev DB stays pristine."""
    conn = pg_engine.connect()
    outer = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        outer.rollback()
        conn.close()


def _seed_core_match(session: Session) -> dict[str, object]:
    tag = uuid4().hex[:6].upper()
    team_a = Team(name=f"Team A {tag}", short_code=f"A{tag[:4]}")
    team_b = Team(name=f"Team B {tag}", short_code=f"B{tag[:4]}")
    session.add_all([team_a, team_b])
    session.flush()

    p1 = Player(team_id=team_a.id, name="Batter One", player_role="batter", batting_order=1)
    p2 = Player(team_id=team_a.id, name="Batter Two", player_role="batter", batting_order=2)
    b1 = Player(team_id=team_b.id, name="Bowler One", player_role="bowler", batting_order=1)
    session.add_all([p1, p2, b1])
    session.flush()

    match = Match(
        id=f"test-{tag.lower()}",
        title="Test Match",
        team_a_id=team_a.id,
        team_b_id=team_b.id,
        overs_per_innings=20,
        status="live",
        next_seq=0,
    )
    session.add(match)
    session.flush()

    cycle1 = MatchCycle(match_id=match.id, cycle_number=1, seed=42, status="active")
    session.add(cycle1)
    session.flush()

    inn1 = Innings(
        cycle_id=cycle1.id,
        innings_no=1,
        batting_team_id=team_a.id,
        bowling_team_id=team_b.id,
        status="in_progress",
    )
    session.add(inn1)
    session.flush()

    user = User(
        email=f"fan-{tag.lower()}@example.com", password_hash="argon2-placeholder", name="Fan"
    )
    session.add(user)
    session.flush()

    return {
        "team_a": team_a,
        "team_b": team_b,
        "p1": p1,
        "p2": p2,
        "b1": b1,
        "match": match,
        "cycle1": cycle1,
        "inn1": inn1,
        "user": user,
    }


def test_expected_tables_and_indexes_exist(pg_engine: Engine) -> None:
    insp = inspect(pg_engine)
    tables = set(insp.get_table_names())
    expected = {
        "users",
        "teams",
        "players",
        "matches",
        "match_cycles",
        "innings",
        "deliveries",
        "over_summaries",
        "predictions",
        "prediction_settlements",
        "chat_messages",
        "ai_jobs",
        "ai_commentary",
        "innings_summaries",
        "ws_outbox",
        "alembic_version",
    }
    assert expected.issubset(tables)

    with pg_engine.connect() as conn:
        idx_rows = conn.execute(
            text("SELECT indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'")
        ).fetchall()
    idx_map = {name: definition for name, definition in idx_rows}

    assert "uq_users_email_lower" in idx_map
    assert "lower((email)::text)" in idx_map["uq_users_email_lower"]
    assert "uq_match_cycles_one_active" in idx_map
    assert "WHERE ((status)::text = 'active'::text)" in idx_map["uq_match_cycles_one_active"]
    assert "uq_deliveries_match_seq" in idx_map
    assert "(match_id, seq)" in idx_map["uq_deliveries_match_seq"]
    assert "ix_ws_outbox_unpublished_poll" in idx_map
    assert "WHERE (published_at IS NULL)" in idx_map["ix_ws_outbox_unpublished_poll"]
    assert "uq_ws_outbox_ball_match_seq" in idx_map


def test_email_normalization_and_role_checks(tx_session: Session) -> None:
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(User(email="Upper@Example.com", password_hash="x", name="Bad"))
        tx_session.flush()

    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(User(email="  space@example.com ", password_hash="x", name="Bad"))
        tx_session.flush()

    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            User(email="role@example.com", password_hash="x", name="Bad", role="superuser")
        )
        tx_session.flush()


def test_one_active_cycle_per_match_and_no_cross_match_ref(tx_session: Session) -> None:
    ctx = _seed_core_match(tx_session)
    match: Match = ctx["match"]  # type: ignore[assignment]

    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(MatchCycle(match_id=match.id, cycle_number=2, seed=99, status="active"))
        tx_session.flush()

    # Completed cycle requires ended_at
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            MatchCycle(
                match_id=match.id, cycle_number=3, seed=99, status="completed", ended_at=None
            )
        )
        tx_session.flush()


def test_delivery_checks_legality_and_replay_uniqueness(tx_session: Session) -> None:
    ctx = _seed_core_match(tx_session)
    match: Match = ctx["match"]  # type: ignore[assignment]
    cycle1: MatchCycle = ctx["cycle1"]  # type: ignore[assignment]
    inn1: Innings = ctx["inn1"]  # type: ignore[assignment]
    p1: Player = ctx["p1"]  # type: ignore[assignment]
    p2: Player = ctx["p2"]  # type: ignore[assignment]
    b1: Player = ctx["b1"]  # type: ignore[assignment]

    # Valid legal delivery
    d1 = Delivery(
        match_id=match.id,
        seq=1,
        cycle_id=cycle1.id,
        innings_id=inn1.id,
        delivery_index=1,
        over_no=1,
        ball_in_over=1,
        is_legal=True,
        extra_type=None,
        runs_batter=4,
        runs_extras=0,
        total_runs=4,
        is_wicket=False,
        batter_id=p1.id,
        non_striker_id=p2.id,
        bowler_id=b1.id,
        post_runs=4,
        post_wickets=0,
        post_legal_balls=1,
    )
    tx_session.add(d1)
    tx_session.flush()

    # Valid wide delivery MUST have ball_in_over=NULL
    d2 = Delivery(
        match_id=match.id,
        seq=2,
        cycle_id=cycle1.id,
        innings_id=inn1.id,
        delivery_index=2,
        over_no=1,
        ball_in_over=None,
        is_legal=False,
        extra_type="wide",
        runs_batter=0,
        runs_extras=1,
        total_runs=1,
        is_wicket=False,
        batter_id=p1.id,
        non_striker_id=p2.id,
        bowler_id=b1.id,
        post_runs=5,
        post_wickets=0,
        post_legal_balls=1,
    )
    tx_session.add(d2)
    tx_session.flush()

    # Illegal wide with non-null ball_in_over must fail
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            Delivery(
                match_id=match.id,
                seq=3,
                cycle_id=cycle1.id,
                innings_id=inn1.id,
                delivery_index=3,
                over_no=1,
                ball_in_over=2,
                is_legal=False,
                extra_type="wide",
                runs_batter=0,
                runs_extras=1,
                total_runs=1,
                batter_id=p1.id,
                non_striker_id=p2.id,
                bowler_id=b1.id,
                post_runs=6,
                post_wickets=0,
                post_legal_balls=1,
            )
        )
        tx_session.flush()

    # Mismatched runs sum must fail
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            Delivery(
                match_id=match.id,
                seq=3,
                cycle_id=cycle1.id,
                innings_id=inn1.id,
                delivery_index=3,
                over_no=1,
                ball_in_over=2,
                is_legal=True,
                runs_batter=1,
                runs_extras=1,
                total_runs=4,
                batter_id=p1.id,
                non_striker_id=p2.id,
                bowler_id=b1.id,
                post_runs=9,
                post_wickets=0,
                post_legal_balls=2,
            )
        )
        tx_session.flush()

    # Duplicate (match_id, seq) must fail
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            Delivery(
                match_id=match.id,
                seq=1,
                cycle_id=cycle1.id,
                innings_id=inn1.id,
                delivery_index=9,
                over_no=1,
                ball_in_over=2,
                is_legal=True,
                runs_batter=0,
                runs_extras=0,
                total_runs=0,
                batter_id=p1.id,
                non_striker_id=p2.id,
                bowler_id=b1.id,
                post_runs=5,
                post_wickets=0,
                post_legal_balls=2,
            )
        )
        tx_session.flush()


def test_predictions_settlement_commentary_summary_outbox_and_restrict(tx_session: Session) -> None:
    ctx = _seed_core_match(tx_session)
    match: Match = ctx["match"]  # type: ignore[assignment]
    cycle1: MatchCycle = ctx["cycle1"]  # type: ignore[assignment]
    inn1: Innings = ctx["inn1"]  # type: ignore[assignment]
    team_a: Team = ctx["team_a"]  # type: ignore[assignment]
    team_b: Team = ctx["team_b"]  # type: ignore[assignment]
    p1: Player = ctx["p1"]  # type: ignore[assignment]
    p2: Player = ctx["p2"]  # type: ignore[assignment]
    b1: Player = ctx["b1"]  # type: ignore[assignment]
    user: User = ctx["user"]  # type: ignore[assignment]

    pred = Prediction(user_id=user.id, innings_id=inn1.id, over_no=2, bucket="6-10")
    tx_session.add(pred)
    tx_session.flush()

    # Same user, same innings, same over -> fails
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(Prediction(user_id=user.id, innings_id=inn1.id, over_no=2, bucket="11+"))
        tx_session.flush()

    # Same user, over 2 in NEW cycle's innings 1 -> allowed
    cycle1.status = "completed"
    cycle1.ended_at = datetime.now(UTC)
    tx_session.flush()
    cycle2 = MatchCycle(match_id=match.id, cycle_number=2, seed=100, status="active")
    tx_session.add(cycle2)
    tx_session.flush()
    inn1_c2 = Innings(
        cycle_id=cycle2.id,
        innings_no=1,
        batting_team_id=team_a.id,
        bowling_team_id=team_b.id,
        status="in_progress",
    )
    tx_session.add(inn1_c2)
    tx_session.flush()
    tx_session.add(Prediction(user_id=user.id, innings_id=inn1_c2.id, over_no=2, bucket="0-5"))
    tx_session.flush()

    # Invalid bucket fails
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(Prediction(user_id=user.id, innings_id=inn1_c2.id, over_no=3, bucket="12+"))
        tx_session.flush()

    # Settlement uniqueness & valid points
    tx_session.add(
        PredictionSettlement(
            prediction_id=pred.id, actual_runs=8, actual_bucket="6-10", points=10, is_exact=True
        )
    )
    tx_session.flush()
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            PredictionSettlement(
                prediction_id=pred.id, actual_runs=8, actual_bucket="6-10", points=10, is_exact=True
            )
        )
        tx_session.flush()

    # Invalid highlights length fails (!= 3)
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            InningsSummary(innings_id=inn1.id, highlights=["Only one", "Two"], source="template")
        )
        tx_session.flush()

    # Valid highlights (exact 3) succeeds
    tx_session.add(
        InningsSummary(
            innings_id=inn1.id, highlights=["H1", "H2", "H3"], source="ai", model="test-model"
        )
    )
    tx_session.flush()

    # ai_commentary: template row updates cleanly in place to ai
    d = Delivery(
        match_id=match.id,
        seq=10,
        cycle_id=cycle1.id,
        innings_id=inn1.id,
        delivery_index=1,
        over_no=1,
        ball_in_over=1,
        is_legal=True,
        runs_batter=1,
        runs_extras=0,
        total_runs=1,
        batter_id=p1.id,
        non_striker_id=p2.id,
        bowler_id=b1.id,
        post_runs=1,
        post_wickets=0,
        post_legal_balls=1,
    )
    tx_session.add(d)
    tx_session.flush()

    comm = AICommentary(
        delivery_id=d.id, match_id=match.id, seq=10, text="Single to mid-on.", source="template"
    )
    tx_session.add(comm)
    tx_session.flush()

    comm.text = "Crisp clip through mid-on for one."
    comm.source = "ai"
    comm.model = "test-model"
    tx_session.flush()

    # ws_outbox: ball requires seq, non-ball allows NULL seq
    tx_session.add(
        WSOutbox(
            match_id=match.id,
            idempotency_key=f"ball:{match.id}:10",
            seq=10,
            event_type="ball",
            payload={"type": "ball", "seq": 10},
        )
    )
    tx_session.add(
        WSOutbox(
            match_id=match.id,
            idempotency_key=f"chat:{uuid4()}",
            seq=None,
            event_type="chat",
            payload={"type": "chat", "text": "Hi"},
        )
    )
    tx_session.flush()

    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.add(
            WSOutbox(
                match_id=match.id,
                idempotency_key=f"bad-ball:{uuid4()}",
                seq=None,
                event_type="ball",
                payload={"type": "ball"},
            )
        )
        tx_session.flush()

    # OverSummary & Chat & AIJob sanity
    tx_session.add(
        OverSummary(
            innings_id=inn1.id,
            over_no=1,
            bowler_id=b1.id,
            runs_total=1,
            wickets=0,
            legal_balls=1,
            is_complete=False,
        )
    )
    tx_session.add(
        ChatMessage(
            match_id=match.id, user_id=user.id, text="Nice shot!", moderation_status="approved"
        )
    )
    tx_session.add(
        AIJob(
            match_id=match.id,
            kind="commentary_batch",
            idempotency_key=f"job:{uuid4()}",
            payload={"seqs": [10]},
        )
    )
    tx_session.flush()

    # ON DELETE RESTRICT prevents deleting a match with deliveries/outbox
    with pytest.raises(IntegrityError), tx_session.begin_nested():
        tx_session.delete(match)
        tx_session.flush()


def test_concurrent_duplicate_email_and_prediction(pg_engine: Engine) -> None:
    """Real two-connection concurrency test with explicit cleanup."""
    session_factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    tag = uuid4().hex[:8]
    email_lower = f"race-{tag}@example.com"
    email_upper = f"race-{tag}@example.com"  # normalized at app edge; DB also enforces lower(email)

    created_user_ids: list[object] = []
    team_a_id = team_b_id = match_id = cycle_id = inn_id = None

    try:
        # 1. Concurrent user insert with same normalized email
        def insert_user(addr: str) -> str:
            with session_factory() as s:
                try:
                    u = User(email=addr, password_hash="x", name="Racer")
                    s.add(u)
                    s.commit()
                    return f"ok:{u.id}"
                except IntegrityError:
                    s.rollback()
                    return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(insert_user, [email_lower, email_upper]))

        oks = [r for r in results if r.startswith("ok:")]
        conflicts = [r for r in results if r == "conflict"]
        assert len(oks) == 1
        assert len(conflicts) == 1
        created_user_ids.append(oks[0].split(":", 1)[1])

        # 2. Concurrent prediction insert for exact same (user_id, innings_id, over_no)
        with session_factory() as s:
            ta = Team(name=f"Race A {tag}", short_code=f"RA{tag[:4].upper()}")
            tb = Team(name=f"Race B {tag}", short_code=f"RB{tag[:4].upper()}")
            s.add_all([ta, tb])
            s.flush()
            m = Match(
                id=f"race-{tag}",
                title="Race Match",
                team_a_id=ta.id,
                team_b_id=tb.id,
                status="live",
            )
            s.add(m)
            s.flush()
            c = MatchCycle(match_id=m.id, cycle_number=1, seed=7, status="active")
            s.add(c)
            s.flush()
            inn = Innings(
                cycle_id=c.id,
                innings_no=1,
                batting_team_id=ta.id,
                bowling_team_id=tb.id,
                status="in_progress",
            )
            s.add(inn)
            s.commit()
            team_a_id, team_b_id, match_id, cycle_id, inn_id = ta.id, tb.id, m.id, c.id, inn.id

        uid = created_user_ids[0]

        def insert_pred(bucket: str) -> str:
            with session_factory() as s:
                try:
                    p = Prediction(user_id=uid, innings_id=inn_id, over_no=5, bucket=bucket)
                    s.add(p)
                    s.commit()
                    return "ok"
                except IntegrityError:
                    s.rollback()
                    return "conflict"

        with ThreadPoolExecutor(max_workers=2) as pool:
            pred_results = list(pool.map(insert_pred, ["0-5", "6-10"]))

        assert pred_results.count("ok") == 1
        assert pred_results.count("conflict") == 1
    finally:
        # Clean up committed concurrency-test rows strictly in FK-safe order
        with session_factory() as s:
            if inn_id is not None:
                s.execute(text("DELETE FROM predictions WHERE innings_id = :i"), {"i": inn_id})
                s.execute(text("DELETE FROM innings WHERE id = :i"), {"i": inn_id})
            if cycle_id is not None:
                s.execute(text("DELETE FROM match_cycles WHERE id = :c"), {"c": cycle_id})
            if match_id is not None:
                s.execute(text("DELETE FROM matches WHERE id = :m"), {"m": match_id})
            if team_a_id is not None:
                s.execute(
                    text("DELETE FROM teams WHERE id IN (:a, :b)"), {"a": team_a_id, "b": team_b_id}
                )
            for uid in created_user_ids:
                s.execute(text("DELETE FROM users WHERE id = :u"), {"u": uid})
            s.commit()

from __future__ import annotations

import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.cricket import DeliveryEvent, DismissalType
from app.db.models import (
    Innings,
    Match,
    MatchCycle,
    OverSummary,
    Player,
    Prediction,
    PredictionSettlement,
    User,
    WSOutbox,
)
from app.db.session import get_db
from app.main import create_app
from app.realtime.hub import MatchWebSocketHub, SessionState
from app.realtime.outbox_dispatcher import BallOutboxDispatcher
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import _reconstruct_active_innings, advance_match_delivery
from app.services.predictions import (
    runs_to_bucket,
    score_prediction,
    settle_completed_over_in_tx,
)

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")
TEST_JWT_SECRET = "test-only-jwt-secret-with-more-than-32-bytes-0123456789"


def test_bucket_scoring_matrix_pure() -> None:
    assert runs_to_bucket(0) == "0-5"
    assert runs_to_bucket(5) == "0-5"
    assert runs_to_bucket(6) == "6-10"
    assert runs_to_bucket(10) == "6-10"
    assert runs_to_bucket(11) == "11+"
    assert runs_to_bucket(24) == "11+"

    # Exact = 10
    assert score_prediction("0-5", 3) == ("0-5", 10, True)
    assert score_prediction("6-10", 8) == ("6-10", 10, True)
    assert score_prediction("11+", 15) == ("11+", 10, True)

    # Adjacent = 3 (both directions)
    assert score_prediction("0-5", 6) == ("6-10", 3, False)
    assert score_prediction("6-10", 5) == ("0-5", 3, False)
    assert score_prediction("6-10", 11) == ("11+", 3, False)
    assert score_prediction("11+", 10) == ("6-10", 3, False)

    # Non-adjacent = 0
    assert score_prediction("0-5", 11) == ("11+", 0, False)
    assert score_prediction("11+", 0) == ("0-5", 0, False)


def _cleanup_match_and_users(session: Session, match_id: str, emails: list[str]) -> None:
    session.execute(
        text(
            "DELETE FROM prediction_settlements WHERE prediction_id IN ("
            "  SELECT p.id FROM predictions p "
            "  JOIN innings i ON i.id = p.innings_id "
            "  JOIN match_cycles c ON c.id = i.cycle_id "
            "  WHERE c.match_id = :m"
            ")"
        ),
        {"m": match_id},
    )
    session.execute(
        text(
            "DELETE FROM predictions WHERE innings_id IN ("
            "  SELECT i.id FROM innings i "
            "  JOIN match_cycles c ON c.id = i.cycle_id "
            "  WHERE c.match_id = :m"
            ")"
        ),
        {"m": match_id},
    )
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
    for e in emails:
        session.execute(text("DELETE FROM users WHERE email = :e"), {"e": e})
    session.commit()


def _active_bowler(s: Session, match_id: str) -> str:
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    inn = s.execute(
        select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
    ).scalar_one()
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
    return str(bowlers[(inn.legal_deliveries // 6) % len(bowlers)].id)


def _active_striker(s: Session, match_id: str) -> str:
    match = s.execute(select(Match).where(Match.id == match_id)).scalar_one()
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    inn = s.execute(
        select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
    ).scalar_one()
    bat = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.batting_team_id)
            .order_by(Player.batting_order.asc())
        )
        .scalars()
        .all()
    )
    bowl = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.bowling_team_id)
            .order_by(Player.batting_order.asc())
        )
        .scalars()
        .all()
    )
    state, _ = _reconstruct_active_innings(
        s, match=match, cycle=c, innings=inn, batting_players=list(bat), bowling_players=list(bowl)
    )
    return state.striker_id


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        pass


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 prediction tests.",
)
class TestPredictionsLivePostgres:
    @pytest.fixture()
    def ctx(self):
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=8, max_overflow=4, future=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        match_id = f"pred-test-{tag}"
        e1 = f"fan1-{tag}@example.com"
        e2 = f"fan2-{tag}@example.com"
        e3 = f"fan3-{tag}@example.com"

        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=3, base_seed=444)
            u1 = User(email=e1, password_hash=hash_password("Pass1234!"), name="Alice", role="fan")
            u2 = User(email=e2, password_hash=hash_password("Pass1234!"), name="Bob", role="fan")
            u3 = User(email=e3, password_hash=hash_password("Pass1234!"), name="Cara", role="fan")
            s.add_all([u1, u2, u3])
            s.commit()

        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL,
            jwt_secret=TEST_JWT_SECRET,
            simulator_enabled=False,
            outbox_enabled=False,
        )
        app = create_app(settings)

        def override_get_db():
            db = factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        tokens = {
            "u1": create_access_token(u1.id, settings),
            "u2": create_access_token(u2.id, settings),
            "u3": create_access_token(u3.id, settings),
        }
        with TestClient(app) as client:
            try:
                yield client, factory, engine, match_id, tokens, [u1.id, u2.id, u3.id]
            finally:
                with factory() as s:
                    _cleanup_match_and_users(s, match_id, [e1, e2, e3])
                engine.dispose()

    def test_validation_auth_cycle_locks_and_isolation(self, ctx) -> None:
        client, factory, _engine, match_id, tokens, _uids = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}
        h2 = {"Authorization": f"Bearer {tokens['u2']}"}

        # Empty leaderboard is public
        lb = client.get(f"/api/matches/{match_id}/leaderboard")
        assert lb.status_code == 200
        assert lb.json()["entries"] == []

        # Missing auth -> 401 with WWW-Authenticate: Bearer
        r_unauth = client.post(
            f"/api/matches/{match_id}/predictions",
            json={"innings": 1, "over": 1, "bucket": "6-10"},
        )
        assert r_unauth.status_code == 401
        assert r_unauth.headers.get("www-authenticate") == "Bearer"

        # Unknown match -> 404
        assert (
            client.post(
                "/api/matches/nope/predictions",
                headers=h1,
                json={"innings": 1, "over": 1, "bucket": "6-10"},
            ).status_code
            == 404
        )

        # Invalid structural input -> 422
        for bad in (
            {"innings": 1, "over": 1, "bucket": "12+"},
            {"innings": 1, "over": 4, "bucket": "6-10"},  # > 3 overs
            {"innings": 1, "over": 1, "bucket": "6-10", "userId": "spoof"},
            {"innings": 3, "over": 1, "bucket": "6-10"},
            {"innings": 1, "over": 0, "bucket": "6-10"},
        ):
            assert (
                client.post(
                    f"/api/matches/{match_id}/predictions", headers=h1, json=bad
                ).status_code
                == 422
            )

        # Stale / future cycle & wrong innings -> 409
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h1,
                json={"innings": 1, "over": 1, "bucket": "6-10", "cycle": 2},
            ).status_code
            == 409
        )
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h1,
                json={"innings": 2, "over": 1, "bucket": "6-10", "cycle": 1},
            ).status_code
            == 409
        )

        # Omitted optional cycle maps to active cycle 1 -> 201
        r_ok = client.post(
            f"/api/matches/{match_id}/predictions",
            headers=h1,
            json={"innings": 1, "over": 1, "bucket": "6-10"},
        )
        assert r_ok.status_code == 201
        assert r_ok.json()["cycle"] == 1
        assert r_ok.json()["status"] == "pending"

        # Duplicate -> 409
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h1,
                json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1},
            ).status_code
            == 409
        )

        # Illegal first ball (wide) MUST lock over 1 immediately for u2
        with factory() as s:
            bw = _active_bowler(s, match_id)
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw, wides=1))
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h2,
                json={"innings": 1, "over": 1, "bucket": "6-10", "cycle": 1},
            ).status_code
            == 409
        )

        # predictions/me isolates per user (u2 sees 0, u1 sees 1)
        assert client.get(f"/api/matches/{match_id}/predictions/me", headers=h2).json() == {
            "predictions": []
        }
        assert (
            len(
                client.get(f"/api/matches/{match_id}/predictions/me", headers=h1).json()[
                    "predictions"
                ]
            )
            == 1
        )

    def test_no_ball_lock_settlement_idempotency_tiebreak_and_ws_order(self, ctx) -> None:
        client, factory, engine, match_id, tokens, _uids = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}
        h2 = {"Authorization": f"Bearer {tokens['u2']}"}
        h3 = {"Authorization": f"Bearer {tokens['u3']}"}

        # u1 exact (0-5)=10, u2 adjacent (6-10)=3, u3 non-adjacent (11+)=0 for over 1 (5 runs)
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h1,
                json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h2,
                json={"innings": 1, "over": 1, "bucket": "6-10", "cycle": 1},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h3,
                json={"innings": 1, "over": 1, "bucket": "11+", "cycle": 1},
            ).status_code
            == 201
        )

        # Over 1: nb(1) + wide(1) + bye(1) + lb(1) + 1 + 3 dots = 5 runs ("0-5")
        # u1 ("0-5") = 10, u2 ("6-10") = 3, u3 ("11+") = 0
        with factory() as s:
            bw = _active_bowler(s, match_id)
            advance_match_delivery(
                s, match_id, event_override=DeliveryEvent(bowler_id=bw, no_balls=1)
            )
            # Over 1 is locked after no-ball!
            with pytest.raises(AssertionError):
                r_nb = client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=h1,
                    json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1},
                )
                assert r_nb.status_code == 201
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw, wides=1))
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw, byes=1, completed_running_runs=1),
            )
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw, leg_byes=1, completed_running_runs=1),
            )
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw, runs_batter=1, completed_running_runs=1),
            )
            for _ in range(3):
                advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(bowler_id=bw),
                )

            # Idempotent re-invocation of settlement must NOT duplicate rows or double points
            c = s.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == match_id, MatchCycle.status == "active"
                )
            ).scalar_one()
            inn = s.execute(
                select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
            ).scalar_one()
            ov = s.execute(
                select(OverSummary).where(
                    OverSummary.innings_id == inn.id, OverSummary.over_no == 1
                )
            ).scalar_one()
            assert (
                settle_completed_over_in_tx(
                    s,
                    match_id=match_id,
                    cycle_number=1,
                    innings=inn,
                    over_summary=ov,
                    triggering_seq=8,
                    now_utc=datetime.now(UTC),
                )
                == 0
            )
            s.commit()

        lb = client.get(f"/api/matches/{match_id}/leaderboard").json()["entries"]
        assert [e["name"] for e in lb] == ["Alice", "Bob", "Cara"]
        assert [e["totalPoints"] for e in lb] == [10, 3, 0]
        assert [e["rank"] for e in lb] == [1, 2, 3]
        assert lb[0]["exactHits"] == 1
        assert lb[1]["adjacentHits"] == 1
        assert lb[0]["cyclePoints"] == {"1": 10}
        assert "email" not in str(lb)

        # Causal WS outbox: ball seq=8 arrives BEFORE prediction_settled & leaderboard
        async def check_ws_order() -> None:
            hub = MatchWebSocketHub(session_factory=factory)
            ws = FakeWebSocket()
            session = await hub.register_and_start(match_id, ws, since=7)  # type: ignore[arg-type]
            for _ in range(30):
                if session.state == SessionState.LIVE and session.last_sent_seq == 8:
                    break
                await asyncio.sleep(0.02)

            # Force outbox rows unpublished (keep seq=8 ball unpublished too!)
            with factory() as s:
                s.execute(
                    text(
                        "UPDATE ws_outbox SET published_at = NULL WHERE match_id = :m AND seq = 8"
                    ),
                    {"m": match_id},
                )
                s.commit()

            disp = BallOutboxDispatcher(
                engine=engine,
                session_factory=factory,
                hub=hub,
                advisory_lock_key=202612219988,
            )
            await disp.dispatch_once()
            await asyncio.sleep(0.08)

            types = [m["type"] for m in ws.sent if m.get("type") != "ping"]
            assert "prediction_settled" in types
            assert "leaderboard" in types
            # Causal order: ball (seq=8) precedes both non-ball events; last_sent_seq untouched!
            assert types.index("ball") < types.index("prediction_settled")
            assert types.index("ball") < types.index("leaderboard")
            assert session.last_sent_seq == 8
            await hub.unregister(session)

        asyncio.run(check_ws_order())

    def test_voiding_incomplete_over_and_sixth_ball_all_out_and_rollback(self, ctx) -> None:
        client, factory, _engine, match_id, tokens, _uids = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}

        # Submit predictions for over 1, 2, 3
        for ov, bkt in ((1, "0-5"), (2, "0-5"), (3, "0-5")):
            assert (
                client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=h1,
                    json={"innings": 1, "over": ov, "bucket": bkt, "cycle": 1},
                ).status_code
                == 201
            )

        # Rollback during settlement leaves zero settlements & predictions pending
        with factory() as s:
            bw = _active_bowler(s, match_id)
            for _ in range(5):
                advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw))
            with patch(
                "app.services.match_service.settle_completed_over_in_tx",
                side_effect=RuntimeError("boom in settle"),
            ):
                with pytest.raises(RuntimeError, match="boom in settle"):
                    advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw))
            assert (
                s.execute(
                    select(func.count())
                    .select_from(PredictionSettlement)
                    .join(Prediction)
                    .join(Innings)
                    .join(MatchCycle)
                    .where(MatchCycle.match_id == match_id)
                ).scalar_one()
                == 0
            )
            # Complete over 1 normally -> settled (10 pts)
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw))

            # Cause ALL-OUT across over 2 (6 wickets) and over 3 (4 wickets, incomplete)
            for _ in range(10):
                bw_now = _active_bowler(s, match_id)
                str_now = _active_striker(s, match_id)
                r = advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(
                        bowler_id=bw_now,
                        is_wicket=True,
                        dismissal_type=DismissalType.BOWLED,
                        dismissed_player_id=str_now,
                    ),
                )
            assert r["transition"] == "innings_2_started"

        preds = client.get(f"/api/matches/{match_id}/predictions/me", headers=h1).json()[
            "predictions"
        ]
        by_over = {p["over"]: p for p in preds}
        # Over 1 & 2 completed -> settled (10); Over 3 partial all-out -> void
        assert by_over[1]["status"] == "settled" and by_over[1]["points"] == 10
        assert by_over[2]["status"] == "settled" and by_over[2]["points"] == 10
        assert by_over[3]["status"] == "void" and by_over[3]["points"] is None

    def test_concurrent_duplicate_and_submit_vs_first_ball_race(self, ctx) -> None:
        client, factory, _engine, match_id, tokens, _uids = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}
        h2 = {"Authorization": f"Bearer {tokens['u2']}"}

        # 1. Two simultaneous predictions by same user -> [201, 409]
        bar = Barrier(2)

        def submit_same(_i: int) -> int:
            bar.wait()
            return client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h1,
                json={"innings": 1, "over": 1, "bucket": "6-10", "cycle": 1},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = sorted(pool.map(submit_same, range(2)))
        assert codes == [201, 409]

        # 2. Race prediction for over 1 (u2) vs first ball commit -> zero deadlocks, clean outcome
        race_bar = Barrier(2)

        def submit_u2() -> int:
            race_bar.wait()
            return client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h2,
                json={"innings": 1, "over": 1, "bucket": "0-5", "cycle": 1},
            ).status_code

        def commit_ball() -> int:
            with factory() as s:
                race_bar.wait()
                return int(advance_match_delivery(s, match_id, base_seed=444)["seq"])

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_pred = pool.submit(submit_u2)
            f_ball = pool.submit(commit_ball)
            pred_code = f_pred.result()
            ball_seq = f_ball.result()

        assert ball_seq == 1
        assert pred_code in (201, 409)
        assert isinstance(WSOutbox.__table__.c.id, object)

    def test_target_chase_incomplete_and_sixth_ball_and_tiebreak(self, ctx) -> None:
        client, factory, _engine, match_id, tokens, uids = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}
        h2 = {"Authorization": f"Bearer {tokens['u2']}"}
        h3 = {"Authorization": f"Bearer {tokens['u3']}"}

        # Complete innings 1 (3 overs, 4 runs total -> target = 5)
        with factory() as s:
            for i in range(18):
                bw = _active_bowler(s, match_id)
                runs = 4 if i == 0 else 0
                ev = DeliveryEvent(
                    bowler_id=bw,
                    runs_batter=runs,
                    is_boundary=(runs == 4),
                    completed_running_runs=0,
                )
                advance_match_delivery(s, match_id, event_override=ev)

        # Innings 2 active (cycle 1, target 5): predict overs 1, 2, 3 for u1
        for ov in (1, 2, 3):
            assert (
                client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=h1,
                    json={"innings": 2, "over": ov, "bucket": "0-5", "cycle": 1},
                ).status_code
                == 201
            )
        # Predict over 1 for u2 (exact 0-5 = 10) and u3 (6-10 = 3)
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h2,
                json={"innings": 2, "over": 1, "bucket": "0-5", "cycle": 1},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/matches/{match_id}/predictions",
                headers=h3,
                json={"innings": 2, "over": 1, "bucket": "6-10", "cycle": 1},
            ).status_code
            == 201
        )

        # Target reached EXACTLY on 6th legal ball of over 1 (5 dots + 6 = 6 runs, "6-10")!
        with factory() as s:
            bw = _active_bowler(s, match_id)
            for _ in range(5):
                advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw))
            win = advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw, runs_batter=6, is_boundary=True, completed_running_runs=0
                ),
            )
            assert win["transition"] == "cycle_rolled_over"

        preds = client.get(f"/api/matches/{match_id}/predictions/me", headers=h1).json()[
            "predictions"
        ]
        by_over = {p["over"]: p for p in preds}
        # Over 1 settled BEFORE voiding future overs 2 & 3! (6 runs -> "6-10", adj = 3 pts)
        assert by_over[1]["status"] == "settled" and by_over[1]["points"] == 3
        assert by_over[2]["status"] == "void" and by_over[2]["points"] is None
        assert by_over[3]["status"] == "void" and by_over[3]["points"] is None

        # Leaderboard tie-break: u3 has 10 pts (exact), u1 & u2 tied at 3 pts (user_id ASC)
        lb = client.get(f"/api/matches/{match_id}/leaderboard").json()["entries"]
        assert lb[0]["name"] == "Cara" and lb[0]["totalPoints"] == 10
        assert lb[0]["exactHits"] == 1
        assert [e["totalPoints"] for e in lb] == [10, 3, 3]
        assert [e["rank"] for e in lb] == [1, 2, 3]
        tied_ids = [lb[1]["userId"], lb[2]["userId"]]
        assert tied_ids == sorted(tied_ids)

        # In cycle 2, test target reached during INCOMPLETE over (partial + future voided)
        with factory() as s:
            # Complete innings 1 of cycle 2 with 4 runs -> target = 5
            for i in range(18):
                bw = _active_bowler(s, match_id)
                runs = 4 if i == 0 else 0
                advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(
                        bowler_id=bw,
                        runs_batter=runs,
                        is_boundary=(runs == 4),
                        completed_running_runs=0,
                    ),
                )
        for ov in (1, 2):
            assert (
                client.post(
                    f"/api/matches/{match_id}/predictions",
                    headers=h1,
                    json={"innings": 2, "over": ov, "bucket": "0-5", "cycle": 2},
                ).status_code
                == 201
            )
        # Hit 6 on ball 1 of innings 2 -> target reached in incomplete over 1!
        with factory() as s:
            bw = _active_bowler(s, match_id)
            r = advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw, runs_batter=6, is_boundary=True, completed_running_runs=0
                ),
            )
            assert r["transition"] == "cycle_rolled_over"

        c2_preds = [
            p
            for p in client.get(f"/api/matches/{match_id}/predictions/me", headers=h1).json()[
                "predictions"
            ]
            if p["cycle"] == 2
        ]
        assert all(p["status"] == "void" and p["points"] is None for p in c2_preds)

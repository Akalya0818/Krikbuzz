from __future__ import annotations

import asyncio
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.cricket.rules import DeliveryEvent
from app.db.models import ChatMessage, MatchCycle, PredictionSettlement, User, WSOutbox
from app.db.session import get_db
from app.main import create_app
from app.realtime.hub import MatchWebSocketHub, SessionState
from app.realtime.outbox_dispatcher import BallOutboxDispatcher
from app.schemas.chat import ChatCreateRequest
from app.schemas.predictions import PredictionCreateRequest
from app.services.chat import (
    ChatModerationUnavailableError,
    ModerationDecision,
    post_chat_message,
)
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import advance_match_delivery
from app.services.predictions import submit_prediction

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")
TEST_JWT_SECRET = "test-jwt-secret-with-at-least-32-bytes-entropy-09"


class FakeWebSocket:
    def __init__(self, delay_seconds: float = 0.0) -> None:
        self.sent: list[dict] = []
        self.closed_code: int | None = None
        self.closed_reason: str | None = None
        self.delay_seconds = delay_seconds

    async def send_json(self, data: dict) -> None:
        if self.delay_seconds > 0:
            await asyncio.sleep(self.delay_seconds)
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        self.closed_code = code
        self.closed_reason = reason


def _cleanup_matches_and_users(s: Session, match_ids: list[str], emails: list[str]) -> None:
    if match_ids:
        for mid in match_ids:
            s.execute(
                text(
                    "DELETE FROM prediction_settlements WHERE prediction_id IN ("
                    "SELECT p.id FROM predictions p "
                    "JOIN innings i ON i.id = p.innings_id "
                    "JOIN match_cycles c ON c.id = i.cycle_id WHERE c.match_id = :m)"
                ),
                {"m": mid},
            )
            s.execute(
                text(
                    "DELETE FROM predictions WHERE innings_id IN ("
                    "SELECT i.id FROM innings i "
                    "JOIN match_cycles c ON c.id = i.cycle_id WHERE c.match_id = :m)"
                ),
                {"m": mid},
            )
            s.execute(text("DELETE FROM chat_messages WHERE match_id = :m"), {"m": mid})
            s.execute(text("DELETE FROM ai_commentary WHERE match_id = :m"), {"m": mid})
            s.execute(text("DELETE FROM ai_jobs WHERE match_id = :m"), {"m": mid})
            s.execute(text("DELETE FROM ws_outbox WHERE match_id = :m"), {"m": mid})
            s.execute(text("DELETE FROM deliveries WHERE match_id = :m"), {"m": mid})
            s.execute(
                text(
                    "DELETE FROM over_summaries WHERE innings_id IN ("
                    "SELECT i.id FROM innings i "
                    "JOIN match_cycles c ON c.id = i.cycle_id WHERE c.match_id = :m)"
                ),
                {"m": mid},
            )
            s.execute(
                text(
                    "DELETE FROM innings_summaries WHERE innings_id IN ("
                    "SELECT i.id FROM innings i "
                    "JOIN match_cycles c ON c.id = i.cycle_id WHERE c.match_id = :m)"
                ),
                {"m": mid},
            )
            s.execute(
                text(
                    "DELETE FROM innings WHERE cycle_id IN ("
                    "SELECT id FROM match_cycles WHERE match_id = :m)"
                ),
                {"m": mid},
            )
            s.execute(text("DELETE FROM match_cycles WHERE match_id = :m"), {"m": mid})
            s.execute(text("DELETE FROM matches WHERE id = :m"), {"m": mid})
    if emails:
        s.execute(text("DELETE FROM users WHERE email = ANY(:emails)"), {"emails": emails})
    s.commit()


def _active_bowler(s: Session, match_id: str) -> str:
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    row = s.execute(
        text(
            "SELECT p.id FROM players p JOIN innings i ON i.bowling_team_id = p.team_id "
            "WHERE i.cycle_id = :c AND i.status = 'in_progress' "
            "ORDER BY p.batting_order DESC LIMIT 1"
        ),
        {"c": c.id},
    ).scalar_one()
    return str(row)


def test_chat_schema_validation_pure() -> None:
    ok = ChatCreateRequest(text="  Great cover drive!  ")
    assert ok.text == "Great cover drive!"

    unicode_ok = ChatCreateRequest(text="Six!! 🏏\nWhat a shot\tbuddy")
    assert "Six!! 🏏" in unicode_ok.text

    for bad in (
        "",
        "    \n\t  ",
        "a" * 501,
        "hello\x00world",
        "ansi\x1b[31mred",
        "bell\x07ring",
        "del\x7fkey",
    ):
        with pytest.raises(ValueError):
            ChatCreateRequest(text=bad)

    with pytest.raises(ValueError):
        ChatCreateRequest.model_validate({"text": "hi", "userId": "spoof"})  # extra=forbid


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 chat tests.",
)
class TestChatLivePostgres:
    @pytest.fixture()
    def ctx(self):
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=12, max_overflow=8, future=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        match_a = f"chat-test-a-{tag}"
        match_b = f"chat-test-b-{tag}"
        e1 = f"chat1-{tag}@example.com"
        e2 = f"chat2-{tag}@example.com"

        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_a, overs_per_innings=2, base_seed=777)
            ensure_demo_match_seeded(s, match_id=match_b, overs_per_innings=2, base_seed=888)
            u1 = User(email=e1, password_hash=hash_password("Pass1234!"), name="Riya", role="fan")
            u2 = User(email=e2, password_hash=hash_password("Pass1234!"), name="Kabir", role="fan")
            s.add_all([u1, u2])
            s.commit()

        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL,
            jwt_secret=TEST_JWT_SECRET,
            simulator_enabled=False,
            outbox_enabled=False,
            llm_provider="fake",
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
        }
        with TestClient(app) as client:
            try:
                yield client, factory, engine, settings, match_a, match_b, tokens, [u1, u2]
            finally:
                with factory() as s:
                    _cleanup_matches_and_users(s, [match_a, match_b], [e1, e2])
                engine.dispose()

    def test_api_validation_security_history_and_query_count(self, ctx) -> None:
        client, factory, engine, _settings, match_a, match_b, tokens, users = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}
        h2 = {"Authorization": f"Bearer {tokens['u2']}"}

        # Empty history is public
        empty = client.get(f"/api/matches/{match_a}/chat")
        assert empty.status_code == 200
        assert empty.json() == {"matchId": match_a, "messages": []}

        # Missing & invalid auth -> 401 with WWW-Authenticate: Bearer
        r_no_auth = client.post(f"/api/matches/{match_a}/chat", json={"text": "Hi"})
        assert r_no_auth.status_code == 401
        assert r_no_auth.headers.get("www-authenticate") == "Bearer"
        r_bad_auth = client.post(
            f"/api/matches/{match_a}/chat",
            headers={"Authorization": "Bearer invalid.jwt.token"},
            json={"text": "Hi"},
        )
        assert r_bad_auth.status_code == 401
        assert r_bad_auth.headers.get("www-authenticate") == "Bearer"

        # Unknown match -> 404
        assert (
            client.post(
                "/api/matches/does-not-exist/chat", headers=h1, json={"text": "Hi"}
            ).status_code
            == 404
        )
        assert client.get("/api/matches/does-not-exist/chat").status_code == 404

        # Validation failures -> 422
        for bad in (
            {"text": ""},
            {"text": "   "},
            {"text": "x" * 501},
            {"text": "bad\x00byte"},
            {"text": "ctrl\x1bchar"},
            {"text": "spoof", "userId": str(users[1].id)},
            {"text": "spoof", "role": "admin"},
            {"text": "spoof", "name": "Fake"},
        ):
            assert (
                client.post(f"/api/matches/{match_a}/chat", headers=h1, json=bad).status_code == 422
            )

        # Limit query boundaries -> 422
        assert client.get(f"/api/matches/{match_a}/chat?limit=0").status_code == 422
        assert client.get(f"/api/matches/{match_a}/chat?limit=201").status_code == 422

        # XSS payload stored verbatim as plain text (no HTML execution/metadata, no email leak)
        xss_text = "<script>alert('xss')</script> <b>Six!</b>"
        t0 = time.perf_counter()
        r1 = client.post(
            f"/api/matches/{match_a}/chat", headers=h1, json={"text": f"  {xss_text}  "}
        )
        post_ms = (time.perf_counter() - t0) * 1000
        assert r1.status_code == 201
        d1 = r1.json()
        assert d1["text"] == xss_text
        assert d1["userId"] == str(users[0].id)
        assert d1["name"] == "Riya"
        assert d1["matchId"] == match_a
        assert "email" not in d1 and "password" not in d1 and "token" not in d1

        # Verify M10 moderation status persisted as approved in DB
        with factory() as s:
            row = s.execute(
                select(ChatMessage).where(ChatMessage.id == UUID(d1["id"]))
            ).scalar_one()
            assert row.moderation_status == "approved"
            assert row.moderation_reason is None
            outbox = s.execute(
                select(WSOutbox).where(WSOutbox.idempotency_key == f"chat:{d1['id']}")
            ).scalar_one()
            assert outbox.event_type == "chat"
            assert outbox.seq is None
            assert outbox.payload["type"] == "chat"
            assert outbox.payload["message"]["id"] == d1["id"]

        # Second user & separate match isolation
        r2 = client.post(f"/api/matches/{match_a}/chat", headers=h2, json={"text": "Second msg"})
        assert r2.status_code == 201
        rb = client.post(f"/api/matches/{match_b}/chat", headers=h1, json={"text": "Match B only"})
        assert rb.status_code == 201

        # History query count check (no N+1) + ascending order + limit=1 returns latest
        query_count = 0

        def _count(_conn, _cursor, _stmt, _params, _ctx, _many):
            nonlocal query_count
            query_count += 1

        event.listen(engine, "before_cursor_execute", _count)
        try:
            hist = client.get(f"/api/matches/{match_a}/chat?limit=50")
        finally:
            event.remove(engine, "before_cursor_execute", _count)

        assert hist.status_code == 200
        assert query_count <= 3, f"Unexpected N+1 query count: {query_count}"
        msgs = hist.json()["messages"]
        assert [m["text"] for m in msgs] == [xss_text, "Second msg"]
        assert "email" not in hist.text and users[0].email not in hist.text
        assert "Match B only" not in hist.text

        latest_one = client.get(f"/api/matches/{match_a}/chat?limit=1").json()["messages"]
        assert [m["text"] for m in latest_one] == ["Second msg"]

        # Rejected messages must not appear in public history
        with factory() as s:
            rej = ChatMessage(
                match_id=match_a,
                user_id=users[0].id,
                text="Should stay hidden",
                moderation_status="rejected",
                moderation_reason="test",
            )
            s.add(rej)
            s.commit()
        msgs_after = client.get(f"/api/matches/{match_a}/chat").json()["messages"]
        assert all(m["text"] != "Should stay hidden" for m in msgs_after)
        assert post_ms >= 0

    def test_rate_limit_window_isolation_restart_and_concurrency(self, ctx) -> None:
        client, factory, _engine, settings, match_a, match_b, tokens, users = ctx
        h1 = {"Authorization": f"Bearer {tokens['u1']}"}
        h2 = {"Authorization": f"Bearer {tokens['u2']}"}

        # First 5 succeed
        for i in range(5):
            r = client.post(f"/api/matches/{match_a}/chat", headers=h1, json={"text": f"m{i}"})
            assert r.status_code == 201

        # 6th rejected with 429 + valid Retry-After
        r6 = client.post(f"/api/matches/{match_a}/chat", headers=h1, json={"text": "blocked"})
        assert r6.status_code == 429
        retry_after = int(r6.headers["retry-after"])
        assert 1 <= retry_after <= 10

        # Different user & different match remain independent
        assert (
            client.post(
                f"/api/matches/{match_a}/chat", headers=h2, json={"text": "u2 ok"}
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/matches/{match_b}/chat", headers=h1, json={"text": "mb ok"}
            ).status_code
            == 201
        )

        # Simulated backend restart (new FastAPI app + new session) keeps persisted limit
        app2 = create_app(settings)

        def override_get_db2():
            db = factory()
            try:
                yield db
            finally:
                db.close()

        app2.dependency_overrides[get_db] = override_get_db2
        with TestClient(app2) as client2:
            assert (
                client2.post(
                    f"/api/matches/{match_a}/chat", headers=h1, json={"text": "after restart"}
                ).status_code
                == 429
            )

        # Expire the oldest message beyond 10s window -> submission opens again!
        with factory() as s:
            oldest_id = s.execute(
                select(ChatMessage.id)
                .where(ChatMessage.match_id == match_a, ChatMessage.user_id == users[0].id)
                .order_by(ChatMessage.created_at.asc())
                .limit(1)
            ).scalar_one()
            s.execute(
                text(
                    "UPDATE chat_messages SET created_at = now() - interval '11 seconds' "
                    "WHERE id = :id"
                ),
                {"id": oldest_id},
            )
            s.commit()

        assert (
            client.post(
                f"/api/matches/{match_a}/chat", headers=h1, json={"text": "reopened"}
            ).status_code
            == 201
        )

        # Concurrency barrier: 10 simultaneous sends by u2 in match_b -> 5x201, 5x429
        barrier = threading.Barrier(10)

        def worker(i: int) -> int:
            barrier.wait(timeout=5)
            with factory() as s:
                u = s.execute(select(User).where(User.id == users[1].id)).scalar_one()
                try:
                    post_chat_message(
                        s,
                        match_id=match_b,
                        user=u,
                        text_content=f"race-{i}",
                        moderation_hook=lambda _t: ModerationDecision("approved", None),
                    )
                    return 201
                except Exception as exc:
                    if exc.__class__.__name__ == "ChatRateLimitError":
                        return 429
                    raise

        with ThreadPoolExecutor(max_workers=10) as pool:
            statuses = sorted(pool.map(worker, range(10)))
        assert statuses == [201] * 5 + [429] * 5

    def test_transaction_rollback_and_poison_isolation(self, ctx) -> None:
        _client, factory, engine, _settings, match_a, _match_b, _tokens, users = ctx

        # Failing moderation hook after lock/count must roll back with zero persisted rows
        def boom(_txt: str) -> ModerationDecision:
            raise RuntimeError("simulated failure")

        with factory() as s:
            u = s.execute(select(User).where(User.id == users[0].id)).scalar_one()
            with pytest.raises(ChatModerationUnavailableError):
                post_chat_message(
                    s, match_id=match_a, user=u, text_content="never saved", moderation_hook=boom
                )
            assert s.execute(select(ChatMessage).where(ChatMessage.match_id == match_a)).all() == []
            assert s.execute(select(WSOutbox).where(WSOutbox.match_id == match_a)).all() == []

        # Poison chat row must NOT block ball delivery!
        with factory() as s:
            advance_match_delivery(s, match_a)
            s.execute(
                text(
                    "INSERT INTO ws_outbox (match_id, idempotency_key, seq, event_type, payload) "
                    'VALUES (:m, :k, NULL, \'chat\', \'{"type":"chat","message":"bad"}\'::jsonb)'
                ),
                {"m": match_a, "k": f"poison-chat-{uuid4().hex[:6]}"},
            )
            s.commit()

        async def run_disp() -> None:
            hub = MatchWebSocketHub(session_factory=factory)
            ws = FakeWebSocket()
            session = await hub.register_and_start(match_a, ws, since=0)  # type: ignore[arg-type]
            for _ in range(30):
                if session.state == SessionState.LIVE:
                    break
                await asyncio.sleep(0.02)
            disp = BallOutboxDispatcher(
                engine=engine,
                session_factory=factory,
                hub=hub,
                advisory_lock_key=202612219977,
                match_id_filter=match_a,
            )
            await disp.dispatch_once()
            # Poison chat row incremented poison_events, while ball seq=1 still delivered!
            assert disp.poison_events >= 1
            assert any(m.get("type") == "ball" and m.get("seq") == 1 for m in ws.sent)
            await hub.unregister(session)

        asyncio.run(run_disp())

    def test_ws_chat_mixed_order_multiclient_and_slow_isolation(self, ctx) -> None:
        _client, factory, engine, _settings, match_a, _match_b, _tokens, users = ctx

        with factory() as s:
            u = s.execute(select(User).where(User.id == users[0].id)).scalar_one()
            submit_prediction(
                s,
                match_id=match_a,
                user=u,
                payload=PredictionCreateRequest(innings=1, over=1, bucket="0-5", cycle=1),
            )
            s.commit()
            bw = _active_bowler(s, match_a)

        async def verify_ws() -> None:
            hub = MatchWebSocketHub(session_factory=factory, live_queue_maxsize=16)
            ws1 = FakeWebSocket()
            ws2 = FakeWebSocket()
            ws_slow = FakeWebSocket(delay_seconds=1.5)

            # Connect at hwm=0 so EVERY event arrives live in true causal order.
            s1 = await hub.register_and_start(match_a, ws1, since=0)  # type: ignore[arg-type]
            s2 = await hub.register_and_start(match_a, ws2, since=0)  # type: ignore[arg-type]
            ss = await hub.register_and_start(match_a, ws_slow, since=0)  # type: ignore[arg-type]
            for _ in range(40):
                if (
                    s1.state == SessionState.LIVE
                    and s2.state == SessionState.LIVE
                    and ss.state == SessionState.LIVE
                ):
                    break
                await asyncio.sleep(0.02)

            disp = BallOutboxDispatcher(
                engine=engine,
                session_factory=factory,
                hub=hub,
                advisory_lock_key=202612219966,
                match_id_filter=match_a,
            )

            # Stage 1: ball(1..5)
            with factory() as s:
                for _ in range(5):
                    advance_match_delivery(s, match_a, event_override=DeliveryEvent(bowler_id=bw))
            await disp.dispatch_once()
            await asyncio.sleep(0.06)

            # Stage 2: chat between ball 5 and ball 6
            with factory() as s:
                u = s.execute(select(User).where(User.id == users[0].id)).scalar_one()
                msg = post_chat_message(
                    s,
                    match_id=match_a,
                    user=u,
                    text_content="Final ball hype!",
                    moderation_hook=lambda _t: ModerationDecision("approved", None),
                )
            await disp.dispatch_once()
            await asyncio.sleep(0.06)
            assert s1.last_sent_seq == 5

            # Stage 3: ball(6) -> prediction_settled -> leaderboard
            with factory() as s:
                advance_match_delivery(s, match_a, event_override=DeliveryEvent(bowler_id=bw))
                assert s.execute(select(PredictionSettlement)).all()
            t0 = time.perf_counter()
            await disp.dispatch_once()
            await asyncio.sleep(0.08)
            bcast_ms = (time.perf_counter() - t0) * 1000
            assert bcast_ms < 2000

            for ws, sess in ((ws1, s1), (ws2, s2)):
                non_ping = [m for m in ws.sent if m.get("type") != "ping"]
                types = [m["type"] for m in non_ping]
                assert types == [
                    "ball",
                    "ball",
                    "ball",
                    "ball",
                    "ball",
                    "chat",
                    "ball",
                    "prediction_settled",
                    "leaderboard",
                ]
                ball_seqs = [m["seq"] for m in non_ping if m.get("type") == "ball"]
                assert ball_seqs == [1, 2, 3, 4, 5, 6]
                chat_ev = next(m for m in non_ping if m.get("type") == "chat")
                assert chat_ev["message"]["id"] == msg.id
                assert chat_ev["message"]["text"] == "Final ball hype!"
                assert sess.last_sent_seq == 6

            # Send one more standalone chat event -> last_sent_seq MUST remain 6!
            with factory() as s:
                u = s.execute(select(User).where(User.id == users[0].id)).scalar_one()
                post_chat_message(
                    s,
                    match_id=match_a,
                    user=u,
                    text_content="After over chat",
                    moderation_hook=lambda _t: ModerationDecision("approved", None),
                )
            await disp.dispatch_once()
            await asyncio.sleep(0.08)
            assert s1.last_sent_seq == 6
            assert any(
                m.get("type") == "chat" and m["message"]["text"] == "After over chat"
                for m in ws1.sent
            )

            # Flood chat events directly to verify slow client gets closed 1013 without blocking s1
            for i in range(25):
                await hub.broadcast(
                    match_a,
                    {
                        "type": "chat",
                        "message": {
                            "id": f"flood-{i}",
                            "matchId": match_a,
                            "userId": str(users[0].id),
                            "name": "Riya",
                            "text": f"flood {i}",
                            "createdAt": "2026-12-24T00:00:00+00:00",
                        },
                    },
                )
                await asyncio.sleep(0.005)
            await asyncio.sleep(0.1)
            assert ss.slow_close is True
            assert s1.last_sent_seq == 6
            assert any(
                m.get("type") == "chat" and m["message"]["id"] == "flood-24" for m in ws1.sent
            )

            # Cleanup & active count drop
            await hub.unregister(s1)
            await hub.unregister(s2)
            await hub.unregister(ss)
            assert hub.active_connections == 0

        asyncio.run(verify_ws())

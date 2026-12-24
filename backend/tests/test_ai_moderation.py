from __future__ import annotations

import asyncio
import json
import os
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.ai.moderation import AIChatModerator, ModerationOutput
from app.ai.provider import (
    FakeLLMProvider,
    GeminiProvider,
    GroqProvider,
    LLMResponseFormatError,
    LLMTimeoutError,
    LLMUnavailableError,
    LLMValidationError,
)
from app.core.config import Settings
from app.core.security import create_access_token, hash_password
from app.db.models import ChatMessage, User, WSOutbox
from app.db.session import get_db
from app.main import create_app
from app.realtime.hub import MatchWebSocketHub, SessionState
from app.realtime.outbox_dispatcher import BallOutboxDispatcher
from app.services.match_seed import ensure_demo_match_seeded

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")
TEST_JWT_SECRET = "test-jwt-secret-with-at-least-32-bytes-entropy-10"


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        pass


def _cleanup(s: Session, match_id: str, email: str) -> None:
    s.execute(text("DELETE FROM chat_messages WHERE match_id = :m"), {"m": match_id})
    s.execute(text("DELETE FROM ai_commentary WHERE match_id = :m"), {"m": match_id})
    s.execute(text("DELETE FROM ai_jobs WHERE match_id = :m"), {"m": match_id})
    s.execute(text("DELETE FROM ws_outbox WHERE match_id = :m"), {"m": match_id})
    s.execute(text("DELETE FROM deliveries WHERE match_id = :m"), {"m": match_id})
    s.execute(
        text(
            "DELETE FROM over_summaries WHERE innings_id IN ("
            "SELECT i.id FROM innings i "
            "JOIN match_cycles c ON c.id = i.cycle_id WHERE c.match_id = :m)"
        ),
        {"m": match_id},
    )
    s.execute(
        text(
            "DELETE FROM innings WHERE cycle_id IN ("
            "SELECT id FROM match_cycles WHERE match_id = :m)"
        ),
        {"m": match_id},
    )
    s.execute(text("DELETE FROM match_cycles WHERE match_id = :m"), {"m": match_id})
    s.execute(text("DELETE FROM matches WHERE id = :m"), {"m": match_id})
    s.execute(text("DELETE FROM users WHERE email = :e"), {"e": email})
    s.commit()


def test_production_forbids_fake_llm_provider() -> None:
    with pytest.raises(ValueError, match="fake"):
        Settings(
            app_env="production",
            database_url="postgresql+psycopg://realuser:realpass@db.example:5432/krikbuzz",
            jwt_secret="a" * 40,
            cors_origins="https://krikbuzz.example",
            ws_allowed_origins="https://krikbuzz.example",
            llm_provider="fake",
        )


def test_moderation_output_schema_consistency() -> None:
    ok = ModerationOutput(decision="approved", category="clean", reason="Nice shot")
    assert ok.decision == "approved"
    rej = ModerationOutput(decision="rejected", category="threat", reason="Threat")
    assert rej.category == "threat"
    with pytest.raises(ValueError):
        ModerationOutput(decision="approved", category="harassment", reason="Invalid")
    with pytest.raises(ValueError):
        ModerationOutput(decision="rejected", category="clean", reason="Invalid")
    with pytest.raises(ValueError):
        ModerationOutput.model_validate(
            {"decision": "approved", "category": "clean", "reason": "ok", "extra": 1}
        )


def test_groq_and_gemini_adapters_with_mock_transport() -> None:
    seen_groq_auth: list[str] = []
    groq_calls = 0

    def groq_handler(request: httpx.Request) -> httpx.Response:
        nonlocal groq_calls
        groq_calls += 1
        seen_groq_auth.append(request.headers.get("authorization", ""))
        if groq_calls == 1:
            return httpx.Response(503, json={"error": "transient"})
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "decision": "approved",
                                    "category": "clean",
                                    "reason": "Harmless cheer",
                                }
                            )
                        }
                    }
                ],
                "usage": {"prompt_tokens": 55, "completion_tokens": 18, "total_tokens": 73},
            },
        )

    groq = GroqProvider(
        api_key="test-secret-groq-key",
        model="openai/gpt-oss-20b",
        max_retries=1,
        transport=httpx.MockTransport(groq_handler),
    )
    res = groq.generate_structured(
        system_prompt="sys", user_prompt="Go Falcons!", schema=ModerationOutput
    )
    assert groq_calls == 2  # retried transient 503 once
    assert seen_groq_auth == ["Bearer test-secret-groq-key", "Bearer test-secret-groq-key"]
    assert res.parsed.decision == "approved"
    assert res.usage.total_tokens == 73

    # Gemini API key must be in header, NEVER in URL query string
    seen_gemini_url: list[str] = []
    seen_gemini_hdr: list[str] = []

    def gemini_handler(request: httpx.Request) -> httpx.Response:
        seen_gemini_url.append(str(request.url))
        seen_gemini_hdr.append(request.headers.get("x-goog-api-key", ""))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "decision": "rejected",
                                            "category": "harassment",
                                            "reason": "Insult",
                                        }
                                    )
                                }
                            ]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 48,
                    "candidatesTokenCount": 16,
                    "totalTokenCount": 64,
                },
            },
        )

    gemini = GeminiProvider(
        api_key="test-secret-gemini-key",
        model="gemini-2.5-flash-lite",
        max_retries=0,
        thinking_budget=0,
        transport=httpx.MockTransport(gemini_handler),
    )
    gres = gemini.generate_structured(
        system_prompt="sys", user_prompt="bad msg", schema=ModerationOutput
    )
    assert "test-secret-gemini-key" not in seen_gemini_url[0]
    assert seen_gemini_hdr[0] == "test-secret-gemini-key"
    assert gres.parsed.decision == "rejected"
    assert gres.usage.total_tokens == 64

    # Faults: timeout, outage, malformed JSON, invalid schema, missing API key
    with pytest.raises(LLMUnavailableError):
        GroqProvider(api_key=None).generate_structured(
            system_prompt="s", user_prompt="u", schema=ModerationOutput
        )
    with pytest.raises(LLMUnavailableError):
        GeminiProvider(api_key=None).generate_structured(
            system_prompt="s", user_prompt="u", schema=ModerationOutput
        )
    with pytest.raises(LLMTimeoutError):

        def _timeout(_r: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out")

        GroqProvider(
            api_key="k", max_retries=0, transport=httpx.MockTransport(_timeout)
        ).generate_structured(system_prompt="s", user_prompt="u", schema=ModerationOutput)

    with pytest.raises(LLMResponseFormatError):
        GroqProvider(
            api_key="k",
            max_retries=0,
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200, json={"choices": [{"message": {"content": "{broken"}}]}
                )
            ),
        ).generate_structured(system_prompt="s", user_prompt="u", schema=ModerationOutput)

    with pytest.raises(LLMValidationError):
        GeminiProvider(
            api_key="k",
            max_retries=0,
            transport=httpx.MockTransport(
                lambda _r: httpx.Response(
                    200,
                    json={
                        "candidates": [
                            {
                                "content": {
                                    "parts": [
                                        {
                                            "text": json.dumps(
                                                {
                                                    "decision": "approved",
                                                    "category": "threat",
                                                    "reason": "oops",
                                                }
                                            )
                                        }
                                    ]
                                }
                            }
                        ]
                    },
                )
            ),
        ).generate_structured(system_prompt="s", user_prompt="u", schema=ModerationOutput)


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 AI moderation tests.",
)
class TestAIModerationLivePostgres:
    @pytest.fixture()
    def ctx(self):
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=8, max_overflow=4, future=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        match_id = f"mod-test-{tag}"
        email = f"mod-{tag}@example.com"

        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=2, base_seed=321)
            user = User(
                email=email, password_hash=hash_password("Pass1234!"), name="Meera", role="fan"
            )
            s.add(user)
            s.commit()

        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL,
            jwt_secret=TEST_JWT_SECRET,
            simulator_enabled=False,
            outbox_enabled=False,
            llm_provider="groq",  # no key by default -> proves real fail-closed 503
            groq_api_key=None,
        )
        app = create_app(settings)

        def override_get_db():
            db = factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db
        token = create_access_token(user.id, settings)
        with TestClient(app) as client:
            try:
                yield client, app, factory, engine, match_id, token, email
            finally:
                with factory() as s:
                    _cleanup(s, match_id, email)
                engine.dispose()

    def test_missing_api_key_fails_closed_503(self, ctx) -> None:
        client, _app, factory, _engine, match_id, token, _email = ctx
        r = client.post(
            f"/api/matches/{match_id}/chat",
            headers={"Authorization": f"Bearer {token}"},
            json={"text": "Nice shot!"},
        )
        assert r.status_code == 503
        with factory() as s:
            assert (
                s.execute(select(ChatMessage).where(ChatMessage.match_id == match_id)).all() == []
            )
            assert s.execute(select(WSOutbox).where(WSOutbox.match_id == match_id)).all() == []

    def test_clean_approved_abusive_rejected_faults_503_and_rate_limit_skips_llm(self, ctx) -> None:
        client, app, factory, engine, match_id, token, email = ctx
        headers = {"Authorization": f"Bearer {token}"}
        fake = FakeLLMProvider()
        app.state.chat_moderator = AIChatModerator(fake)

        # 1. Clean message -> 201, approved, outbox created, WS broadcast
        r_ok = client.post(
            f"/api/matches/{match_id}/chat", headers=headers, json={"text": "What a yorker!"}
        )
        assert r_ok.status_code == 201
        ok_id = r_ok.json()["id"]
        assert "email" not in r_ok.text and email not in r_ok.text

        # 2. Abusive message -> 422, persisted rejected, ZERO outbox row, hidden from history
        r_bad = client.post(
            f"/api/matches/{match_id}/chat",
            headers=headers,
            json={"text": "You are an idiot, I hate you!"},
        )
        assert r_bad.status_code == 422
        with factory() as s:
            rows = (
                s.execute(
                    select(ChatMessage)
                    .where(ChatMessage.match_id == match_id)
                    .order_by(ChatMessage.created_at.asc())
                )
                .scalars()
                .all()
            )
            assert [r.moderation_status for r in rows] == ["approved", "rejected"]
            assert rows[1].moderation_reason is not None
            outbox_rows = (
                s.execute(select(WSOutbox).where(WSOutbox.match_id == match_id)).scalars().all()
            )
            assert len(outbox_rows) == 1
            assert outbox_rows[0].payload["message"]["id"] == ok_id

        # WS must receive ONLY the approved message, NEVER the rejected one
        async def check_ws() -> None:
            hub = MatchWebSocketHub(session_factory=factory)
            ws = FakeWebSocket()
            sess = await hub.register_and_start(match_id, ws, since=0)  # type: ignore[arg-type]
            for _ in range(30):
                if sess.state == SessionState.LIVE:
                    break
                await asyncio.sleep(0.02)
            disp = BallOutboxDispatcher(
                engine=engine,
                session_factory=factory,
                hub=hub,
                advisory_lock_key=202612219955,
                match_id_filter=match_id,
            )
            await disp.dispatch_once()
            await asyncio.sleep(0.05)
            chats = [m for m in ws.sent if m.get("type") == "chat"]
            assert len(chats) == 1
            assert chats[0]["message"]["id"] == ok_id
            assert "idiot" not in json.dumps(ws.sent)
            await hub.unregister(sess)

        asyncio.run(check_ws())

        # History contains ONLY the approved message
        hist = client.get(f"/api/matches/{match_id}/chat").json()["messages"]
        assert [m["text"] for m in hist] == ["What a yorker!"]

        # 3. Provider faults: timeout, outage, malformed_json, invalid_schema -> ALL 503, 0 rows
        for fault in ("timeout", "outage", "malformed_json", "invalid_schema"):
            fake.fault = fault
            rf = client.post(
                f"/api/matches/{match_id}/chat",
                headers=headers,
                json={"text": f"fault-{fault}"},
            )
            assert rf.status_code == 503, (fault, rf.status_code)
            with factory() as s:
                assert (
                    len(
                        s.execute(select(ChatMessage).where(ChatMessage.match_id == match_id)).all()
                    )
                    == 2
                )

        # 4. Fill remaining 3 rate-limit slots (already have 2 rows: 1 approved + 1 rejected)
        fake.fault = None
        for i in range(3):
            assert (
                client.post(
                    f"/api/matches/{match_id}/chat", headers=headers, json={"text": f"clean-{i}"}
                ).status_code
                == 201
            )

        calls_before_limit = fake.call_count
        # 5. Sixth attempt in 10s -> 429 WITHOUT invoking the LLM!
        r_lim = client.post(
            f"/api/matches/{match_id}/chat", headers=headers, json={"text": "rate-limited"}
        )
        assert r_lim.status_code == 429
        assert 1 <= int(r_lim.headers["retry-after"]) <= 10
        assert fake.call_count == calls_before_limit

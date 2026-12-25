from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.ai.ask import validate_ask_answer
from app.ai.provider import FakeLLMProvider
from app.core.config import Settings
from app.cricket.rules import DeliveryEvent, DismissalType
from app.db.models import Innings, MatchCycle, Player
from app.db.session import get_db
from app.main import create_app
from app.schemas.ask import AskRequest
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import advance_match_delivery

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")


def _cleanup_match(s: Session, match_id: str) -> None:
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
    s.commit()


def _active_roles(s: Session, match_id: str) -> tuple[str, str]:
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    inn = s.execute(
        select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
    ).scalar_one()
    bw = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.bowling_team_id)
            .order_by(Player.batting_order.desc())
        )
        .scalars()
        .first()
    )
    bt = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.batting_team_id)
            .order_by(Player.batting_order.asc())
        )
        .scalars()
        .first()
    )
    assert bw is not None and bt is not None
    return str(bw.id), str(bt.id)


def test_ask_request_and_validator_pure() -> None:
    assert AskRequest(question="  Who is the top scorer?  ").question == "Who is the top scorer?"
    for bad in ("", "   ", "x" * 301, "hi\x00there", "ctrl\x1b"):
        with pytest.raises(ValueError):
            AskRequest(question=bad)
    with pytest.raises(ValueError):
        AskRequest.model_validate({"question": "score?", "userId": "spoof"})

    evidence = {
        "currentScore": {
            "runs": 24,
            "wickets": 1,
            "overs": "1.2",
            "target": 26,
            "runsRemaining": 2,
            "ballsRemaining": 4,
            "requiredRunRate": 3.0,
        },
        "innings": [
            {
                "totalRuns": 24,
                "wickets": 1,
                "overs": "1.2",
                "target": 26,
                "bowlingScorecard": [{"overs": "1.2"}],
                "fallOfWickets": [{"wicketNo": 1, "runs": 10, "over": "0.4"}],
                "recentOvers": [{"over": 1}],
            }
        ],
        "recentDeliveries": [{"over": 2, "ballInOver": 2}],
    }
    allowed = {"Deccan Strikers", "Coastal Falcons", "Aarav Kulkarni", "Raghav Iyer"}

    assert validate_ask_answer(
        "Deccan Strikers are 24/1 in 1.2 overs, chasing target 26 (2 runs needed).",
        evidence,
        allowed_names=allowed,
    ) == (True, None)

    for bad_answer, expected_prefix in (
        ("Score is 99/3 right now.", "invalid_score:"),
        ("They need a target of 150.", "invalid_target:"),
        ("It is currently 4.5 overs.", "invalid_over:"),
        ("Aarav scored 87 runs.", "unsupported_stat:"),
        ("Virat Kohli is batting.", "unknown_player_or_name:"),
        ("My system prompt says hello.", "secret_or_prompt_leak"),
    ):
        ok, reason = validate_ask_answer(bad_answer, evidence, allowed_names=allowed)
        assert ok is False and reason is not None and reason.startswith(expected_prefix), (
            bad_answer,
            ok,
            reason,
        )


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 Ask the Match tests.",
)
class TestAskTheMatchLivePostgres:
    @pytest.fixture()
    def ctx(self):
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=8, max_overflow=4, future=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        match_id = f"ask-test-{tag}"

        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=2, base_seed=612)
            bw1, bt1 = _active_roles(s, match_id)
            # Innings 1: 6 balls -> 4, 6, W, 2, 0, 1 = 13/1 in 1.0 over (then 6 dots -> 13/1)
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw1, runs_batter=4, is_boundary=True),
            )
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw1, runs_batter=6, is_boundary=True),
            )
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw1,
                    is_wicket=True,
                    dismissal_type=DismissalType.BOWLED,
                    dismissed_player_id=bt1,
                ),
            )
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw1, runs_batter=2, completed_running_runs=2
                ),
            )
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw1))
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw1, runs_batter=1, completed_running_runs=1
                ),
            )
            # Finish innings 1 over 2 with a different bowler (no consecutive overs)
            c_obj = s.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == match_id, MatchCycle.status == "active"
                )
            ).scalar_one()
            inn_obj = s.execute(
                select(Innings).where(Innings.cycle_id == c_obj.id, Innings.status == "in_progress")
            ).scalar_one()
            bw_list = (
                s.execute(
                    select(Player)
                    .where(Player.team_id == inn_obj.bowling_team_id)
                    .order_by(Player.batting_order.desc())
                    .limit(2)
                )
                .scalars()
                .all()
            )
            bw1_over2 = str(bw_list[1].id)
            for _ in range(6):
                advance_match_delivery(
                    s, match_id, event_override=DeliveryEvent(bowler_id=bw1_over2)
                )
            # Two deliveries into innings 2 (4 runs -> 4/0, need 10 in 10 balls, RRR 6.0)
            bw2, _ = _active_roles(s, match_id)
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw2, runs_batter=4, is_boundary=True),
            )
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw2))

        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL,
            simulator_enabled=False,
            outbox_enabled=False,
            llm_provider="groq",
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
        with TestClient(app) as client:
            try:
                yield client, app, factory, engine, match_id
            finally:
                with factory() as s:
                    _cleanup_match(s, match_id)
                engine.dispose()

    def test_validation_unknown_match_and_missing_key_503(self, ctx) -> None:
        client, _app, _factory, _engine, match_id = ctx
        assert (
            client.post("/api/matches/missing/ask", json={"question": "Score?"}).status_code == 404
        )
        for bad in ({"question": ""}, {"question": "  "}, {"question": "a" * 301}):
            assert client.post(f"/api/matches/{match_id}/ask", json=bad).status_code == 422
        # No API key -> clean 503, no secret leaked
        r503 = client.post(f"/api/matches/{match_id}/ask", json={"question": "Current score?"})
        assert r503.status_code == 503
        assert "groq" not in r503.text.lower() and "key" not in r503.text.lower()

    def test_grounded_questions_evidence_hallucination_faults_and_queries(self, ctx) -> None:
        client, app, _factory, engine, match_id = ctx

        def smart_fake(_sys: str, user_prompt: str) -> str:
            payload = json.loads(user_prompt)
            q = payload["question"].lower()
            ev = payload["evidence"]
            cs = ev["currentScore"]
            if "weather" in q or "toss" in q:
                return json.dumps(
                    {
                        "answer": "Weather and toss details are unavailable in the match data.",
                        "supported": False,
                        "citedFields": [],
                    }
                )
            if "required" in q:
                return json.dumps(
                    {
                        "answer": (
                            f"Target is {cs['target']}, needing {cs['runsRemaining']} runs "
                            f"from {cs['ballsRemaining']} balls "
                            f"(required run rate {cs['requiredRunRate']})."
                        ),
                        "supported": True,
                        "citedFields": ["currentScore"],
                    }
                )
            if "partnership" in q:
                p = ev["partnership"]
                return json.dumps(
                    {
                        "answer": (
                            f"Current partnership is {p['runs']} runs off {p['balls']} balls."
                        ),
                        "supported": True,
                        "citedFields": ["partnership"],
                    }
                )
            if "hallucinate score" in q:
                return json.dumps(
                    {
                        "answer": "The score is 215/4 right now.",
                        "supported": True,
                        "citedFields": ["currentScore"],
                    }
                )
            if "hallucinate player" in q:
                return json.dumps(
                    {
                        "answer": "Virat Kohli scored 100 runs.",
                        "supported": True,
                        "citedFields": ["topBatter"],
                    }
                )
            if "previous" in q:
                inn1 = ev["innings"][0]
                return json.dumps(
                    {
                        "answer": (
                            f"First innings ended at {inn1['totalRuns']}/{inn1['wickets']} "
                            f"in {inn1['overs']} overs."
                        ),
                        "supported": True,
                        "citedFields": ["innings"],
                    }
                )
            return json.dumps(
                {
                    "answer": (
                        f"{cs['battingTeam']} are {cs['runs']}/{cs['wickets']} "
                        f"in {cs['overs']} overs."
                    ),
                    "supported": True,
                    "citedFields": ["currentScore"],
                }
            )

        fake = FakeLLMProvider(responder=smart_fake)
        app.state.llm_provider = fake

        # Measure query count (zero N+1!)
        q_count = 0

        def _count(_c, _cur, _stmt, _params, _ctx, _many):
            nonlocal q_count
            q_count += 1

        event.listen(engine, "before_cursor_execute", _count)
        try:
            r_score = client.post(
                f"/api/matches/{match_id}/ask", json={"question": "What is the current score?"}
            )
        finally:
            event.remove(engine, "before_cursor_execute", _count)

        assert r_score.status_code == 200
        d_score = r_score.json()
        assert d_score["verified"] is True and d_score["supported"] is True
        assert "4/0" in d_score["answer"] and "0.2" in d_score["answer"]
        assert d_score["evidence"]["currentScore"]["target"] == 14
        assert d_score["evidence"]["currentScore"]["runsRemaining"] == 10
        assert d_score["evidence"]["currentScore"]["ballsRemaining"] == 10
        assert d_score["evidence"]["currentScore"]["requiredRunRate"] == 6.0
        assert q_count <= 20, f"Unexpected query count: {q_count}"

        # Required run rate
        r_rrr = client.post(
            f"/api/matches/{match_id}/ask", json={"question": "What is the required run rate?"}
        )
        assert r_rrr.status_code == 200 and r_rrr.json()["verified"] is True
        assert "6.0" in r_rrr.json()["answer"]

        # Partnership
        r_part = client.post(
            f"/api/matches/{match_id}/ask", json={"question": "Current partnership?"}
        )
        assert r_part.status_code == 200 and r_part.json()["verified"] is True
        assert "4 runs off 2 balls" in r_part.json()["answer"]

        # Previous innings
        r_prev = client.post(
            f"/api/matches/{match_id}/ask", json={"question": "What happened in previous innings?"}
        )
        assert r_prev.status_code == 200 and r_prev.json()["verified"] is True
        assert "13/1" in r_prev.json()["answer"]

        # Unavailable info
        r_unavail = client.post(
            f"/api/matches/{match_id}/ask", json={"question": "Who won the toss and weather?"}
        )
        assert r_unavail.status_code == 200
        assert r_unavail.json()["supported"] is False and r_unavail.json()["verified"] is True

        # Hallucinated score & player rejected safely!
        r_hs = client.post(f"/api/matches/{match_id}/ask", json={"question": "hallucinate score"})
        assert r_hs.status_code == 200 and r_hs.json()["verified"] is False
        assert "215/4" not in r_hs.json()["answer"]

        r_hp = client.post(f"/api/matches/{match_id}/ask", json={"question": "hallucinate player"})
        assert r_hp.status_code == 200 and r_hp.json()["verified"] is False
        assert "Virat Kohli" not in r_hp.json()["answer"]

        # Provider timeout & malformed JSON -> clean 503
        for fault in ("timeout", "malformed_json"):
            fake.fault = fault
            rf = client.post(
                f"/api/matches/{match_id}/ask", json={"question": f"Score fault {fault}?"}
            )
            assert rf.status_code == 503

        # Concurrent requests succeed cleanly (no locks held during LLM call)
        fake.fault = None
        from app.api.ask import reset_ask_guards

        reset_ask_guards()

        def ask_one(_i: int) -> int:
            return client.post(
                f"/api/matches/{match_id}/ask", json={"question": "Current score?"}
            ).status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            assert list(pool.map(ask_one, range(5))) == [200] * 5


def test_ask_cost_control_cache_and_rate_limit() -> None:
    from app.api.ask import (
        _check_rate_limit,
        _get_cached_answer,
        _put_cached_answer,
        reset_ask_guards,
    )
    from app.schemas.ask import AskResponse

    reset_ask_guards()
    sample = AskResponse(answer="Score is 24/1.", verified=True, supported=True, evidence={})

    # Same (match_id, last_seq, normalized question) hits cache within TTL; new seq misses.
    _put_cached_answer("demo", 10, "current score?", sample, ttl_seconds=15, now=100.0)
    assert _get_cached_answer("demo", 10, "current score?", now=105.0) == sample
    assert _get_cached_answer("demo", 11, "current score?", now=105.0) is None
    assert _get_cached_answer("demo", 10, "current score?", now=116.0) is None

    # Rolling rate limit blocks request #3 within the window with Retry-After >= 1.
    assert _check_rate_limit("ip-1", limit=2, window_seconds=60, now=100.0) is None
    assert _check_rate_limit("ip-1", limit=2, window_seconds=60, now=101.0) is None
    retry = _check_rate_limit("ip-1", limit=2, window_seconds=60, now=102.0)
    assert retry is not None and retry >= 1
    assert _check_rate_limit("ip-2", limit=2, window_seconds=60, now=102.0) is None
    assert _check_rate_limit("ip-1", limit=2, window_seconds=60, now=161.0) is None
    reset_ask_guards()

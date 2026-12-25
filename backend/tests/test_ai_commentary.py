from __future__ import annotations

import asyncio
import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.ai.commentary import (
    BallContextPacket,
    build_deterministic_commentary,
    validate_commentary_grounding,
)
from app.ai.provider import FakeLLMProvider
from app.core.config import Settings
from app.cricket.rules import DeliveryEvent, DismissalType
from app.db.models import AICommentary, AIJob, Innings, MatchCycle, Player, WSOutbox
from app.db.session import get_db
from app.main import create_app
from app.realtime.hub import MatchWebSocketHub, SessionState
from app.realtime.outbox_dispatcher import BallOutboxDispatcher
from app.services.commentary import (
    CommentaryWorker,
    enqueue_commentary_batches,
    process_one_commentary_job,
)
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import advance_match_delivery

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")


class FakeWebSocket:
    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_json(self, data: dict) -> None:
        self.sent.append(data)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        pass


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


def _sample_packet(**overrides) -> BallContextPacket:
    base = {
        "seq": 10,
        "matchId": "demo",
        "cycle": 1,
        "innings": 1,
        "over": 2,
        "ballInOver": 3,
        "isLegal": True,
        "extraType": None,
        "runsBatter": 1,
        "runsExtras": 0,
        "totalRuns": 1,
        "isWicket": False,
        "dismissalType": None,
        "batter": "Aarav Kulkarni",
        "nonStriker": "Devansh Nair",
        "bowler": "Raghav Iyer",
        "dismissedPlayer": None,
        "battingTeam": "Deccan Strikers",
        "bowlingTeam": "Coastal Falcons",
        "postRuns": 12,
        "postWickets": 1,
        "oversDisplay": "1.3",
        "targetRuns": None,
    }
    base.update(overrides)
    return BallContextPacket(**base)


def test_deterministic_fallback_all_delivery_types() -> None:
    cases = [
        (_sample_packet(runsBatter=0, totalRuns=0), "Dot ball"),
        (_sample_packet(runsBatter=1, totalRuns=1), "1 run"),
        (_sample_packet(runsBatter=4, totalRuns=4), "FOUR"),
        (_sample_packet(runsBatter=6, totalRuns=6), "SIX"),
        (
            _sample_packet(
                isLegal=False,
                ballInOver=None,
                extraType="wide",
                runsBatter=0,
                runsExtras=2,
                totalRuns=2,
            ),
            "2 wides",
        ),
        (
            _sample_packet(
                isLegal=False,
                ballInOver=None,
                extraType="no_ball",
                runsBatter=4,
                runsExtras=1,
                totalRuns=5,
            ),
            "No ball",
        ),
        (
            _sample_packet(extraType="bye", runsBatter=0, runsExtras=2, totalRuns=2),
            "2 byes",
        ),
        (
            _sample_packet(extraType="leg_bye", runsBatter=0, runsExtras=1, totalRuns=1),
            "1 leg bye",
        ),
        (
            _sample_packet(
                runsBatter=0,
                totalRuns=0,
                isWicket=True,
                dismissalType="run_out",
                dismissedPlayer="Devansh Nair",
            ),
            "run out",
        ),
    ]
    for pkt, expected_sub in cases:
        line = build_deterministic_commentary(pkt)
        assert expected_sub in line
        ok, reason = validate_commentary_grounding(line, pkt)
        assert ok is True, (line, reason)


def test_grounding_validator_blocks_hallucinations() -> None:
    dot = _sample_packet(runsBatter=0, totalRuns=0)
    squad = {"Aarav Kulkarni", "Devansh Nair", "Raghav Iyer", "Kabir Sharma"}

    assert validate_commentary_grounding(
        "Tight line from Raghav Iyer and Aarav Kulkarni plays it safely back.",
        dot,
        squad_names=squad,
    ) == (True, None)

    hallucinations = [
        ("Aarav Kulkarni smashes a massive six over the ropes!", "hallucinated_six"),
        ("Lovely shot for four to the boundary!", "hallucinated_boundary"),
        ("Clean bowled! Huge wicket falls!", "hallucinated_wicket"),
        ("Oh no, that is a no ball called!", "hallucinated_no_ball"),
        ("Way down leg, signaled wide!", "hallucinated_wide"),
        ("Sneaky bye stolen by the batters.", "hallucinated_bye"),
        ("They sneak a leg bye there.", "hallucinated_leg_bye"),
        ("Score moves to 45/2 now.", "hallucinated_score"),
        ("At 4.5 overs they look calm.", "hallucinated_over"),
        ("That adds 8 runs to the board.", "hallucinated_run_count"),
        ("Kabir Sharma cheers after that dot ball.", "uninvolved_player:Kabir Sharma"),
        ("Virat Kohli drives through covers.", "unknown_proper_noun:Virat Kohli"),
    ]
    for text_line, expected_reason in hallucinations:
        ok, reason = validate_commentary_grounding(text_line, dot, squad_names=squad)
        assert ok is False, (text_line, expected_reason)
        assert reason == expected_reason, (text_line, reason, expected_reason)

    run_out_pkt = _sample_packet(
        runsBatter=0,
        totalRuns=0,
        isWicket=True,
        dismissalType="run_out",
        dismissedPlayer="Aarav Kulkarni",
    )
    ok_ro, reason_ro = validate_commentary_grounding(
        "Aarav Kulkarni is bowled out!", run_out_pkt, squad_names=squad
    )
    assert ok_ro is False and reason_ro == "wrong_dismissal_bowled"


def _active_bowler(s: Session, match_id: str) -> str:
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    inn = s.execute(
        select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
    ).scalar_one()
    p = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.bowling_team_id)
            .order_by(Player.batting_order.desc())
        )
        .scalars()
        .first()
    )
    assert p is not None
    return str(p.id)


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 commentary tests.",
)
class TestAICommentaryLivePostgres:
    @pytest.fixture()
    def ctx(self):
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=8, max_overflow=4, future=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        match_id = f"comm-test-{tag}"
        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=3, base_seed=511)

        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL,
            simulator_enabled=False,
            outbox_enabled=False,
            commentary_worker_enabled=False,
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
                yield client, factory, engine, match_id
            finally:
                with factory() as s:
                    _cleanup_match(s, match_id)
                engine.dispose()

    def test_batch_enqueue_idempotency_upgrade_hallucination_and_ws(self, ctx) -> None:
        client, factory, engine, match_id = ctx

        # Generate 6 varied deliveries: dot, 4, 6, wide, no-ball+1, caught wicket
        with factory() as s:
            bw = _active_bowler(s, match_id)
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw))
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw, runs_batter=4, is_boundary=True),
            )
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bw, runs_batter=6, is_boundary=True),
            )
            advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw, wides=1))
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw, no_balls=1, runs_batter=1, completed_running_runs=1
                ),
            )
            # After 1 run on ball 5, original non-striker (batting_order=2) is on strike.
            c_obj = s.execute(
                select(MatchCycle).where(
                    MatchCycle.match_id == match_id, MatchCycle.status == "active"
                )
            ).scalar_one()
            inn_obj = s.execute(
                select(Innings).where(Innings.cycle_id == c_obj.id, Innings.status == "in_progress")
            ).scalar_one()
            striker = s.execute(
                select(Player).where(
                    Player.team_id == inn_obj.batting_team_id, Player.batting_order == 2
                )
            ).scalar_one()
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw,
                    is_wicket=True,
                    dismissal_type=DismissalType.CAUGHT,
                    dismissed_player_id=str(striker.id),
                ),
            )

        # Idempotent enqueueing: second call creates 0 duplicate jobs
        with factory() as s:
            assert enqueue_commentary_batches(s, match_id=match_id, batch_size=6) == 1
            assert enqueue_commentary_batches(s, match_id=match_id, batch_size=6) == 0
            assert len(s.execute(select(AIJob).where(AIJob.match_id == match_id)).all()) == 1

        # Fake provider returns accurate lines for seq 1..5, HALLUCINATED player for seq 6!
        def responder(_sys: str, user_prompt: str) -> str:
            packets = json.loads(user_prompt)
            lines = []
            for p in packets:
                if p["seq"] == 6:
                    lines.append({"seq": 6, "text": "Virat Kohli takes a stunning catch!"})
                elif p["seq"] == 1:
                    lines.append(
                        {
                            "seq": 1,
                            "text": (
                                f"Controlled delivery from {p['bowler']} to {p['batter']}, no run."
                            ),
                        }
                    )
                elif p["runsBatter"] == 6:
                    lines.append(
                        {"seq": p["seq"], "text": f"Huge six struck cleanly by {p['batter']}!"}
                    )
                elif p["runsBatter"] == 4:
                    lines.append(
                        {
                            "seq": p["seq"],
                            "text": f"Crisp boundary from {p['batter']} off {p['bowler']}.",
                        }
                    )
                elif p["extraType"] == "wide":
                    lines.append(
                        {"seq": p["seq"], "text": f"Drifting wide down leg by {p['bowler']}."}
                    )
                else:
                    lines.append(
                        {
                            "seq": p["seq"],
                            "text": (
                                f"Overstepped no ball from {p['bowler']}, {p['batter']} works it."
                            ),
                        }
                    )
            return json.dumps({"lines": lines})

        fake = FakeLLMProvider(responder=responder)
        outcome = process_one_commentary_job(factory, fake)
        assert outcome is not None
        assert outcome["status"] == "completed"
        assert outcome["upgraded"] == 5
        assert outcome["rejected"] == 1

        # Check API endpoint (ascending seq, honest source='ai' vs 'template')
        resp = client.get(f"/api/matches/{match_id}/commentary?limit=10")
        assert resp.status_code == 200
        entries = resp.json()["commentary"]
        assert [e["seq"] for e in entries] == [1, 2, 3, 4, 5, 6]
        assert [e["source"] for e in entries] == ["ai", "ai", "ai", "ai", "ai", "template"]
        assert all(e["model"] == "deterministic-fake-v1" for e in entries[:5])
        assert entries[5]["model"] is None
        assert "Virat Kohli" not in entries[5]["text"]

        assert client.get("/api/matches/missing-id/commentary").status_code == 404
        assert client.get(f"/api/matches/{match_id}/commentary?limit=0").status_code == 422
        assert client.get(f"/api/matches/{match_id}/commentary?limit=201").status_code == 422

        # WS commentary event lane delivers 5 ai updates WITHOUT mutating last_sent_seq!
        async def check_ws() -> None:
            hub = MatchWebSocketHub(session_factory=factory)
            ws = FakeWebSocket()
            sess = await hub.register_and_start(match_id, ws, since=6)  # type: ignore[arg-type]
            for _ in range(30):
                if sess.state == SessionState.LIVE:
                    break
                await asyncio.sleep(0.02)
            disp = BallOutboxDispatcher(
                engine=engine,
                session_factory=factory,
                hub=hub,
                advisory_lock_key=202612219944,
                match_id_filter=match_id,
            )
            await disp.dispatch_once()
            await asyncio.sleep(0.06)
            comm_events = [m for m in ws.sent if m.get("type") == "commentary"]
            assert [m["seq"] for m in comm_events] == [1, 2, 3, 4, 5]
            assert all(m["source"] == "ai" for m in comm_events)
            assert sess.last_sent_seq == 6
            await hub.unregister(sess)

        asyncio.run(check_ws())

    def test_retries_dead_letter_poison_isolation_and_worker_leadership(self, ctx) -> None:
        _client, factory, engine, match_id = ctx
        with factory() as s:
            advance_match_delivery(s, match_id)
            assert enqueue_commentary_batches(s, match_id=match_id, force_flush=True) == 1

        # Timeout/outage exhausts max_attempts=3 -> dead_letter, template intact!
        failing = FakeLLMProvider(fault="timeout")
        for attempt in range(3):
            out = process_one_commentary_job(factory, failing)
            assert out is not None
            if attempt < 2:
                assert out["status"] == "failed"
                with factory() as s:
                    s.execute(
                        text(
                            "UPDATE ai_jobs SET next_run_at = now() - interval '1 second' "
                            "WHERE match_id = :m"
                        ),
                        {"m": match_id},
                    )
                    s.commit()
            else:
                assert out["status"] == "dead_letter"

        with factory() as s:
            c_row = s.execute(
                select(AICommentary).where(AICommentary.match_id == match_id, AICommentary.seq == 1)
            ).scalar_one()
            assert c_row.source == "template"
            assert c_row.model is None
            # Poison commentary outbox row must NOT block ball seq=1!
            s.execute(
                text(
                    "INSERT INTO ws_outbox (match_id, idempotency_key, seq, event_type, payload) "
                    "VALUES (:m, :k, 1, 'commentary', '{\"type\":\"commentary\"}'::jsonb)"
                ),
                {"m": match_id, "k": f"poison-comm-{uuid4().hex[:6]}"},
            )
            s.commit()

        async def check_poison_and_leader() -> None:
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
                advisory_lock_key=202612219933,
                match_id_filter=match_id,
            )
            await disp.dispatch_once()
            assert disp.poison_events >= 1
            assert any(m.get("type") == "ball" and m.get("seq") == 1 for m in ws.sent)
            assert len([m for m in ws.sent if m.get("type") == "commentary"]) == 0
            await hub.unregister(sess)

            # Single-leader advisory lock check
            w1 = CommentaryWorker(
                engine=engine,
                session_factory=factory,
                provider=failing,
                match_id=match_id,
                advisory_lock_key=202612219922,
            )
            w2 = CommentaryWorker(
                engine=engine,
                session_factory=factory,
                provider=failing,
                match_id=match_id,
                advisory_lock_key=202612219922,
            )
            assert w1.try_acquire_leadership() is True
            assert w2.try_acquire_leadership() is False
            w1.release_leadership()
            assert w2.try_acquire_leadership() is True
            w2.release_leadership()

        asyncio.run(check_poison_and_leader())
        with factory() as s:
            assert (
                len(
                    s.execute(
                        select(WSOutbox).where(
                            WSOutbox.match_id == match_id, WSOutbox.event_type == "ball"
                        )
                    ).all()
                )
                == 1
            )


def test_commentary_enhance_rate_limit_unit() -> None:
    from app.api.commentary import (
        _ENHANCE_LIMIT,
        _check_enhance_rate_limit,
        reset_commentary_rate_limit,
    )

    reset_commentary_rate_limit()
    for i in range(_ENHANCE_LIMIT):
        assert _check_enhance_rate_limit("ip-demo", 100.0 + i) is None
    retry = _check_enhance_rate_limit("ip-demo", 110.0)
    assert retry is not None and retry >= 1
    assert _check_enhance_rate_limit("ip-other", 110.0) is None
    assert _check_enhance_rate_limit("ip-demo", 161.0) is None
    reset_commentary_rate_limit()

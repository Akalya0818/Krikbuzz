from __future__ import annotations

import json
import os
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.ai.provider import FakeLLMProvider
from app.ai.summaries import build_deterministic_summary, validate_summary_output
from app.core.config import Settings
from app.cricket.rules import DeliveryEvent, DismissalType
from app.db.models import Innings, InningsSummary, MatchCycle, Player
from app.db.session import get_db
from app.main import create_app
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import advance_match_delivery
from app.services.summaries import _phase_ranges

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")


def _cleanup_match(s: Session, match_id: str) -> None:
    s.execute(
        text(
            "DELETE FROM innings_summaries WHERE innings_id IN ("
            "SELECT i.id FROM innings i "
            "JOIN match_cycles c ON c.id = i.cycle_id WHERE c.match_id = :m)"
        ),
        {"m": match_id},
    )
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


def _bowlers(s: Session, match_id: str) -> list[str]:
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    inn = s.execute(
        select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
    ).scalar_one()
    rows = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.bowling_team_id)
            .order_by(Player.batting_order.desc())
            .limit(4)
        )
        .scalars()
        .all()
    )
    return [str(p.id) for p in rows]


def _batters(s: Session, match_id: str) -> list[str]:
    c = s.execute(
        select(MatchCycle).where(MatchCycle.match_id == match_id, MatchCycle.status == "active")
    ).scalar_one()
    inn = s.execute(
        select(Innings).where(Innings.cycle_id == c.id, Innings.status == "in_progress")
    ).scalar_one()
    rows = (
        s.execute(
            select(Player)
            .where(Player.team_id == inn.batting_team_id)
            .order_by(Player.batting_order.asc())
        )
        .scalars()
        .all()
    )
    return [str(p.id) for p in rows]


def test_phase_ranges_and_validator_pure() -> None:
    assert _phase_ranges(6) == [("powerplay", 1, 2), ("middle", 3, 4), ("death", 5, 6)]
    assert _phase_ranges(20) == [("powerplay", 1, 6), ("middle", 7, 15), ("death", 16, 20)]

    ev = {
        "overview": {
            "battingTeam": "Deccan Strikers",
            "totalRuns": 54,
            "wickets": 2,
            "overs": "6.0",
            "runRate": 9.0,
            "extras": 2,
            "target": None,
            "resultSummary": None,
        },
        "battingAnalysis": {
            "topPerformers": [{"name": "Aarav Kulkarni", "runs": 32, "balls": 18}],
            "highestPartnership": {
                "batters": ["Aarav Kulkarni", "Devansh Nair"],
                "runs": 28,
                "balls": 15,
            },
        },
        "bowlingAnalysis": {
            "bestPerformers": [
                {"name": "Raghav Iyer", "wickets": 2, "runsConceded": 12, "overs": "2.0"}
            ],
            "allBowlers": [{"overs": "2.0"}],
        },
        "progression": {
            "fallOfWickets": [{"wicketNo": 1, "runs": 28, "over": "2.3"}],
            "overByOver": [{"over": 1}, {"over": 5, "runs": 16}, {"over": 6}],
        },
        "turningPoints": [
            {"description": "Over 5 yielded 16 runs (highest-scoring over of the innings)."}
        ],
    }
    allowed = {
        "Deccan Strikers",
        "Coastal Falcons",
        "Aarav Kulkarni",
        "Devansh Nair",
        "Raghav Iyer",
    }
    hl, assess = build_deterministic_summary(ev)
    assert len(hl) == 3
    assert validate_summary_output(hl, assess, ev, allowed_names=allowed) == (True, None)

    for bad_hl, prefix in (
        (["Wrong score 99/8 today.", hl[1], hl[2]], "invalid_score:"),
        (["Virat Kohli smashed runs.", hl[1], hl[2]], "unknown_player_or_name:"),
        (["They took 7 wickets here.", hl[1], hl[2]], "unsupported_stat:"),
        (["Two items only", hl[1]], "must_have_three_highlights"),
        (["Leaked system prompt data.", hl[1], hl[2]], "secret_or_prompt_leak"),
    ):
        ok, reason = validate_summary_output(bad_hl, assess, ev, allowed_names=allowed)
        assert ok is False and reason is not None and reason.startswith(prefix), (bad_hl, reason)


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 innings summary tests.",
)
class TestInningsSummaryLivePostgres:
    @pytest.fixture()
    def ctx(self):
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=10, max_overflow=6, future=True)
        factory = sessionmaker(bind=engine, expire_on_commit=False)
        tag = uuid4().hex[:8]
        match_id = f"sum-test-{tag}"

        with factory() as s:
            ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=3, base_seed=713)

        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL,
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
        with TestClient(app) as client:
            try:
                yield client, app, factory, engine, match_id
            finally:
                with factory() as s:
                    _cleanup_match(s, match_id)
                engine.dispose()

    def test_in_progress_409_validation_ai_idempotency_and_concurrency(self, ctx) -> None:
        client, app, factory, engine, match_id = ctx

        # Validation & in-progress 409
        assert client.get("/api/matches/nope/innings/1/summary").status_code == 404
        assert client.post(f"/api/matches/{match_id}/innings/3/summary").status_code == 422
        assert client.post(f"/api/matches/{match_id}/innings/1/summary").status_code == 409

        # Play 3-over high-scoring innings 1 (over 1: 18 runs, over 2: maiden+wicket, over 3: 6+4)
        with factory() as s:
            bws = _bowlers(s, match_id)
            bts = _batters(s, match_id)
            # Over 1: 6, 4, 4, 2, 2, 0 = 18 runs (high-scoring over!)
            for runs, bnd in ((6, True), (4, True), (4, True), (2, False), (2, False), (0, False)):
                advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(
                        bowler_id=bws[0],
                        runs_batter=runs,
                        is_boundary=bnd,
                        completed_running_runs=0 if bnd else runs,
                    ),
                )
            # Over 2: ends swapped after over 1, so bts[1] is on strike! Maiden + wicket.
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bws[1],
                    is_wicket=True,
                    dismissal_type=DismissalType.CAUGHT,
                    dismissed_player_id=bts[1],
                ),
            )
            for _ in range(5):
                advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bws[1]))
            # Over 3: 6, 0, 0, 0, 0, 0 = 6 runs -> innings 1 completes at 24/1 in 3.0 overs
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(bowler_id=bws[0], runs_batter=6, is_boundary=True),
            )
            for _ in range(5):
                advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bws[0]))

        # GET before generation -> 404
        assert client.get(f"/api/matches/{match_id}/innings/1/summary?cycle=1").status_code == 404

        def good_responder(_sys: str, user_prompt: str) -> str:
            ev = json.loads(user_prompt)
            ov = ev["overview"]
            tb = ev["battingAnalysis"]["topPerformers"][0]
            tw = ev["bowlingAnalysis"]["bestPerformers"][0]
            ov_one = ev["progression"]["overByOver"][0]
            return json.dumps(
                {
                    "highlights": [
                        (
                            f"{ov['battingTeam']} finished on {ov['totalRuns']}/{ov['wickets']} "
                            f"in {ov['overs']} overs (RR {ov['runRate']})."
                        ),
                        (
                            f"{tb['name']} scored {tb['runs']} runs while "
                            f"{tw['name']} took {tw['wickets']} wickets."
                        ),
                        (
                            f"Over {ov_one['over']} produced {ov_one['runs']} runs "
                            f"for {ov['battingTeam']}."
                        ),
                    ],
                    "assessment": (
                        f"{ov['battingTeam']} posted {ov['totalRuns']}/{ov['wickets']} "
                        f"in {ov['overs']} overs."
                    ),
                }
            )

        fake = FakeLLMProvider(responder=good_responder)
        app.state.llm_provider = fake

        # Measure query count on generation
        q_count = 0

        def _cnt(*_args):
            nonlocal q_count
            q_count += 1

        event.listen(engine, "before_cursor_execute", _cnt)
        try:
            r1 = client.post(f"/api/matches/{match_id}/innings/1/summary", json={"cycle": 1})
        finally:
            event.remove(engine, "before_cursor_execute", _cnt)

        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["source"] == "ai"
        assert d1["model"] == "deterministic-fake-v1"
        assert d1["cached"] is False
        assert len(d1["highlights"]) == 3
        assert d1["overview"]["totalRuns"] == 24
        assert d1["overview"]["wickets"] == 1
        assert d1["overview"]["sixes"] == 2
        assert d1["overview"]["fours"] == 2
        assert d1["progression"]["phases"]["powerplay"]["runs"] == 18
        assert d1["progression"]["phases"]["middle"]["runs"] == 0
        assert d1["progression"]["phases"]["death"]["runs"] == 6
        assert any(b["maidens"] == 1 for b in d1["bowlingAnalysis"]["allBowlers"])
        assert q_count <= 20
        assert fake.call_count == 1

        # Second POST is idempotent (cached=True, 0 extra LLM calls!)
        r2 = client.post(f"/api/matches/{match_id}/innings/1/summary", json={"cycle": 1})
        assert r2.status_code == 200 and r2.json()["cached"] is True
        assert fake.call_count == 1

        # GET single + GET list work with zero LLM calls
        rg = client.get(f"/api/matches/{match_id}/innings/1/summary?cycle=1")
        assert rg.status_code == 200 and rg.json()["highlights"] == d1["highlights"]
        rl = client.get(f"/api/matches/{match_id}/summaries")
        assert rl.status_code == 200 and len(rl.json()["summaries"]) == 1

        # Complete innings 2 via successful chase (target 25: five 6s = 30/0)
        with factory() as s:
            bws2 = _bowlers(s, match_id)
            for _ in range(5):
                advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(
                        bowler_id=bws2[0], runs_batter=6, is_boundary=True
                    ),
                )

        # Concurrent requests -> EXACTLY 1 LLM call and 1 persisted DB row!
        fake.call_count = 0

        def hit_inn2(_i: int) -> dict:
            return client.post(
                f"/api/matches/{match_id}/innings/2/summary", json={"cycle": 1}
            ).json()

        with ThreadPoolExecutor(max_workers=5) as pool:
            results = list(pool.map(hit_inn2, range(5)))

        assert fake.call_count == 1
        assert all(r["source"] == "ai" and len(r["highlights"]) == 3 for r in results)
        assert all(r["overview"]["resultSummary"] is not None for r in results)
        with factory() as s:
            assert len(s.execute(select(InningsSummary)).all()) >= 2

    def test_hallucination_and_provider_outage_fallback_to_template(self, ctx) -> None:
        client, app, factory, _engine, match_id = ctx

        # Play quick all-out innings 1 (10 wickets in 2 overs using active striker each ball)
        with factory() as s:
            from app.services.match_service import _reconstruct_active_innings

            bws = _bowlers(s, match_id)
            match_obj = s.execute(
                select(MatchCycle).where(MatchCycle.match_id == match_id)
            ).scalar_one()
            from app.db.models import Match

            m_row = s.execute(select(Match).where(Match.id == match_id)).scalar_one()
            for w_idx in range(10):
                inn_row = s.execute(
                    select(Innings).where(
                        Innings.cycle_id == match_obj.id, Innings.status == "in_progress"
                    )
                ).scalar_one()
                bat_p = (
                    s.execute(
                        select(Player)
                        .where(Player.team_id == inn_row.batting_team_id)
                        .order_by(Player.batting_order.asc())
                    )
                    .scalars()
                    .all()
                )
                bowl_p = (
                    s.execute(
                        select(Player)
                        .where(Player.team_id == inn_row.bowling_team_id)
                        .order_by(Player.batting_order.asc())
                    )
                    .scalars()
                    .all()
                )
                st, _ = _reconstruct_active_innings(
                    s,
                    match=m_row,
                    cycle=match_obj,
                    innings=inn_row,
                    batting_players=list(bat_p),
                    bowling_players=list(bowl_p),
                )
                bw = bws[w_idx // 6]
                advance_match_delivery(
                    s,
                    match_id,
                    event_override=DeliveryEvent(
                        bowler_id=bw,
                        is_wicket=True,
                        dismissal_type=DismissalType.BOWLED,
                        dismissed_player_id=st.striker_id,
                    ),
                )

        # 1. Hallucinated LLM output -> safe deterministic template fallback!
        def bad_responder(_sys: str, _user: str) -> str:
            return json.dumps(
                {
                    "highlights": [
                        "Virat Kohli hit 200 runs here.",
                        "Final score was 299/0 in 3.0 overs.",
                        "Totally invented turning point with 15 wickets.",
                    ],
                    "assessment": "Unsupported assessment mentioning 299/0.",
                }
            )

        app.state.llm_provider = FakeLLMProvider(responder=bad_responder)
        r_hal = client.post(f"/api/matches/{match_id}/innings/1/summary", json={"cycle": 1})
        assert r_hal.status_code == 200
        d_hal = r_hal.json()
        assert d_hal["source"] == "template"
        assert d_hal["model"] is None
        assert d_hal["fallbackReason"].startswith("validation_failed:")
        assert len(d_hal["highlights"]) == 3
        assert "Virat Kohli" not in str(d_hal["highlights"])
        assert "0/10" in d_hal["highlights"][0] and "all out" in d_hal["highlights"][0]

        # Complete innings 2 via successful chase (1 run off ball 1 -> 1/0 wins!)
        with factory() as s:
            bws2 = _bowlers(s, match_id)
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bws2[0], runs_batter=1, completed_running_runs=1
                ),
            )

        # 2. Provider timeout -> safe deterministic template fallback!
        app.state.llm_provider = FakeLLMProvider(fault="timeout")
        r_to = client.post(f"/api/matches/{match_id}/innings/2/summary", json={"cycle": 1})
        assert r_to.status_code == 200
        d_to = r_to.json()
        assert d_to["source"] == "template"
        assert d_to["model"] is None
        assert d_to["fallbackReason"].startswith("provider_unavailable:")
        assert len(d_to["highlights"]) == 3
        assert "won by" in d_to["highlights"][0]

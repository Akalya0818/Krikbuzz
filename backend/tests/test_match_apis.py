from __future__ import annotations

import json
import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings
from app.cricket import DeliveryEvent, DismissalType
from app.db.models import Innings, MatchCycle, Player, WSOutbox
from app.db.session import get_db
from app.main import create_app
from app.services.match_queries import prepare_replay_context, stream_replay_json
from app.services.match_seed import ensure_demo_match_seeded
from app.services.match_service import advance_match_delivery

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 match API tests.",
)


def _cleanup_match(session, match_id: str) -> None:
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
    engine = create_engine(PG_URL, pool_size=6, max_overflow=4, future=True)
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture()
def api_ctx(pg_engine: Engine):
    factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
    match_id = f"api-test-{uuid4().hex[:8]}"
    with factory() as s:
        ensure_demo_match_seeded(s, match_id=match_id, overs_per_innings=1, base_seed=321)

    settings = Settings(
        app_env="test",
        db_check_on_startup=False,
        database_url=PG_URL or "",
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
    try:
        yield client, factory, pg_engine, match_id
    finally:
        with factory() as s:
            _cleanup_match(s, match_id)


def _first_bowler_id(s, match_id: str) -> str:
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


def test_matches_list_detail_unknown_and_since_validation(api_ctx) -> None:
    client, _factory, _engine, match_id = api_ctx

    # Match list includes seeded test match (and demo if present)
    lst = client.get("/api/matches")
    assert lst.status_code == 200
    ids = {m["id"] for m in lst.json()["matches"]}
    assert match_id in ids
    item = next(m for m in lst.json()["matches"] if m["id"] == match_id)
    assert item["lastSeq"] == 0
    assert item["cycle"] == 1
    assert item["innings"] == 1

    # Unknown match -> 404 on detail & replay
    assert client.get("/api/matches/does-not-exist").status_code == 404
    assert client.get("/api/matches/does-not-exist/balls").status_code == 404

    # Empty replay serializes EXACTLY as {"balls":[]}
    empty = client.get(f"/api/matches/{match_id}/balls")
    assert empty.status_code == 200
    assert empty.text == '{"balls":[]}'

    # Invalid since -> 422
    for bad in ("-1", "abc", "9223372036854775808"):
        assert client.get(f"/api/matches/{match_id}/balls?since={bad}").status_code == 422


def test_replay_continuity_outbox_match_missing_commentary_and_scorecard(api_ctx) -> None:
    client, factory, engine, match_id = api_ctx

    with factory() as s:
        bw1 = _first_bowler_id(s, match_id)
        # Wide (illegal) -> 4 -> bye -> run-out -> 3 singles = finishes innings 1!
        advance_match_delivery(s, match_id, event_override=DeliveryEvent(bowler_id=bw1, wides=1))
        advance_match_delivery(
            s,
            match_id,
            event_override=DeliveryEvent(bowler_id=bw1, runs_batter=4, is_boundary=True),
        )
        advance_match_delivery(
            s,
            match_id,
            event_override=DeliveryEvent(bowler_id=bw1, byes=1, completed_running_runs=1),
        )
        advance_match_delivery(
            s,
            match_id,
            event_override=DeliveryEvent(
                bowler_id=bw1,
                is_wicket=True,
                dismissal_type=DismissalType.RUN_OUT,
                dismissed_player_id=str(
                    s.execute(
                        select(Player)
                        .join(
                            Innings,
                            Innings.batting_team_id == Player.team_id,
                        )
                        .join(MatchCycle, MatchCycle.id == Innings.cycle_id)
                        .where(
                            MatchCycle.match_id == match_id,
                            Innings.status == "in_progress",
                            Player.batting_order == 1,
                        )
                    )
                    .scalar_one()
                    .id
                ),
            ),
        )
        for _ in range(3):
            advance_match_delivery(
                s,
                match_id,
                event_override=DeliveryEvent(
                    bowler_id=bw1, runs_batter=1, completed_running_runs=1
                ),
            )
        # Start innings 2 (continuity across innings transition)
        bw2 = _first_bowler_id(s, match_id)
        advance_match_delivery(
            s,
            match_id,
            event_override=DeliveryEvent(bowler_id=bw2, runs_batter=6, is_boundary=True),
        )
        # Remove commentary for seq=2 to prove replay NEVER skips deliveries without commentary
        s.execute(
            text("DELETE FROM ai_commentary WHERE match_id = :m AND seq = 2"),
            {"m": match_id},
        )
        s.commit()

    # Count SQL queries executed during full replay (verify zero N+1 pattern!)
    query_count = 0

    def count_sql(_conn, _cur, _stmt, _params, _ctx, _many):
        nonlocal query_count
        query_count += 1

    event.listen(engine, "before_cursor_execute", count_sql)
    try:
        full = client.get(f"/api/matches/{match_id}/balls?since=0")
    finally:
        event.remove(engine, "before_cursor_execute", count_sql)

    assert full.status_code == 200
    balls = full.json()["balls"]
    assert len(balls) == 8
    # Fixed small query count independent of number of balls/players (no N+1)
    assert query_count <= 10

    seqs = [b["seq"] for b in balls]
    assert seqs == [1, 2, 3, 4, 5, 6, 7, 8]
    assert all(b["type"] == "ball" and isinstance(b["seq"], int) for b in balls)

    # Continuity across innings transition
    assert balls[6]["innings"] == 1
    assert balls[7]["innings"] == 2

    # Missing commentary returns null without dropping ball seq=2
    assert balls[1]["seq"] == 2
    assert balls[1]["commentary"] is None
    assert balls[0]["commentary"]["source"] == "template"

    # REST core matches stored ws_outbox payload core for seq=1
    with factory() as s:
        outbox_row = s.execute(
            select(WSOutbox).where(
                WSOutbox.match_id == match_id,
                WSOutbox.seq == 1,
                WSOutbox.event_type == "ball",
            )
        ).scalar_one()
    core_keys = (
        "type",
        "seq",
        "matchId",
        "cycle",
        "innings",
        "over",
        "ballInOver",
        "isLegal",
        "extraType",
        "runsBatter",
        "runsExtras",
        "totalRuns",
        "isWicket",
        "dismissalType",
        "batterId",
        "bowlerId",
        "scoreboard",
    )
    for key in core_keys:
        assert balls[0][key] == outbox_row.payload[key], f"Mismatch on {key}"

    # Tail replay & beyond-latest replay
    tail = client.get(f"/api/matches/{match_id}/balls?since=5")
    assert [b["seq"] for b in tail.json()["balls"]] == [6, 7, 8]
    assert client.get(f"/api/matches/{match_id}/balls?since=8").text == '{"balls":[]}'
    assert client.get(f"/api/matches/{match_id}/balls?since=999").text == '{"balls":[]}'

    # Detail scorecard accuracy (inn1: 1 wide + 4 + 1 bye + W(run out) + 3 singles = 9/1 in 1.0)
    detail = client.get(f"/api/matches/{match_id}")
    assert detail.status_code == 200
    d = detail.json()
    assert d["lastSeq"] == 8
    assert len(d["innings"]) == 2
    inn1 = d["innings"][0]
    assert inn1["status"] == "completed"
    assert inn1["totalRuns"] == 9
    assert inn1["wickets"] == 1
    assert inn1["overs"] == "1.0"
    assert inn1["runRate"] == 9.0
    # Run-out MUST NOT credit bowler wickets; bye MUST NOT charge bowler runs (8 conceded)
    assert inn1["bowlingScorecard"][0]["wickets"] == 0
    assert inn1["bowlingScorecard"][0]["runsConceded"] == 8
    # Current over deliveries of inn1 include the illegal wide!
    assert any(
        b["extraType"] == "wide" and b["ballInOver"] is None for b in inn1["currentOverDeliveries"]
    )

    inn2 = d["innings"][1]
    assert inn2["status"] == "in_progress"
    assert inn2["target"] == 10
    assert inn2["totalRuns"] == 6


def test_hwm_stops_before_concurrent_commit_and_chunked_streaming(api_ctx) -> None:
    _client, factory, _engine, match_id = api_ctx

    with factory() as s:
        for _ in range(4):
            advance_match_delivery(s, match_id, base_seed=321)

    # Open replay snapshot (captures HWM=4), then commit seq=5 concurrently on another session!
    s_read = factory()
    ctx = prepare_replay_context(s_read, match_id, 0)
    assert ctx is not None
    assert ctx.high_water_mark == 4

    with factory() as s_write:
        advance_match_delivery(s_write, match_id, base_seed=321)

    # Streaming with tiny chunk_size=2 still emits valid JSON stopping strictly at HWM=4
    raw = b"".join(stream_replay_json(s_read, ctx, chunk_size=2)).decode("utf-8")
    parsed = json.loads(raw)
    assert [b["seq"] for b in parsed["balls"]] == [1, 2, 3, 4]

    # Next replay request recovers seq=5
    with factory() as s_next:
        ctx2 = prepare_replay_context(s_next, match_id, 4)
        assert ctx2 is not None
        assert ctx2.high_water_mark == 5
        raw2 = b"".join(stream_replay_json(s_next, ctx2, chunk_size=2)).decode("utf-8")
    assert [b["seq"] for b in json.loads(raw2)["balls"]] == [5]


def test_replay_uses_match_seq_index_plan(pg_engine: Engine) -> None:
    """Verify uq_deliveries_match_seq supports ordered (match_id, seq) replay scans.

    On tiny dev tables (~hundreds of rows), Postgres may legitimately pick a Seq Scan
    because the whole heap fits in a few pages; disabling seqscan verifies index usability.
    """
    with pg_engine.connect() as conn:
        tx = conn.begin()
        try:
            conn.execute(text("SET LOCAL enable_seqscan = off"))
            plan_lines = [
                row[0]
                for row in conn.execute(
                    text(
                        "EXPLAIN SELECT id, seq FROM deliveries "
                        "WHERE match_id = 'demo' AND seq > 0 AND seq <= 10000 "
                        "ORDER BY seq ASC LIMIT 250"
                    )
                ).fetchall()
            ]
        finally:
            tx.rollback()
    plan = "\n".join(plan_lines)
    assert "uq_deliveries_match_seq" in plan

from __future__ import annotations

import ast
import json
from dataclasses import FrozenInstanceError, replace
from pathlib import Path

import pytest

from app.cricket import (
    DeliveryEvent,
    DeliveryGenerator,
    DismissalType,
    GeneratorProbabilities,
    InningsState,
    InvalidDeliveryError,
    apply_delivery,
    calculate_run_rate,
    calculate_strike_rate,
    create_initial_innings_state,
    format_overs,
)

BAT_XI = tuple(f"BAT-{i}" for i in range(1, 12))
BOWL_XI = tuple(f"BOWL-{i}" for i in range(1, 6))


def _fresh_state(
    *,
    innings_no: int = 1,
    overs_per_innings: int = 20,
    target_runs: int | None = None,
) -> InningsState:
    return create_initial_innings_state(
        innings_no=innings_no,  # type: ignore[arg-type]
        overs_per_innings=overs_per_innings,
        batting_order=BAT_XI,
        bowling_squad=BOWL_XI,
        opening_bowler_id=BOWL_XI[0],
        target_runs=target_runs,
    )


def test_engine_has_no_web_db_or_ai_imports() -> None:
    forbidden = {"fastapi", "sqlalchemy", "psycopg", "alembic", "httpx", "openai", "groq", "google"}
    cricket_dir = Path(__file__).resolve().parents[1] / "app" / "cricket"
    for py_file in cricket_dir.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden, py_file.name
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden, py_file.name


def test_formatting_and_zero_ball_guards() -> None:
    assert format_overs(0) == "0.0"
    assert format_overs(5) == "0.5"
    assert format_overs(6) == "1.0"
    assert format_overs(26) == "4.2"
    assert calculate_run_rate(0, 0) == 0.0
    assert calculate_run_rate(25, 0) == 0.0
    assert calculate_run_rate(36, 24) == 9.0
    assert calculate_run_rate(10, 7) == 8.57
    assert calculate_strike_rate(0, 0) == 0.0
    assert calculate_strike_rate(15, 10) == 150.0
    assert calculate_strike_rate(10, 7) == 142.86


def test_normal_runs_boundaries_dot_and_deep_immutability() -> None:
    s0 = _fresh_state()
    o_dot = apply_delivery(s0, DeliveryEvent(bowler_id=BOWL_XI[0]))
    assert o_dot.state.total_runs == 0
    assert o_dot.state.legal_deliveries == 1
    assert o_dot.ball_in_over == 1
    assert o_dot.batter_ball_faced is True
    assert o_dot.strike_rotated is False

    # Original state is completely untouched
    assert s0.total_runs == 0
    assert s0.legal_deliveries == 0
    assert s0.get_batter("BAT-1").balls_faced == 0
    assert s0.get_bowler("BOWL-1").legal_deliveries == 0

    with pytest.raises(FrozenInstanceError):
        s0.total_runs = 99  # type: ignore[misc]
    with pytest.raises(FrozenInstanceError):
        s0.batter_stats[0].runs = 99  # type: ignore[misc]
    with pytest.raises(TypeError):
        s0.batter_stats[0] = s0.batter_stats[1]  # type: ignore[index]

    # Single, two, three, four, six
    s = o_dot.state
    s1 = apply_delivery(
        s, DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=1, completed_running_runs=1)
    )
    assert s1.state.striker_id == "BAT-2"
    assert s1.strike_rotated is True

    s2 = apply_delivery(
        s1.state, DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=2, completed_running_runs=2)
    )
    assert s2.state.striker_id == "BAT-2"

    s3 = apply_delivery(
        s2.state, DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=3, completed_running_runs=3)
    )
    assert s3.state.striker_id == "BAT-1"

    s4 = apply_delivery(
        s3.state,
        DeliveryEvent(
            bowler_id=BOWL_XI[0], runs_batter=4, is_boundary=True, completed_running_runs=0
        ),
    )
    assert s4.state.striker_id == "BAT-1"
    assert s4.state.get_batter("BAT-1").fours == 1

    s6 = apply_delivery(
        s4.state,
        DeliveryEvent(
            bowler_id=BOWL_XI[0], runs_batter=6, is_boundary=True, completed_running_runs=0
        ),
    )
    assert s6.over_completed is True
    assert s6.state.formatted_overs == "1.0"
    assert s6.state.get_batter("BAT-1").sixes == 1
    assert s6.state.get_batter("BAT-1").runs == 11
    assert s6.state.get_batter("BAT-2").runs == 5
    # End-of-over swap moves BAT-2 onto strike
    assert s6.state.striker_id == "BAT-2"
    assert s6.state.total_runs == 16


def test_wide_no_ball_bye_leg_bye_rules() -> None:
    s0 = _fresh_state()

    # 1. Single wide: illegal, ball_in_over=None, balls_faced+0, no rotation, bowler charged
    w1 = apply_delivery(s0, DeliveryEvent(bowler_id=BOWL_XI[0], wides=1, completed_running_runs=0))
    assert w1.is_legal is False
    assert w1.ball_in_over is None
    assert w1.over_no == 1
    assert w1.batter_ball_faced is False
    assert w1.bowler_runs_conceded == 1
    assert w1.state.legal_deliveries == 0
    assert w1.state.total_runs == 1
    assert w1.state.striker_id == "BAT-1"
    assert w1.state.get_batter("BAT-1").balls_faced == 0

    # 2. Wide + 1 completed run: wides=2, illegal, rotates strike, bowler charged 2
    w2 = apply_delivery(
        w1.state, DeliveryEvent(bowler_id=BOWL_XI[0], wides=2, completed_running_runs=1)
    )
    assert w2.is_legal is False
    assert w2.state.total_runs == 3
    assert w2.bowler_runs_conceded == 2
    assert w2.state.striker_id == "BAT-2"
    assert w2.state.get_batter("BAT-1").balls_faced == 0

    # 3. No-ball with 0 batter runs: illegal, balls_faced unchanged, NO rotation, bowler charged 1
    nb0 = apply_delivery(
        w2.state, DeliveryEvent(bowler_id=BOWL_XI[0], no_balls=1, completed_running_runs=0)
    )
    assert nb0.is_legal is False
    assert nb0.ball_in_over is None
    assert nb0.batter_ball_faced is False
    assert nb0.bowler_runs_conceded == 1
    assert nb0.state.legal_deliveries == 0
    assert nb0.state.striker_id == "BAT-2"
    assert nb0.state.get_batter("BAT-2").balls_faced == 0

    # 4. No-ball with 4 batter runs (boundary): batter +4, balls_faced +0, bowler +5, NO rotation
    nb4 = apply_delivery(
        nb0.state,
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            no_balls=1,
            runs_batter=4,
            is_boundary=True,
            completed_running_runs=0,
        ),
    )
    assert nb4.is_legal is False
    assert nb4.batter_ball_faced is False
    assert nb4.bowler_runs_conceded == 5
    assert nb4.state.total_runs == 9
    assert nb4.state.get_batter("BAT-2").runs == 4
    assert nb4.state.get_batter("BAT-2").fours == 1
    assert nb4.state.get_batter("BAT-2").balls_faced == 0
    assert nb4.state.striker_id == "BAT-2"

    # 5. No-ball + 1 batter run: total=2 (even!), completed_running=1 -> MUST rotate strike!
    nb1 = apply_delivery(
        nb4.state,
        DeliveryEvent(bowler_id=BOWL_XI[0], no_balls=1, runs_batter=1, completed_running_runs=1),
    )
    assert nb1.total_runs == 2
    assert nb1.batter_ball_faced is False
    assert nb1.bowler_runs_conceded == 2
    assert nb1.state.get_batter("BAT-2").runs == 5
    assert nb1.state.get_batter("BAT-2").balls_faced == 0
    assert nb1.state.striker_id == "BAT-1"

    # 6. Bye (1 run): legal, balls_faced+1, batter runs+0, bowler runs+0, rotates strike
    bye = apply_delivery(
        nb1.state, DeliveryEvent(bowler_id=BOWL_XI[0], byes=1, completed_running_runs=1)
    )
    assert bye.is_legal is True
    assert bye.ball_in_over == 1
    assert bye.batter_ball_faced is True
    assert bye.bowler_runs_conceded == 0
    assert bye.state.get_batter("BAT-1").runs == 0
    assert bye.state.get_batter("BAT-1").balls_faced == 1
    assert bye.state.striker_id == "BAT-2"

    # 7. Leg-bye (2 runs): legal, balls_faced+1, batter runs+0, bowler runs+0, retains strike
    lb = apply_delivery(
        bye.state, DeliveryEvent(bowler_id=BOWL_XI[0], leg_byes=2, completed_running_runs=2)
    )
    assert lb.is_legal is True
    assert lb.ball_in_over == 2
    assert lb.batter_ball_faced is True
    assert lb.bowler_runs_conceded == 0
    assert lb.state.get_batter("BAT-2").runs == 5
    assert lb.state.get_batter("BAT-2").balls_faced == 1
    assert lb.state.striker_id == "BAT-2"
    assert lb.state.get_bowler("BOWL-1").runs_conceded == 11
    assert lb.state.get_bowler("BOWL-1").legal_deliveries == 2


def test_sixth_ball_odd_run_double_swap_keeps_striker() -> None:
    s = _fresh_state()
    for _ in range(5):
        s = apply_delivery(s, DeliveryEvent(bowler_id=BOWL_XI[0])).state
    out = apply_delivery(
        s, DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=1, completed_running_runs=1)
    )
    assert out.over_completed is True
    assert out.state.formatted_overs == "1.0"
    assert out.state.striker_id == "BAT-1"


def test_wickets_caught_modern_rule_run_out_and_all_out() -> None:
    s0 = _fresh_state()
    # Bowler-creditable caught dismissal -> incoming BAT-3 faces next delivery
    caught = apply_delivery(
        s0,
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            is_wicket=True,
            dismissal_type=DismissalType.CAUGHT,
            dismissed_player_id="BAT-1",
        ),
    )
    assert caught.bowler_wicket_credited is True
    assert caught.state.get_bowler("BOWL-1").wickets == 1
    assert caught.state.get_batter("BAT-1").is_out is True
    assert caught.state.get_batter("BAT-1").dismissal_type == DismissalType.CAUGHT
    assert caught.state.striker_id == "BAT-3"
    assert caught.state.non_striker_id == "BAT-2"

    # Run-out MUST NOT increment bowler wickets
    ro = apply_delivery(
        caught.state,
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            is_wicket=True,
            dismissal_type=DismissalType.RUN_OUT,
            dismissed_player_id="BAT-2",
        ),
    )
    assert ro.bowler_wicket_credited is False
    assert ro.state.get_bowler("BOWL-1").wickets == 1
    assert ro.state.wickets == 2
    assert ro.state.striker_id == "BAT-3"
    assert ro.state.non_striker_id == "BAT-4"

    # Complete 10 wickets -> all_out (rotate bowler only at over boundary)
    s = ro.state
    while not s.is_complete:
        bowler_id = BOWL_XI[(s.legal_deliveries // 6) % 2]
        s = apply_delivery(
            s,
            DeliveryEvent(
                bowler_id=bowler_id,
                is_wicket=True,
                dismissal_type=DismissalType.BOWLED,
                dismissed_player_id=s.striker_id,
            ),
        ).state
    assert s.wickets == 10
    assert s.completion_reason == "all_out"


def test_overs_complete_and_second_innings_target_chase() -> None:
    s = _fresh_state(innings_no=1, overs_per_innings=1)
    for _ in range(6):
        s = apply_delivery(
            s, DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=1, completed_running_runs=1)
        ).state
    assert s.is_complete is True
    assert s.completion_reason == "overs_complete"
    assert s.formatted_overs == "1.0"

    # Delivery after completion must be rejected
    with pytest.raises(InvalidDeliveryError, match="completed innings"):
        apply_delivery(s, DeliveryEvent(bowler_id=BOWL_XI[1]))

    # Target chase in innings 2
    s2 = _fresh_state(innings_no=2, overs_per_innings=1, target_runs=7)
    o1 = apply_delivery(
        s2,
        DeliveryEvent(
            bowler_id=BOWL_XI[0], runs_batter=6, is_boundary=True, completed_running_runs=0
        ),
    )
    assert o1.innings_completed is False
    o2 = apply_delivery(
        o1.state, DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=1, completed_running_runs=1)
    )
    assert o2.innings_completed is True
    assert o2.completion_reason == "target_reached"


def test_validation_rejects_impossible_and_unsupported_events() -> None:
    with pytest.raises(InvalidDeliveryError):
        _fresh_state(innings_no=1, target_runs=150)

    s = _fresh_state()
    cases = [
        DeliveryEvent(bowler_id="UNKNOWN"),
        DeliveryEvent(bowler_id="BAT-1"),
        DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=-1),
        DeliveryEvent(bowler_id=BOWL_XI[0], runs_batter=7, completed_running_runs=7),
        DeliveryEvent(bowler_id=BOWL_XI[0], no_balls=1, byes=1, completed_running_runs=1),
        DeliveryEvent(bowler_id=BOWL_XI[0], wides=4, is_boundary=True, completed_running_runs=0),
        DeliveryEvent(bowler_id=BOWL_XI[0], wides=1, completed_running_runs=1),
        DeliveryEvent(bowler_id=BOWL_XI[0], no_balls=2, completed_running_runs=0),
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            no_balls=1,
            is_wicket=True,
            dismissal_type=DismissalType.BOWLED,
            dismissed_player_id="BAT-1",
        ),
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            no_balls=1,
            is_wicket=True,
            dismissal_type=DismissalType.CAUGHT,
            dismissed_player_id="BAT-1",
        ),
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            is_wicket=True,
            dismissal_type=DismissalType.BOWLED,
            dismissed_player_id="BAT-9",
        ),
    ]
    for bad in cases:
        with pytest.raises(InvalidDeliveryError):
            apply_delivery(s, bad)

    # Dismissed batter forced back onto strike must fail
    out_state = apply_delivery(
        s,
        DeliveryEvent(
            bowler_id=BOWL_XI[0],
            is_wicket=True,
            dismissal_type=DismissalType.BOWLED,
            dismissed_player_id="BAT-1",
        ),
    ).state
    corrupt = replace(out_state, striker_id="BAT-1")
    with pytest.raises(InvalidDeliveryError, match="Dismissed batter"):
        apply_delivery(corrupt, DeliveryEvent(bowler_id=BOWL_XI[0]))


def test_generator_reproducibility_and_json_rng_state_restore() -> None:
    s_a = _fresh_state(overs_per_innings=20)
    s_b = _fresh_state(overs_per_innings=20)
    gen_a = DeliveryGenerator(seed=20261221)
    gen_b = DeliveryGenerator(seed=20261221)

    for _ in range(30):
        ev_a = gen_a.next_delivery(s_a)
        ev_b = gen_b.next_delivery(s_b)
        assert ev_a == ev_b
        s_a = apply_delivery(s_a, ev_a).state
        s_b = apply_delivery(s_b, ev_b).state

    # JSON round-trip RNG state into a completely fresh generator instance
    saved_json = json.dumps(gen_a.get_state())
    restored = DeliveryGenerator(seed=99999)
    restored.set_state(json.loads(saved_json))

    s_r = s_a
    for _ in range(40):
        if s_a.is_complete:
            break
        ev_a = gen_a.next_delivery(s_a)
        ev_r = restored.next_delivery(s_r)
        assert ev_a == ev_r
        s_a = apply_delivery(s_a, ev_a).state
        s_r = apply_delivery(s_r, ev_r).state


def test_multi_innings_600_delivery_invariants() -> None:
    gen = DeliveryGenerator(seed=42, probabilities=GeneratorProbabilities())
    total_deliveries = 0
    innings_count = 0

    while total_deliveries < 600:
        innings_count += 1
        state = _fresh_state(innings_no=1, overs_per_innings=20)
        acc_runs = 0
        acc_extras = 0
        acc_batter_runs = 0
        acc_legal = 0
        acc_wickets = 0
        acc_bowler_wickets = 0
        dismissed: set[str] = set()

        while not state.is_complete and total_deliveries < 600:
            prev_runs = state.total_runs
            prev_wickets = state.wickets
            prev_legal = state.legal_deliveries
            assert state.striker_id not in dismissed
            assert state.non_striker_id not in dismissed

            event = gen.next_delivery(state)
            outcome = apply_delivery(state, event)
            state = outcome.state
            total_deliveries += 1

            assert state.total_runs >= prev_runs
            assert state.wickets >= prev_wickets
            assert state.wickets <= 10
            assert outcome.runs_batter + outcome.runs_extras == outcome.total_runs
            assert state.legal_deliveries == prev_legal + (1 if outcome.is_legal else 0)

            acc_runs += outcome.total_runs
            acc_batter_runs += outcome.runs_batter
            acc_extras += outcome.runs_extras
            acc_legal += 1 if outcome.is_legal else 0
            if outcome.is_wicket:
                acc_wickets += 1
                assert outcome.dismissed_player_id is not None
                dismissed.add(outcome.dismissed_player_id)
                if outcome.bowler_wicket_credited:
                    acc_bowler_wickets += 1

            assert acc_runs == state.total_runs
            assert acc_batter_runs + acc_extras == state.total_runs
            assert acc_legal == state.legal_deliveries
            assert acc_wickets == state.wickets

        assert sum(b.runs for b in state.batter_stats) == acc_batter_runs
        assert sum(b.balls_faced for b in state.batter_stats) == acc_legal
        assert sum(bw.legal_deliveries for bw in state.bowler_stats) == acc_legal
        assert sum(bw.wickets for bw in state.bowler_stats) == acc_bowler_wickets

    assert total_deliveries == 600
    assert innings_count >= 1

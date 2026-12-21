from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from app.cricket.rules import DeliveryEvent, DismissalType, InningsState, InvalidDeliveryError


@dataclass(frozen=True, slots=True)
class GeneratorProbabilities:
    """Configurable relative weights for believable T20 simulated deliveries."""

    dot: float = 30.0
    single: float = 28.0
    two: float = 10.0
    three: float = 2.0
    four: float = 11.0
    six: float = 6.0
    wide: float = 3.0
    wide_plus_one: float = 0.8
    no_ball_dot: float = 0.8
    no_ball_runs: float = 0.9
    bye: float = 1.5
    leg_bye: float = 2.0
    wicket: float = 4.0

    def __post_init__(self) -> None:
        values = [
            self.dot,
            self.single,
            self.two,
            self.three,
            self.four,
            self.six,
            self.wide,
            self.wide_plus_one,
            self.no_ball_dot,
            self.no_ball_runs,
            self.bye,
            self.leg_bye,
            self.wicket,
        ]
        if any(v < 0 for v in values) or sum(values) <= 0:
            raise InvalidDeliveryError("Generator probabilities must be >= 0 with positive sum.")

    def as_weighted_keys(self) -> tuple[list[str], list[float]]:
        keys = [
            "dot",
            "single",
            "two",
            "three",
            "four",
            "six",
            "wide",
            "wide_plus_one",
            "no_ball_dot",
            "no_ball_runs",
            "bye",
            "leg_bye",
            "wicket",
        ]
        weights = [getattr(self, k) for k in keys]
        return keys, weights


def serialize_rng_state(rng: random.Random) -> dict[str, Any]:
    """Serialize random.Random state into a strictly JSON-safe dict."""
    version, internal_state, gauss_next = rng.getstate()
    return {
        "version": int(version),
        "internal_state": [int(x) for x in internal_state],
        "gauss_next": None if gauss_next is None else float(gauss_next),
    }


def deserialize_rng_state(data: dict[str, Any]) -> tuple[int, tuple[int, ...], float | None]:
    """Validate and reconstruct the exact nested tuple required by random.Random.setstate."""
    if not isinstance(data, dict):
        raise ValueError("Serialized RNG state must be a dict.")
    version = data.get("version")
    internal = data.get("internal_state")
    gauss_next = data.get("gauss_next")
    if version != 3 or not isinstance(internal, list) or len(internal) != 625:
        raise ValueError("Invalid RNG state version or internal_state length.")
    if not all(isinstance(x, int) and not isinstance(x, bool) for x in internal):
        raise ValueError("RNG internal_state entries must be integers.")
    if gauss_next is not None and not isinstance(gauss_next, (int, float)):
        raise ValueError("RNG gauss_next must be a float or None.")
    return (version, tuple(internal), None if gauss_next is None else float(gauss_next))


class DeliveryGenerator:
    """Isolated, seeded delivery generator with JSON-safe state persistence."""

    def __init__(
        self,
        seed: int,
        probabilities: GeneratorProbabilities | None = None,
    ) -> None:
        self._rng = random.Random(seed)
        self._probabilities = probabilities or GeneratorProbabilities()

    def get_state(self) -> dict[str, Any]:
        return serialize_rng_state(self._rng)

    def set_state(self, data: dict[str, Any]) -> None:
        self._rng.setstate(deserialize_rng_state(data))

    def choose_next_bowler(self, state: InningsState) -> str:
        """Select bowler for the upcoming legal delivery (rotates at over boundary)."""
        if state.legal_deliveries == 0 or state.legal_deliveries % 6 != 0:
            return state.current_bowler_id
        candidates = [p for p in state.bowling_squad if p != state.current_bowler_id]
        if not candidates:
            return state.current_bowler_id
        return self._rng.choice(candidates)

    def next_delivery(self, state: InningsState) -> DeliveryEvent:
        """Generate one valid DeliveryEvent accepted by apply_delivery."""
        if state.is_complete:
            raise InvalidDeliveryError("Cannot generate a delivery for a completed innings.")

        bowler_id = self.choose_next_bowler(state)
        keys, weights = self._probabilities.as_weighted_keys()
        kind = self._rng.choices(keys, weights=weights, k=1)[0]

        if kind == "dot":
            return DeliveryEvent(bowler_id=bowler_id, runs_batter=0, completed_running_runs=0)
        if kind == "single":
            return DeliveryEvent(bowler_id=bowler_id, runs_batter=1, completed_running_runs=1)
        if kind == "two":
            return DeliveryEvent(bowler_id=bowler_id, runs_batter=2, completed_running_runs=2)
        if kind == "three":
            return DeliveryEvent(bowler_id=bowler_id, runs_batter=3, completed_running_runs=3)
        if kind == "four":
            return DeliveryEvent(
                bowler_id=bowler_id,
                runs_batter=4,
                completed_running_runs=0,
                is_boundary=True,
            )
        if kind == "six":
            return DeliveryEvent(
                bowler_id=bowler_id,
                runs_batter=6,
                completed_running_runs=0,
                is_boundary=True,
            )
        if kind == "wide":
            return DeliveryEvent(bowler_id=bowler_id, wides=1, completed_running_runs=0)
        if kind == "wide_plus_one":
            return DeliveryEvent(bowler_id=bowler_id, wides=2, completed_running_runs=1)
        if kind == "no_ball_dot":
            return DeliveryEvent(bowler_id=bowler_id, no_balls=1, completed_running_runs=0)
        if kind == "no_ball_runs":
            runs = self._rng.choices([1, 2, 4, 6], weights=[50, 20, 20, 10], k=1)[0]
            if runs in (4, 6):
                return DeliveryEvent(
                    bowler_id=bowler_id,
                    no_balls=1,
                    runs_batter=runs,
                    completed_running_runs=0,
                    is_boundary=True,
                )
            return DeliveryEvent(
                bowler_id=bowler_id,
                no_balls=1,
                runs_batter=runs,
                completed_running_runs=runs,
            )
        if kind == "bye":
            runs = self._rng.choices([1, 2], weights=[80, 20], k=1)[0]
            return DeliveryEvent(bowler_id=bowler_id, byes=runs, completed_running_runs=runs)
        if kind == "leg_bye":
            runs = self._rng.choices([1, 2], weights=[80, 20], k=1)[0]
            return DeliveryEvent(bowler_id=bowler_id, leg_byes=runs, completed_running_runs=runs)

        # Wicket branch
        dismissal = self._rng.choices(
            [
                DismissalType.CAUGHT,
                DismissalType.BOWLED,
                DismissalType.LBW,
                DismissalType.RUN_OUT,
                DismissalType.STUMPED,
                DismissalType.HIT_WICKET,
            ],
            weights=[45, 22, 14, 12, 5, 2],
            k=1,
        )[0]
        if dismissal == DismissalType.RUN_OUT:
            dismissed_id = self._rng.choice([state.striker_id, state.non_striker_id])
            return DeliveryEvent(
                bowler_id=bowler_id,
                is_wicket=True,
                dismissal_type=DismissalType.RUN_OUT,
                dismissed_player_id=dismissed_id,
                completed_running_runs=0,
            )
        return DeliveryEvent(
            bowler_id=bowler_id,
            is_wicket=True,
            dismissal_type=dismissal,
            dismissed_player_id=state.striker_id,
            completed_running_runs=0,
        )

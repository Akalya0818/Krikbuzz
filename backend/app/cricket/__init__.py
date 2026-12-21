"""Pure, deterministic cricket scoring engine (documented rules subset).

Zero FastAPI, SQLAlchemy, database, or LLM dependencies.
"""

from app.cricket.generator import (
    DeliveryGenerator,
    GeneratorProbabilities,
    deserialize_rng_state,
    serialize_rng_state,
)
from app.cricket.rules import (
    BallOutcome,
    BatterStats,
    BowlerStats,
    CompletionReason,
    DeliveryEvent,
    DismissalType,
    InningsState,
    InvalidDeliveryError,
    apply_delivery,
    calculate_run_rate,
    calculate_strike_rate,
    create_initial_innings_state,
    format_overs,
    is_bowler_creditable,
)

__all__ = [
    "BallOutcome",
    "BatterStats",
    "BowlerStats",
    "CompletionReason",
    "DeliveryEvent",
    "DeliveryGenerator",
    "DismissalType",
    "GeneratorProbabilities",
    "InningsState",
    "InvalidDeliveryError",
    "apply_delivery",
    "calculate_run_rate",
    "calculate_strike_rate",
    "create_initial_innings_state",
    "deserialize_rng_state",
    "format_overs",
    "is_bowler_creditable",
    "serialize_rng_state",
]

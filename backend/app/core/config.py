from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_JWT_PLACEHOLDER = "dev-insecure-jwt-secret-change-me-local-only"


class Settings(BaseSettings):
    """Application settings validated strictly at startup."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"

    backend_port: int = Field(default=8000, ge=1, le=65535)
    database_url: str = Field(
        default="postgresql+psycopg://krikbuzz:change-me-local-only@localhost:5432/krikbuzz"
    )
    db_check_on_startup: bool = True
    # Pool sized to accommodate API requests + dedicated simulator advisory-lock connection.
    db_pool_size: int = Field(default=8, ge=4, le=50)
    db_max_overflow: int = Field(default=8, ge=0, le=50)

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    ws_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Authentication & JWT (HS256)
    jwt_secret: str = _DEV_JWT_PLACEHOLDER
    jwt_algorithm: Literal["HS256"] = "HS256"
    jwt_issuer: str = "krikbuzz-live"
    jwt_audience: str = "krikbuzz-live-users"
    jwt_expire_minutes: int = Field(default=60, ge=5, le=1440)

    # Optional env-based admin bootstrap (must supply BOTH or NEITHER)
    admin_email: str | None = None
    admin_password: str | None = None

    # Always-live demo match simulator (enabled in deployed/demo configs; off in unit tests)
    simulator_enabled: bool = False
    simulator_interval_seconds: float = Field(default=2.5, ge=0.05, le=10.0)
    simulator_leader_retry_seconds: float = Field(default=5.0, ge=0.1, le=60.0)
    # Fixed 64-bit PostgreSQL session advisory-lock keys (avoids hashtext collisions).
    simulator_advisory_lock_key: int = 202612210005
    demo_match_id: str = "demo"
    demo_overs_per_innings: int = Field(default=6, ge=1, le=50)
    demo_seed: int = 20261221

    # WebSocket hub & transactional ball outbox dispatcher
    ws_live_queue_maxsize: int = Field(default=256, ge=4, le=4096)
    ws_replay_chunk_size: int = Field(default=200, ge=10, le=1000)
    ws_replay_concurrency: int = Field(default=4, ge=1, le=32)
    ws_heartbeat_seconds: float = Field(default=15.0, ge=1.0, le=120.0)
    ws_send_timeout_seconds: float = Field(default=5.0, ge=0.2, le=30.0)
    outbox_enabled: bool = False
    outbox_match_id: str | None = None
    outbox_poll_interval_seconds: float = Field(default=0.25, ge=0.05, le=0.5)
    outbox_advisory_lock_key: int = 202612210007

    # AI / LLM provider (M10+; production forbids 'fake', missing keys fail closed with HTTP 503)
    llm_provider: Literal["groq", "gemini", "fake"] = "groq"
    llm_model: str | None = None
    llm_timeout_seconds: float = Field(default=5.0, ge=0.5, le=30.0)
    llm_max_retries: int = Field(default=1, ge=0, le=3)
    gemini_api_key: str | None = None
    groq_api_key: str | None = None

    # Ask the Match cost-control safeguards (rate limit + short seq-keyed cache)
    ask_rate_limit_max: int = Field(default=10, ge=1, le=120)
    ask_rate_limit_window_seconds: int = Field(default=60, ge=5, le=3600)
    ask_cache_ttl_seconds: int = Field(default=15, ge=0, le=300)

    # M11 Asynchronous grounded AI commentary micro-batch worker
    commentary_worker_enabled: bool = False
    commentary_batch_size: int = Field(default=6, ge=1, le=12)
    commentary_flush_interval_seconds: float = Field(default=15.0, ge=1.0, le=60.0)
    commentary_poll_interval_seconds: float = Field(default=2.0, ge=0.2, le=30.0)
    commentary_advisory_lock_key: int = 202612210011

    # M20 Production hardening & observability
    metrics_enabled: bool = True
    security_headers_enabled: bool = True

    # M22 Optional Redis Pub/Sub bridge (PostgreSQL + outbox remain authoritative)
    redis_enabled: bool = False
    redis_url: str | None = None
    redis_channel_prefix: str = "krikbuzz:events"
    redis_connect_timeout_seconds: float = Field(default=3.0, ge=0.5, le=15.0)
    instance_id: str | None = None

    # M24 Opt-in Web Push Notifications (private key stays strictly server-side)
    push_enabled: bool = False
    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str | None = None
    push_timeout_seconds: float = Field(default=5.0, ge=0.5, le=30.0)
    push_max_attempts: int = Field(default=3, ge=1, le=6)

    @field_validator("cors_origins", "ws_allowed_origins")
    @classmethod
    def validate_origins_not_empty(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("At least one explicit origin must be configured.")
        return ",".join(origins)

    @field_validator(
        "admin_email",
        "admin_password",
        "outbox_match_id",
        "llm_model",
        "gemini_api_key",
        "groq_api_key",
        "redis_url",
        "instance_id",
        "vapid_public_key",
        "vapid_private_key",
        "vapid_subject",
        mode="before",
    )
    @classmethod
    def blank_str_to_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def ws_allowed_origin_list(self) -> list[str]:
        return [item.strip() for item in self.ws_allowed_origins.split(",") if item.strip()]

    @model_validator(mode="after")
    def enforce_guardrails(self) -> Settings:
        if bool(self.admin_email) != bool(self.admin_password):
            raise ValueError(
                "Partial admin bootstrap config: set BOTH ADMIN_EMAIL and ADMIN_PASSWORD, "
                "or omit both."
            )

        if self.app_env == "production":
            if "*" in self.cors_origin_list or "*" in self.ws_allowed_origin_list:
                raise ValueError("Wildcard '*' origins are forbidden in production.")
            if "change-me-local-only" in self.database_url:
                raise ValueError("Placeholder database credentials are forbidden in production.")
            lowered_secret = self.jwt_secret.lower()
            if (
                self.jwt_secret == _DEV_JWT_PLACEHOLDER
                or "change-me" in lowered_secret
                or "placeholder" in lowered_secret
            ):
                raise ValueError("Placeholder JWT_SECRET is forbidden in production.")
            if len(self.jwt_secret.encode("utf-8")) < 32:
                raise ValueError("JWT_SECRET must be at least 32 bytes in production.")
            if self.llm_provider == "fake":
                raise ValueError("LLM_PROVIDER='fake' is forbidden in production.")
            if self.redis_enabled and not self.redis_url:
                raise ValueError("REDIS_URL is required when REDIS_ENABLED=true in production.")
        if self.redis_enabled and not self.redis_url:
            raise ValueError("REDIS_URL must be configured when REDIS_ENABLED=true.")
        if self.push_enabled and not (
            self.vapid_public_key and self.vapid_private_key and self.vapid_subject
        ):
            raise ValueError(
                "VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY, and VAPID_SUBJECT are required "
                "when PUSH_ENABLED=true."
            )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

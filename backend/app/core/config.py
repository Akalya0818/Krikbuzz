from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    ws_allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    @field_validator("cors_origins", "ws_allowed_origins")
    @classmethod
    def validate_origins_not_empty(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("At least one explicit origin must be configured.")
        return ",".join(origins)

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def ws_allowed_origin_list(self) -> list[str]:
        return [item.strip() for item in self.ws_allowed_origins.split(",") if item.strip()]

    @model_validator(mode="after")
    def enforce_production_guardrails(self) -> Settings:
        if self.app_env == "production":
            if "*" in self.cors_origin_list or "*" in self.ws_allowed_origin_list:
                raise ValueError("Wildcard '*' origins are forbidden in production.")
            if "change-me-local-only" in self.database_url:
                raise ValueError("Placeholder database credentials are forbidden in production.")
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

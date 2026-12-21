from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import create_app


def _make_test_app(cors_origins: str = "http://localhost:5173") -> TestClient:
    settings = Settings(
        app_env="test",
        db_check_on_startup=False,
        cors_origins=cors_origins,
        ws_allowed_origins=cors_origins,
    )
    return TestClient(create_app(settings))


def test_health_returns_exact_ok_payload() -> None:
    client = _make_test_app()
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert "X-Request-ID" in response.headers


def test_cors_allows_configured_origin_and_blocks_unknown() -> None:
    client = _make_test_app(cors_origins="https://krikbuzz.example.com")

    allowed = client.get("/api/health", headers={"Origin": "https://krikbuzz.example.com"})
    assert allowed.headers.get("access-control-allow-origin") == "https://krikbuzz.example.com"

    blocked = client.get("/api/health", headers={"Origin": "https://evil.example.com"})
    assert blocked.headers.get("access-control-allow-origin") is None


def test_production_rejects_wildcard_cors_and_placeholder_db() -> None:
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            cors_origins="*",
            ws_allowed_origins="https://krikbuzz.example.com",
            database_url="postgresql+psycopg://app:strong-secret@db:5432/krikbuzz",
        )

    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            cors_origins="https://krikbuzz.example.com",
            ws_allowed_origins="https://krikbuzz.example.com",
            database_url="postgresql+psycopg://krikbuzz:change-me-local-only@db:5432/krikbuzz",
        )


def test_empty_origins_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", cors_origins=" , ")

"""Tests for M20 observability, readiness, security headers, and log redaction."""

from __future__ import annotations

import json
import logging
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.logging import JsonFormatter, redact_secrets
from app.main import create_app


def _make_client(**overrides) -> TestClient:
    defaults = {
        "app_env": "test",
        "db_check_on_startup": False,
        "jwt_secret": "m20-test-jwt-secret-with-more-than-32-bytes-01234",
        "cors_origins": "http://localhost:5173",
        "ws_allowed_origins": "http://localhost:5173",
        "simulator_enabled": False,
        "outbox_enabled": False,
        "commentary_worker_enabled": False,
    }
    defaults.update(overrides)
    return TestClient(create_app(Settings(**defaults)))


def test_security_headers_attached_to_responses() -> None:
    client = _make_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert res.headers["X-Frame-Options"] == "DENY"
    assert res.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in res.headers["Permissions-Policy"]


def test_readiness_returns_200_when_db_ok_and_503_when_db_down() -> None:
    client = _make_client()
    with patch("app.main._ping_database", return_value=None):
        ok = client.get("/api/health/ready")
    assert ok.status_code == 200
    assert ok.json() == {"status": "ready", "database": "ok", "redis": "disabled"}

    with patch("app.main._ping_database", side_effect=RuntimeError("connection refused")):
        down = client.get("/api/health/ready")
    assert down.status_code == 503
    assert down.json() == {"status": "not_ready", "database": "unavailable", "redis": "disabled"}


def test_metrics_endpoint_reports_http_and_realtime_counts() -> None:
    with _make_client(metrics_enabled=True) as client:
        client.get("/api/health")
        client.get("/api/matches/demo/balls?since=-1")  # 422

        res = client.get("/api/metrics")
        assert res.status_code == 200
        assert res.headers.get("Cache-Control") == "no-store"
        body = res.json()
        assert body["http"]["requestsTotal"] == 2
        assert body["http"]["errors4xx"] == 1
        assert body["http"]["errors5xx"] == 0
        assert isinstance(body["realtime"]["activeConnections"], int)

    with _make_client(metrics_enabled=False) as disabled:
        assert disabled.get("/api/metrics").status_code == 404


def test_production_hides_openapi_docs() -> None:
    client = _make_client(
        app_env="production",
        database_url="postgresql+psycopg://app_user:super-strong-pw@db:5432/krikbuzz",
        jwt_secret="prod-jwt-secret-with-plenty-of-entropy-0123456789abcdef",
        cors_origins="https://krikbuzz.example.com",
        ws_allowed_origins="https://krikbuzz.example.com",
    )
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize(
    ("raw", "forbidden"),
    [
        ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc.def", "eyJhbGciOiJIUzI1NiJ9"),
        ("groq fail " + "gsk_" + "x" * 20, "gsk_" + "x" * 20),
        ("openai " + "sk-proj-" + "1" * 20, "sk-proj-" + "1" * 20),
        ("gemini " + "AIza" + "FakeTestVal" * 3, "AIza" + "FakeTestVal" * 3),
    ],
)
def test_log_formatter_redacts_secrets(raw: str, forbidden: str) -> None:
    assert forbidden not in redact_secrets(raw)
    formatter = JsonFormatter()
    record = logging.LogRecord("test", logging.ERROR, __file__, 1, raw, (), None)
    parsed = json.loads(formatter.format(record))
    assert forbidden not in parsed["message"]
    assert "[REDACTED]" in parsed["message"]

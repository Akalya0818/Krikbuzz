"""Cross-cutting API contract tests validating M01-M18 HTTP routes, headers, and schemas.

Runs without external LLM keys and without mutating demo match data.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def _make_contract_client() -> TestClient:
    settings = Settings(
        app_env="test",
        db_check_on_startup=False,
        jwt_secret="contract-test-jwt-secret-with-more-than-32-bytes-1234",
        cors_origins="http://localhost:5173",
        ws_allowed_origins="http://localhost:5173",
        simulator_enabled=False,
        outbox_enabled=False,
        commentary_worker_enabled=False,
    )
    return TestClient(create_app(settings))


def test_openapi_exposes_all_mandatory_routes() -> None:
    client = _make_contract_client()
    schema = client.get("/openapi.json")
    assert schema.status_code == 200
    paths = schema.json()["paths"]

    expected = {
        "/api/health": {"get"},
        "/api/auth/signup": {"post"},
        "/api/auth/login": {"post"},
        "/api/auth/me": {"get"},
        "/api/matches": {"get"},
        "/api/matches/{match_id}": {"get"},
        "/api/matches/{match_id}/balls": {"get"},
        "/api/matches/{match_id}/predictions": {"post"},
        "/api/matches/{match_id}/predictions/me": {"get"},
        "/api/matches/{match_id}/leaderboard": {"get"},
        "/api/matches/{match_id}/chat": {"get", "post"},
        "/api/matches/{match_id}/commentary": {"get"},
        "/api/matches/{match_id}/ask": {"post"},
        "/api/matches/{match_id}/summaries": {"get"},
        "/api/matches/{match_id}/innings/{innings_no}/summary": {"get", "post"},
    }
    for path, methods in expected.items():
        assert path in paths, f"Missing route in OpenAPI schema: {path}"
        for method in methods:
            assert method in paths[path], f"Missing method {method.upper()} on {path}"


def test_health_and_request_id_contract() -> None:
    client = _make_contract_client()
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert "X-Request-ID" in res.headers
    assert len(res.headers["X-Request-ID"]) > 0


def test_protected_endpoints_reject_missing_and_malformed_bearer_tokens() -> None:
    client = _make_contract_client()
    cases = [
        ("GET", "/api/auth/me", None),
        ("POST", "/api/matches/demo/predictions", {"innings": 1, "over": 2, "bucket": "0-5"}),
        ("GET", "/api/matches/demo/predictions/me", None),
        ("POST", "/api/matches/demo/chat", {"text": "Hello"}),
    ]
    for method, url, body in cases:
        res = client.request(method, url, json=body)
        assert res.status_code == 401, f"{method} {url} returned {res.status_code}"
        assert res.headers.get("www-authenticate", "").lower().startswith("bearer")

        bad = client.request(
            method,
            url,
            json=body,
            headers={"Authorization": "Bearer not.a.valid.jwt"},
        )
        assert bad.status_code == 401
        assert bad.headers.get("www-authenticate", "").lower().startswith("bearer")


@pytest.mark.parametrize(
    ("method", "url", "payload"),
    [
        (
            "POST",
            "/api/auth/signup",
            {"email": "a@example.com", "password": "password123", "name": "A", "role": "admin"},
        ),
        (
            "POST",
            "/api/matches/demo/ask",
            {"question": "   "},
        ),
        (
            "POST",
            "/api/matches/demo/ask",
            {"question": "Score?", "extraField": True},
        ),
        (
            "POST",
            "/api/matches/demo/ask",
            {"question": "x" * 301},
        ),
        (
            "POST",
            "/api/matches/demo/innings/1/summary",
            {"cycle": 1, "unexpected": "bad"},
        ),
        (
            "POST",
            "/api/matches/demo/innings/3/summary",
            {},
        ),
    ],
)
def test_strict_pydantic_validation_returns_422(method: str, url: str, payload: dict) -> None:
    client = _make_contract_client()
    res = client.request(method, url, json=payload)
    assert res.status_code == 422


@pytest.mark.parametrize(
    "url",
    [
        "/api/matches/demo/balls?since=-1",
        "/api/matches/demo/balls?since=abc",
        "/api/matches/demo/balls?since=99999999999999999999",
        "/api/matches/demo/commentary?limit=0",
        "/api/matches/demo/commentary?limit=201",
        "/api/matches/demo/chat?limit=0",
        "/api/matches/demo/chat?limit=201",
        "/api/matches/demo/innings/0/summary",
        "/api/matches/demo/innings/3/summary",
    ],
)
def test_query_and_path_bounds_return_422(url: str) -> None:
    client = _make_contract_client()
    res = client.get(url)
    assert res.status_code == 422

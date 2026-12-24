"""Module 24 — Web Push notification config, security, schema, and preference tests."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.db.models import NotificationPreference
from app.main import create_app
from app.schemas.push import NotificationPreferencesModel, PushSubscriptionCreateRequest
from app.services.push import (
    DisabledPushProvider,
    build_alert_payload,
    is_user_eligible_for_event,
    mask_endpoint_host,
)


def _make_client(**overrides) -> TestClient:
    defaults = {
        "app_env": "test",
        "db_check_on_startup": False,
        "jwt_secret": "m24-test-jwt-secret-with-more-than-32-bytes-01234",
        "cors_origins": "http://localhost:5173",
        "ws_allowed_origins": "http://localhost:5173",
        "simulator_enabled": False,
        "outbox_enabled": False,
        "commentary_worker_enabled": False,
    }
    defaults.update(overrides)
    return TestClient(create_app(Settings(**defaults)))


def test_push_config_validation_and_no_private_key_leak() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", push_enabled=True, vapid_public_key="pub-only")

    client = _make_client(
        push_enabled=True,
        vapid_public_key="BFakePublicVapidKeyForTesting",
        vapid_private_key="SUPER_SECRET_PRIVATE_KEY_NEVER_EXPOSE",
        vapid_subject="mailto:alerts@example.com",
    )
    res = client.get("/api/push/config")
    assert res.status_code == 200
    body = res.json()
    assert body == {"enabled": True, "vapidPublicKey": "BFakePublicVapidKeyForTesting"}
    assert "SUPER_SECRET_PRIVATE_KEY_NEVER_EXPOSE" not in res.text

    with _make_client(
        push_enabled=True,
        vapid_public_key="BFakePublicVapidKeyForTesting",
        vapid_private_key="SUPER_SECRET_PRIVATE_KEY_NEVER_EXPOSE",
        vapid_subject="mailto:alerts@example.com",
    ) as live_client:
        metrics = live_client.get("/api/metrics")
        assert metrics.status_code == 200
        assert metrics.json()["push"] == {"enabled": True, "configured": True}
        assert "SUPER_SECRET_PRIVATE_KEY_NEVER_EXPOSE" not in metrics.text


def test_push_endpoints_require_authentication() -> None:
    client = _make_client()
    for method, url, body in (
        ("GET", "/api/push/subscriptions", None),
        (
            "POST",
            "/api/push/subscriptions",
            {
                "endpoint": "https://push.example.com/sub/1",
                "keys": {"p256dh": "abcdefghij12345", "auth": "12345678"},
            },
        ),
        ("DELETE", "/api/push/subscriptions/00000000-0000-0000-0000-000000000001", None),
        ("GET", "/api/push/preferences", None),
        ("PUT", "/api/push/preferences", {"enabled": False}),
    ):
        res = client.request(method, url, json=body)
        assert res.status_code == 401
        assert res.headers.get("www-authenticate", "").lower().startswith("bearer")


def test_subscription_and_preferences_validation() -> None:
    with pytest.raises(ValidationError):
        PushSubscriptionCreateRequest(
            endpoint="http://evil.example.com/push",
            keys={"p256dh": "abcdefghij12345", "auth": "12345678"},
        )
    ok = PushSubscriptionCreateRequest(
        endpoint="https://fcm.googleapis.com/fcm/send/abc123",
        keys={"p256dh": "abcdefghij12345", "auth": "12345678"},
    )
    assert mask_endpoint_host(ok.endpoint) == "fcm.googleapis.com"

    with pytest.raises(ValidationError):
        NotificationPreferencesModel(mutedMatches=["../etc/passwd"])
    valid_prefs = NotificationPreferencesModel(mutedMatches=["demo", "demo", "match-2"])
    assert valid_prefs.mutedMatches == ["demo", "match-2"]


def test_preference_eligibility_and_safe_payload() -> None:
    pref = NotificationPreference(
        enabled=True,
        wickets=False,
        innings_complete=True,
        match_complete=True,
        muted_matches=["muted-1"],
    )
    assert is_user_eligible_for_event(None, match_id="demo", event_kind="wicket") is True
    assert is_user_eligible_for_event(pref, match_id="demo", event_kind="wicket") is False
    assert is_user_eligible_for_event(pref, match_id="demo", event_kind="innings_complete") is True
    assert (
        is_user_eligible_for_event(pref, match_id="muted-1", event_kind="innings_complete") is False
    )

    pref.enabled = False
    assert is_user_eligible_for_event(pref, match_id="demo", event_kind="match_complete") is False

    bad_payload = build_alert_payload(
        match_id="https://evil.example.com",
        event_kind="wicket",
        title="WICKET!",
        body="Arjun Rao caught out.",
    )
    assert bad_payload["matchId"] == "demo"
    assert bad_payload["path"] == "/matches/demo"

    disabled_res = DisabledPushProvider().send(
        endpoint="https://push.example.com/1",
        p256dh="abcdefghij12345",
        auth="12345678",
        payload=bad_payload,
        timeout_seconds=1.0,
    )
    assert disabled_res.outcome == "retryable_failure"
    assert disabled_res.error == "push_provider_disabled"

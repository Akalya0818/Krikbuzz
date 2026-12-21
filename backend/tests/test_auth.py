from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import uuid4

import jwt
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker

from app.api.deps import require_admin
from app.core.config import Settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import User
from app.db.session import get_db
from app.main import create_app
from app.services.bootstrap import ensure_admin_user

PG_URL = os.getenv("LIVE_POSTGRES_TEST_URL")
TEST_JWT_SECRET = "test-only-jwt-secret-with-more-than-32-bytes-0123456789"


def test_config_rejects_partial_admin_bootstrap_and_weak_prod_jwt() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="test", admin_email="admin@example.com", admin_password=None)

    with pytest.raises(ValidationError):
        Settings(app_env="test", admin_email=None, admin_password="strong-password-123")

    # Both blank strings normalize to None (normal dev startup works cleanly)
    ok = Settings(app_env="test", admin_email="  ", admin_password="")
    assert ok.admin_email is None
    assert ok.admin_password is None

    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            database_url="postgresql+psycopg://app:strong@db:5432/krikbuzz",
            jwt_secret="dev-insecure-jwt-secret-change-me-local-only",
        )

    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            database_url="postgresql+psycopg://app:strong@db:5432/krikbuzz",
            jwt_secret="too-short",
        )


def test_argon2id_uses_unique_salts_for_identical_passwords() -> None:
    h1 = hash_password("SamePassword123!")
    h2 = hash_password("SamePassword123!")
    assert h1.startswith("$argon2id$")
    assert h2.startswith("$argon2id$")
    assert h1 != h2
    assert verify_password("SamePassword123!", h1) is True
    assert verify_password("SamePassword123!", h2) is True
    assert verify_password("WrongPassword!", h1) is False


@pytest.mark.skipif(
    not PG_URL,
    reason="Set LIVE_POSTGRES_TEST_URL to run live PostgreSQL 16 auth tests.",
)
class TestAuthLivePostgres:
    @pytest.fixture()
    def pg_engine(self) -> Engine:
        assert PG_URL is not None
        engine = create_engine(PG_URL, pool_size=4, max_overflow=2, future=True)
        try:
            yield engine
        finally:
            engine.dispose()

    @pytest.fixture()
    def client_and_cleanup(self, pg_engine: Engine):
        settings = Settings(
            app_env="test",
            db_check_on_startup=False,
            database_url=PG_URL or "",
            jwt_secret=TEST_JWT_SECRET,
            jwt_issuer="krikbuzz-live-test",
            jwt_audience="krikbuzz-live-test-users",
            jwt_expire_minutes=60,
        )
        app = create_app(settings)
        factory = sessionmaker(bind=pg_engine, expire_on_commit=False)
        created_emails: list[str] = []

        def override_get_db():
            db = factory()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_get_db

        # Test-only route exercising require_admin (does not pollute production app routes)
        @app.get("/api/_test/admin-only")
        def admin_only_probe(admin: Annotated[User, Depends(require_admin)]) -> dict[str, str]:
            return {"admin_id": str(admin.id), "role": admin.role}

        client = TestClient(app)
        try:
            yield client, factory, settings, created_emails
        finally:
            with factory() as s:
                for email in created_emails:
                    s.execute(
                        text("DELETE FROM users WHERE lower(email) = lower(:e)"), {"e": email}
                    )
                s.commit()

    def test_signup_login_normalization_and_no_password_leak(self, client_and_cleanup) -> None:
        client, factory, _settings, created = client_and_cleanup
        tag = uuid4().hex[:8]
        raw_email = f"  Fan.{tag}@Example.COM  "
        norm_email = f"fan.{tag}@example.com"
        created.append(norm_email)

        # Client-supplied role must be REJECTED (extra="forbid" -> 422)
        bad_role = client.post(
            "/api/auth/signup",
            json={
                "email": norm_email,
                "password": "example-password-123",
                "name": "Hacker",
                "role": "admin",
            },
        )
        assert bad_role.status_code == 422

        # Valid signup
        res = client.post(
            "/api/auth/signup",
            json={
                "email": raw_email,
                "password": "example-password-123",
                "name": "  Cricket Fan  ",
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert "token" in body
        assert body["user"]["email"] == norm_email
        assert body["user"]["name"] == "Cricket Fan"
        assert body["user"]["role"] == "fan"
        assert "password" not in res.text
        assert "password_hash" not in res.text

        # Check stored row in PG
        with factory() as s:
            u = s.execute(select(User).where(User.email == norm_email)).scalar_one()
            assert u.email == norm_email
            assert u.password_hash.startswith("$argon2id$")
            assert "example-password-123" not in u.password_hash

        # Login success
        login_res = client.post(
            "/api/auth/login",
            json={"email": f"FAN.{tag}@example.com", "password": "example-password-123"},
        )
        assert login_res.status_code == 200
        assert "password" not in login_res.text
        assert "password_hash" not in login_res.text

        # Incorrect password and unknown email return IDENTICAL generic 401
        wrong_pw = client.post(
            "/api/auth/login",
            json={"email": norm_email, "password": "wrong-password"},
        )
        unknown_email = client.post(
            "/api/auth/login",
            json={"email": f"nobody-{tag}@example.com", "password": "wrong-password"},
        )
        assert wrong_pw.status_code == 401
        assert unknown_email.status_code == 401
        assert wrong_pw.json() == unknown_email.json()
        assert wrong_pw.headers.get("www-authenticate") == "Bearer"

        # /me works with valid token
        me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {body['token']}"})
        assert me.status_code == 200
        assert me.json()["email"] == norm_email

    def test_duplicate_and_concurrent_signup_return_409(self, client_and_cleanup) -> None:
        client, _factory, _settings, created = client_and_cleanup
        tag = uuid4().hex[:8]
        base_email = f"dup-{tag}@example.com"
        created.append(base_email)

        r1 = client.post(
            "/api/auth/signup",
            json={"email": base_email, "password": "password-1234", "name": "One"},
        )
        assert r1.status_code == 200

        # Exact, mixed-case, whitespace duplicates -> 409
        for variant in (base_email, base_email.upper(), f"  {base_email}  "):
            dup = client.post(
                "/api/auth/signup",
                json={"email": variant, "password": "password-1234", "name": "Two"},
            )
            assert dup.status_code == 409

        # Concurrent duplicates -> exactly one 200, one 409
        race_email = f"race-{tag}@example.com"
        created.append(race_email)

        def call_signup(addr: str) -> int:
            return client.post(
                "/api/auth/signup",
                json={"email": addr, "password": "password-1234", "name": "Racer"},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(call_signup, [race_email, f"  {race_email.upper()} "]))
        assert sorted(codes) == [200, 409]

    def test_jwt_validation_deleted_user_and_forged_role_claim(self, client_and_cleanup) -> None:
        client, factory, settings, created = client_and_cleanup
        tag = uuid4().hex[:8]
        email = f"jwt-{tag}@example.com"
        created.append(email)

        signup = client.post(
            "/api/auth/signup",
            json={"email": email, "password": "password-1234", "name": "JWT Fan"},
        )
        assert signup.status_code == 200
        user_id = signup.json()["user"]["id"]
        valid_token = signup.json()["token"]

        # Missing & malformed auth header
        for headers in ({}, {"Authorization": "Basic abc"}, {"Authorization": "Bearer "}):
            res = client.get("/api/auth/me", headers=headers)
            assert res.status_code == 401
            assert res.headers.get("www-authenticate") == "Bearer"

        # Malformed token
        assert (
            client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code
            == 401
        )

        # Wrong signature
        bad_sig = jwt.encode(
            {
                "sub": user_id,
                "iat": int(datetime.now(UTC).timestamp()),
                "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
                "iss": settings.jwt_issuer,
                "aud": settings.jwt_audience,
            },
            "different-secret-that-is-also-long-enough-123456",
            algorithm="HS256",
        )
        assert (
            client.get("/api/auth/me", headers={"Authorization": f"Bearer {bad_sig}"}).status_code
            == 401
        )

        # Expired token
        expired = jwt.encode(
            {
                "sub": user_id,
                "iat": int((datetime.now(UTC) - timedelta(minutes=20)).timestamp()),
                "exp": int((datetime.now(UTC) - timedelta(minutes=5)).timestamp()),
                "iss": settings.jwt_issuer,
                "aud": settings.jwt_audience,
            },
            settings.jwt_secret,
            algorithm="HS256",
        )
        assert (
            client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code
            == 401
        )

        # Wrong issuer & audience
        for iss, aud in (("wrong-iss", settings.jwt_audience), (settings.jwt_issuer, "wrong-aud")):
            bad_claim = jwt.encode(
                {
                    "sub": user_id,
                    "iat": int(datetime.now(UTC).timestamp()),
                    "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
                    "iss": iss,
                    "aud": aud,
                },
                settings.jwt_secret,
                algorithm="HS256",
            )
            assert (
                client.get(
                    "/api/auth/me", headers={"Authorization": f"Bearer {bad_claim}"}
                ).status_code
                == 401
            )

        # Fan rejected by require_admin (403)
        assert (
            client.get(
                "/api/_test/admin-only", headers={"Authorization": f"Bearer {valid_token}"}
            ).status_code
            == 403
        )

        # Forged role='admin' claim inside a cryptographically valid JWT still fails (403)
        forged_role = jwt.encode(
            {
                "sub": user_id,
                "role": "admin",
                "iat": int(datetime.now(UTC).timestamp()),
                "exp": int((datetime.now(UTC) + timedelta(minutes=10)).timestamp()),
                "iss": settings.jwt_issuer,
                "aud": settings.jwt_audience,
            },
            settings.jwt_secret,
            algorithm="HS256",
        )
        assert (
            client.get(
                "/api/_test/admin-only", headers={"Authorization": f"Bearer {forged_role}"}
            ).status_code
            == 403
        )

        # Deleted user rejected even with valid token (401)
        with factory() as s:
            s.execute(text("DELETE FROM users WHERE id = :id"), {"id": user_id})
            s.commit()
        assert (
            client.get(
                "/api/auth/me", headers={"Authorization": f"Bearer {valid_token}"}
            ).status_code
            == 401
        )

    def test_admin_bootstrap_idempotency_and_fan_protection(self, client_and_cleanup) -> None:
        client, factory, settings, created = client_and_cleanup
        tag = uuid4().hex[:8]
        admin_email = f"admin-{tag}@example.com"
        fan_email = f"existing-fan-{tag}@example.com"
        created.extend([admin_email, fan_email])

        with factory() as s:
            assert ensure_admin_user(s, f"  {admin_email.upper()} ", "AdminPass123!") == "created"
            # Re-running bootstrap must NOT overwrite password
            assert ensure_admin_user(s, admin_email, "DifferentPass999!") == "exists"

            admin_row = s.execute(select(User).where(User.email == admin_email)).scalar_one()
            assert verify_password("AdminPass123!", admin_row.password_hash) is True
            assert verify_password("DifferentPass999!", admin_row.password_hash) is False

            # Admin token accepted by require_admin
            admin_token = create_access_token(admin_row.id, settings)

        probe = client.get(
            "/api/_test/admin-only", headers={"Authorization": f"Bearer {admin_token}"}
        )
        assert probe.status_code == 200
        assert probe.json()["role"] == "admin"

        # Existing fan must NOT be silently promoted
        fan_signup = client.post(
            "/api/auth/signup",
            json={"email": fan_email, "password": "FanPassword123!", "name": "Existing Fan"},
        )
        assert fan_signup.status_code == 200
        with factory() as s:
            with pytest.raises(RuntimeError, match="Refusing silent promotion"):
                ensure_admin_user(s, fan_email, "AdminPass123!")

        with factory() as s:
            fan_row = s.execute(select(User).where(User.email == fan_email)).scalar_one()
            assert fan_row.role == "fan"

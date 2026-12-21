from __future__ import annotations

import os

import pytest

from app.main import check_database_connection


@pytest.mark.skipif(
    not os.getenv("LIVE_POSTGRES_TEST_URL"),
    reason="Set LIVE_POSTGRES_TEST_URL to verify live PostgreSQL 16 connectivity.",
)
def test_live_postgresql_16_connectivity() -> None:
    version = check_database_connection(os.environ["LIVE_POSTGRES_TEST_URL"])
    assert "PostgreSQL 16" in version

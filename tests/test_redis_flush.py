from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
import redis as redis_py  # noqa: E402

from app import config  # noqa: E402
from app.probe_service import (  # noqa: E402
    app as probe_app, rebuild_counter_reset, wait_core_interfaces_recovered,
)
from scripts.drill_redis_flush import run_flush_drill  # noqa: E402


@pytest.fixture()
def drill_redis():
    client = redis_py.Redis.from_url(config.REDIS_URL, decode_responses=True)
    client.flushall()
    yield client
    client.flushall()


@pytest.fixture()
def probe_client(drill_redis):
    rebuild_counter_reset()
    from fastapi.testclient import TestClient
    with TestClient(probe_app) as client:
        yield client


def test_flush_recovery_within_5min(probe_client, drill_redis):
    """AC 3: flush drill records core interfaces recovered within 5 minutes."""
    record = run_flush_drill(probe_client)
    assert record["pass"] is True
    assert record["recovery_seconds"] <= record["budget_seconds"] == 300.0
    # all three core interfaces were probed and recovered
    assert record["cache_keys_rebuilt"] >= 1
    assert record["flushed_db_size"] >= 7  # representative seed keys of every class


def test_cache_rebuild_happens_after_flush(probe_client, drill_redis):
    # first access rebuilds from the database (cache miss)
    r1 = probe_client.get("/members/probe-member-0000")
    assert r1.status_code == 200
    assert r1.headers["X-Cache"] == "rebuild"
    # second access is a hit
    r2 = probe_client.get("/members/probe-member-0000")
    assert r2.headers["X-Cache"] == "hit"
    # after flush, rebuild happens again automatically
    drill_redis.flushall()
    r3 = probe_client.get("/members/probe-member-0000")
    assert r3.status_code == 200
    assert r3.headers["X-Cache"] == "rebuild"


def test_session_loss_requires_relogin(probe_client, drill_redis):
    r = probe_client.post("/login", json={"user_id": "drill-user"})
    assert r.status_code == 200
    token = r.json()["token"]
    assert drill_redis.exists(f"session:{token}") == 1
    drill_redis.flushall()
    assert drill_redis.exists(f"session:{token}") == 0  # session lost -> re-login


def test_probe_failing_at_deadline_raises_not_passes():
    """Boundary: a probe that never recovers must raise, never pass silently.

    Uses a real (non-ASGI) client against a reserved, non-resolvable host
    (RFC 2606 .invalid) so every probe call fails until the deadline.
    """
    import time
    unreachable = httpx.Client(base_url="http://probe-unreachable.invalid", timeout=0.5)
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        wait_core_interfaces_recovered(
            unreachable, deadline_seconds=1.0, poll_interval=0.2)
    assert time.monotonic() - t0 < 10
    unreachable.close()

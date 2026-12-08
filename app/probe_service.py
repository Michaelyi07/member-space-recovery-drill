"""FastAPI probe service demonstrating Redis cache rebuild after a flush drill.

Redis key classification (see docs/redis_key_classification.md):
- cache:*        disposable cache, rebuilt automatically on miss
- session:*      non-disposable, requires users to re-login after loss
- rate_limit:*   non-disposable counters
- queue:*        non-disposable queues
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime, timezone

import redis as redis_py
from fastapi import FastAPI, HTTPException, Request, Response

from . import config
from .models import AttachmentRecord

app = FastAPI(title="recovery-drill probe service")

_rdb: redis_py.Redis | None = None


def rdb() -> redis_py.Redis:
    global _rdb
    if _rdb is None:
        _rdb = redis_py.Redis.from_url(config.REDIS_URL, decode_responses=True, protocol=2)
    return _rdb


def _db_session():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    if not hasattr(app.state, "engine"):
        app.state.engine = create_engine(config.DATABASE_URL, future=True)
    return Session(app.state.engine, future=True)


def rebuild_counter_reset() -> None:
    app.state.rebuilds = 0


@app.post("/login")
def login(body: dict) -> dict:
    """Creates a session:* key. Session loss means users must re-login."""
    user_id = str(body.get("user_id") or uuid.uuid4())
    token = uuid.uuid4().hex
    rdb().setex(f"session:{token}", 3600, json.dumps({
        "user_id": user_id,
        "issued_at": datetime.now(timezone.utc).isoformat(),
    }))
    return {"token": token, "user_id": user_id}


@app.get("/members/{member_id}")
def member_profile(member_id: str, response: Response) -> dict:
    """Cache-aside member profile: on cache miss, rebuild from the database."""
    key = f"cache:member:{member_id}"
    hit = rdb().get(key)
    if hit:
        response.headers["X-Cache"] = "hit"
        return json.loads(hit)
    with _db_session() as s:
        rec = s.get(AttachmentRecord, member_id) if _is_uuid(member_id) else None
    payload = {
        "member_id": member_id,
        "name": f"member-{member_id[:8]}" if rec else "unknown",
        "rebuilt_at": datetime.now(timezone.utc).isoformat(),
    }
    rdb().setex(key, 600, json.dumps(payload))
    app.state.rebuilds = getattr(app.state, "rebuilds", 0) + 1
    response.headers["X-Cache"] = "rebuild"
    return payload


@app.post("/events/{event_id}/register")
def event_register(event_id: str, request: Request) -> dict:
    """Registration: writes a queue:* item and a rate_limit:* counter."""
    client_ip = request.client.host if request.client else "unknown"
    rl_key = f"rate_limit:register:{client_ip}"
    count = rdb().incr(rl_key)
    rdb().expire(rl_key, 60)
    if count > 30:
        raise HTTPException(status_code=429, detail="rate limit exceeded")
    rdb().rpush(f"queue:registrations", json.dumps({
        "event_id": event_id, "ip": client_ip,
        "at": datetime.now(timezone.utc).isoformat(),
    }))
    return {"event_id": event_id, "queued": True, "attempts": count}


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def wait_core_interfaces_recovered(
    client, deadline_seconds: float = 300.0, poll_interval: float = 0.5
) -> float:
    """Poll login, member profile and event registration until all return 200.

    `client` is a sync test/probe client (fastapi.testclient.TestClient).
    Returns measured recovery time in seconds; raises TimeoutError past the
    deadline (a failing probe is a FAIL, never a pass by omission).
    """
    started = time.monotonic()
    checks = {
        "login": lambda: client.post("/login", json={"user_id": "probe-user"}),
        "member_profile": lambda: client.get("/members/probe-member-0000"),
        "event_register": lambda: client.post("/events/drill-event-001/register"),
    }
    pending = dict(checks)
    while True:
        elapsed = time.monotonic() - started
        for name, fn in list(pending.items()):
            try:
                resp = fn()
                ok = resp.status_code == 200
                if name == "member_profile":
                    # recovery means the cache-aside path actually rebuilt the
                    # cache after the flush, not just any cached response
                    ok = ok and resp.headers.get("X-Cache") == "rebuild"
                if ok:
                    del pending[name]
            except Exception:
                pass
        if not pending:
            return time.monotonic() - started
        if elapsed >= deadline_seconds:
            raise TimeoutError(
                f"core interfaces not recovered within {deadline_seconds}s: {sorted(pending)}"
            )
        time.sleep(poll_interval)

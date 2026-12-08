"""Redis flush drill: clears Redis, records cache rebuild and recovery time.

The drill:
1. writes representative keys of every class (cache:*, session:*,
   rate_limit:*, queue:*) plus a session the drill user will lose,
2. records the flush timestamp, then FLUSHALL (drill Redis instance only --
   never production; the target is controlled by REDIS_URL),
3. polls the three core interfaces (login, member profile, event register)
   until each returns 200, measuring recovery time against the 5-minute
   pass criterion,
4. writes the drill record (markdown) with re-login impact scope.

Usage:
    python scripts/drill_redis_flush.py --record evidence/redis_flush_drill.md
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone

# UTF-8 stdout/stderr (Windows GBK code page safety); reconfigure keeps the
# original stream objects intact so pytest capture keeps working.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

import redis as redis_py  # noqa: E402

from app import config  # noqa: E402
from app.probe_service import wait_core_interfaces_recovered  # noqa: E402

FLUSH_RECOVERY_BUDGET_SECONDS = 300.0  # pass criterion: within 5 minutes


def seed_keys(client: redis_py.Redis) -> dict:
    """Write one representative key per classified prefix."""
    client.set("cache:member:probe-0001", json.dumps({"member_id": "probe-0001"}))
    client.set("cache:member:probe-0002", json.dumps({"member_id": "probe-0002"}))
    client.set("cache:knowledge:sop-001", "sop body")
    client.setex("session:drill-token-1", 3600, json.dumps({"user_id": "drill-user"}))
    client.setex("session:drill-token-2", 3600, json.dumps({"user_id": "drill-user-2"}))
    client.set("rate_limit:register:10.0.0.9", "3")
    client.rpush("queue:registrations", json.dumps({"event_id": "seed-event"}))
    return {
        "cache_keys": 3, "session_keys": 2, "rate_limit_keys": 1, "queue_keys": 1,
    }


def ensure_persistence(client: redis_py.Redis) -> dict:
    """Enable and verify persistence for the non-discardable classes.

    The drill target is the Redis instance named by REDIS_URL (a drill
    instance, never production). AOF is switched on and the resulting config
    is returned for the drill record.
    """
    current = client.config_get("appendonly") or {}
    if current.get("appendonly") != "yes":
        client.config_set("appendonly", "yes")
    final = client.config_get("appendonly") or {}
    return {
        "appendonly": final.get("appendonly", "unknown"),
        "enabled": final.get("appendonly") == "yes",
    }


def run_flush_drill(probe_client) -> dict:
    client = redis_py.Redis.from_url(config.REDIS_URL, decode_responses=True, protocol=2)
    persistence = ensure_persistence(client)
    seeded = seed_keys(client)

    flush_at = datetime.now(timezone.utc)
    flushed_keys = client.dbsize()
    client.flushall()  # drill target only (REDIS_URL), never production

    # Sessions are non-disposable-but-loss-accepted: after the flush every
    # session:* key is gone and drill users must re-login. The cache rebuild
    # path (cache:*) is what the probe measures.
    recovery_seconds = wait_core_interfaces_recovered(
        probe_client, deadline_seconds=FLUSH_RECOVERY_BUDGET_SECONDS)
    rebuilt_cache_keys = sum(1 for k in client.scan_iter("cache:*"))
    record = {
        "drill": "redis_flush",
        "persistence": persistence,
        "flushed_at": flush_at.isoformat(),
        "flushed_db_size": flushed_keys,
        "seeded": seeded,
        "recovery_seconds": round(recovery_seconds, 3),
        "budget_seconds": FLUSH_RECOVERY_BUDGET_SECONDS,
        "pass": recovery_seconds <= FLUSH_RECOVERY_BUDGET_SECONDS,
        "cache_keys_rebuilt": rebuilt_cache_keys,
        "relogin_impact": {
            "scope": "all session:* holders",
            "sessions_lost": seeded["session_keys"],
            "user_action": "re-login required; rate_limit:* and queue:* must be "
                           "re-seeded by their owning subsystems",
        },
        "executed_at": datetime.now(timezone.utc).isoformat(),
    }
    return record


def render_markdown(record: dict) -> str:
    lines = [
        "# Redis flush drill record",
        "",
        f"- flushed_at (UTC): {record['flushed_at']}",
        f"- flushed db size: {record['flushed_db_size']} keys",
        f"- recovery time: **{record['recovery_seconds']} s** (budget {record['budget_seconds']:.0f} s)",
        f"- pass criterion (core interfaces recovered within 5 minutes): **{'PASS' if record['pass'] else 'FAIL'}**",
        f"- persistence (non-discardable classes): appendonly={record['persistence']['appendonly']} "
        f"({'enabled' if record['persistence']['enabled'] else 'NOT ENABLED'})",
        f"- cache:* keys rebuilt automatically: {record['cache_keys_rebuilt']}",
        "",
        "## Re-login impact scope",
        f"- scope: {record['relogin_impact']['scope']}",
        f"- sessions lost: {record['relogin_impact']['sessions_lost']}",
        f"- user action: {record['relogin_impact']['user_action']}",
        "",
        "## Key classes at flush time",
        json.dumps(record["seeded"], indent=2),
    ]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="redis flush drill")
    parser.add_argument("--record", default=None, help="markdown record path")
    parser.add_argument("--json", dest="json_out", default=None)
    parser.add_argument("--serve-only", action="store_true",
                        help="start the probe service without drilling")
    args = parser.parse_args(argv)

    if args.serve_only:
        import uvicorn
        from app.probe_service import app as probe_app, rebuild_counter_reset
        rebuild_counter_reset()
        uvicorn.run(probe_app, host="127.0.0.1", port=8451, log_level="warning")
        return 0

    from fastapi.testclient import TestClient
    from app.probe_service import app as probe_app, rebuild_counter_reset

    rebuild_counter_reset()
    with TestClient(probe_app) as probe_client:
        record = run_flush_drill(probe_client)

    print(f"redis flush drill: recovery={record['recovery_seconds']}s "
          f"budget={record['budget_seconds']:.0f}s pass={record['pass']} "
          f"cache_rebuilt={record['cache_keys_rebuilt']} "
          f"persistence_appendonly={record['persistence']['appendonly']}")
    if args.json_out:
        open(args.json_out, "w", encoding="utf-8").write(
            json.dumps(record, indent=2) + "\n")
    if args.record:
        open(args.record, "w", encoding="utf-8").write(render_markdown(record))
    return 0 if (record["pass"] and record["persistence"]["enabled"]) else 4


if __name__ == "__main__":
    sys.exit(main())

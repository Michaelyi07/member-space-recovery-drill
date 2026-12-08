# Redis Key Classification and Persistence Configuration

Applies to the Member Space Platform Redis deployment. Fictional test data only.

## Key classification table

| Prefix | Class | Discardable? | Contents | Persistence | Loss impact |
|---|---|---|---|---|---|
| `cache:*` | cache | **discardable** (safe to lose) | member profile cache, knowledge file cache, dashboard aggregates | none (rebuild on miss) | none: rebuilt automatically on first access after loss |
| `rate_limit:*` | rate limiting | **non-discardable** | registration/login attempt counters | AOF (everysec) + RDB snapshot | counters reset; a lost counter briefly widens the effective rate-limit window — re-seeded by the owning subsystem |
| `session:*` | session | **non-discardable** (loss accepted only in drills) | login sessions (user_id, issued_at) | AOF (everysec) + RDB snapshot | all holders must re-login; scope = every active session:* key |
| `queue:*` | queue | **non-discardable** | registration work queue (`queue:registrations`), notification queue | AOF (always) + RDB snapshot | enqueued work items lost; downstream idempotency re-queues from the database source |

Every listed prefix maps to exactly one class; `tests/test_redis_keys.py`
asserts this mapping is complete and unambiguous.

## Persistence configuration (redis.conf)

Non-discardable classes require persistence enabled. This drill uses the
Redis 5.0.14 local instance; the production private deployment uses the same
directives:

```conf
# RDB snapshot
save 900 1
save 300 10
save 60 10000
dbfilename dump.rdb
dir /var/lib/redis

# AOF
appendonly yes
appendfsync everysec        # use "always" for the queue:* write path
aof-use-rdb-preamble yes

# Only queue:* workloads need appendfsync always; the drill records the
# trade-off in the annual plan (Q3 persistence review).
```

## Flush drill semantics

- The flush drill runs against the drill Redis instance selected by
  `REDIS_URL` (never production).
- After FLUSHALL the probe service rebuilds `cache:*` keys on first access
  (cache-aside with `X-Cache: rebuild` response header).
- `session:*` loss is an accepted, recorded impact: users re-login. The drill
  record captures scope and measured recovery time.
- Pass criterion: core interfaces (login, member profile, event register)
  recovered within 5 minutes of the flush.

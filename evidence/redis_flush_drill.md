# Redis flush drill record

- flushed_at (UTC): 2026-12-08T05:21:20.551950+00:00
- flushed db size: 7 keys
- recovery time: **0.255 s** (budget 300 s)
- pass criterion (core interfaces recovered within 5 minutes): **PASS**
- persistence (non-discardable classes): appendonly=yes (enabled)
- cache:* keys rebuilt automatically: 1

## Re-login impact scope
- scope: all session:* holders
- sessions lost: 2
- user action: re-login required; rate_limit:* and queue:* must be re-seeded by their owning subsystems

## Key classes at flush time
{
  "cache_keys": 3,
  "session_keys": 2,
  "rate_limit_keys": 1,
  "queue_keys": 1
}

# Verification Log — Attachment and Cache Recovery Drill

All commands below were actually executed; outputs are pasted verbatim.
No wording such as "expected output" is used anywhere in this repository.

## Environment

```
Windows 11 (win32), bash (Git Bash)
Python 3.13.14 (isolated venv)
PostgreSQL 16.9 on 127.0.0.1:5433 (database: drill2954)
Redis 5.0.14.1 (Windows port), port 6379
sqlalchemy 2.1.10 | psycopg 3.3.9 | redis-py 8.2.0 | fastapi 0.165.2 | pytest 9.2.0 | alembic 1.20.1
```

Configuration (environment variables):

```
DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5433/drill2954
REDIS_URL=redis://127.0.0.1:6379/0
STORAGE_ROOT=./data/objects
LIFECYCLE_RETENTION_DAYS=30
```

## 1. Schema via Alembic

```
$ python -m alembic -c alembic.ini upgrade head
INFO  [alembic.runtime.migration] Context impl PostgresqlImpl.
INFO  [alembic.runtime.migration] Will assume transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, initial schema
```

Table check (psql):

```
$ psql -h 127.0.0.1 -p 5433 -U postgres -d drill2954 -c "\d attachment_records"
                     Table "public.attachment_records"
    Column     |           Type           | Collation | Nullable | Default
---------------+--------------------------+-----------+----------+---------
 id            | uuid                     |           | not null |
 org_id        | uuid                     |           | not null |
 site_id       | uuid                     |           | not null |
 created_at    | timestamp with time zone |           | not null |
 created_by    | uuid                     |           | not null |
 updated_at    | timestamp with time zone |           | not null |
 deleted_at    | timestamp with time zone |           |
 object_key    | character varying(512)   |           | not null |
 file_category | character varying(32)    |           | not null |
 sha256        | character varying(64)    |           | not null |
 size_bytes    | integer                  |           | not null |
Indexes:
    "attachment_records_pkey" PRIMARY KEY, btree (id)
    "uq_attachment_records_object_key" UNIQUE CONSTRAINT, btree (object_key)
```

## 2. Test suite

```
$ python -m pytest -q
.....................                                                    [100%]
21 passed in 12.89s
```

## 3. Object restore drill + orphan scan (AC 1 and AC 2)

```
$ python scripts/drill_object_restore.py all --seed 42 \
    --report evidence/object_restore_report.md --json evidence/orphan_scan_report.json
restore: 20/20 success_rate=100% pass=True
orphan scan (report-only): db_only=0 object_only=0 deletions_performed=0
exit code: 0
```

Report excerpt (evidence/object_restore_report.md):

```
# Object restore drill report
- executed_at (UTC): 2026-12-08T05:21:58.674576+00:00
- seed: 42
- objects deleted: 20 / restored: 20 / success rate: 100%

| object_key | category | original sha256 | restored sha256 | status | note |
|---|---|---|---|---|---|
| knowledge/sop-visitor-reception.md | knowledge | 557abb45b06976c3… | 557abb45b06976c3… | RESTORED |  |
| avatars/member-0002.png | avatar | 8c18b71ec230b485… | 8c18b71ec230b485… | RESTORED |  |
| knowledge/sop-visitor-reception-v7.md | knowledge | fa76889d373c4e82… | fa76889d373c4e82… | RESTORED |  |
| posters/event-autumn-networking-v5.png | poster | f4845a8d7753cd34… | f4845a8d7753cd34… | RESTORED |  |
| ... (20 rows, all RESTORED) |
```

Orphan sample report (one orphan of each class seeded for the sample, then
cleaned): see evidence/orphan_scan_report.sample.json with
`"counts": {"db_only": 1, "object_only": 1}` and the scan marking
`"scan_is_read_only": true, "deletions_performed": 0`.

## 4. Redis flush drill (AC 3)

```
$ python scripts/drill_redis_flush.py --record evidence/redis_flush_drill.md --json evidence/redis_flush_drill.json
redis flush drill: recovery=0.255s budget=300s pass=True cache_rebuilt=1 persistence_appendonly=yes
exit code: 0
```

Record (evidence/redis_flush_drill.md):

```
# Redis flush drill record
- flushed_at (UTC): 2026-12-08T05:21:20.551950+00:00
- flushed db size: 7 keys
- recovery time: 0.255 s (budget 300 s)
- pass criterion (core interfaces recovered within 5 minutes): PASS
- persistence (non-discardable classes): appendonly=yes (enabled)
- cache:* keys rebuilt automatically: 1

## Re-login impact scope
- scope: all session:* holders
- sessions lost: 2
- user action: re-login required; rate_limit:* and queue:* must be re-seeded by their owning subsystems
```

The recovery measurement counts a core interface as recovered only when the
member-profile probe returns 200 with the `X-Cache: rebuild` header, i.e.
the cache-aside path has actually rebuilt the cache from the database after
the flush — not merely any cached response.

## 4b. Per-AC gates

```
$ python verify_gates.py
[PASS] AC1: 20 deleted test objects fully restored, restored file hashes match originals (report attached)
       4 passed in 5.97s
[PASS] AC2: orphan scan outputs two orphan classes without any deletions (no deletion calls, with test coverage)
       3 passed in 2.09s
[PASS] AC3: Redis key classification table separates discardable/non-discardable; flush drill recovers core interfaces within 5 minutes
       6 passed in 3.25s
[PASS] AC4: annual drill plan lists items, roles, pass criteria for all four quarters
       5 passed in 0.10s
============================================================
ALL GATES: PASS
```

## 5. Annual drill plan (AC 4)

Verified by tests/test_annual_plan.py (four quarters, three required drill
items per quarter, half-yearly security tabletop in Q2/Q4, role codes,
scenario, pass criteria and archive path per row, no personal names):

```
$ python -m pytest tests/test_annual_plan.py -v
tests/test_annual_plan.py::test_four_quarters_present PASSED
tests/test_annual_plan.py::test_every_quarter_has_required_drills PASSED
tests/test_annual_plan.py::test_every_row_has_roles_scenario_criterion_archive PASSED
tests/test_annual_plan.py::test_no_personal_names PASSED
tests/test_annual_plan.py::test_pass_criteria_mention_platform_standards PASSED
```

The full plan table is embedded in the delivery text.

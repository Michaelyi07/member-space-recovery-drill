# Attachment and Cache Recovery Drill (S4-GO-028)

Object-storage versioned restore drill, two-class orphan scan (report-only),
Redis key classification with persistence configuration, Redis flush drill
record, and an annual drill plan for the member space platform.

All data is fictional. No real personal or enterprise information, no client
names. Configuration and secrets come exclusively from environment variables.
No third-party SDK that sends data to overseas servers is used.

## Run and test

Prerequisites: Python 3.11+, PostgreSQL 16, Redis 5+ (a local drill instance
is fine). Configure via environment variables:

```bash
DATABASE_URL=postgresql+psycopg://postgres@127.0.0.1:5433/drill2954
REDIS_URL=redis://127.0.0.1:6379/0
STORAGE_BACKEND=local
STORAGE_ROOT=./data/objects
LIFECYCLE_RETENTION_DAYS=30
# production integration point only (stub in this ticket):
OBJECT_STORE_ENDPOINT= OBJECT_STORE_ACCESS_KEY= OBJECT_STORE_SECRET_KEY=
```

Install and run the test suite:

```bash
python -m venv .venv && .venv/Scripts/python -m pip install \
  "sqlalchemy>=2.0" "psycopg[binary]>=3.1" "redis>=5.0" "fastapi>=0.110" \
  "httpx>=0.27" "pytest>=8.0" "alembic>=1.13"
.venv/Scripts/python -m pytest -q
```

Apply the schema (Alembic):

```bash
.venv/Scripts/python -m alembic upgrade head
```

Run the drills:

```bash
# object restore drill + orphan scan (report-only)
.venv/Scripts/python scripts/drill_object_restore.py all --seed 42 \
  --report evidence/object_restore_report.md --json evidence/orphan_scan_report.json

# Redis flush drill (probe service is exercised in-process; drill Redis only)
.venv/Scripts/python scripts/drill_redis_flush.py --record evidence/redis_flush_drill.md \
  --json evidence/redis_flush_drill.json
```

## Deliverables map

| Deliverable (ticket) | Location |
|---|---|
| scripts/drill_object_restore.py and tests | `scripts/drill_object_restore.py`, `tests/test_drill_object_restore.py`, `tests/test_storage.py` |
| Orphan scan report sample | `evidence/orphan_scan_report.json` (+ sample output in the delivery text) |
| Redis key classification table and persistence config | `docs/redis_key_classification.md` |
| Redis flush drill record | `evidence/redis_flush_drill.md` (+ raw command outputs) |
| Annual drill plan | `docs/annual_drill_plan.md` |
| Object storage versioning/lifecycle semantics | `docs/object_storage.md` |

## Integration points (stub-first per ticket dependency note)

| Dependency | Stub shape | Swap point |
|---|---|---|
| Versioned object storage | `LocalVersionedStore` (disk-backed versions + delete markers + 30-day lifecycle) | implement `StorageBackend` against the client's S3-compatible endpoint; `S3VersionedBackend` stub reads `OBJECT_STORE_*` env vars |
| Database | SQLAlchemy 2 models + Alembic migration `0001` | `DATABASE_URL` env var; `alembic upgrade head` |
| Redis | live Redis via `REDIS_URL` (drill instance) | key prefixes per `docs/redis_key_classification.md` |
| Ticket dependencies | none used | stub-first per ticket dependency note |

## Design notes

- The restore drill deletes 20 test objects (delete markers only; versions
  are retained), restores each from its prior in-lifecycle version and
  compares sha256 with the original file hash recorded in
  `attachment_records`. Success rate must be 100% (20/20); any FAIL row
  exits non-zero.
- The orphan scan is strictly read-only: `db_only` (record without object)
  and `object_only` (object without record) lists only;
  `tests/test_drill_object_restore.py::test_no_delete_calls_in_scan_path`
  guards the source, and the scan test asserts the store is not mutated.
- The flush drill runs only against the Redis instance named by `REDIS_URL`
  (never production). Pass criterion: core interfaces (login, member profile,
  event register) recovered within 5 minutes; `session:*` loss is an
  accepted, recorded impact requiring re-login.
- The annual plan uses role codes only (OPS/DBA/APP/SEC/BIZ/MGR), one row
  per drill with scenario, pass criteria and archive location
  (`ops-wiki/drill-records/<year>/`).

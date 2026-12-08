"""Attachment and cache recovery drill (object storage side).

Two operations, in one drill script:

1. Restore drill: seeds 20 fictional objects into the versioned store with
   database attachment records, "accidentally" deletes all 20, restores each
   from its prior version and compares sha256 against the original file hash
   recorded in attachment_records. Success rate must be 100% (20/20); any
   mismatch or missing version is a FAIL row and the drill exits non-zero.

2. Orphan scan (report-only): joins the store's live object keys with the
   attachment_records table and emits exactly two orphan classes:
   - db_only:     database has a record but the object does not exist
   - object_only: object exists but the database has no record
   The scan only reports; it never deletes anything.

Usage:
    python scripts/drill_object_restore.py restore --seed 42 --report out.md
    python scripts/drill_object_restore.py scan --json out.json
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import uuid
from datetime import datetime, timezone

# UTF-8 stdout/stderr (Windows GBK code page safety); reconfigure keeps the
# original stream objects intact so pytest capture keeps working.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app import config  # noqa: E402
from app.models import AttachmentRecord, Base  # noqa: E402
from app.storage import LocalVersionedStore, StorageBackend, sha256_hex  # noqa: E402

FILE_CATEGORIES = ("avatar", "attachment", "poster", "knowledge")

SEED_OBJECTS = [
    ("avatars/member-0001.png", "avatar"),
    ("avatars/member-0002.png", "avatar"),
    ("attachments/company-profile-a.pdf", "attachment"),
    ("attachments/company-profile-b.pdf", "attachment"),
    ("attachments/lease-agreement-2026.pdf", "attachment"),
    ("posters/event-autumn-networking.png", "poster"),
    ("posters/event-investor-night.png", "poster"),
    ("knowledge/sop-visitor-reception.md", "knowledge"),
    ("knowledge/sop-fire-drill.md", "knowledge"),
    ("knowledge/handbook-benefits.md", "knowledge"),
]


def make_payload(key: str) -> bytes:
    """Deterministic fictional payload per object key."""
    return f"fictional test payload for {key}\n".encode("utf-8") * 3


def seed_objects(session: Session, store: StorageBackend) -> list[AttachmentRecord]:
    """Create fictional objects + attachment records (idempotent per key)."""
    created = []
    for key, category in SEED_OBJECTS:
        data = make_payload(key)
        store.put(key, data)
        rec = session.query(AttachmentRecord).filter_by(object_key=key).one_or_none()
        if rec is None:
            rec = AttachmentRecord(
                object_key=key, file_category=category,
                sha256=sha256_hex(data), size_bytes=len(data),
            )
            session.add(rec)
        else:
            rec.sha256 = sha256_hex(data)
            rec.size_bytes = len(data)
        created.append(rec)
    session.commit()
    return created


def run_restore_drill(
    session: Session, store: StorageBackend, seed: int = 42, count: int = 20
) -> dict:
    """Randomly delete `count` test objects, restore from prior versions,
    verify restored sha256 == original sha256 from attachment_records."""
    # Expand to 20 test objects: cycle the seed set with suffixed keys.
    all_keys: list[tuple[str, str]] = list(SEED_OBJECTS)
    i = 0
    while len(all_keys) < count:
        base, category = SEED_OBJECTS[i % len(SEED_OBJECTS)]
        stem, dot, ext = base.rpartition(".")
        all_keys.append((f"{stem}-v{i}{dot}{ext}", category))
        i += 1

    rng = random.Random(seed)
    # Build a candidate pool twice the drill size so the rng.sample below is
    # a genuine random selection (not degenerate "everything").
    pool = list(all_keys)
    i = 0
    while len(pool) < 2 * count:
        base, category = SEED_OBJECTS[i % len(SEED_OBJECTS)]
        stem, dot, ext = base.rpartition(".")
        pool.append((f"{stem}-c{i}{dot}{ext}", category))
        i += 1
    chosen = rng.sample(pool, count)

    rows = []
    for key, category in chosen:
        data = make_payload(key)
        original_sha = sha256_hex(data)
        store.put(key, data)
        rec = session.query(AttachmentRecord).filter_by(object_key=key).one_or_none()
        if rec is None:
            rec = AttachmentRecord(
                object_key=key, file_category=category,
                sha256=original_sha, size_bytes=len(data),
            )
            session.add(rec)
            session.commit()

        store.delete(key)  # accidental deletion (delete marker; version retained)

        restored_version = None
        restored_sha = None
        status = "FAIL"
        note = ""
        try:
            restored_version = store.restore_previous_version(key)
            restored_sha = sha256_hex(store.get(key))
            db_sha = session.query(AttachmentRecord).filter_by(object_key=key).one().sha256
            if restored_sha == original_sha and restored_sha == db_sha:
                status = "RESTORED"
            else:
                note = "hash mismatch"
        except FileNotFoundError:
            note = "no prior version within lifecycle window"
        rows.append({
            "object_key": key,
            "category": category,
            "original_sha256": original_sha,
            "restored_sha256": restored_sha,
            "restored_version_id": restored_version,
            "status": status,
            "note": note,
        })

    restored_n = sum(1 for r in rows if r["status"] == "RESTORED")
    success_rate = restored_n / len(rows)
    report = {
        "drill": "object_restore",
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "seed": seed,
        "objects_deleted": len(rows),
        "restored": restored_n,
        "success_rate": success_rate,
        "pass": success_rate == 1.0,
        "rows": rows,
    }
    return report


def scan_orphans(session: Session, store: StorageBackend) -> dict:
    """Report-only orphan scan. Emits exactly two classes; deletes nothing."""
    store_keys = set(store.list_objects())
    db_keys = {k for (k,) in session.query(AttachmentRecord.object_key).all()}
    db_only = sorted(db_keys - store_keys)
    object_only = sorted(store_keys - db_keys)
    return {
        "drill": "orphan_scan",
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "scan_is_read_only": True,
        "deletions_performed": 0,
        "orphan_classes": {
            "db_only": db_only,      # database has a record, object missing
            "object_only": object_only,  # object exists, database has no record
        },
        "counts": {"db_only": len(db_only), "object_only": len(object_only)},
    }


def _bootstrap(session: Session, store: LocalVersionedStore) -> None:
    Base.metadata.create_all(session.bind)
    seed_objects(session, store)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="object restore drill + orphan scan")
    parser.add_argument("action", choices=["restore", "scan", "all"])
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--report", default=None, help="markdown report path")
    parser.add_argument("--json", dest="json_out", default=None, help="json output path")
    parser.add_argument("--database-url", default=config.DATABASE_URL)
    parser.add_argument("--storage-root", default=config.STORAGE_ROOT)
    args = parser.parse_args(argv)

    engine = create_engine(args.database_url, future=True)
    store = LocalVersionedStore(root=args.storage_root)
    exit_code = 0

    with Session(engine, future=True) as session:
        Base.metadata.create_all(engine)
        seed_objects(session, store)

        results = {}
        if args.action in ("restore", "all"):
            report = run_restore_drill(session, store, seed=args.seed)
            results["restore"] = report
            if not report["pass"]:
                exit_code = 3
            md = [
                "# Object restore drill report",
                "",
                f"- executed_at (UTC): {report['executed_at']}",
                f"- seed: {report['seed']}",
                f"- objects deleted: {report['objects_deleted']} / restored: {report['restored']} / success rate: {report['success_rate']:.0%}",
                "",
                "| object_key | category | original sha256 | restored sha256 | status | note |",
                "|---|---|---|---|---|---|",
            ]
            for r in report["rows"]:
                md.append(
                    f"| {r['object_key']} | {r['category']} | {r['original_sha256'][:16]}… "
                    f"| {(r['restored_sha256'] or '')[:16]}… | {r['status']} | {r['note']} |"
                )
            if args.report:
                open(args.report, "w", encoding="utf-8").write("\n".join(md) + "\n")
            print(f"restore: {report['restored']}/{report['objects_deleted']} "
                  f"success_rate={report['success_rate']:.0%} pass={report['pass']}")

        if args.action in ("scan", "all"):
            scan = scan_orphans(session, store)
            results["orphan_scan"] = scan
            out = json.dumps(scan, indent=2, ensure_ascii=False)
            if args.json_out:
                open(args.json_out, "w", encoding="utf-8").write(out + "\n")
            print(f"orphan scan (report-only): db_only={scan['counts']['db_only']} "
                  f"object_only={scan['counts']['object_only']} "
                  f"deletions_performed={scan['deletions_performed']}")

        if args.json_out and args.action == "all":
            pass  # json_out already holds scan output; restore uses --report

    return exit_code


if __name__ == "__main__":
    sys.exit(main())

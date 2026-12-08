from __future__ import annotations

import inspect
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402
from app.models import AttachmentRecord, Base  # noqa: E402
from app.storage import LocalVersionedStore, sha256_hex  # noqa: E402
from scripts.drill_object_restore import (  # noqa: E402
    run_restore_drill, scan_orphans, seed_objects, SEED_OBJECTS,
)


@pytest.fixture(scope="module")
def module_engine():
    engine = create_engine(config.DATABASE_URL, future=True)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture()
def clean_session(module_engine):
    with Session(module_engine, future=True) as s:
        # each test starts from an empty table so store tmp dirs and the
        # shared module-scoped database stay consistent (isolation)
        s.query(AttachmentRecord).delete()
        s.commit()
        yield s
        s.rollback()


@pytest.fixture()
def drill_store(tmp_path):
    return LocalVersionedStore(root=str(tmp_path / "objects"), retention_days=30)


def test_restore_20_matches_hashes(clean_session, drill_store):
    Base.metadata.create_all(clean_session.bind)
    seed_objects(clean_session, drill_store)
    report = run_restore_drill(clean_session, drill_store, seed=42, count=20)
    assert report["objects_deleted"] == 20
    assert report["restored"] == 20, "restore success rate must be 100% (20/20)"
    assert report["success_rate"] == 1.0 and report["pass"] is True
    for row in report["rows"]:
        assert row["status"] == "RESTORED"
        assert row["restored_sha256"] == row["original_sha256"]


def test_restore_report_rows_have_expected_fields(clean_session, drill_store):
    Base.metadata.create_all(clean_session.bind)
    seed_objects(clean_session, drill_store)
    report = run_restore_drill(clean_session, drill_store, seed=7, count=20)
    for row in report["rows"]:
        assert {"object_key", "category", "original_sha256", "restored_sha256",
                "restored_version_id", "status", "note"} <= set(row)


def test_orphan_scan_emits_exactly_two_classes(clean_session, drill_store):
    Base.metadata.create_all(clean_session.bind)
    seed_objects(clean_session, drill_store)
    # one orphan of each class
    clean_session.add(AttachmentRecord(object_key="db-only-orphan.txt",
                                       file_category="attachment",
                                       sha256=sha256_hex(b"x"), size_bytes=1))
    clean_session.commit()
    drill_store.put("object-only-orphan.bin", b"orphan")
    scan = scan_orphans(clean_session, drill_store)
    classes = scan["orphan_classes"]
    assert set(classes) == {"db_only", "object_only"}, "exactly two orphan classes"
    assert classes["db_only"] == ["db-only-orphan.txt"]
    assert classes["object_only"] == ["object-only-orphan.bin"]
    assert scan["deletions_performed"] == 0 and scan["scan_is_read_only"] is True


def test_no_delete_calls_in_scan_path():
    """Source-level guard: scan_orphans contains no deletion calls.

    Regex matches call shapes only (attribute calls and os/shutil helpers),
    so field names like deletions_performed do not false-positive.
    """
    import re
    src = inspect.getsource(scan_orphans)
    pattern = r"\.(delete|remove|unlink|rmtree)\s*\(|os\.remove|shutil\.|flushall|\.flush\s*\("
    assert re.search(pattern, src) is None, \
        "orphan scan path must not perform any deletion call"


def test_scan_is_read_only_against_store(clean_session, drill_store):
    Base.metadata.create_all(clean_session.bind)
    seed_objects(clean_session, drill_store)
    before = sorted(drill_store.list_objects())
    scan_orphans(clean_session, drill_store)
    assert sorted(drill_store.list_objects()) == before, \
        "orphan scan must not mutate the store"

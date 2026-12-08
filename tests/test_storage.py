from __future__ import annotations

import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402
from app.models import Base  # noqa: E402
from app.storage import LocalVersionedStore, sha256_hex  # noqa: E402


@pytest.fixture()
def pg_engine():
    engine = create_engine(config.DATABASE_URL, future=True)
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)


@pytest.fixture()
def session(pg_engine):
    with Session(pg_engine, future=True) as s:
        yield s


@pytest.fixture()
def store(tmp_path):
    return LocalVersionedStore(root=str(tmp_path / "objects"), retention_days=30)


def test_versioning_and_lifecycle(store):
    key = "avatars/member-0001.png"
    v1 = store.put(key, b"version one")
    v2 = store.put(key, b"version two")
    assert store.get(key) == b"version two"
    assert store.get(key, version_id=v1) == b"version one"
    versions = store.list_versions(key)
    assert {v.version_id for v in versions} == {v1, v2}
    store.delete(key)
    # delete marker: live get fails but prior versions remain retrievable
    with pytest.raises(FileNotFoundError):
        store.get(key)
    assert store.get(key, version_id=v1) == b"version one"


def test_restore_previous_version_recovers_deleted_object(store):
    key = "attachments/lease-agreement-2026.pdf"
    data = b"restorable payload"
    store.put(key, data)
    store.delete(key)
    new_vid = store.restore_previous_version(key)
    assert store.get(key) == data
    assert sha256_hex(store.get(key)) == sha256_hex(data)
    assert new_vid in {v.version_id for v in store.list_versions(key)}


def test_out_of_lifecycle_restore_fails(tmp_path):
    store = LocalVersionedStore(root=str(tmp_path / "objects"), retention_days=30)
    key = "posters/event-investor-night.png"
    store.put(key, b"old payload")
    # Backdate the only version beyond the 30-day lifecycle window.
    idx = store._read_index(key)
    from datetime import datetime, timedelta, timezone
    old = (datetime.now(timezone.utc) - timedelta(days=31)).isoformat()
    for row in idx:
        row["created_at"] = old
    store._write_index(key, idx)
    store.delete(key)
    with pytest.raises(FileNotFoundError):
        store.restore_previous_version(key)


def test_business_table_has_all_convention_columns(pg_engine):
    from sqlalchemy import inspect
    cols = {c["name"] for c in inspect(pg_engine).get_columns("attachment_records")}
    assert {"id", "org_id", "site_id", "created_at", "created_by",
            "updated_at", "deleted_at"} <= cols

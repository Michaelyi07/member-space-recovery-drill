"""Object storage with versioning and a 30-day lifecycle.

StorageBackend is the production integration point: a versioned S3-compatible
endpoint can be plugged in via environment variables (see README). The
LocalVersionedStore keeps every version on disk so that an accidentally deleted
object is recoverable within the lifecycle retention window (30 days).
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass
class ObjectVersion:
    version_id: str
    key: str
    sha256: str
    size_bytes: int
    created_at: datetime  # UTC
    is_delete_marker: bool = False

    def within_lifecycle(self, now: datetime, retention_days: int) -> bool:
        return (now - self.created_at) <= timedelta(days=retention_days)


class StorageBackend:
    """Protocol for versioned object stores (S3-compatible stub included)."""

    def put(self, key: str, data: bytes) -> str:  # returns version_id
        raise NotImplementedError

    def get(self, key: str, version_id: str | None = None) -> bytes:
        raise NotImplementedError

    def delete(self, key: str) -> None:  # adds a delete marker; versions are retained
        raise NotImplementedError

    def list_objects(self) -> list[str]:
        raise NotImplementedError

    def list_versions(self, key: str) -> list[ObjectVersion]:
        raise NotImplementedError


class LocalVersionedStore(StorageBackend):
    """Disk-backed versioned store.

    Layout: <root>/<key-hash>/versions.json (index), <key-hash>/<vid>.bin
    (blobs), <key-hash>/key.txt (readable key pointer).
    """

    def __init__(self, root: str | None = None, retention_days: int | None = None):
        self.root = Path(root or config.STORAGE_ROOT)
        self.retention_days = retention_days or config.LIFECYCLE_RETENTION_DAYS
        self.root.mkdir(parents=True, exist_ok=True)

    def _dir(self, key: str) -> Path:
        d = self.root / hashlib.sha256(key.encode("utf-8")).hexdigest()
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _read_index(self, key: str) -> list[dict]:
        p = self._dir(key) / "versions.json"
        if not p.exists():
            return []
        return json.loads(p.read_text(encoding="utf-8"))

    def _write_index(self, key: str, rows: list[dict]) -> None:
        (self._dir(key) / "versions.json").write_text(
            json.dumps(rows, indent=1), encoding="utf-8"
        )

    def put(self, key: str, data: bytes) -> str:
        vid = uuid.uuid4().hex
        (self._dir(key) / f"{vid}.bin").write_bytes(data)
        (self._dir(key) / "key.txt").write_text(key, encoding="utf-8")
        rows = self._read_index(key)
        rows.append({
            "version_id": vid,
            "sha256": sha256_hex(data),
            "size_bytes": len(data),
            "created_at": datetime.now(timezone.utc).isoformat(),
            "is_delete_marker": False,
        })
        self._write_index(key, rows)
        return vid

    def delete(self, key: str) -> None:
        rows = self._read_index(key)
        rows.append({
            "version_id": uuid.uuid4().hex,
            "sha256": "",
            "size_bytes": 0,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "is_delete_marker": True,
        })
        self._write_index(key, rows)

    def list_versions(self, key: str) -> list[ObjectVersion]:
        return [
            ObjectVersion(
                version_id=r["version_id"], key=key, sha256=r["sha256"],
                size_bytes=r["size_bytes"],
                created_at=datetime.fromisoformat(r["created_at"]),
                is_delete_marker=r["is_delete_marker"],
            )
            for r in self._read_index(key)
        ]

    def list_objects(self) -> list[str]:
        """Live objects only: the newest index entry must not be a delete marker."""
        keys: list[str] = []
        for d in self.root.iterdir():
            ptr = d / "key.txt"
            if not (d.is_dir() and ptr.exists()):
                continue
            key = ptr.read_text(encoding="utf-8")
            idx = d / "versions.json"
            rows = json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else []
            if rows and rows[-1].get("is_delete_marker"):
                continue
            keys.append(key)
        return sorted(keys)

    def get(self, key: str, version_id: str | None = None) -> bytes:
        rows = self._read_index(key)
        if version_id is None:
            # S3 versioning semantics: after a delete marker, plain GET fails.
            if not rows or rows[-1].get("is_delete_marker"):
                raise FileNotFoundError(key)
            version_id = rows[-1]["version_id"]
        return (self._dir(key) / f"{version_id}.bin").read_bytes()

    def live_versions(self, key: str, now: datetime | None = None) -> list[ObjectVersion]:
        """Non-deleted versions that are still inside the lifecycle window."""
        now = now or datetime.now(timezone.utc)
        out = []
        for v in self.list_versions(key):
            if v.is_delete_marker:
                continue
            if v.within_lifecycle(now, self.retention_days):
                out.append(v)
        return out

    def restore_previous_version(self, key: str) -> str:
        """Recover an accidentally deleted object from its prior version.

        Re-puts the latest in-lifecycle version's bytes as a new live version.
        Returns the new version_id. Raises FileNotFoundError when no prior
        version exists within the lifecycle window.
        """
        rows = self.live_versions(key)
        if not rows:
            raise FileNotFoundError(key)
        data = self.get(key, rows[-1].version_id)
        return self.put(key, data)


class S3VersionedBackend(StorageBackend):
    """Integration stub for a versioned S3-compatible endpoint.

    Credentials and endpoint come exclusively from environment variables
    (OBJECT_STORE_ENDPOINT / OBJECT_STORE_ACCESS_KEY / OBJECT_STORE_SECRET_KEY).
    This ticket uses the local backend; production wiring is documented in the
    README integration-points section.
    """

    def __init__(self) -> None:
        if not config.OBJECT_STORE_ENDPOINT:
            raise RuntimeError(
                "OBJECT_STORE_ENDPOINT is not set; S3 backend is a stub in this ticket"
            )

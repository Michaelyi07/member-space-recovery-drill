"""Environment-only configuration. Secrets and endpoints come from env vars."""
from __future__ import annotations

import os


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


DATABASE_URL = _env("DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:5433/drill2954")
REDIS_URL = _env("REDIS_URL", "redis://127.0.0.1:6379/0")
STORAGE_BACKEND = _env("STORAGE_BACKEND", "local")
STORAGE_ROOT = _env("STORAGE_ROOT", "./data/objects")
# S3-compatible endpoint stub (production integration point; see README).
OBJECT_STORE_ENDPOINT = _env("OBJECT_STORE_ENDPOINT", "")
OBJECT_STORE_ACCESS_KEY = _env("OBJECT_STORE_ACCESS_KEY", "")
OBJECT_STORE_SECRET_KEY = _env("OBJECT_STORE_SECRET_KEY", "")
LIFECYCLE_RETENTION_DAYS = int(_env("LIFECYCLE_RETENTION_DAYS", "30"))

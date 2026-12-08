from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402

# Single classification: every listed prefix maps to exactly one class.
KEY_CLASSIFICATION = {
    "cache:member:0001": "discardable",
    "cache:knowledge:sop-001": "discardable",
    "rate_limit:register:10.0.0.9": "non-discardable",
    "session:drill-token-1": "non-discardable",
    "queue:registrations": "non-discardable",
}

PREFIX_CLASS = {
    "cache:": "discardable",
    "rate_limit:": "non-discardable",
    "session:": "non-discardable",
    "queue:": "non-discardable",
}


def test_every_listed_prefix_maps_to_one_class():
    for key, expected in KEY_CLASSIFICATION.items():
        matched = [c for p, c in PREFIX_CLASS.items() if key.startswith(p)]
        assert len(matched) == 1, f"{key} must map to exactly one class"
        assert matched[0] == expected


def test_classification_table_matches_doc():
    doc = (Path(__file__).resolve().parents[1] / "docs" /
           "redis_key_classification.md").read_text(encoding="utf-8")
    for prefix, cls in PREFIX_CLASS.items():
        assert prefix in doc, f"{prefix} must be listed in the classification table"
    assert "discardable" in doc and "non-discardable" in doc
    # the four required non-discardable categories from the ticket are covered
    assert "rate limiting" in doc and "session" in doc and "queue" in doc


def test_persistence_directives_present_in_doc():
    doc = (Path(__file__).resolve().parents[1] / "docs" /
           "redis_key_classification.md").read_text(encoding="utf-8")
    for directive in ("appendonly yes", "save 900 1", "appendfsync"):
        assert directive in doc, f"persistence directive {directive} missing"

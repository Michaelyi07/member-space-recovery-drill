from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DOC = (Path(__file__).resolve().parents[1] / "docs" / "annual_drill_plan.md")

REQUIRED_ITEMS_PER_QUARTER = (
    "database recovery drill", "application rollback drill", "file recovery drill",
)


def _rows() -> list[list[str]]:
    rows = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        if line.startswith("|") and not line.startswith("| Quarter"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 6 and not set(cells[0]) <= {"-", " ", "Q"}:
                rows.append(cells)
    return rows


def test_four_quarters_present():
    rows = _rows()
    quarters = {r[0] for r in rows}
    assert quarters == {"Q1", "Q2", "Q3", "Q4"}, f"got {quarters}"


def test_every_quarter_has_required_drills():
    rows = _rows()
    body = DOC.read_text(encoding="utf-8").lower()
    for q in ("Q1", "Q2", "Q3", "Q4"):
        q_rows = [r for r in rows if r[0] == q]
        items = " ".join(r[1].lower() for r in q_rows)
        for required in REQUIRED_ITEMS_PER_QUARTER:
            assert required in items, f"{q} missing {required}"
    # security tabletop twice a year
    tabletops = [r for r in rows if "tabletop" in r[1].lower()]
    assert {r[0] for r in tabletops} == {"Q2", "Q4"}


def test_every_row_has_roles_scenario_criterion_archive():
    rows = _rows()
    assert rows, "plan table must not be empty"
    for r in rows:
        quarter, item, roles, scenario, criterion, archive = r[:6]
        assert quarter and item and roles and scenario and criterion and archive
        # roles use role codes, never personal names
        assert re.search(r"\b(OPS|DBA|APP|SEC|BIZ|MGR)\b", roles), \
            f"roles must use role codes in row {quarter}/{item}"
        assert "ops-wiki/drill-records/" in archive, \
            f"archive location missing in row {quarter}/{item}"


def test_no_personal_names():
    """No personal names: role codes only (AC 4 boundary)."""
    text = DOC.read_text(encoding="utf-8")
    assert not re.search(r"\b(Mr\.|Ms\.|Dr\.)\s+[A-Z][a-z]+", text)


def test_pass_criteria_mention_platform_standards():
    body = DOC.read_text(encoding="utf-8").lower()
    assert "success rate 100%" in body
    assert "within 5 minutes" in body

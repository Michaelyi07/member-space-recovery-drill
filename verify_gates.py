# -*- coding: utf-8 -*-
"""verify_gates.py — per-AC verification gates (pytest-subset mode).

Runs a focused pytest subset per acceptance criterion and reports the real
pytest summary line; exit 0 only when every gate passes.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PY = sys.executable
REPO_ROOT = Path(__file__).resolve().parent

AC1 = ("AC1: 20 deleted test objects fully restored, restored file hashes match originals (report attached)", [
    "tests/test_drill_object_restore.py::test_restore_20_matches_hashes",
    "tests/test_drill_object_restore.py::test_restore_report_rows_have_expected_fields",
    "tests/test_storage.py::test_restore_previous_version_recovers_deleted_object",
    "tests/test_storage.py::test_versioning_and_lifecycle",
])
AC2 = ("AC2: orphan scan outputs two orphan classes without any deletions (no deletion calls, with test coverage)", [
    "tests/test_drill_object_restore.py::test_orphan_scan_emits_exactly_two_classes",
    "tests/test_drill_object_restore.py::test_no_delete_calls_in_scan_path",
    "tests/test_drill_object_restore.py::test_scan_is_read_only_against_store",
])
AC3 = ("AC3: Redis key classification table separates discardable/non-discardable; flush drill recovers core interfaces within 5 minutes", [
    "tests/test_redis_keys.py::test_every_listed_prefix_maps_to_one_class",
    "tests/test_redis_keys.py::test_classification_table_matches_doc",
    "tests/test_redis_keys.py::test_persistence_directives_present_in_doc",
    "tests/test_redis_flush.py::test_flush_recovery_within_5min",
    "tests/test_redis_flush.py::test_cache_rebuild_happens_after_flush",
    "tests/test_redis_flush.py::test_session_loss_requires_relogin",
])
AC4 = ("AC4: annual drill plan lists items, roles, pass criteria for all four quarters", [
    "tests/test_annual_plan.py::test_four_quarters_present",
    "tests/test_annual_plan.py::test_every_quarter_has_required_drills",
    "tests/test_annual_plan.py::test_every_row_has_roles_scenario_criterion_archive",
    "tests/test_annual_plan.py::test_no_personal_names",
    "tests/test_annual_plan.py::test_pass_criteria_mention_platform_standards",
])


def main() -> None:
    ok_all = True
    for name, tests in [AC1, AC2, AC3, AC4]:
        nodeids = [str(REPO_ROOT / t) for t in tests]
        r = subprocess.run(
            [PY, "-m", "pytest", "-q", "--tb=short",
             "--rootdir", str(REPO_ROOT),
             "-c", str(REPO_ROOT / "pytest.ini"),
             *nodeids],
            capture_output=True, text=True)
        lines = (r.stdout or "").strip().splitlines()
        summary = lines[-1] if lines else "(no output)"
        ok = r.returncode == 0
        ok_all = ok_all and ok
        print(f"[{'PASS' if ok else 'FAIL'}] {name}\n       {summary}")
    print("=" * 60)
    print("ALL GATES:", "PASS" if ok_all else "FAIL")
    sys.exit(0 if ok_all else 1)


if __name__ == "__main__":
    main()

# -*- coding: utf-8 -*-
"""Per-acceptance-criterion verification gates (real PG16, focused pytest subsets)."""
from __future__ import annotations

import subprocess
import sys

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

PY = sys.executable
GATES = [
    ("AC1 20-pair matrix: 5 legal + 15 illegal 409", ["tests/test_matrix.py::test_matrix_all_20_pairs"]),
    ("AC2 accept -> one registration + learning record, idempotent", ["tests/test_review.py::test_t4_accept_side_effects_idempotent_and_failure_tolerant",
                                                                     "tests/test_review.py::test_t4b_activity_failure_does_not_fail_decision"]),
    ("AC3 reject notice excludes reason + audit row", ["tests/test_review.py::test_t5_reject_notice_no_reason_and_audit",
                                                       "tests/test_review.py::test_t5b_notify_failure_does_not_fail_decision"]),
    ("AC4 no score/rank in response schema", ["tests/test_review.py::test_t6_no_score_no_rank_in_any_response_schema"]),
    ("422 before 409 + detail digests", ["tests/test_review.py::test_t2_field_validation_422_before_409",
                                         "tests/test_review.py::test_t3_detail_answers_signed_urls_and_digests"]),
    ("Schema verbatim + list filters", ["tests/test_review.py::test_t0_schema_verbatim_fields",
                                        "tests/test_review.py::test_t7_list_filters_pagination_inclusive_dates"]),
]


def main() -> None:
    ok_all = True
    for name, nodeids in GATES:
        r = subprocess.run([PY, "-m", "pytest", "-q", "--tb=short", *nodeids],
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

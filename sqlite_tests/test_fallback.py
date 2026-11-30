"""Offline reproducibility tests — expect hardcoded order text, shared rules."""
from __future__ import annotations

from sqlite_fallback import SQLiteReviewStore

LEGAL = [
    ("submitted", "start_screening", "screening", {}),
    ("screening", "to_interview", "interview", {"interview_time": "t", "interview_form": "online"}),
    ("interview", "accept", "accepted", {}),
    ("screening", "reject", "rejected", {"internal_reason": "materials incomplete"}),
    ("interview", "reject", "rejected", {"internal_reason": "not fit"}),
]


def test_sq1_legal_edges_and_audit():
    for fr, action, to, extra in LEGAL:
        s = SQLiteReviewStore()
        aid = s.add_application("Fictional Applicant")
        s.conn.execute("UPDATE application SET status=? WHERE id=?", (fr, aid))
        r = s.decide(aid, action, extra)
        assert r["status_code"] == 200 and r["status"] == to
        rows = s.audit_rows(aid)
        assert len(rows) == 1 and rows[0]["from_status"] == fr and rows[0]["to_status"] == to


def test_sq2_illegal_pairs_409():
    legal = {(f, a) for f, a, _, _ in LEGAL}
    for status in ("submitted", "screening", "interview", "accepted", "rejected"):
        for action in ("start_screening", "to_interview", "accept", "reject"):
            if (status, action) in legal:
                continue
            s = SQLiteReviewStore()
            aid = s.add_application("Fictional Applicant")
            s.conn.execute("UPDATE application SET status=? WHERE id=?", (status, aid))
            body = {"interview_time": "t", "interview_form": "f"} if action == "to_interview" else (
                {"internal_reason": "r"} if action == "reject" else {})
            r = s.decide(aid, action, body)
            assert r["status_code"] == 409 and status in r["detail"]


def test_sq3_422_fields_and_reason_redaction():
    s = SQLiteReviewStore()
    aid = s.add_application("Fictional Applicant")
    missing = s.decide(aid, "to_interview", {})
    assert missing["status_code"] == 422 and "interview_time" in missing["detail"]
    # move to screening first (reject is legal only from screening/interview)
    assert s.decide(aid, "start_screening", {})["status_code"] == 200
    r = s.decide(aid, "reject", {"internal_reason": "SECRET-INTERNAL-REASON-42"})
    assert r["status_code"] == 200
    assert "SECRET-INTERNAL-REASON-42" not in r["notice"]
    assert all("SECRET-INTERNAL-REASON-42" not in row["copy"] for row in s.audit_rows(aid))

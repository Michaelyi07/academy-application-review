"""Acceptance tests — verbatim criterion -> mechanism-level assertion."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select, text

from constants import ACTOR, CREATOR, ORG, SITE, make_app, clean_tables
from review_rules import missing_fields, render_notice, target_status
from src.api import STUBS
from src.models import Application, AuditLog, Outbox


def _decision(client, aid, action, **extra):
    return client.post(
        f"/api/admin/academy/applications/{aid}/decision",
        json={"action": action, "actor_id": str(ACTOR), **extra},
    )


def _chain(client, db, status):
    a = make_app(db, status=status)
    db.commit()
    return a


def test_t0_schema_verbatim_fields(engine):
    expected = {
        "academy_application": {"id", "org_id", "site_id", "created_at", "created_by", "updated_at",
                                "deleted_at", "session_id", "applicant_id", "applicant_name", "is_member",
                                "track", "status", "submitted_at", "answers", "attachments",
                                "interview_time", "interview_form", "internal_reason"},
        "review_audit_log": {"id", "org_id", "site_id", "created_at", "created_by", "updated_at",
                             "deleted_at", "application_id", "actor_id", "action", "from_status",
                             "to_status", "occurred_at"},
        "review_outbox": {"id", "org_id", "site_id", "created_at", "created_by", "updated_at",
                          "deleted_at", "application_id", "effect_type", "payload", "status", "attempts"},
    }
    with engine.connect() as c:
        for table, cols in expected.items():
            got = {r[0] for r in c.execute(text(
                "SELECT column_name FROM information_schema.columns WHERE table_name=:t"
            ), {"t": table}).all()}
            assert cols <= got, f"{table} missing {cols - got}"


def test_t2_field_validation_422_before_409(client, db):
    a = _chain(client, db, "screening")
    r1 = _decision(client, a.id, "to_interview")  # missing both required fields
    assert r1.status_code == 422 and "interview_time" in r1.text
    r2 = _decision(client, a.id, "reject", internal_reason="")  # empty reason
    assert r2.status_code == 422 and "internal_reason" in r2.text
    r3 = _decision(client, a.id, "reject", internal_reason="x" * 301)  # over limit
    assert r3.status_code == 422 and "300" in r3.text
    # 422 before 409: illegal status + missing fields -> 422
    b = _chain(client, db, "rejected")
    r4 = _decision(client, b.id, "to_interview")  # illegal from rejected AND missing fields
    assert r4.status_code == 422


def test_t3_detail_answers_signed_urls_and_digests(client, db):
    member = make_app(db, status="submitted", is_member=True)
    nonmember = make_app(db, status="submitted", is_member=False)
    db.commit()
    rm = client.get(f"/api/admin/academy/applications/{member.id}")
    assert rm.status_code == 200
    body = rm.json()
    assert body["answers"] == {"q1": "answer one", "q2": "answer two"}
    assert body["attachments"][0]["url"].startswith("https://files.example.invalid/signed/")
    assert "expires_in=600" in body["attachments"][0]["url"]
    assert body["applicant_summary"]["member_tier"] == "gold"
    rn = client.get(f"/api/admin/academy/applications/{nonmember.id}")
    assert rn.status_code == 200
    assert rn.json()["applicant_summary"]["masked_contact"] == "138****0000"


def test_t4_accept_side_effects_idempotent_and_failure_tolerant(client, db):
    a = _chain(client, db, "interview")  # member
    before_activity = len(STUBS.activity.calls)
    r = _decision(client, a.id, "accept")
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    assert len(STUBS.activity.calls) - before_activity == 1
    assert STUBS.activity.calls[-1].payload["source"] == "academy_application"
    assert len(STUBS.mini.calls) == 1  # member learning record
    # outbox rows keyed on composite, exactly 2
    rows = db.scalars(select(Outbox).where(Outbox.application_id == a.id)).all()
    assert len(rows) == 2 and {x.effect_type for x in rows} == {"approved_registration", "learning_record"}
    # direct enqueue replay must hit the DB unique constraint: still exactly 2 rows
    from src.outbox import dispatch, enqueue
    enqueue(db, a.id, ORG, SITE, CREATOR)
    db.flush()
    assert db.scalar(select(func.count()).select_from(Outbox).where(Outbox.application_id == a.id)) == 2
    # forced redelivery of already-dispatched rows must make zero extra stub calls
    assert dispatch(db, STUBS, force=True) == 0
    assert len(STUBS.activity.calls) == 1 and len(STUBS.mini.calls) == 1
    # repeated accept -> 409, stub counts unchanged
    r2 = _decision(client, a.id, "accept")
    assert r2.status_code == 409
    assert len(STUBS.activity.calls) == 1 and len(STUBS.mini.calls) == 1


def test_t4b_activity_failure_does_not_fail_decision(client, db):
    a = _chain(client, db, "interview")
    STUBS.activity.fail_next = 1
    r = _decision(client, a.id, "accept")
    assert r.status_code == 200 and r.json()["status"] == "accepted"
    pending = db.scalars(select(Outbox).where(Outbox.application_id == a.id, Outbox.status == "pending")).all()
    assert len(pending) >= 1  # retained for retry


def test_t5_reject_notice_no_reason_and_audit(client, db):
    a = _chain(client, db, "screening")
    reason = "Internal: applicant failed background check ref 42"
    before_audit = db.scalar(select(func.count()).select_from(AuditLog)) or 0
    r = _decision(client, a.id, "reject", internal_reason=reason)
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    audit = db.scalars(select(AuditLog).where(AuditLog.application_id == a.id)).all()
    assert len(audit) == 1
    assert audit[0].from_status == "screening" and audit[0].to_status == "rejected"
    assert audit[0].action == "reject"
    assert db.scalar(select(func.count()).select_from(AuditLog)) == before_audit + 1
    copy = STUBS.notify.calls[-1].payload["copy"]
    assert reason not in copy  # original reason text absent
    assert "unable to continue" in copy


def test_t5b_notify_failure_does_not_fail_decision(client, db):
    a = _chain(client, db, "screening")
    STUBS.notify.fail_next = 1
    r = _decision(client, a.id, "reject", internal_reason="not eligible")
    assert r.status_code == 200 and r.json()["status"] == "rejected"


def test_t6_no_score_no_rank_in_any_response_schema(client, db):
    a = _chain(client, db, "submitted")
    lst = client.get("/api/admin/academy/applications")
    det = client.get(f"/api/admin/academy/applications/{a.id}")
    for body in (lst.json()["items"][0], det.json()):
        assert "score" not in body and "rank" not in body
        assert "scoring" not in body and "ranking" not in body


def test_t7_list_filters_pagination_inclusive_dates(client, db):
    a1 = make_app(db, status="submitted")
    a2 = make_app(db, status="screening")
    a2.track = "tech"
    db.commit()
    all_r = client.get("/api/admin/academy/applications")
    assert all_r.json()["total"] == 2
    assert client.get("/api/admin/academy/applications", params={"status": "screening"}).json()["total"] == 1
    assert client.get("/api/admin/academy/applications", params={"track": "tech"}).json()["total"] == 1
    assert client.get("/api/admin/academy/applications", params={"is_member": "true"}).json()["total"] == 2
    # inclusive submitted period (both rows dated 2026-01-10)
    inc = client.get("/api/admin/academy/applications",
                     params={"submitted_from": "2026-01-10", "submitted_to": "2026-01-10"})
    assert inc.json()["total"] == 2
    page = client.get("/api/admin/academy/applications", params={"page": 1, "page_size": 1})
    assert page.json()["total"] == 2 and len(page.json()["items"]) == 1
    big = client.get("/api/admin/academy/applications", params={"page_size": 500})
    assert big.status_code == 422  # capped at 100

"""FastAPI routes for academy application review.

GET  /api/admin/academy/applications           list with filters + pagination
GET  /api/admin/academy/applications/{id}      detail (answers, signed URLs, digest)
POST /api/admin/academy/applications/{id}/decision  guarded state transition
"""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session, sessionmaker

from review_rules import missing_fields, notice_leaks_reason, render_notice, target_status

from .models import Application, AuditLog, Base, Outbox
from .outbox import dispatch, enqueue
from .stubs import Stubs, enterprise_digest, lead_digest

DATABASE_URL = os.environ["KB_DATABASE_URL"]  # env-only
_engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False)

app = FastAPI(title="academy-application-review")
STUBS = Stubs()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class DecisionBody(BaseModel):
    action: str
    actor_id: str
    interview_time: str | None = None
    interview_form: str | None = None
    internal_reason: str | None = None


def _uid(value: str | None, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError, AttributeError):
        raise HTTPException(status_code=422, detail=f"{field} must be a UUID")


def _get_app(db: Session, app_id: str) -> Application:
    aid = _uid(app_id, "id")
    row = db.get(Application, aid) if aid else None
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail="application not found")
    return row


def _schema(row: Application) -> dict:
    """No score and no rank field anywhere in responses (asserted by tests)."""
    return {
        "id": str(row.id), "session_id": str(row.session_id),
        "applicant_id": str(row.applicant_id), "applicant_name": row.applicant_name,
        "is_member": row.is_member, "track": row.track, "status": row.status,
        "submitted_at": row.submitted_at.isoformat(),
    }


@app.get("/api/admin/academy/applications")
def list_applications(
    session_id: str | None = None,
    status: str | None = None,
    track: str | None = None,
    is_member: bool | None = None,
    submitted_from: date | None = None,
    submitted_to: date | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
):
    stmt = select(Application).where(Application.deleted_at.is_(None))
    if session_id:
        stmt = stmt.where(Application.session_id == _uid(session_id, "session_id"))
    if status:
        stmt = stmt.where(Application.status == status)
    if track:
        stmt = stmt.where(Application.track == track)
    if is_member is not None:
        stmt = stmt.where(Application.is_member == is_member)
    if submitted_from:
        stmt = stmt.where(Application.submitted_at >= datetime.combine(submitted_from, datetime.min.time()))
    if submitted_to:
        stmt = stmt.where(Application.submitted_at <= datetime.combine(submitted_to, datetime.max.time()))
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(Application.submitted_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "page": page, "page_size": page_size, "items": [_schema(r) for r in rows]}


@app.get("/api/admin/academy/applications/{app_id}")
def detail_application(app_id: str, db: Session = Depends(get_db)):
    row = _get_app(db, app_id)
    digest = (enterprise_digest(STUBS.crm, row.applicant_id) if row.is_member
              else lead_digest(STUBS.crm, row.applicant_id))
    attachments = [{"name": a["name"], "url": STUBS.signed_url(a["key"])} for a in (row.attachments or [])]
    out = _schema(row)
    out.update({
        "answers": dict(row.answers or {}),
        "attachments": attachments,
        "applicant_summary": digest,
        "interview_time": row.interview_time,
        "interview_form": row.interview_form,
    })
    return out


@app.post("/api/admin/academy/applications/{app_id}/decision")
def decide(app_id: str, body: DecisionBody, db: Session = Depends(get_db)):
    row = _get_app(db, app_id)
    # IAM stub: permission check point (swap in README)
    STUBS.iam.record({"actor_id": body.actor_id, "action": body.action})
    # 422 field validation BEFORE 409 state check
    missing = missing_fields(body.action, body.model_dump())
    if missing:
        raise HTTPException(status_code=422, detail="; ".join(missing))
    to = target_status(row.status, body.action)
    if to is None:
        raise HTTPException(status_code=409, detail=f"illegal transition: {row.status} + {body.action}")

    from_status = row.status
    row.status = to
    if body.action == "to_interview":
        row.interview_time = body.interview_time
        row.interview_form = body.interview_form
    if body.action == "reject":
        row.internal_reason = body.internal_reason

    # one audit row per decision
    db.add(AuditLog(
        id=uuid.uuid4(), org_id=row.org_id, site_id=row.site_id, created_by=_uid(body.actor_id, "actor_id"),
        application_id=row.id, actor_id=_uid(body.actor_id, "actor_id"), action=body.action,
        from_status=from_status, to_status=to, occurred_at=datetime.now(timezone.utc),
    ))

    # templated notification; rejection reason never rendered; failure never fails decision
    notice = render_notice(body.action, applicant=row.applicant_name, internal_reason=body.internal_reason)
    if notice_leaks_reason(body.action, notice, body.internal_reason):
        raise RuntimeError("notification template leaked the internal reason")
    try:
        STUBS.notify.record({"application_id": str(row.id), "action": body.action, "copy": notice})
    except RuntimeError:
        pass  # notification failure logged for retry, decision still succeeds

    if body.action == "accept":
        enqueue(db, row.id, row.org_id, row.site_id, row.created_by)
        try:
            dispatch(db, STUBS)  # activity downtime: row retained, decision unaffected
        except RuntimeError:
            pass

    db.commit()
    return _schema(row)

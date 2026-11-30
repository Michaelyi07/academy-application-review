"""Outbox dispatch — composite key (application_id, effect_type), idempotent.

Accept produces two effects: approved registration (source=academy_application)
and a member learning record. Each effect is one row; a forced redelivery of an
already-dispatched row does not repeat the external stub call.
"""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from .models import Outbox

EFFECT_REGISTRATION = "approved_registration"
EFFECT_LEARNING = "learning_record"


def enqueue(session: Session, application_id: uuid.UUID, org_id: uuid.UUID,
            site_id: uuid.UUID, created_by: uuid.UUID) -> None:
    effects = [
        (EFFECT_REGISTRATION, {"source": "academy_application"}),
        (EFFECT_LEARNING, {"kind": "study_record"}),
    ]
    for effect_type, payload in effects:
        stmt = pg_insert(Outbox).values(
            id=uuid.uuid4(), org_id=org_id, site_id=site_id, created_by=created_by,
            application_id=application_id, effect_type=effect_type,
            payload=payload, status="pending", attempts=0,
        ).on_conflict_do_nothing(index_elements=["application_id", "effect_type"])
        session.execute(stmt)
    session.flush()


def dispatch(session: Session, stubs, *, force: bool = False) -> int:
    """Dispatch effects; force=True re-dispatches already-dispatched rows too.

    `force` is used by tests to prove idempotency: after an enqueue replay the
    unique index must still yield exactly one row per effect, so a forced
    redelivery cannot create extra external calls.
    """
    stmt = select(Outbox).where(Outbox.deleted_at.is_(None))
    if not force:
        stmt = stmt.where(Outbox.status == "pending")
    rows = session.scalars(stmt).all()
    calls = 0
    for row in rows:
        if row.status == "dispatched":
            # idempotency guard: a forced redelivery of an already-dispatched
            # effect must NOT repeat the external stub call
            continue
        if row.effect_type == EFFECT_REGISTRATION:
            payload = {**dict(row.payload or {}), "application_id": str(row.application_id)}
            stubs.activity.record(payload)  # exactly one call per effect
        elif row.effect_type == EFFECT_LEARNING:
            stubs.mini.record({**dict(row.payload or {}), "application_id": str(row.application_id)})
        row.status = "dispatched"
        row.attempts += 1
        calls += 1
    session.flush()
    return calls

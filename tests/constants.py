import uuid
from datetime import datetime, timezone

ORG = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
SITE = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
CREATOR = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
SESSION = uuid.UUID("10000000-0000-4000-8000-000000000001")
ACTOR = uuid.UUID("20000000-0000-4000-8000-000000000001")
SUBMITTED = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)


def make_app(db, status="submitted", is_member=True):
    from src.models import Application

    a = Application(
        id=uuid.uuid4(), org_id=ORG, site_id=SITE, created_by=CREATOR,
        session_id=SESSION, applicant_id=uuid.uuid4(), applicant_name="Fictional Applicant",
        is_member=is_member, track="general", status=status, submitted_at=SUBMITTED,
        answers={"q1": "answer one", "q2": "answer two"},
        attachments=[{"key": "file-A", "name": "proof.pdf"}],
    )
    db.add(a)
    db.flush()
    return a


def clean_tables(engine):
    from sqlalchemy import text
    with engine.begin() as c:
        for t in ("review_outbox", "review_audit_log", "academy_application"):
            c.execute(text(f"TRUNCATE TABLE {t} CASCADE"))

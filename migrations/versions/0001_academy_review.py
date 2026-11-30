"""create academy_application, review_audit_log, review_outbox

Revision ID: 0001_academy_review
Revises:
Create Date: 2026-11-30
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0001_academy_review"
down_revision = None
branch_labels = None
depends_on = None


def _biz():
    return [
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_by", UUID(as_uuid=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "academy_application",
        *_biz(),
        sa.Column("session_id", UUID(as_uuid=True), nullable=False),
        sa.Column("applicant_id", UUID(as_uuid=True), nullable=False),
        sa.Column("applicant_name", sa.String(128), nullable=False),
        sa.Column("is_member", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("track", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="submitted"),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answers", JSONB, nullable=False, server_default="{}"),
        sa.Column("attachments", JSONB, nullable=False, server_default="[]"),
        sa.Column("interview_time", sa.String(64), nullable=True),
        sa.Column("interview_form", sa.String(64), nullable=True),
        sa.Column("internal_reason", sa.Text, nullable=True),
    )
    op.create_index("ix_academy_application_session_id", "academy_application", ["session_id"])
    op.create_index("ix_academy_application_status", "academy_application", ["status"])
    op.create_index("ix_app_session_status_track", "academy_application", ["session_id", "status", "track"])
    for col in ("org_id", "site_id"):
        op.create_index(f"ix_academy_application_{col}", "academy_application", [col])

    op.create_table(
        "review_audit_log",
        *_biz(),
        sa.Column("application_id", UUID(as_uuid=True), nullable=False),
        sa.Column("actor_id", UUID(as_uuid=True), nullable=False),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("from_status", sa.String(20), nullable=False),
        sa.Column("to_status", sa.String(20), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_review_audit_log_application_id", "review_audit_log", ["application_id"])
    for col in ("org_id", "site_id"):
        op.create_index(f"ix_review_audit_log_{col}", "review_audit_log", [col])

    op.create_table(
        "review_outbox",
        *_biz(),
        sa.Column("application_id", UUID(as_uuid=True), nullable=False),
        sa.Column("effect_type", sa.String(48), nullable=False),
        sa.Column("payload", JSONB, nullable=False, server_default="{}"),
        sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.UniqueConstraint("application_id", "effect_type", name="uq_outbox_app_effect"),
    )
    for col in ("org_id", "site_id"):
        op.create_index(f"ix_review_outbox_{col}", "review_outbox", [col])


def downgrade() -> None:
    for t in ("review_outbox", "review_audit_log", "academy_application"):
        op.drop_table(t)

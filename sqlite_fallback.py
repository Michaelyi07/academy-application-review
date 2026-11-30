"""Self-contained SQLite fallback for offline reproducibility (zero dependencies).

Imports the SAME zero-dependency `review_rules` predicates as production and
applies the transition-table / 422 field rules on an in-memory SQLite database
using only the Python standard library. No SQLAlchemy is loaded.

This is an ADDITIONAL reproduction aid; the authoritative PG16 suite covers the
real JSONB columns, Alembic migration and ORM persistence.
"""
from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from review_rules import missing_fields, render_notice, target_status


class SQLiteReviewStore:
    def __init__(self, path: str = ":memory:") -> None:
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(
            "CREATE TABLE application (id TEXT PRIMARY KEY, applicant_name TEXT, "
            "status TEXT, answers TEXT, internal_reason TEXT, interview_time TEXT, "
            "interview_form TEXT, is_member INTEGER)"
        )
        self.conn.execute(
            "CREATE TABLE audit (id TEXT PRIMARY KEY, application_id TEXT, action TEXT, "
            "from_status TEXT, to_status TEXT, copy TEXT)"
        )
        self.conn.commit()

    def add_application(self, applicant_name: str, is_member: bool = True) -> str:
        aid = str(uuid.uuid4())
        self.conn.execute(
            "INSERT INTO application (id,applicant_name,status,answers,internal_reason,"
            "interview_time,interview_form,is_member) VALUES (?,?,?,?,?,?,?,?)",
            (aid, applicant_name, "submitted", "{}", None, None, None, int(is_member)),
        )
        self.conn.commit()
        return aid

    def decide(self, app_id: str, action: str, body: dict) -> dict:
        """422 field validation BEFORE 409 state check; one audit + templated notice."""
        missing = missing_fields(action, body)  # shared predicate
        if missing:
            return {"status_code": 422, "detail": missing}
        row = self.conn.execute("SELECT * FROM application WHERE id=?", (app_id,)).fetchone()
        if row is None:
            return {"status_code": 404, "detail": "not found"}
        to = target_status(row["status"], action)  # shared transition table
        if to is None:
            return {"status_code": 409, "detail": f"illegal transition: {row['status']} + {action}"}
        notice = render_notice(action, applicant=row["applicant_name"],
                               internal_reason=body.get("internal_reason"))  # shared template
        self.conn.execute("UPDATE application SET status=? WHERE id=?", (to, app_id))
        self.conn.execute(
            "INSERT INTO audit (id,application_id,action,from_status,to_status,copy) VALUES (?,?,?,?,?,?)",
            (str(uuid.uuid4()), app_id, action, row["status"], to, notice),
        )
        self.conn.commit()
        return {"status_code": 200, "status": to, "notice": notice}

    def audit_rows(self, app_id: str) -> list[dict]:
        return [dict(r) for r in self.conn.execute(
            "SELECT * FROM audit WHERE application_id=?", (app_id,)).fetchall()]

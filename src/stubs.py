"""Integration stubs (S2-IAM, S2-CRM, S3-MINI, activity, audit, notification).

Each stub records calls for assertions; swap points are documented in README.
No overseas-data SDK; no real personal or enterprise data.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field


@dataclass
class Call:
    payload: dict


class RecordingStub:
    def __init__(self, name: str) -> None:
        self.name = name
        self.calls: list[Call] = []
        self.fail_next = 0

    def record(self, payload: dict):
        if self.fail_next > 0:
            self.fail_next -= 1
            raise RuntimeError(f"{self.name} injected failure")  # no recorded call on failure
        self.calls.append(Call(dict(payload)))
        return uuid.uuid4()


class Stubs:
    def __init__(self) -> None:
        self.iam = RecordingStub("S2-IAM")
        self.crm = RecordingStub("S2-CRM")
        self.mini = RecordingStub("S3-MINI")
        self.activity = RecordingStub("activity-module")
        self.audit = RecordingStub("audit")
        self.notify = RecordingStub("notification")

    def signed_url(self, key: str, expires_in: int = 600) -> str:
        """S3-MINI stub: deterministic signed-URL shape with expiry."""
        return f"https://files.example.invalid/signed/{key}?expires_in={expires_in}"


def enterprise_digest(crm: RecordingStub, applicant_id: uuid.UUID) -> dict:
    """S2-CRM stub: member applicant -> enterprise digest."""
    crm.record({"kind": "enterprise_digest", "applicant_id": str(applicant_id)})
    return {"name": "Fictional Member Enterprise", "industry": "services", "member_tier": "gold"}


def lead_digest(crm: RecordingStub, applicant_id: uuid.UUID) -> dict:
    """S2-CRM stub: non-member applicant -> lead digest with masked contact."""
    crm.record({"kind": "lead_digest", "applicant_id": str(applicant_id)})
    return {"source": "campaign", "masked_contact": "138****0000"}

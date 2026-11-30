"""Pure review rules — zero dependencies (standard library only).

Single source of truth for the decision transition table, field requirements and
notification-copy redaction. Both the production API and the offline SQLite
fallback import this module, so they cannot drift. No SQLAlchemy, no I/O.
"""
from __future__ import annotations

ACTION_STATUSES = ("submitted", "screening", "interview", "accepted", "rejected")
ACTIONS = ("start_screening", "to_interview", "accept", "reject")

# Explicit transition table: (current_status, action) -> target_status
TRANSITIONS: dict[tuple[str, str], str] = {
    ("submitted", "start_screening"): "screening",
    ("screening", "to_interview"): "interview",
    ("interview", "accept"): "accepted",
    ("screening", "reject"): "rejected",
    ("interview", "reject"): "rejected",
}

REJECT_REASON_MAX = 300


def target_status(current: str, action: str) -> str | None:
    """None means the (status, action) pair is illegal -> HTTP 409."""
    return TRANSITIONS.get((current, action))


def missing_fields(action: str, body: dict) -> list[str]:
    """Required-field validation, run BEFORE the state check (422 before 409)."""
    missing: list[str] = []
    if action == "to_interview":
        if not str(body.get("interview_time") or "").strip():
            missing.append("interview_time")
        if not str(body.get("interview_form") or "").strip():
            missing.append("interview_form")
    if action == "reject":
        reason = str(body.get("internal_reason") or "")
        if not reason.strip():
            missing.append("internal_reason")
        elif len(reason) > REJECT_REASON_MAX:
            missing.append(f"internal_reason exceeds {REJECT_REASON_MAX} chars")
    return missing


def render_notice(action: str, *, applicant: str, internal_reason: str | None = None) -> str:
    """Templated applicant notice. The rejection reason is internal-only."""
    if action == "start_screening":
        return f"Dear {applicant}, your application has entered preliminary screening."
    if action == "to_interview":
        return f"Dear {applicant}, please attend the interview as scheduled."
    if action == "accept":
        return f"Dear {applicant}, congratulations, you have been admitted."
    if action == "reject":
        # internal_reason deliberately NOT rendered
        return f"Dear {applicant}, we are unable to continue your application at this stage."
    raise ValueError(f"unknown action: {action}")


def notice_leaks_reason(action: str, notice: str, internal_reason: str | None) -> bool:
    """Guard: rejection copy must never contain the original reason text."""
    if action != "reject" or not internal_reason:
        return False
    return internal_reason.strip() in notice

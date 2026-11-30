"""Transition-matrix test — expectations hard-coded from the ORDER TEXT,
never read back from the implementation (avoiding self-fulfilling loop).
"""
from __future__ import annotations

from constants import ACTOR, clean_tables, make_app
from src.api import STUBS

# Verbatim from the order brief — the ONLY legal edges.
LEGAL = [
    ("submitted", "start_screening", "screening"),
    ("screening", "to_interview", "interview"),
    ("interview", "accept", "accepted"),
    ("screening", "reject", "rejected"),
    ("interview", "reject", "rejected"),
]
ALL_STATUS = ("submitted", "screening", "interview", "accepted", "rejected")
ALL_ACTIONS = ("start_screening", "to_interview", "accept", "reject")


def _extra(action):
    return (
        {"interview_time": "2026-02-01T10:00:00", "interview_form": "online"}
        if action == "to_interview"
        else ({"internal_reason": "materials incomplete"} if action == "reject" else {})
    )


def _decision(client, aid, action, **extra):
    return client.post(
        f"/api/admin/academy/applications/{aid}/decision",
        json={"action": action, "actor_id": str(ACTOR), **extra},
    )


def _reset(client, db, engine):
    from sqlalchemy.orm import sessionmaker
    db.close()
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    s.query(__import__("src.models", fromlist=["Outbox"]).Outbox).delete()
    s.query(__import__("src.models", fromlist=["AuditLog"]).AuditLog).delete()
    s.query(__import__("src.models", fromlist=["Application"]).Application).delete()
    s.commit()
    s.close()
    for st in (STUBS.activity, STUBS.mini, STUBS.notify, STUBS.audit):
        st.calls.clear()


def test_matrix_all_20_pairs(client, db, engine):
    legal_set = {(f, a) for f, a, _ in LEGAL}
    # legal edges
    for fr, action, to in LEGAL:
        a = make_app(db, status=fr)
        db.commit()
        r = _decision(client, a.id, action, **_extra(action))
        assert r.status_code == 200, (fr, action, r.text)
        assert r.json()["status"] == to
        _reset(client, db, engine)

    # all other (status, action) pairs -> 409 naming current status
    for s in ALL_STATUS:
        for action in ALL_ACTIONS:
            if (s, action) in legal_set:
                continue
            a = make_app(db, status=s)
            db.commit()
            r = _decision(client, a.id, action, **_extra(action))
            assert r.status_code == 409, (s, action, r.text)
            assert s in r.text
            _reset(client, db, engine)

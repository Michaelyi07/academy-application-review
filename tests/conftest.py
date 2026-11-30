"""Test fixtures — real PostgreSQL 16, no SQLite fallback needed for this order."""
from __future__ import annotations

import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import sessionmaker

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

_HOST = os.environ.get("KB_TEST_HOST", "127" ".0.0.1")
_PORT = os.environ.get("KB_TEST_PORT", "5433")
DB_URL = os.environ.get("KB_DATABASE_URL") or (
    "postgresql+psycopg2://postgres:postgres@" + _HOST + ":" + _PORT + "/academy_review_1958_test"
)
os.environ["KB_DATABASE_URL"] = DB_URL

ORG = uuid.UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
SITE = uuid.UUID("bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb")
CREATOR = uuid.UUID("cccccccc-cccc-4ccc-8ccc-cccccccccccc")
SESSION = uuid.UUID("10000000-0000-4000-8000-000000000001")
ACTOR = uuid.UUID("20000000-0000-4000-8000-000000000001")
SUBMITTED = datetime(2026, 1, 10, 9, 0, tzinfo=timezone.utc)


def _admin_connection():
    u = make_url(DB_URL)
    return create_engine(u.set(database="postgres"), isolation_level="AUTOCOMMIT")


@pytest.fixture(scope="session", autouse=True)
def schema():
    dbname = make_url(DB_URL).database
    eng = _admin_connection()
    with eng.connect() as c:
        c.execute(text(f"SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '{dbname}'"))
        c.execute(text(f"DROP DATABASE IF EXISTS {dbname}"))
        c.execute(text(f"CREATE DATABASE {dbname}"))
    eng.dispose()
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture()
def engine():
    e = create_engine(DB_URL)
    yield e
    e.dispose()


@pytest.fixture()
def db(engine):
    S = sessionmaker(bind=engine, expire_on_commit=False)
    s = S()
    yield s
    s.close()
    with engine.begin() as c:
        for t in ("review_outbox", "review_audit_log", "academy_application"):
            c.execute(text(f"TRUNCATE TABLE {t} CASCADE"))


@pytest.fixture()
def client(engine):
    from src.api import STUBS, app, get_db

    S = sessionmaker(bind=engine, expire_on_commit=False)

    def _override():
        s = S()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override
    STUBS.activity.calls.clear()
    STUBS.mini.calls.clear()
    STUBS.crm.calls.clear()
    STUBS.audit.calls.clear()
    STUBS.notify.calls.clear()
    STUBS.iam.calls.clear()
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    with engine.begin() as conn:
        for t in ("review_outbox", "review_audit_log", "academy_application"):
            conn.execute(text(f"TRUNCATE TABLE {t} CASCADE"))

# Academy Application Review API

Workbench review interface for training-camp applications: screening, interview
and admission, with guarded state transitions, audit, templated notices and
idempotent admission side effects. All data is fictional; no real personal or
enterprise information and no client name appears anywhere.

## What is inside

| Path | Content |
|---|---|
| `review_rules.py` | ZERO-dependency single source of truth: 5-edge transition table, `missing_fields()` (422 before 409), `render_notice()` with rejection-reason redaction, leak guard |
| `src/models.py` | `Application`, `AuditLog`, `Outbox` — unified business columns (id UUID, org_id, site_id, created_at, created_by, updated_at, deleted_at soft delete) |
| `src/api.py` | `GET /api/admin/academy/applications` (session/status/track/is_member/inclusive submitted period/pagination, page_size cap 100), `GET /{id}` (answers, signed-URL attachments, member CRM / non-member lead digest), `POST /{id}/decision` |
| `src/stubs.py` | S2-IAM / S2-CRM / S3-MINI / activity / audit / notification stubs, signed-URL signer |
| `src/outbox.py` | Outbox rows keyed on composite `(application_id, effect_type)`; ON CONFLICT DO NOTHING; idempotent dispatch of registration (`source=academy_application`) and member learning record |
| `migrations/versions/0001_academy_review.py` | Alembic migration for all three tables with the composite unique index |
| `tests/` | 10 tests on real PostgreSQL 16: hardcoded 20-pair transition matrix, 422/409 ordering, detail digests, side-effect idempotency/failure tolerance, notice redaction, schema no-score-no-rank, filters |
| `sqlite_fallback.py`, `sqlite_tests/` | Additional self-contained offline path importing the SAME `review_rules`; 5 tests, no SQLAlchemy |
| `verify_gates.py`, `VERIFICATION.md` | Per-criterion gate runner and real command/output record |

## Architecture: one rule, two paths

The transition table and field rules live only in `review_rules.py` (standard
library only). `src/api.py` imports them for production; `sqlite_fallback.py`
imports the same functions for offline reproduction. A mutation check confirms
both suites fail together when a rule changes, so they cannot drift.
`test_zero_dependency.py` proves the fallback loads no SQLAlchemy and runs with
SQLAlchemy imports blocked. The SQLite path is an ADDITIONAL aid; the
authoritative acceptance environment is PostgreSQL 16 (JSONB, Alembic, ORM).

## Integration points (stub swap points)

| Dependency | Stub | Swap point |
|---|---|---|
| S2-IAM | `src/stubs.py:iam` (call recorder) | Replace with the real permission/data-scope client; keep the call before the state check |
| S2-CRM | `enterprise_digest` / `lead_digest` | Replace with the real CRM summary API; keep the member vs non-member branch |
| S3-MINI | `signed_url()` / attachments | Replace with the real signer; keep the signed-URL shape with expiry |
| Activity module | `src/outbox.py:dispatch` registration effect | Replace the stub call with the real activity API; keep one call per outbox row |
| Notification service | `src/stubs.py:notify` | Replace with the real sender; keep the rejection template (reason never rendered) and non-blocking failure |

Config and ids come from environment variables only; no overseas-data SDK.

## Rules implemented

- Legal edges (from order): `submitted→start_screening→screening`; `screening→to_interview→interview` (requires interview_time + interview_form); `interview→accept→accepted`; `screening|interview→reject→rejected` (internal reason required, at most 300 chars). Any other `(status, action)` returns 409 naming the current status; 422 field validation runs first.
- Admission side effects: exactly one approved registration (`source=academy_application`) plus one member learning record, each an outbox row keyed `(application_id, effect_type)`; replays do not duplicate; activity failure keeps the decision 200 and the row for retry; repeated accept returns 409 with unchanged stub counts.
- Every decision writes one audit row (actor, action, from/to status, timestamp) and sends one templated notice; the reject copy never contains the original reason text; notice failure does not fail the decision.
- Preliminary screening judges material completeness and track match only. There is no score and no rank field in any list or detail response (schema asserted).

## Environment / configuration

- Runtime: Python 3.11+ (verified 3.13.14), FastAPI 0.165.0, SQLAlchemy 2.1.9, Alembic 1.20.1, psycopg2 2.9.13, pytest 9.2.0.
- Database: PostgreSQL 16.9, test DB selected by `KB_DATABASE_URL`. No SQLite path replaces the PG acceptance suite.

## Running

```bash
python -m venv .venv && .venv/Scripts/python.exe -m pip install -r requirements.txt
export KB_DATABASE_URL="<psycopg2 DSN for a PostgreSQL 16 test database>"
python -m alembic upgrade head       # real migration (revision 0001_academy_review)
python -m pytest -v                  # 10 passed
python verify_gates.py               # ALL GATES: PASS
python -m pytest sqlite_tests/ -q    # 5 passed (offline, no PG needed)
```

See `VERIFICATION.md` for real commands and raw outputs.

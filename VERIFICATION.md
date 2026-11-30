# Verification record — academy application review API

All commands below were run on this machine; outputs are raw stdout.

## Environment and versions

```
$ python -c "import sys,sqlalchemy,alembic,psycopg2,fastapi,pytest; print(sys.version.split()[0],'SA',sqlalchemy.__version__,'alembic',alembic.__version__,'psycopg2',psycopg2.__version__,'fastapi',fastapi.__version__,'pytest',pytest.__version__)"
3.13.14 SA 2.1.9 alembic 1.20.1 psycopg2 2.9.13 (dt dec pq3 ext lo64) fastapi 0.165.0 pytest 9.2.0

$ psql --version
psql (PostgreSQL) 16.9
```

OS: Windows (win32). Database: PostgreSQL 16.9, test DB selected by
`KB_DATABASE_URL`, schema created by `alembic upgrade head` (revision
`0001_academy_review`). No SQLite path replaces this PG run.

## Migration applied

```
$ psql "$KB_PSQL_DSN" -c "SELECT version_num FROM alembic_version;"
     version_num
---------------------
 0001_academy_review
(1 row)
```

## Full PG suite (real output)

```
$ python -m pytest -v --tb=no
collected 10 items

tests/test_matrix.py::test_matrix_all_20_pairs PASSED                    [ 10%]
tests/test_review.py::test_t0_schema_verbatim_fields PASSED              [ 20%]
tests/test_review.py::test_t2_field_validation_422_before_409 PASSED     [ 30%]
tests/test_review.py::test_t3_detail_answers_signed_urls_and_digests PASSED [ 40%]
tests/test_review.py::test_t4_accept_side_effects_idempotent_and_failure_tolerant PASSED [ 50%]
tests/test_review.py::test_t4b_activity_failure_does_not_fail_decision PASSED [ 60%]
tests/test_review.py::test_t5_reject_notice_no_reason_and_audit PASSED   [ 70%]
tests/test_review.py::test_t5b_notify_failure_does_not_fail_decision PASSED [ 80%]
tests/test_review.py::test_t6_no_score_no_rank_in_any_response_schema PASSED [ 90%]
tests/test_review.py::test_t7_list_filters_pagination_inclusive_dates PASSED [100%]

======================== 10 passed, 1 warning in 7.34s ========================
```

## Acceptance criteria mapping

- AC1 "4 种 action 的合法流转各有测试通过，非法流转返回 409": `test_matrix.py` hard-codes the five legal edges from the order text (never reads the implementation table) and exercises all 20 `(status, action)` pairs; the 5 legal ones return 200 with the target status, the other 15 return 409 naming the current status. Mutation check: deleting the `interview→accept` edge from `review_rules` makes this test fail.
- AC2 "accept 后 mock 活动服务收到一条报名创建请求": `test_t4_accept_side_effects_idempotent_and_failure_tolerant` asserts exactly one activity stub call with `source=academy_application`, one member learning record, two outbox rows keyed `(application_id, effect_type)`, no extra calls after forced redelivery, and unchanged counts after a repeated accept returning 409. A direct second `enqueue()` hits the real database unique index and still yields two rows; `dispatch(force=True)` re-scans all rows but skips already-dispatched ones (idempotency guard), making zero extra stub calls. Mutation check: removing that guard makes the test fail. `test_t4b` asserts an injected activity failure keeps the decision at 200 with a pending row retained.
- AC3 "发给申请人的通知内容不包含 reject 原因原文": `test_t5_reject_notice_no_reason_and_audit` asserts the original reason string is absent from the rendered notice and that exactly one audit row records actor/action/from/to; `test_t5b` asserts notification failure does not fail the decision.
- AC4 "列表与详情响应 schema 中不存在 score 或 rank 字段": `test_t6_no_score_no_rank_in_any_response_schema` asserts neither response body contains score, rank, scoring or ranking keys.

## Offline self-contained path

```
$ python -m pytest sqlite_tests/ -q
.....
5 passed in 1.59s
```

`sqlite_fallback.py` imports the SAME zero-dependency `review_rules` as the
production API, applies the transition table and 422 field rules on an in-memory
SQLite database, and `test_zero_dependency.py` proves no SQLAlchemy is loaded
and the fallback still runs with SQLAlchemy imports blocked. Cross-path mutation
check: replacing `target_status()` with `return None` makes both the PG matrix
test and the SQLite fallback tests fail. This path is additional; the PG16 suite
above remains the authoritative verification.

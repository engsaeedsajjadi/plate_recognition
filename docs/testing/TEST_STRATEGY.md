# Test Strategy

## Principles

- Integration tests use **real PostgreSQL and Redis**, not mocks, because tenant isolation,
  migrations and transactions are where bugs hide.
- AI tests never report accuracy. Accuracy needs a labelled, independent dataset (not available yet).
- Tests that need unavailable external resources are marked and skipped with a reason, never faked:
  `requires_weights`, `requires_ocr_model`.

## Suites

| Suite | Location | Runs against | Command |
|---|---|---|---|
| API unit + integration | `apps/api/tests` | PostgreSQL 16, Redis 7, real Celery worker subprocess | `pytest -q` |
| Web unit | `apps/web/tests` | Node (vitest) | `npm test` |
| Lint/format | – | – | `ruff check . && ruff format --check .`, `npm run lint`, `npm run typecheck` |
| Images | CI `images` job | Docker | `docker compose build` |

Configuration: `ANPR_TEST_DATABASE_URL`, `ANPR_TEST_REDIS_URL` (defaults in `apps/api/tests/conftest.py`).
The test database is migrated down and up at session start.

## Last run (2026-12-04, build environment)

- API: 27 passed (PostgreSQL 16.15, Redis 7.0.15, Python 3.12).
- Web: 5 passed; ESLint clean; `tsc` clean; production build succeeds.
- Manual: status page rendered in Chromium (fa/light, en/dark, 390 px mobile) against the running API
  with a live Celery worker; no console errors.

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

## Last run (2026-12-04, build environment, Phase 2)

- Python: 117 passed, 2 skipped (real YOLOv3 weights, real Hezar model) — PostgreSQL 16.15, Redis 7.0.15,
  Python 3.12, OpenCV 4.14, onnxruntime 1.32.
- Owner's machine (OpenCV 4.14, Python 3.10): `test_real_yolov3_detects_a_plate_in_every_sample` passed.

Opt-in model tests:
- `ANPR_DETECTOR_WEIGHTS=/path/yolov3-license-plate.weights pytest ai/tests/test_detection.py`
- `ANPR_TEST_OCR_MODEL=1 pytest ai/tests/test_ocr.py` (needs Hugging Face access or a populated cache)

## Earlier run (Phase 1)

- API: 27 passed (PostgreSQL 16.15, Redis 7.0.15, Python 3.12).
- Web: 5 passed; ESLint clean; `tsc` clean; production build succeeds.
- Manual: status page rendered in Chromium (fa/light, en/dark, 390 px mobile) against the running API
  with a live Celery worker; no console errors.

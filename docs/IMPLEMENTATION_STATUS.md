# Implementation Status

Last updated: 2026-12-04 · Branch: `feature/phase-2-recognition-engine`

Statuses: **COMPLETE** · **PARTIALLY COMPLETE** · **NOT IMPLEMENTED** · **BLOCKED** · **NOT VERIFIED**.
A feature is COMPLETE only when it works and is covered by a test that was actually run.

## Phase 0 — Repository audit: COMPLETE

`docs/audit/*`.

## Phase 1 — Core foundation: COMPLETE (except Nginx runtime check)

| Item | Status | Evidence |
|---|---|---|
| FastAPI app, config, logging + redaction, correlation IDs, error envelope, security headers, CORS | COMPLETE | API tests |
| PostgreSQL + async SQLAlchemy, Alembic with tested downgrade | COMPLETE | migration round-trip test |
| Redis, Celery, health (live/ready/info) | COMPLETE | tests incl. real worker subprocess |
| Next.js dashboard shell (RTL/LTR, Vazirmatn, light/dark, status page) | COMPLETE | build, vitest, browser screenshots |
| Docker images + `docker-compose.yml` build | COMPLETE | GitHub Actions run `47300332707` (`images` job: `docker compose build` passed) |
| Compose stack actually started end-to-end | NOT VERIFIED | images built in CI, stack not started |
| Nginx reverse proxy | NOT VERIFIED | config not executed |
| CI (lint, tests with Postgres/Redis, web, images) | COMPLETE | run `47300332707` all jobs green |

## Phase 2 — AI recognition: PARTIALLY COMPLETE

| Item | Status | Evidence / limitation |
|---|---|---|
| Detector interface, box validation, NMS, configurable thresholds | COMPLETE | `ai/tests/test_detection.py` |
| YOLOv3 Darknet/OpenCV adapter (migrated from `pelak.py`), model SHA-256 versioning | COMPLETE | Real weights on owner's machine: 4/4 samples detected, same scores as the original code (`test_real_yolov3_detects_a_plate_in_every_sample` passed there) |
| ONNX Runtime adapter (yolov8/yolov5 layouts, CPU; CUDA selectable) | PARTIALLY COMPLETE | Verified with synthetic ONNX graphs; no real ONNX plate model exists; CUDA untested |
| GPU inference | NOT VERIFIED | no GPU in any test environment |
| OCR interface, letterbox preprocessing, batching | COMPLETE | `ai/tests/test_ocr.py` |
| Hezar CRNN adapter | NOT VERIFIED / BLOCKED | contract tested with a stand-in; real model never executed (Hugging Face unreachable). Run `ANPR_TEST_OCR_MODEL=1 pytest ai/tests/test_ocr.py` on a machine with access. |
| Character-level OCR confidence | NOT IMPLEMENTED | Hezar does not expose it; field exists in `OcrResult` |
| Image validation (magic bytes, size, pixel limits), quality assessment | COMPLETE | `test_preprocessing.py`, API upload tests |
| Rotation correction (deskew) | COMPLETE | synthetic rotated plates ±7…15° |
| Full perspective (keystone) correction | NOT IMPLEMENTED | |
| Vehicle detection (optional stage) | NOT IMPLEMENTED | |
| Normalisation (Persian/Arabic digits, letter variants) | COMPLETE | `test_validation.py` |
| Iranian plate format registry (standard, motorcycle; configurable) | COMPLETE | `test_validation.py`; letter categories informational, need regulatory verification |
| Government/special/diplomatic formats beyond the standard layout | PARTIALLY COMPLETE | letters registered; distinct layouts not modelled (no data) |
| Confidence policy (auto/review/reject), configurable thresholds | COMPLETE | `test_pipeline.py`; thresholds uncalibrated |
| Multi-plate pipeline with stage timings | COMPLETE | `test_pipeline.py`, API tests |
| Storage abstraction (local filesystem, atomic writes, key validation) | COMPLETE | `test_storage_rejects_unsafe_keys`; S3 adapter NOT IMPLEMENTED |
| DB: `model_versions`, `recognition_runs`, `recognition_results`, `recognition_reviews` + migration `0002` | COMPLETE | `alembic check` clean; round-trip test |
| API: image (sync-with-timeout), jobs (async), job status, results search/pagination, result detail, media, engine status | COMPLETE | `test_recognition.py` (19 tests) |
| Worker execution (models only in Celery workers) | COMPLETE | end-to-end test with a real Celery worker process |
| Review workflow (confirm/correct/reject, history, originals preserved) | COMPLETE | `test_review_workflow_preserves_original`; reviewer is free text until Phase 3 auth |
| Recognition endpoints protected | PARTIALLY COMPLETE | refused in production until auth (Phase 3); open in development |
| Legacy `pelak.py` on the shared engine | COMPLETE | `legacy_tests/test_pelak.py` (fake models); real OCR not run |
| AI evaluation (accuracy) | BLOCKED | no labelled dataset |
| Worker Docker image (PyTorch CPU + Hezar) | COMPLETE (build) | built in CI run `47302778413`; not started against real models |

## Phases 3–8: NOT IMPLEMENTED

## Known blockers

| Blocker | Impact | Action needed |
|---|---|---|
| Hugging Face unreachable from build environment | Hezar OCR never executed | Run the opt-in OCR test on a machine with access, or provide a cache directory |
| Detector weights only on owner's machine; licence unknown | Real detection tests run only there | Owner to confirm licence |
| No labelled evaluation dataset | No accuracy figures, thresholds uncalibrated | Collect and label an independent test set |

## Phase 3 — enterprise backend: PARTIALLY COMPLETE

| Item | Status |
|---|---|
| Login, rotating refresh tokens with reuse detection, logout, password change, login rate limit | COMPLETE |
| Role/permission checks, organisation and branch scoping (cross-tenant tests) | COMPLETE |
| Organisations, branches, members, append-only audit log | COMPLETE |
| Vehicles with plate aliases and sighting history | COMPLETE |
| Camera registry with encrypted stream URL | COMPLETE |
| Camera connection test, health, snapshots | NOT IMPLEMENTED (Phase 5) |
| Vehicle import/export | NOT IMPLEMENTED |
| PostgreSQL Row Level Security | NOT IMPLEMENTED (isolation is application-level plus composite foreign keys) |
| Custom roles, API keys, password reset by email | NOT IMPLEMENTED |
| Dashboard login screen | NOT IMPLEMENTED (Phase 4) |
| Docker stack with these changes | NOT VERIFIED |

Notes: recognition rows created before migration 0003 have no organisation and are not visible through the API.
Failed logins are audited without an organisation, so they do not appear in `GET audit-logs`.
A duplicate email is reported as a conflict, which tells a member administrator that the address exists.

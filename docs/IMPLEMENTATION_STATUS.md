# Implementation Status

Last updated: 2026-12-24 · Branch: `feature/phase-7-8-edge-hardening`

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
| Compose stack actually started end-to-end | COMPLETE (CI, without detector weights) | `images` job: `up --wait`, health, login through Nginx |
| Nginx reverse proxy | COMPLETE | HTTP exercised in CI; TLS config checked with `nginx -t` |
| CI (lint, tests with Postgres/Redis, web, images) | COMPLETE | run `47300332707` all jobs green |

## Phase 2 — AI recognition: PARTIALLY COMPLETE

OCR update (2026-12-24): the real Hezar model now runs in CI (`scripts/ocr_check.py`, hand-marked
boxes). Pipeline default (letterbox, no deskew) read 3 of 4 sample photos exactly; with deskew 2 of 4,
so deskew is now off. This is a smoke test, **not** an accuracy figure. With plain resizing one photo
was read wrongly but in a valid format, so OCR confidence alone must not be trusted.

| Item | Status | Evidence / limitation |
|---|---|---|
| Detector interface, box validation, NMS, configurable thresholds | COMPLETE | `ai/tests/test_detection.py` |
| YOLOv3 Darknet/OpenCV adapter (migrated from `pelak.py`), model SHA-256 versioning | COMPLETE | Real weights on owner's machine: 4/4 samples detected, same scores as the original code (`test_real_yolov3_detects_a_plate_in_every_sample` passed there) |
| ONNX Runtime adapter (yolov8/yolov5 layouts, CPU; CUDA selectable) | PARTIALLY COMPLETE | Verified with synthetic ONNX graphs; no real ONNX plate model exists; CUDA untested |
| GPU inference | NOT VERIFIED | no GPU in any test environment |
| OCR interface, letterbox preprocessing, batching | COMPLETE | `ai/tests/test_ocr.py` |
| Hezar CRNN adapter | COMPLETE | real model executed in the CI `images` job |
| Character-level OCR confidence | NOT IMPLEMENTED | Hezar does not expose it; field exists in `OcrResult` |
| Image validation (magic bytes, size, pixel limits), quality assessment | COMPLETE | `test_preprocessing.py`, API upload tests |
| Rotation correction (deskew) | COMPLETE, disabled by default | synthetic plates pass; hurt accuracy on real samples |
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
| Detector weights only on owner's machine; licence unknown | Real detection tests run only there | Owner to confirm licence |
| No labelled evaluation dataset | No accuracy figures, thresholds uncalibrated | Collect and label an independent test set |

## Phase 3 — enterprise backend: PARTIALLY COMPLETE

| Item | Status |
|---|---|
| Login, rotating refresh tokens with reuse detection, logout, password change, login rate limit | COMPLETE |
| Role/permission checks, organisation and branch scoping (cross-tenant tests) | COMPLETE |
| Organisations, branches, members, append-only audit log, vehicles, cameras (encrypted stream URL) | COMPLETE |
| Edge API keys (per branch, revocable) | COMPLETE |
| Vehicle import/export, PostgreSQL Row Level Security, custom roles, password reset by email | NOT IMPLEMENTED |

## Phase 4 — dashboard: PARTIALLY COMPLETE

Sign-in, overview, recognition, review, live events, alerts, vehicles, access, parking, cameras,
branches, users, API keys, audit: built and clicked through against the real API (Persian, desktop).
English, dark theme and mobile not re-checked for the new pages. Pagination is limited to the latest 100 rows.

## Phase 5 — live ANPR: PARTIALLY COMPLETE

| Item | Status |
|---|---|
| Stream reading with reconnect, connection state and offline alert, test endpoint | NOT VERIFIED on a real camera |
| Multi-frame voting, duplicate suppression, evidence frame and review entry | COMPLETE (video-file simulator, fake models) |
| Real models on video | NOT VERIFIED |
| WebSocket push, snapshots, several camera workers | NOT IMPLEMENTED (the dashboard polls) |

## Phase 6 — access control and parking: PARTIALLY COMPLETE

| Item | Status |
|---|---|
| Rules (plate or all registered, dates, hours, weekdays, priority), deny by default, manual override | COMPLETE |
| Parking sessions, fees, occupancy, manual exit, alerts, CSV reports | COMPLETE |
| Barrier / gate hardware control, payments, subscriptions, notifications (SMS, messaging apps) | NOT IMPLEMENTED |

## Phase 7 — hybrid/edge: PARTIALLY COMPLETE

Edge agent with SQLite outbox and idempotent delivery: tested with fake models and a fake server
function; not run against real cameras. Offline access decisions, image upload, remote configuration:
NOT IMPLEMENTED.

## Phase 8 — hardening: PARTIALLY COMPLETE

| Item | Status |
|---|---|
| Production compose override with TLS | configuration checked in CI; not deployed |
| Backup and restore scripts | COMPLETE (round trip in CI) |
| Security scans in CI, regression tests, one internal attack/fuzz/load run | COMPLETE, see [SECURITY_TESTING.md](SECURITY_TESTING.md) |
| Independent penetration test, capacity testing, metrics, image retention | NOT IMPLEMENTED |

Known security notes: dashboard tokens are kept in `localStorage`; users with `camera:write` can make the
server open any rtsp/http address (the test only reports success and frame size).

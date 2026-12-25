# Changelog

## Unreleased — Phases 4–8

- Dashboard with sign-in and pages for every module; plates shown in their physical order.
- Live camera service with multi-frame voting and a video simulator; access rules, parking, alerts, reports.
- Edge agent with offline queue, production compose with TLS, backup and restore scripts.
- Security test run: eight classes of findings fixed, security workflow added (`docs/SECURITY_TESTING.md`).
- Fixed: worker image lacked `requests`, `pillow`, `packaging` and a writable model cache, so OCR could not
  run in Docker. Deskew disabled by default.

## Unreleased — Phase 3

- Added authentication, roles, organisations, branches, members, audit log, cameras and vehicles.
- Recognition endpoints now require authentication and are scoped to the organisation and branch.
- Nginx overwrites `X-Forwarded-For` so clients cannot spoof their address.

## [Unreleased] — `feature/phase-2-recognition-engine`

### Added
- `ai/` recognition engine: detector interface + YOLOv3 Darknet/OpenCV and ONNX Runtime adapters,
  OCR interface + Hezar CRNN adapter (batched, letterbox), image validation and quality assessment,
  deskew, CLAHE, Persian/Arabic normalisation, configurable Iranian plate format registry,
  confidence policy, multi-plate pipeline with timings and model versions.
- API `recognition` module: storage abstraction, migration `0002` (model versions, runs, results, reviews),
  image/job endpoints, result search, media endpoints, engine status, review workflow.
- Celery tasks `recognition.process_run`, `recognition.engine_status`; worker Docker target with PyTorch CPU.
- Docs: `AI_PIPELINE.md`, `DATABASE_SCHEMA.md`.

### Changed
- `yolov3-license-plate.cfg` and `license_plate.names` moved to `ai/models/yolov3-license-plate/`.
- `pelak.py` now runs on the shared engine (weights still found at the old location).
- `requirements.txt` installs the package with the `legacy` and `ocr` extras.

## `feature/phase-0-audit-and-foundation`

### Added
- Phase 0 audit: `docs/audit/REPOSITORY_AUDIT.md`, `EXISTING_FEATURES.md`, `TECHNICAL_RISKS.md`, `MIGRATION_PLAN.md`.
- FastAPI backend foundation (`apps/api`): settings, structured logging with redaction, correlation IDs,
  error envelope, security headers, CORS, async SQLAlchemy, Alembic with baseline migration, Redis,
  Celery with heartbeat task, liveness/readiness/system-info endpoints.
- Next.js dashboard shell (`apps/web`): Persian RTL / English LTR, self-hosted Vazirmatn, light/dark theme,
  live system-status page.
- Dockerfiles, `docker-compose.yml`, Nginx config, `.env.example`, GitHub Actions CI.
- Test suites: 27 API tests (PostgreSQL + Redis), 5 web unit tests.

## [0.0.1] — 2026-12-04 (`main`, `f4af7b2`)
- Flask demo `pelak.py`: YOLOv3 plate detection + Hezar CRNN OCR, Iranian plate rendering.

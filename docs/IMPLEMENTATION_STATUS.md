# Implementation Status

Last updated: 2026-12-04 · Branch: `feature/phase-0-audit-and-foundation`

Statuses: **COMPLETE** · **PARTIALLY COMPLETE** · **NOT IMPLEMENTED** · **BLOCKED** · **NOT VERIFIED**.
A feature is COMPLETE only when it works and is covered by a test that was actually run.

## Phase 0 — Repository audit: COMPLETE

`docs/audit/*`. Detection verified on the owner's machine; OCR could not be executed (Hugging Face blocked).

## Phase 1 — Core foundation: PARTIALLY COMPLETE

| Item | Status | Evidence |
|---|---|---|
| Project structure (`apps/api`, `apps/web`, `infrastructure`, `docs`) | COMPLETE | – |
| FastAPI app factory, `/api/v1` prefix, OpenAPI | COMPLETE | tests |
| Configuration via env (`ANPR_*`), `.env.example`, production safety checks | COMPLETE | `test_config_and_logging.py` |
| Structured JSON logging, correlation IDs, secret redaction (RTSP/DB URLs, bearer tokens, sensitive keys) | COMPLETE | `test_config_and_logging.py`, `test_middleware_and_errors.py` |
| Consistent error envelope, no internal detail leakage on 500 | COMPLETE | `test_middleware_and_errors.py` |
| Security headers, configurable CORS | COMPLETE | `test_middleware_and_errors.py` |
| SQLAlchemy 2 async + PostgreSQL, UUID/UTC mixins, naming conventions | COMPLETE | used by readiness/migration tests |
| Alembic (async), baseline migration, up/down round-trip | COMPLETE | `test_migrations_and_worker.py` against PostgreSQL 16 |
| Redis client | COMPLETE | readiness tests against Redis 7 |
| Celery app + heartbeat task | COMPLETE | real worker subprocess in `test_health.py` |
| Health: liveness, readiness (DB, schema-at-head, Redis, worker), system info | COMPLETE | `test_health.py` |
| Next.js dashboard shell: RTL/LTR, self-hosted Vazirmatn, light/dark, live status page on real API | COMPLETE | `npm run build`; vitest; browser screenshots against the running API |
| Docker images (API/worker, web) | NOT VERIFIED | Docker Hub blocked in the build environment; CI job `images` builds them |
| `docker-compose.yml` | NOT VERIFIED (syntax validated) | `docker compose config --quiet` passes; stack not started |
| Nginx reverse proxy config | NOT VERIFIED | nginx not installable in the build environment |
| CI workflow (lint, tests with Postgres/Redis services, web build, image build) | NOT VERIFIED | written; runs on first push to GitHub |
| Persistent file storage abstraction | NOT IMPLEMENTED | Phase 2 (needed by recognition uploads) |
| `docker-compose.edge.yml`, `docker-compose.production.yml` | NOT IMPLEMENTED | Phases 7–8; not created as empty placeholders |

## Phases 2–8: NOT IMPLEMENTED

AI recognition engine, enterprise backend (auth, tenants, cameras, vehicles, events), dashboard pages,
live ANPR, access control, parking, hybrid/edge, production hardening.

## Legacy

`pelak.py` Flask demo: unchanged and still functional where the weights and Hezar model are available.

## Known blockers

| Blocker | Impact | Action needed |
|---|---|---|
| Hugging Face unreachable from build environment | Hezar OCR cannot be executed here | Run OCR tests on a machine with access, or provide a local model cache |
| Detector weights only on owner's machine; licence unknown | Detection tests skip in CI | Owner to confirm licence; supply path via configuration |
| Docker Hub unreachable from build environment | Images not built locally | Verified by CI after push |

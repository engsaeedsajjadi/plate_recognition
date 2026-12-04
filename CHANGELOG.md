# Changelog

## [Unreleased] — `feature/phase-0-audit-and-foundation`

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

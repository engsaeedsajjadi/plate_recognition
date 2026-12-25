# Migration Plan

## Principles

- `main` stays at the working Flask demo until a release is approved; work happens on
  `develop` and `feature/*` branches.
- The legacy Flask app (`pelak.py`) keeps working throughout. Once the new recognition engine
  (Phase 2) is in place, `pelak.py` becomes a thin client of `ai/` so there is one pipeline.
- Model files are never committed. Paths are configuration.

## Mapping of existing code

| Existing | Destination | Phase |
|---|---|---|
| `pelak.py: detect_plates()` | `ai/detection/darknet.py` (`DarknetOpenCVDetector`) behind `ai/detection/base.py` | 2 |
| `pelak.py: crop_box()` | `ai/preprocessing/crop.py` | 2 |
| `pelak.py: read_plate_text()`, `extract_text()` | `ai/ocr/hezar.py` (`HezarCrnnOcr`) behind `ai/ocr/base.py` | 2 |
| `pelak.py: parse_plate()`, digit maps | `ai/validation/normalization.py`, `ai/validation/iranian.py` | 2 |
| `pelak.py: process_image()` | `ai/pipelines/image.py` | 2 |
| Upload handling | `apps/api/app/modules/recognition` + storage abstraction | 2 |
| `templates/index.html` plate rendering | `apps/web` plate component | 4 |
| `yolov3-license-plate.cfg`, `.names` | `ai/models/yolov3-license-plate/` (weights placed there by the operator) | 2 |

## Phase 1 scope (foundation)

1. Root `pyproject.toml` (tooling + packages), Python 3.12.
2. `apps/api`: FastAPI app factory, settings (pydantic-settings, env vars, `.env.example`),
   structured JSON logging, correlation IDs, consistent error format, security headers,
   CORS from config.
3. Database: SQLAlchemy 2 async engine/session, declarative base with UUID + UTC timestamps,
   Alembic configured (async), first migration.
4. Redis client; Celery app with a real health task.
5. Health endpoints: liveness, readiness (DB, Redis, worker), version info.
6. Docker: API/worker Dockerfile, `docker-compose.yml` (postgres, redis, api, worker),
   Nginx reverse proxy config.
7. `apps/web`: Next.js + TypeScript + Tailwind, RTL/LTR, Vazirmatn self-hosted, a status page
   that reads the real health endpoint.
8. CI workflow: lint + tests against PostgreSQL and Redis services.
9. Tests run against real PostgreSQL 16 and Redis 7.

## Verification in this environment

- PostgreSQL 16 and Redis 7 run natively → integration tests are real.
- Docker Hub is blocked → compose files validated with `docker compose config`; image builds
  are NOT VERIFIED until CI or the owner's machine builds them.
- Hugging Face is blocked → real OCR model tests are skipped here and documented.

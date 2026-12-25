# System Architecture

This document describes what exists now and the boundaries it is designed to grow into.
Components marked *(planned)* do not exist yet.

## Shape

A **modular monolith** API plus separately deployable workers:

```
            ┌─────────────┐
 browser ──▶│   Nginx     │── /api, /docs ──▶ FastAPI (apps/api)  ──▶ PostgreSQL
            │             │── /          ──▶ Next.js (apps/web)      Redis (cache, Celery broker)
            └─────────────┘                        │
                                                   └── Celery tasks ──▶ worker processes
                                                                         (AI inference: planned)
 edge agent (planned) ── RTSP ──▶ local inference ──▶ local queue ──▶ sync to central API
```

## Backend layout (`apps/api/app`)

| Package | Responsibility |
|---|---|
| `core/` | settings, logging, error envelope |
| `middleware/` | request context (correlation ID, access log), security headers |
| `database/` | engine/session, declarative base, model registry for migrations |
| `services/` | infrastructure clients (Redis) |
| `worker/` | Celery application and tasks |
| `modules/<name>/` | one package per business module (router, schemas, service, models). Only `health` exists today. |

Rules:
- A module talks to another module only through its service functions, never its tables directly,
  so it can be extracted later.
- Long-running work (video, reports, batch recognition) is a Celery task; the API returns a job ID.
- All timestamps are UTC (`timestamptz`, session `timezone=UTC`).
- Configuration only through `ANPR_*` environment variables; production refuses unsafe defaults.

## Health model

| Endpoint | Meaning | Used by |
|---|---|---|
| `GET /api/v1/health/live` | process is serving | container liveness |
| `GET /api/v1/health/ready` | DB reachable, schema at Alembic head, Redis reachable (critical); worker reachable (non-critical → `degraded`) | load balancer, dashboard |
| `GET /api/v1/system/info` | version, environment, commit | dashboard, support |

## Frontend (`apps/web`)

Next.js App Router, TypeScript, Tailwind v4. Same-origin calls to `/api` (Nginx in Docker, Next rewrites
in development), so no CORS is needed by default. Fonts are self-hosted for offline installations.

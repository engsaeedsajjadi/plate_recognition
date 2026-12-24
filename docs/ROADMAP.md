# Roadmap

Phases are implemented strictly in order. Status per item lives in `IMPLEMENTATION_STATUS.md`.

| Phase | Scope | Deliverable | Status |
|---|---|---|---|
| 0 | Repository audit | `docs/audit/*` | COMPLETE |
| 1 | Foundation: FastAPI, PostgreSQL, Alembic, Redis, Celery, logging, health, Next.js shell, Docker, CI | Runnable foundation | COMPLETE (Nginx runtime not verified) |
| 2 | AI engine: detector adapters (Darknet/OpenCV, ONNX Runtime), OCR adapters (Hezar CRNN), letterbox preprocessing, normalisation, Iranian plate format registry, confidence policy, `recognition_results` + `model_versions`, storage abstraction, `POST /recognition/image`, review workflow data model; legacy `pelak.py` moved onto the engine | Working recognition engine | PARTIALLY COMPLETE (OCR model not executed; see status) |
| 3 | Auth (Argon2id, JWT + refresh rotation), organisations, branches, users, roles/permissions, tenant isolation (+ RLS), cameras, vehicles, traffic events, audit logs | Enterprise API | PARTIALLY COMPLETE |
| 4 | Dashboard: design system, login, dashboard KPIs, recognition UI, traffic history, vehicles, cameras, organisations, reports | Enterprise dashboard | PARTIALLY COMPLETE |
| 5 | RTSP ingestion workers, bounded queues, tracking, event generation, duplicate suppression, WebSocket | Live ANPR | PARTIALLY COMPLETE |
| 6 | Access rules + decision engine, barrier adapter interface + simulator, parking sessions/capacity/tariffs | Access & parking | PARTIALLY COMPLETE |
| 7 | Edge agent, persistent queue, sync with idempotency/backoff/dead-letter, `docker-compose.edge.yml` | Hybrid deployment | PARTIALLY COMPLETE |
| 8 | Security review, performance baselines, backup/restore, metrics, `docker-compose.production.yml`, release | Production candidate | PARTIALLY COMPLETE |

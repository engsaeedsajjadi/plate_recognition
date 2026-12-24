# Plate Recognition Enterprise · پلاک‌خوان سازمانی

Automatic Number Plate Recognition (ANPR) platform for Iranian vehicle plates, being built from the
original single-file Flask demo into a modular, multi-tenant product (cloud, on-premise and edge).

> **Status:** early development. Phase 0 (audit) and Phase 1 (foundation) are done; Phase 2
> (recognition engine and API) is partially complete — the Hezar OCR model has not yet been executed in
> testing. Enterprise modules, live cameras, access control and parking are **not implemented yet**. See [docs/IMPLEMENTATION_STATUS.md](docs/IMPLEMENTATION_STATUS.md) for the honest,
> per-feature state and [docs/ROADMAP.md](docs/ROADMAP.md) for the plan.

## Repository layout

```
apps/api/        FastAPI backend (modular monolith), Alembic migrations, tests
apps/web/        Next.js + TypeScript + Tailwind dashboard (Persian RTL / English LTR)
infrastructure/  Dockerfiles, Nginx
docs/            audit, architecture, API, testing, roadmap, status
ai/              recognition engine (detection, OCR, validation, pipeline); detector cfg in ai/models/
pelak.py         legacy Flask demo, now running on the ai/ engine
samples/         sample plate images
```

## Quick start (Docker Compose)

```bash
cp .env.example .env        # set POSTGRES_PASSWORD and ANPR_SECRET_KEY
docker compose up --build
```

Open <http://localhost:8080>. The dashboard shows live health of PostgreSQL, migrations, Redis and the
Celery worker. API docs: <http://localhost:8080/docs>.

## Local development (without Docker)

Requirements: Python 3.12+, Node 22+, PostgreSQL 16, Redis 7.

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[api,dev]"

# API
cd apps/api
export ANPR_DATABASE_URL=postgresql+asyncpg://anpr:<password>@127.0.0.1:5432/anpr
alembic upgrade head
uvicorn app.main:app --reload --port 8000
celery -A app.worker.celery_app worker --loglevel=INFO     # second terminal

# Dashboard (third terminal; proxies /api to 127.0.0.1:8000)
cd apps/web && npm install && npm run dev
```

### Tests

```bash
pytest -q                     # API: needs PostgreSQL + Redis (see apps/api/tests/conftest.py)
ruff check . && ruff format --check .
cd apps/web && npm run lint && npm run typecheck && npm test
```

## Legacy demo (پلاک‌یاب)

The original Flask page still works, now on the shared engine:

```bash
pip install -r requirements.txt
python pelak.py               # http://127.0.0.1:5000
```

It needs `yolov3-license-plate.weights` (≈235 MB, not in Git) in `ai/models/yolov3-license-plate/`
(the old location next to `pelak.py` still works, or set `ANPR_DETECTOR_WEIGHTS`), and network access
to Hugging Face on first run to download the Hezar OCR model. OpenCV must be 4.x — OpenCV 5 removed
Darknet support.

## Recognition API

With the stack running, `POST /api/v1/recognition/image` (multipart `file`) returns detected plates
with raw/normalised text, confidences and a decision (auto-accept / review / reject). The worker needs
the weights: set `ANPR_MODELS_DIR` in `.env` to the folder containing `yolov3-license-plate.weights`.
See [docs/architecture/AI_PIPELINE.md](docs/architecture/AI_PIPELINE.md) and
[docs/api/API_REFERENCE.md](docs/api/API_REFERENCE.md).

## Model files

Model weights are never committed. The detector weights' provenance and licence are unknown
(see [docs/audit/TECHNICAL_RISKS.md](docs/audit/TECHNICAL_RISKS.md)); confirm them before any
commercial distribution. No accuracy figures are published until a labelled evaluation set exists.

## First sign-in

After the stack is up, create the first administrator once:

```
docker compose exec api python -m app.cli create-admin --email you@example.com --organization "My Company" --slug my-company
```

Then open `/docs`, call `POST /api/v1/auth/login`, and put the `access_token` into **Authorize**.

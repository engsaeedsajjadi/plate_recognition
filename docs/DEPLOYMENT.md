# Deployment

## Single site (Docker Compose)

1. `cp .env.example .env`; set `ANPR_SECRET_KEY`, `POSTGRES_PASSWORD`, `ANPR_TIMEZONE`.
2. Put `yolov3-license-plate.weights` in `ai/models/yolov3-license-plate/` (or set `ANPR_MODELS_DIR`).
3. `docker compose up -d --build` (the first recognition downloads the OCR model from Hugging Face).
4. Create the administrator once:
   `docker compose exec api python -m app.cli create-admin --email you@example.com --organization "My Company" --slug my-company`
5. Open <http://localhost:8080> (`ANPR_HTTP_PORT` changes the port).

## Production (HTTPS)

Put `fullchain.pem` and `privkey.pem` in a folder, set `ANPR_TLS_DIR` to it in `.env`, then:

```bash
docker compose -f docker-compose.yml -f docker-compose.production.yml up -d --build
```

Needs Docker Compose 2.24 or newer. Before exposing it: use a random secret key, set a separate
`ANPR_ENCRYPTION_KEY`, restrict who can reach the host, and schedule backups.

## Live cameras

Add a camera (branch, direction, RTSP URL) in the dashboard and press **Test**. The `camera` service
reads every active camera and records passages. Run one instance only. A recorded video can be
replayed through the same path:

```bash
docker compose cp clip.mp4 camera:/tmp/clip.mp4
docker compose exec camera python -m app.camera.simulate --camera-id <uuid> --video /tmp/clip.mp4
```

Not verified against a physical camera.

## Edge agent (remote site, unreliable network)

Create an API key for the branch (dashboard → API keys). On the site computer, with the package and
model weights installed (`pip install ".[api,ocr]"`, `apps/api` on `PYTHONPATH`), write `edge.json`:

```json
{"server": "https://anpr.example.com", "api_key": "anpr_...", "outbox": "edge-outbox.db",
 "cameras": [{"id": null, "url": "rtsp://user:password@192.168.1.20/stream", "direction": "in"}]}
```

```bash
ANPR_EDGE_CONFIG=edge.json python -m app.edge.agent
```

Passages are queued on disk while the server is unreachable. The agent does not make access decisions
or control barriers, and does not upload images.

## Backup and restore

```bash
scripts/backup.sh backups        # database + stored images
scripts/restore.sh backups/<timestamp>
```

Back up `.env` separately and securely. The scripts need a POSIX shell (Linux, or Git Bash / WSL on Windows).

## Not provided

Barrier hardware control, automatic deletion of old images, metrics/monitoring, high availability.

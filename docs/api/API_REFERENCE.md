# API Reference

The authoritative, always-current contract is the generated OpenAPI document:
`GET /api/v1/openapi.json` (Swagger UI at `/docs`). This page summarises conventions and lists
implemented endpoints only.

## Conventions

- Base path `/api/v1`. Breaking changes get a new version prefix.
- Every response carries `X-Request-ID` (client may send a safe one: `[A-Za-z0-9._-]{1,64}`).
- Errors always use one envelope:

```json
{ "error": { "code": "validation_error", "message": "Request validation failed",
             "details": [{ "loc": ["query", "limit"], "msg": "...", "type": "int_parsing" }],
             "request_id": "4f1c..." } }
```

`code` is stable and machine-readable; `message` is for humans; 500 responses never include internal details.

## Implemented endpoints

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/api/v1/health/live` | none | Liveness: `{"status":"ok"}` |
| GET | `/api/v1/health/ready` | none | Readiness report; 200 when `ready`/`degraded`, 503 when `not_ready` |
| GET | `/api/v1/system/info` | none | Name, version, environment, git commit |

Health endpoints are unauthenticated by design (probes). Their detail strings are redacted of credentials.

### Recognition (`/api/v1/recognition`)

> **No authentication yet.** Until Phase 3, these endpoints answer `403 authentication_not_configured`
> when `ANPR_ENVIRONMENT=production`. They work in development/test only.

| Method | Path | Description |
|---|---|---|
| POST | `/recognition/image` | multipart `file`. Waits up to `ANPR_RECOGNITION_WAIT_S` (default 20 s). `200` with the job when it finished (status `completed` or `failed`), `202` when still processing. |
| POST | `/recognition/jobs` | multipart `file`. Queues and returns `202` immediately. |
| GET | `/recognition/jobs/{job_id}` | Job status, image metadata, quality, timings, model versions, results. |
| GET | `/recognition/jobs/{job_id}/image` | Original image bytes. |
| GET | `/recognition/results` | Search: `plate` (substring, any digit script; matches original or corrected text), `decision`, `review_status`, `created_from`, `created_to`, `limit` (1–200), `offset`. Returns `{items,total,limit,offset}`. |
| GET | `/recognition/results/{id}` | Result with review history. |
| GET | `/recognition/results/{id}/crop` | Plate crop (JPEG). |
| POST | `/recognition/results/{id}/review` | `{"action":"confirm"\|"correct"\|"reject","corrected_text"?,"reason"?}`. Corrections are normalised and must match a registered plate format (`422 invalid_plate` otherwise). Original OCR fields are never changed. |
| GET | `/recognition/engine` | Which models a worker (or the API process in inline mode) has loaded; `503` when no worker answers. |

Upload errors: `413 file_too_large|image_too_large`, `415 unsupported_type`, `422 corrupt_image|empty_file`.
Job failure codes: `engine_unavailable` (model missing/unloadable — message says which), `processing_error`
(internal; details only in logs).

Result fields: `raw_text` (exact OCR output), `normalized_text`, `display_text` (Persian digits),
`detection_confidence`, `ocr_confidence`, `validation_score`, `confidence`, `validation{status,format,category,parts,issues}`,
`decision`, `review_status`, `corrected_text`, `final_text`. Media are served only through these endpoints;
storage paths are never returned.

## Authentication and tenancy (Phase 3)

All endpoints except `health/*`, `auth/login` and `auth/refresh` need `Authorization: Bearer <access_token>`.
Users with several memberships (and platform super admins) select the organisation with `X-Organization-ID`.

| Method and path | Permission |
|---|---|
| `POST auth/login`, `auth/refresh`, `auth/logout`, `auth/password`, `GET auth/me` | own account |
| `GET/POST organizations`, `PATCH organizations/{id}` | platform super admin |
| `GET/POST branches`, `PATCH branches/{id}` | `branch:read` / `branch:write` |
| `GET/POST users`, `PATCH users/{id}` | `user:read` / `user:write` |
| `GET/POST cameras`, `GET/PATCH cameras/{id}` | `camera:read` / `camera:write` |
| `GET/POST vehicles`, `GET/PATCH vehicles/{id}`, `GET vehicles/{id}/history` | `vehicle:read` / `vehicle:write` |
| `recognition/*` | `recognition:read` / `submit` / `review` |
| `GET audit-logs` | `audit:read` |

The role to permission matrix is in `apps/api/app/modules/identity/permissions.py`. Recognition uploads take
optional `branch_id` / `camera_id` query parameters. The review body no longer has a `reviewer` field: the
signed-in user is recorded. Camera stream URLs are write-only.

## Traffic, access, parking and edge

| Method and path | Permission |
|---|---|
| `GET events` (`plate`, `camera_id`), `POST events` (manual passage) | `recognition:read` / `review` |
| `GET/POST access/rules`, `PATCH/DELETE access/rules/{id}`, `POST access/check` (dry run) | `access:read` / `access:write` |
| `GET access/decisions`, `POST access/decisions` (operator override) | `access:read` / `recognition:review` |
| `GET/POST parking/facilities`, `PATCH parking/facilities/{id}`, `GET parking/occupancy` | `parking:read` / `parking:write` |
| `GET parking/sessions`, `POST parking/sessions/{id}/close` | `parking:read` / `parking:write` |
| `GET alerts`, `PATCH alerts/{id}` (acknowledge) | `recognition:read` / `review` |
| `GET analytics/overview`, `GET reports/traffic`, `GET reports/parking` (CSV) | `recognition:read` / `parking:read` |
| `POST cameras/{id}/test` | `camera:write` |
| `GET/POST api-keys`, `DELETE api-keys/{id}` | `user:write` |
| `POST edge/events` | header `X-API-Key`; repeat-safe by `source_event_id` |

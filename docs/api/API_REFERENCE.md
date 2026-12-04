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

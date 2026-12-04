# Database Schema

PostgreSQL 16, SQLAlchemy 2, Alembic (`apps/api/migrations`). All primary keys are UUIDs, all
timestamps `timestamptz` in UTC, constraint names follow a fixed naming convention.
Images are never stored in the database — only storage keys.

## Migrations

| Revision | Content | Downgrade |
|---|---|---|
| `0001` | extensions `pgcrypto`, `citext` | no-op (extensions may be shared) |
| `0002` | `model_versions`, `recognition_runs`, `recognition_results`, `recognition_reviews` | drops the four tables |

Rollback strategy: every migration has a tested downgrade (CI runs base → head on a fresh database;
`test_migrations_downgrade_and_upgrade_roundtrip` runs head → base → head). Destructive production
rollbacks require a backup first (Phase 8 adds backup/restore tooling).

## Tables

### `model_versions`
One row per distinct model (`kind` detector|ocr, `name`, `version`) — unique. `sha256` of the weights file
when known, `framework`, `details` (JSONB: device, input size, layout…), `first_seen_at`.

### `recognition_runs`
One per submitted image. `status` queued → processing → completed|failed (check constraint). Image metadata
(`content_type` from magic bytes, `image_sha256`, `width`, `height`, storage `image_key`, sanitised
`original_filename`), `quality` and `timings_ms` (JSONB), `processing_duration_ms`, `error_code`/`error_message`,
FKs to the detector and OCR `model_versions` that produced it, `started_at`, `completed_at`.
Indexes: `created_at`, `status`.

### `recognition_results`
One per detected plate (`run_id`, `plate_index` unique). Box, `crop_key`, `deskew_angle`;
`detection_confidence`, `ocr_confidence` (nullable), `validation_score`, `confidence`;
`raw_text` (exact OCR output), `normalized_text`, `display_text`; `validation_status`, `plate_format`,
`plate_category`, `plate_parts` / `validation_issues` (JSONB); `decision` (auto_accept|review|reject);
`review_status` (none|pending|confirmed|corrected|rejected); `corrected_text`; `final_text`
(= corrected or normalised, used for search). Indexes: `final_text`, `normalized_text`, `review_status`, `created_at`.
The original recognition columns are never updated after insert.

### `recognition_reviews`
Append-only review history: `action` (confirm|correct|reject), `previous_status`, `new_status`,
`previous_text`, `corrected_text`, `reason`, `reviewer` (free text until users exist — Phase 3 adds a user FK),
`created_at`.

## Not yet present

Organisation scoping (`organization_id` + RLS) arrives with the tenancy module in Phase 3 and will be added to
these tables by migration. Retention/deletion jobs for images and plate data: Phase 8.

"""Celery tasks."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from app.core.config import get_settings
from app.database import models as _models  # noqa: F401 - register every table for foreign keys
from app.worker.celery_app import celery_app


@celery_app.task(name="system.heartbeat")
def heartbeat() -> dict[str, str]:
    """Round-trip task used to verify that a worker consumes from the broker."""
    return {"status": "ok", "timestamp": datetime.now(UTC).isoformat()}


@celery_app.task(name="recognition.process_run", acks_late=True)
def process_recognition_run(run_id: str) -> str:
    """Run the recognition pipeline for a queued run. Idempotent (re-delivery is harmless)."""
    from app.database.session import Database
    from app.modules.recognition.service import process_run
    from app.services.storage import LocalFileStorage

    settings = get_settings()

    async def _run() -> str:
        # A fresh engine per task: each task runs in its own event loop.
        db = Database(settings, pool_size=1)
        try:
            return await process_run(
                db.sessionmaker, LocalFileStorage(settings.storage_root), settings, uuid.UUID(run_id)
            )
        finally:
            await db.dispose()

    return asyncio.run(_run())


@celery_app.task(name="recognition.engine_status")
def recognition_engine_status() -> dict[str, Any]:
    """Report (loading if necessary) the models held by this worker process."""
    from app.modules.recognition.engine import engine_status

    return engine_status(get_settings(), load=True)

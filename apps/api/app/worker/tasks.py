"""Celery tasks."""

from __future__ import annotations

from datetime import UTC, datetime

from app.worker.celery_app import celery_app


@celery_app.task(name="system.heartbeat")
def heartbeat() -> dict[str, str]:
    """Round-trip task used to verify that a worker consumes from the broker."""
    return {"status": "ok", "timestamp": datetime.now(UTC).isoformat()}

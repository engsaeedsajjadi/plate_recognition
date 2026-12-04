"""Celery application used by background AI/report workers.

Start a worker with::

    celery -A app.worker.celery_app worker --loglevel=INFO
"""

from __future__ import annotations

from celery import Celery

from app.core.config import Settings, get_settings


def create_celery(settings: Settings) -> Celery:
    app = Celery(
        "anpr", broker=settings.broker_url, backend=settings.result_backend, include=["app.worker.tasks"]
    )
    app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_acks_late=True,  # a task is re-delivered if a worker dies mid-way
        worker_prefetch_multiplier=1,  # fair dispatch for long AI tasks
        result_expires=60 * 60 * 24,
        broker_connection_retry_on_startup=True,
    )
    return app


# Module-level instance for the `celery -A app.worker.celery_app worker` command and task registration.
celery_app = create_celery(get_settings())

"""FastAPI application factory.

Run locally::

    uvicorn app.main:app --app-dir apps/api --reload
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse, register_error_handlers
from app.core.logging import configure_logging
from app.database.session import Database
from app.middleware.request_context import RequestContextMiddleware, SecurityHeadersMiddleware
from app.modules.cameras.router import router as cameras_router
from app.modules.health.router import router as health_router
from app.modules.identity.auth_router import router as auth_router
from app.modules.identity.router import router as identity_router
from app.modules.recognition.router import router as recognition_router
from app.modules.traffic.router import router as traffic_router
from app.modules.vehicles.router import router as vehicles_router
from app.services.redis_client import create_redis
from app.services.storage import LocalFileStorage
from app.worker.celery_app import create_celery

log = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.db = Database(settings)
        app.state.redis = create_redis(settings)
        app.state.celery = create_celery(settings)
        app.state.storage = LocalFileStorage(settings.storage_root)
        log.info("API starting", extra={"environment": settings.environment.value, "version": __version__})
        try:
            yield
        finally:
            app.state.celery.close()
            await app.state.redis.aclose()
            await app.state.db.dispose()
            log.info("API stopped")

    docs = settings.enable_docs
    app = FastAPI(
        title=settings.app_name,
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url=f"{settings.api_prefix}/openapi.json" if docs else None,
        responses={500: {"model": ErrorResponse}},
    )

    register_error_handlers(app)

    # Order: the last added middleware runs first. Request context wraps everything.
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type", "X-Request-ID", "X-Organization-ID", "X-API-Key"],
            expose_headers=["X-Request-ID"],
        )
    app.add_middleware(SecurityHeadersMiddleware, hsts=settings.is_production)
    app.add_middleware(RequestContextMiddleware)

    app.include_router(health_router, prefix=settings.api_prefix)
    for router in (
        auth_router,
        identity_router,
        cameras_router,
        vehicles_router,
        recognition_router,
        traffic_router,
    ):
        app.include_router(router, prefix=settings.api_prefix)
    return app


app = create_app()

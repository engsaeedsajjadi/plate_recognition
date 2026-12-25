"""Health and system information endpoints."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app import __version__
from app.modules.health.service import ReadinessReport, check_readiness

router = APIRouter(tags=["system"])


class LivenessResponse(BaseModel):
    status: Literal["ok"] = "ok"


class SystemInfo(BaseModel):
    name: str
    version: str
    environment: str
    git_commit: str | None


@router.get("/health/live", response_model=LivenessResponse, summary="Liveness probe")
async def liveness() -> LivenessResponse:
    """The process is up and serving requests. Does not touch dependencies."""
    return LivenessResponse()


@router.get(
    "/health/ready",
    response_model=ReadinessReport,
    summary="Readiness probe",
    responses={503: {"model": ReadinessReport, "description": "A critical dependency is unavailable"}},
)
async def readiness(request: Request, response: Response) -> ReadinessReport:
    """Checks PostgreSQL, the migration state, Redis and (non-critically) the Celery workers."""
    state = request.app.state
    settings = state.settings
    report = await check_readiness(
        state.db.engine,
        state.redis,
        state.celery,
        timeout_s=settings.health_check_timeout_s,
        check_worker=settings.health_check_worker,
    )
    if report.status == "not_ready":
        response.status_code = 503
    return report


@router.get("/system/info", response_model=SystemInfo, summary="Build and environment information")
async def system_info(request: Request) -> SystemInfo:
    settings = request.app.state.settings
    return SystemInfo(
        name=settings.app_name,
        version=__version__,
        environment=settings.environment.value,
        git_commit=settings.git_commit,
    )

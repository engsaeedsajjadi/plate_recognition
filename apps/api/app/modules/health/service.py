"""Dependency checks for liveness/readiness probes."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from functools import lru_cache
from pathlib import Path
from typing import Literal

import anyio
from alembic.config import Config
from alembic.script import ScriptDirectory
from celery import Celery
from pydantic import BaseModel
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.logging import redact

log = logging.getLogger(__name__)

ALEMBIC_INI = Path(__file__).resolve().parents[3] / "alembic.ini"

CheckStatus = Literal["ok", "error", "skipped"]


class CheckResult(BaseModel):
    status: CheckStatus
    critical: bool
    latency_ms: float | None = None
    detail: str | None = None


class ReadinessReport(BaseModel):
    status: Literal["ready", "degraded", "not_ready"]
    checks: dict[str, CheckResult]


@lru_cache
def expected_schema_heads() -> frozenset[str]:
    config = Config(str(ALEMBIC_INI))
    return frozenset(ScriptDirectory.from_config(config).get_heads())


async def _timed(
    name: str, critical: bool, timeout_s: float, probe: Callable[[], Awaitable[str | None]]
) -> tuple[str, CheckResult]:
    started = time.perf_counter()
    try:
        async with asyncio.timeout(timeout_s):
            detail = await probe()
        status: CheckStatus = "ok"
    except TimeoutError:
        status, detail = "error", f"timed out after {timeout_s}s"
    except Exception as exc:  # report, never crash the probe endpoint
        status, detail = "error", redact(f"{type(exc).__name__}: {exc}")
        log.warning("Health check failed", extra={"check": name, "error": detail})
    latency = round((time.perf_counter() - started) * 1000, 2)
    return name, CheckResult(status=status, critical=critical, latency_ms=latency, detail=detail)


async def check_readiness(
    engine: AsyncEngine, redis: Redis, celery: Celery, *, timeout_s: float, check_worker: bool
) -> ReadinessReport:
    async def database() -> str | None:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return None

    async def schema() -> str | None:
        async with engine.connect() as conn:
            exists = (await conn.execute(text("SELECT to_regclass('alembic_version') IS NOT NULL"))).scalar()
            current = (
                set((await conn.execute(text("SELECT version_num FROM alembic_version"))).scalars())
                if exists
                else set()
            )
        expected = expected_schema_heads()
        if current != expected:
            raise RuntimeError(
                f"database schema at {sorted(current) or 'none'}, expected {sorted(expected)}; run migrations"
            )
        return ",".join(sorted(current))

    async def cache() -> str | None:
        if not await redis.ping():
            raise RuntimeError("PING returned false")
        return None

    async def worker() -> str | None:
        # limit=1 returns as soon as one worker answers; without it ping always waits the full timeout.
        replies = await anyio.to_thread.run_sync(
            lambda: celery.control.ping(timeout=timeout_s * 0.75, limit=1)
        )
        if not replies:
            raise RuntimeError("no Celery worker replied")
        return "at least one worker replied"

    probes = [
        _timed("database", True, timeout_s, database),
        _timed("schema", True, timeout_s, schema),
        _timed("redis", True, timeout_s, cache),
    ]
    if check_worker:
        probes.append(_timed("worker", False, timeout_s, worker))

    checks = dict(await asyncio.gather(*probes))
    if not check_worker:
        checks["worker"] = CheckResult(status="skipped", critical=False, detail="disabled by configuration")

    if any(c.status == "error" and c.critical for c in checks.values()):
        overall: Literal["ready", "degraded", "not_ready"] = "not_ready"
    elif any(c.status == "error" for c in checks.values()):
        overall = "degraded"
    else:
        overall = "ready"
    return ReadinessReport(status=overall, checks=checks)

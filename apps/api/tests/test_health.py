from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import asyncpg
from httpx import AsyncClient

from tests.conftest import API_DIR, TEST_DATABASE_URL, TEST_REDIS_URL


async def test_liveness(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_with_real_dependencies(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")
    body = response.json()
    assert response.status_code == 200, body
    assert body["status"] == "ready"
    assert body["checks"]["database"]["status"] == "ok"
    assert body["checks"]["schema"]["status"] == "ok"
    assert body["checks"]["redis"]["status"] == "ok"
    assert body["checks"]["worker"]["status"] == "skipped"


async def test_readiness_fails_when_redis_is_down(client_factory) -> None:
    async with client_factory(redis_url="redis://127.0.0.1:1/0", health_check_timeout_s=1.0) as client:
        response = await client.get("/api/v1/health/ready")
    body = response.json()
    assert response.status_code == 503
    assert body["status"] == "not_ready"
    assert body["checks"]["redis"]["status"] == "error"
    assert body["checks"]["database"]["status"] == "ok"


async def test_readiness_detects_unmigrated_schema(client_factory) -> None:
    admin_dsn = TEST_DATABASE_URL.replace("+asyncpg", "")
    name = f"anpr_empty_{uuid.uuid4().hex[:8]}"
    conn = await asyncpg.connect(admin_dsn)
    await conn.execute(f'CREATE DATABASE "{name}"')
    try:
        empty_url = TEST_DATABASE_URL.rsplit("/", 1)[0] + f"/{name}"
        async with client_factory(database_url=empty_url) as client:
            response = await client.get("/api/v1/health/ready")
        body = response.json()
        assert response.status_code == 503
        assert body["checks"]["database"]["status"] == "ok"
        assert body["checks"]["schema"]["status"] == "error"
        assert "run migrations" in body["checks"]["schema"]["detail"]
    finally:
        await conn.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await conn.close()


async def test_error_detail_does_not_leak_database_password(client_factory) -> None:
    bad_url = "postgresql+asyncpg://anpr:super-secret-pw@127.0.0.1:1/anpr"
    async with client_factory(database_url=bad_url, health_check_timeout_s=1.0) as client:
        response = await client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert "super-secret-pw" not in response.text


async def test_system_info(client: AsyncClient) -> None:
    response = await client.get("/api/v1/system/info")
    assert response.status_code == 200
    body = response.json()
    assert body["environment"] == "test"
    assert body["version"]


async def test_readiness_sees_real_celery_worker(client_factory, tmp_path: Path) -> None:
    env = {
        **os.environ,
        "ANPR_REDIS_URL": TEST_REDIS_URL,
        "ANPR_DATABASE_URL": TEST_DATABASE_URL,
        "PYTHONPATH": str(API_DIR),
    }
    worker = subprocess.Popen(  # noqa: S603, ASYNC220 - fixed argv, background process, test only
        [
            sys.executable,
            "-m",
            "celery",
            "-A",
            "app.worker.celery_app",
            "worker",
            "--pool=solo",
            "--loglevel=WARNING",
            f"--hostname=test-{uuid.uuid4().hex[:6]}@%h",
        ],
        cwd=API_DIR,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=(tmp_path / "worker.log").open("w"),
    )
    try:
        deadline = time.monotonic() + 30
        status = None
        async with client_factory(health_check_worker=True, health_check_timeout_s=2.0) as client:
            while time.monotonic() < deadline:
                body = (await client.get("/api/v1/health/ready")).json()
                status = body["checks"]["worker"]["status"]
                if status == "ok":
                    break
                await asyncio.sleep(1)
        assert status == "ok", (tmp_path / "worker.log").read_text()
        assert body["status"] == "ready"
    finally:
        worker.terminate()
        worker.wait(timeout=15)

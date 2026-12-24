"""Test fixtures. Tests run against real PostgreSQL and Redis.

Configure with:
    ANPR_TEST_DATABASE_URL  (default postgresql+asyncpg://anpr:anpr_dev_password@127.0.0.1:5432/anpr_test)
    ANPR_TEST_REDIS_URL     (default redis://127.0.0.1:6379/15)
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.core.config import Environment, Settings
from app.main import create_app

API_DIR = Path(__file__).resolve().parents[1]
TEST_DATABASE_URL = os.environ.get(
    "ANPR_TEST_DATABASE_URL", "postgresql+asyncpg://anpr:anpr_dev_password@127.0.0.1:5432/anpr_test"
)
TEST_REDIS_URL = os.environ.get("ANPR_TEST_REDIS_URL", "redis://127.0.0.1:6379/15")


def alembic_config(database_url: str) -> Config:
    config = Config(str(API_DIR / "alembic.ini"))
    config.attributes["database_url"] = database_url
    config.attributes["skip_logging_config"] = True
    return config


def make_settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "environment": Environment.TEST,
        "database_url": TEST_DATABASE_URL,
        "redis_url": TEST_REDIS_URL,
        "health_check_worker": False,
        "log_format": "console",
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


async def _client_for(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app, raise_app_exceptions=False)
        async with AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    async for c in _client_for(create_app(make_settings())):
        yield c


@pytest.fixture
def client_factory():
    """Build a client for an app with custom settings: ``async with client_factory(...) as c``."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def factory(app: FastAPI | None = None, **overrides: object) -> AsyncIterator[AsyncClient]:
        app = app or create_app(make_settings(**overrides))
        async for c in _client_for(app):
            yield c

    return factory


ADMIN_EMAIL = "root@example.test"
ADMIN_PASSWORD = "correct-horse-battery"

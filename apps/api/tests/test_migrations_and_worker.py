from __future__ import annotations

import asyncio

import asyncpg
from alembic import command
from alembic.script import ScriptDirectory

from app.modules.health.service import expected_schema_heads
from app.worker.tasks import heartbeat
from tests.conftest import TEST_DATABASE_URL, alembic_config


def test_single_migration_head() -> None:
    heads = ScriptDirectory.from_config(alembic_config(TEST_DATABASE_URL)).get_heads()
    assert len(heads) == 1
    assert frozenset(heads) == expected_schema_heads()


def test_migrations_downgrade_and_upgrade_roundtrip() -> None:
    # Sync test: Alembic's env.py runs its own event loop.
    config = alembic_config(TEST_DATABASE_URL)
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    async def inspect() -> tuple[str, set[str]]:
        conn = await asyncpg.connect(TEST_DATABASE_URL.replace("+asyncpg", ""))
        try:
            version = await conn.fetchval("SELECT version_num FROM alembic_version")
            extensions = {r["extname"] for r in await conn.fetch("SELECT extname FROM pg_extension")}
        finally:
            await conn.close()
        return version, extensions

    version, extensions = asyncio.run(inspect())
    assert version in expected_schema_heads()
    assert {"pgcrypto", "citext"} <= extensions


def test_heartbeat_task_runs_eagerly() -> None:
    result = heartbeat.apply().get()
    assert result["status"] == "ok"

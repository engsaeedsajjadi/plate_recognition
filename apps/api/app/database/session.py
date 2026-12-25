"""Async SQLAlchemy engine/session management."""

from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings


class Database:
    def __init__(self, settings: Settings, *, pool_size: int | None = None) -> None:
        self.engine: AsyncEngine = create_async_engine(
            settings.database_url,
            pool_size=pool_size or settings.database_pool_size,
            pool_pre_ping=True,
            echo=settings.database_echo,
            # All timestamps are stored and compared in UTC.
            connect_args={"server_settings": {"timezone": "UTC", "application_name": "anpr-api"}},
        )
        self.sessionmaker = async_sessionmaker(self.engine, expire_on_commit=False)

    async def session(self) -> AsyncIterator[AsyncSession]:
        """FastAPI dependency: one session per request, committed by the caller, rolled back on error."""
        async with self.sessionmaker() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    async def dispose(self) -> None:
        await self.engine.dispose()

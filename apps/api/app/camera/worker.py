"""Live ANPR service: ``python -m app.camera.worker``. Run exactly one instance per installation.

Reads every active camera that has a stream URL, keeps its connection status up to date and records
passages. Cameras added, changed or disabled through the API are picked up within a few seconds.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import UTC, datetime

import anyio
from sqlalchemy import select, update

from ai.errors import ModelUnavailableError
from app.camera.processor import CameraInfo, CameraProcessor
from app.camera.source import CaptureSource, Source
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.core.security import decrypt_secret
from app.database import models as _models  # noqa: F401  (register every table)
from app.database.session import Database
from app.modules.cameras.models import Camera
from app.modules.recognition.engine import get_pipeline
from app.modules.traffic.models import Alert
from app.services.storage import LocalFileStorage

log = logging.getLogger(__name__)

_RELOAD_S = 10.0
_HEARTBEAT_S = 10.0
_MAX_BACKOFF_S = 60.0


async def set_connection(db: Database, info: CameraInfo, state: str) -> None:
    """Store the camera state; raise one alert when a camera goes offline."""
    async with db.sessionmaker() as session:
        previous = await session.scalar(
            select(Camera.connection).where(Camera.id == info.id).with_for_update()
        )
        values: dict = {"connection": state, "updated_at": Camera.updated_at}
        if state == "online":
            values["last_seen_at"] = datetime.now(UTC)
        await session.execute(update(Camera).where(Camera.id == info.id).values(**values))
        if state == "offline" and previous != "offline":
            name = await session.scalar(select(Camera.name).where(Camera.id == info.id))
            session.add(
                Alert(
                    organization_id=info.organization_id,
                    branch_id=info.branch_id,
                    kind="camera_offline",
                    severity="warning",
                    message=f"Camera offline: {name}",
                )
            )
        await session.commit()


async def stream(
    db: Database,
    processor: CameraProcessor,
    source: Source,
    stop: asyncio.Event,
) -> None:
    """Feed frames until the source ends or ``stop`` is set."""
    loop = asyncio.get_running_loop()
    beat = 0.0
    while not stop.is_set():
        got = await anyio.to_thread.run_sync(source.read, processor.settings.camera_interval_s)
        if got is None:
            break
        if loop.time() >= beat:
            await set_connection(db, processor.camera, "online")
            beat = loop.time() + _HEARTBEAT_S
        await processor.feed(*got)
    await processor.flush()


async def watch(db: Database, processor: CameraProcessor, url: str, stop: asyncio.Event) -> None:
    backoff = 2.0
    info = processor.camera
    while not stop.is_set():
        try:
            source = await anyio.to_thread.run_sync(CaptureSource, url)
            try:
                backoff = 2.0
                await stream(db, processor, source, stop)
            finally:
                source.close()
        except ConnectionError:
            log.warning("Camera stream unavailable", extra={"camera_id": str(info.id)})
        except Exception:
            # the URL holds credentials and may appear in library messages: log the camera only
            log.error("Camera processing failed", extra={"camera_id": str(info.id)}, exc_info=True)
        if stop.is_set():
            break
        await set_connection(db, info, "offline")
        try:
            await asyncio.wait_for(stop.wait(), backoff)
        except TimeoutError:
            backoff = min(backoff * 2, _MAX_BACKOFF_S)


async def run(settings: Settings, stop: asyncio.Event) -> None:
    db = Database(settings)
    storage = LocalFileStorage(settings.storage_root)
    tasks: dict = {}  # camera id -> (fingerprint, stop event, task)
    try:
        while not stop.is_set():
            try:
                pipeline = await anyio.to_thread.run_sync(get_pipeline, settings)
            except ModelUnavailableError as exc:
                log.error("Recognition engine unavailable", extra={"error": str(exc)})
                pipeline = None
            if pipeline is not None:
                async with db.sessionmaker() as session:
                    cameras = list(
                        await session.scalars(
                            select(Camera).where(Camera.is_active, Camera.stream_url_encrypted.is_not(None))
                        )
                    )
                wanted = {c.id: (c.stream_url_encrypted, c.direction, c.branch_id) for c in cameras}
                for camera_id, (fingerprint, halt, task) in list(tasks.items()):
                    if wanted.get(camera_id) != fingerprint or task.done():
                        halt.set()
                        await asyncio.wait([task], timeout=15)
                        task.cancel()
                        del tasks[camera_id]
                for camera in cameras:
                    if camera.id in tasks:
                        continue
                    url = decrypt_secret(settings, camera.stream_url_encrypted)
                    if url is None:
                        log.error(
                            "Stream URL cannot be decrypted (encryption key changed?)",
                            extra={"camera_id": str(camera.id)},
                        )
                        continue
                    info = CameraInfo(camera.id, camera.organization_id, camera.branch_id, camera.direction)
                    processor = CameraProcessor(info, settings, db.sessionmaker, storage, pipeline)
                    halt = asyncio.Event()
                    task = asyncio.create_task(watch(db, processor, url, halt))
                    tasks[camera.id] = (wanted[camera.id], halt, task)
            try:
                await asyncio.wait_for(stop.wait(), _RELOAD_S)
            except TimeoutError:
                pass
    finally:
        for _, halt, _task in tasks.values():
            halt.set()
        if tasks:
            _, pending = await asyncio.wait([t for _, _, t in tasks.values()], timeout=15)
            for task in pending:
                task.cancel()
        await db.dispose()


async def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for name in ("SIGINT", "SIGTERM"):
        try:
            loop.add_signal_handler(getattr(signal, name), stop.set)
        except NotImplementedError:  # Windows: Ctrl+C cancels the main task instead
            pass
    log.info("Camera service starting")
    await run(settings, stop)


if __name__ == "__main__":
    asyncio.run(main())

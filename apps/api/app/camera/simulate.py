"""Camera simulator: run a recorded video through the live pipeline for one registered camera.

    python -m app.camera.simulate --camera-id <uuid> --video clip.mp4

Events, access decisions and parking sessions are written exactly as for a live camera.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

from app.camera.processor import CameraInfo, CameraProcessor
from app.camera.source import CaptureSource
from app.core.config import Settings, get_settings
from app.database import models as _models  # noqa: F401
from app.database.session import Database
from app.modules.cameras.models import Camera
from app.modules.recognition.engine import get_pipeline
from app.services.storage import LocalFileStorage


async def simulate(settings: Settings, camera_id: uuid.UUID, video: str) -> int:
    db = Database(settings)
    try:
        async with db.sessionmaker() as session:
            camera = await session.get(Camera, camera_id)
        if camera is None:
            raise LookupError("camera not found")
        info = CameraInfo(camera.id, camera.organization_id, camera.branch_id, camera.direction)
        processor = CameraProcessor(
            info, settings, db.sessionmaker, LocalFileStorage(settings.storage_root), get_pipeline(settings)
        )
        source = CaptureSource(video)
        total = 0
        try:
            while (got := source.read(settings.camera_interval_s)) is not None:
                total += await processor.feed(*got)
        finally:
            source.close()
        return total + await processor.flush()
    finally:
        await db.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--camera-id", type=uuid.UUID, required=True)
    parser.add_argument("--video", required=True)
    args = parser.parse_args()
    try:
        total = asyncio.run(simulate(get_settings(), args.camera_id, args.video))
    except (LookupError, ConnectionError) as exc:
        sys.exit(f"error: {exc}")
    print(f"Recorded {total} passage(s)")


if __name__ == "__main__":
    main()

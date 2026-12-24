"""Frames of one camera → voted plate passages → evidence, traffic event, access and parking."""

from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime

import anyio
import numpy as np
from sqlalchemy.ext.asyncio import async_sessionmaker

from ai.pipelines import ImageRecognition, RecognitionPipeline
from ai.preprocessing import assess_quality
from ai.tracking import PlateTracker, Vote
from app.core.config import Settings
from app.modules.recognition.service import Origin, save_camera_recognition
from app.modules.traffic import service
from app.services.storage import Storage

log = logging.getLogger(__name__)

# the loaded models are shared by all cameras of the process and are not thread-safe
_inference = threading.Lock()


@dataclass(frozen=True)
class CameraInfo:
    id: uuid.UUID
    organization_id: uuid.UUID
    branch_id: uuid.UUID
    direction: str
    """in | out | both ("both" cannot tell which way a vehicle goes, so events are "unknown")."""


class CameraProcessor:
    def __init__(
        self,
        camera: CameraInfo,
        settings: Settings,
        sessionmaker: async_sessionmaker,
        storage: Storage,
        pipeline: RecognitionPipeline,
    ) -> None:
        self.camera = camera
        self.settings = settings
        self.sessionmaker = sessionmaker
        self.storage = storage
        self.pipeline = pipeline
        self.tracker = PlateTracker(min_reads=settings.camera_min_reads)

    def _recognise(self, frame: np.ndarray) -> ImageRecognition:
        with _inference:
            return self.pipeline.run(frame)

    async def feed(self, frame: np.ndarray, seconds: float) -> int:
        """Process one frame; returns how many passages were recorded."""
        recognition = await anyio.to_thread.run_sync(self._recognise, frame)
        votes = self.tracker.update(recognition.plates, frame, seconds)
        return await self._record(votes)

    async def flush(self) -> int:
        """Report plates still being tracked (end of a video or lost connection)."""
        votes = self.tracker.update([], None, float("inf"))
        return await self._record(votes)

    async def _record(self, votes: list[Vote]) -> int:
        recorded = 0
        for vote in votes:
            validation = vote.plate.validation
            if validation.status == "unknown":
                continue  # not a plate format: noise
            certain = (
                validation.status == "valid"
                and vote.reads >= self.settings.camera_min_reads
                and vote.agreement >= 0.6
                and vote.confidence >= self.settings.policy_auto_accept
            )
            decision = "auto_accept" if certain else "review"
            plate = replace(vote.plate, index=0, confidence=round(vote.confidence, 4), decision=decision)
            frame = vote.frame
            assert isinstance(frame, np.ndarray)
            evidence = ImageRecognition(
                assess_quality(frame), [plate], self.pipeline.detector.info, self.pipeline.ocr.info, {}
            )
            direction = self.camera.direction if self.camera.direction in ("in", "out") else "unknown"
            async with self.sessionmaker() as session:
                result = await service.record_passage(
                    session,
                    self.settings,
                    service.Passage(
                        organization_id=self.camera.organization_id,
                        branch_id=self.camera.branch_id,
                        camera_id=self.camera.id,
                        plate=vote.text,
                        confidence=plate.confidence,
                        certain=certain,
                        direction=direction,
                        occurred_at=datetime.now(UTC),
                        source="camera",
                    ),
                )
                if not result.duplicate:
                    origin = Origin(self.camera.organization_id, self.camera.branch_id, self.camera.id, None)
                    run = await save_camera_recognition(session, self.storage, origin, frame, evidence)
                    await session.refresh(run, ["results"])
                    result.event.result_id = run.results[0].id
                    recorded += 1
                await session.commit()
        return recorded

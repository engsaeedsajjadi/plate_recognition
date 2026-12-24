"""Edge agent: durable outbox and delivery rules (no network)."""

from __future__ import annotations

import asyncio
from pathlib import Path

from ai.pipelines import RecognitionPipeline
from ai.tests.fakes import FakeDetector, FakeOcr
from ai.types import BoundingBox, Detection, OcrResult
from app.edge.agent import EdgeCamera, Outbox, flush, watch
from tests.conftest import make_settings


def test_events_survive_outage_and_restart(tmp_path: Path) -> None:
    path = str(tmp_path / "outbox.db")
    outbox = Outbox(path)
    outbox.add({"n": 1})
    outbox.add({"n": 2})

    def down(body: dict) -> int:
        raise ConnectionRefusedError

    assert flush(outbox, down) == 0
    assert flush(outbox, lambda body: 503) == 0
    assert flush(outbox, lambda body: 401) == 0
    outbox.close()

    reopened = Outbox(path)
    received: list[int] = []
    assert flush(reopened, lambda body: received.append(body["n"]) or 200) == 2
    assert received == [1, 2] and reopened.pending() == []


def test_a_rejected_event_does_not_block_the_queue(tmp_path: Path) -> None:
    outbox = Outbox(str(tmp_path / "outbox.db"))
    outbox.add({"n": 1})
    outbox.add({"n": 2})
    assert flush(outbox, lambda body: 422 if body["n"] == 1 else 200) == 1
    assert outbox.pending() == []


async def test_agent_queues_a_passage_from_a_source(tmp_path: Path) -> None:
    class Frames:
        def __init__(self, url: str) -> None:
            self.left = 5

        def read(self, skip_s: float):
            import numpy as np

            self.left -= 1
            return None if self.left < 0 else (np.zeros((200, 300, 3), dtype=np.uint8), 5.0 - self.left)

        def close(self) -> None: ...

    pipeline = RecognitionPipeline(
        FakeDetector([Detection(BoundingBox(20, 50, 180, 95), 0.99)]), FakeOcr([OcrResult("12ب34567", 0.99)])
    )
    outbox = Outbox(str(tmp_path / "outbox.db"))
    camera = EdgeCamera("rtsp://example.invalid/stream", "in")
    await watch(camera, make_settings(), pipeline, outbox, asyncio.Lock(), Frames, forever=False)
    [(_, body)] = outbox.pending()
    assert body["plate"] == "12ب34567" and body["direction"] == "in" and body["certain"] is True

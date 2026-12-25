"""Edge agent: read local cameras, keep passages on disk and deliver them to the central server.

    ANPR_EDGE_CONFIG=edge.json python -m app.edge.agent

edge.json (holds credentials: keep it readable by the service account only):
    {"server": "https://anpr.example.com", "api_key": "anpr_...", "outbox": "edge-outbox.db",
     "cameras": [{"id": "<camera uuid or null>", "url": "rtsp://...", "direction": "in"}]}

Passages survive network outages and restarts in a SQLite outbox and are delivered at least once;
the server ignores repeats. Access decisions are made by the server: while offline the agent only
records, it does not open barriers. Evidence images are not uploaded.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import sys
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from ai.pipelines import RecognitionPipeline
from ai.tracking import PlateTracker, Vote
from app.camera.source import CaptureSource, Source
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.modules.recognition.engine import get_pipeline

log = logging.getLogger("app.edge")


class Outbox:
    """Durable queue. A row is deleted only after the server has accepted it."""

    def __init__(self, path: str) -> None:
        self._db = sqlite3.connect(path)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS outbox (id INTEGER PRIMARY KEY, body TEXT NOT NULL, rejected TEXT)"
        )
        self._db.commit()

    def add(self, body: dict) -> None:
        with self._db:
            self._db.execute("INSERT INTO outbox (body) VALUES (?)", (json.dumps(body),))

    def pending(self, limit: int = 50) -> list[tuple[int, dict]]:
        rows = self._db.execute(
            "SELECT id, body FROM outbox WHERE rejected IS NULL ORDER BY id LIMIT ?", (limit,)
        )
        return [(row_id, json.loads(body)) for row_id, body in rows]

    def delivered(self, row_id: int) -> None:
        with self._db:
            self._db.execute("DELETE FROM outbox WHERE id = ?", (row_id,))

    def reject(self, row_id: int, reason: str) -> None:
        with self._db:
            self._db.execute("UPDATE outbox SET rejected = ? WHERE id = ?", (reason[:500], row_id))

    def close(self) -> None:
        self._db.close()


Send = Callable[[dict], int]
"""Deliver one event and return the HTTP status (raise OSError when unreachable)."""


def http_sender(server: str, api_key: str) -> Send:
    if not server.startswith(("https://", "http://")):
        raise ValueError("server must be an http(s) URL")
    url = server.rstrip("/") + "/api/v1/edge/events"

    def send(body: dict) -> int:
        request = urllib.request.Request(  # noqa: S310 (scheme checked above)
            url,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "X-API-Key": api_key},
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
                return response.status
        except urllib.error.HTTPError as exc:
            return exc.code

    return send


def flush(outbox: Outbox, send: Send) -> int:
    """Deliver queued events in order; stop at the first temporary failure. Returns the number sent."""
    sent = 0
    for row_id, body in outbox.pending():
        try:
            status = send(body)
        except OSError:
            break
        if 200 <= status < 300:
            outbox.delivered(row_id)
            sent += 1
        elif status in (400, 404, 409, 413, 422):
            # this event can never be accepted: keep it for inspection, do not block the queue
            log.error("Server rejected an event", extra={"status": status, "row": row_id})
            outbox.reject(row_id, f"HTTP {status}")
        else:  # authentication, rate limit or server trouble: retry later
            log.warning("Delivery postponed", extra={"status": status})
            break
    return sent


@dataclass(frozen=True)
class EdgeCamera:
    url: str
    direction: str = "unknown"
    id: str | None = None


def event_body(vote: Vote, camera: EdgeCamera, settings: Settings) -> dict | None:
    validation = vote.plate.validation
    if validation.status == "unknown":
        return None
    certain = (
        validation.status == "valid"
        and vote.reads >= settings.camera_min_reads
        and vote.agreement >= 0.6
        and vote.confidence >= settings.policy_auto_accept
    )
    return {
        "source_event_id": uuid.uuid4().hex,
        "plate": vote.text,
        "direction": camera.direction if camera.direction in ("in", "out") else "unknown",
        "confidence": round(vote.confidence, 4),
        "certain": certain,
        "occurred_at": datetime.now(UTC).isoformat(),
        "camera_id": camera.id,
    }


async def watch(
    camera: EdgeCamera,
    settings: Settings,
    pipeline: RecognitionPipeline,
    outbox: Outbox,
    lock: asyncio.Lock,
    open_source: Callable[[str], Source] = CaptureSource,
    forever: bool = True,
) -> None:
    def queue(votes: list[Vote]) -> None:
        for vote in votes:
            if body := event_body(vote, camera, settings):
                outbox.add(body)

    backoff = 2.0
    while True:
        tracker = PlateTracker(min_reads=settings.camera_min_reads)
        try:
            source = await asyncio.to_thread(open_source, camera.url)
            try:
                while got := await asyncio.to_thread(source.read, settings.camera_interval_s):
                    backoff = 2.0
                    async with lock:  # one inference at a time: the models are not thread-safe
                        recognition = await asyncio.to_thread(pipeline.run, got[0])
                    queue(tracker.update(recognition.plates, None, got[1]))
            finally:
                source.close()
        except ConnectionError:
            log.warning("Camera unavailable", extra={"camera": camera.id})
        queue(tracker.update([], None, float("inf")))
        if not forever:
            return
        await asyncio.sleep(backoff)
        backoff = min(backoff * 2, 60.0)


async def deliver(outbox: Outbox, send: Send) -> None:
    while True:
        # sqlite connections stay on this thread; a send blocks for at most its 10 s timeout
        flush(outbox, send)
        await asyncio.sleep(3)


async def run(config: dict, settings: Settings) -> None:
    cameras = [EdgeCamera(c["url"], c.get("direction", "unknown"), c.get("id")) for c in config["cameras"]]
    send = http_sender(config["server"], config["api_key"])
    outbox = Outbox(config.get("outbox", "edge-outbox.db"))
    pipeline = get_pipeline(settings)
    lock = asyncio.Lock()
    try:
        await asyncio.gather(
            deliver(outbox, send), *(watch(c, settings, pipeline, outbox, lock) for c in cameras)
        )
    finally:
        outbox.close()


def main() -> None:
    path = os.environ.get("ANPR_EDGE_CONFIG")
    if not path:
        sys.exit("error: set ANPR_EDGE_CONFIG to the path of the edge configuration file")
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_format)
    asyncio.run(run(json.loads(Path(path).read_text(encoding="utf-8")), settings))


if __name__ == "__main__":
    main()

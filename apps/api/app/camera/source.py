"""Frame sources (RTSP/HTTP streams and video files) read with OpenCV's FFmpeg backend.

Stream URLs carry credentials: they are never logged, and FFmpeg's own logging is silenced.
"""

from __future__ import annotations

import os
from typing import Protocol

# must be set before OpenCV opens its first stream
os.environ.setdefault("OPENCV_FFMPEG_CAPTURE_OPTIONS", "rtsp_transport;tcp")
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")
os.environ.setdefault("OPENCV_LOG_LEVEL", "SILENT")

import cv2
import numpy as np

_TIMEOUT_MS = 8000


class Source(Protocol):
    def read(self, skip_s: float) -> tuple[np.ndarray, float] | None:
        """Block until a frame about ``skip_s`` seconds later. Returns (frame, seconds) or None at the end."""

    def close(self) -> None: ...


class CaptureSource:
    def __init__(self, url: str) -> None:
        params = [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, _TIMEOUT_MS, cv2.CAP_PROP_READ_TIMEOUT_MSEC, _TIMEOUT_MS]
        self._capture = cv2.VideoCapture(url, cv2.CAP_FFMPEG, params)
        if not self._capture.isOpened():
            self._capture.release()
            raise ConnectionError("could not open the stream")
        fps = self._capture.get(cv2.CAP_PROP_FPS)
        self._fps = fps if 1 <= fps <= 120 else 25.0
        self._frames = 0

    def read(self, skip_s: float) -> tuple[np.ndarray, float] | None:
        # grab() every frame so a live stream does not build up delay; decode only the wanted one
        for _ in range(max(1, round(skip_s * self._fps))):
            if not self._capture.grab():
                return None
            self._frames += 1
        ok, frame = self._capture.retrieve()
        return (frame, self._frames / self._fps) if ok else None

    def close(self) -> None:
        self._capture.release()


def probe(url: str) -> tuple[int, int] | None:
    """(width, height) of the first frame, or None when the stream cannot be read."""
    try:
        source = CaptureSource(url)
    except ConnectionError:
        return None
    try:
        got = source.read(0)
        return None if got is None else (int(got[0].shape[1]), int(got[0].shape[0]))
    finally:
        source.close()

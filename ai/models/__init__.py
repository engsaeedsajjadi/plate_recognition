"""Model file locations and fingerprints.

Model weights are never committed to Git. ``yolov3-license-plate/`` holds the Darknet cfg and class
names; the operator places ``yolov3-license-plate.weights`` there (or points the configuration at
another path).
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parent
YOLOV3_DIR = MODELS_DIR / "yolov3-license-plate"
YOLOV3_CFG = YOLOV3_DIR / "yolov3-license-plate.cfg"
YOLOV3_NAMES = YOLOV3_DIR / "license_plate.names"
YOLOV3_WEIGHTS = YOLOV3_DIR / "yolov3-license-plate.weights"


@lru_cache(maxsize=16)
def _sha256(path: str, size: int, mtime_ns: int) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def file_sha256(path: Path | str) -> str:
    """SHA-256 of a model file, cached per (path, size, mtime) so workers hash each file once."""
    stat = Path(path).stat()
    return _sha256(str(path), stat.st_size, stat.st_mtime_ns)

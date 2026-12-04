"""YOLOv3 (Darknet cfg + weights) detector executed with OpenCV DNN.

This is the detector of the original ``pelak.py``. OpenCV 5 removed the Darknet importer, so it
requires OpenCV 4.x. For new models prefer :class:`ai.detection.onnx.OnnxYoloDetector`.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from ai.detection.base import DetectorConfig, non_max_suppression, validate_box
from ai.errors import ModelUnavailableError
from ai.models import file_sha256
from ai.types import BoundingBox, Detection, ModelInfo

log = logging.getLogger(__name__)


class DarknetOpenCVDetector:
    def __init__(
        self,
        cfg_path: Path,
        weights_path: Path,
        config: DetectorConfig | None = None,
        *,
        device: Literal["cpu", "cuda"] = "cpu",
        name: str = "yolov3-license-plate",
    ) -> None:
        if not hasattr(cv2.dnn, "readNetFromDarknet"):
            raise ModelUnavailableError(
                f"OpenCV {cv2.__version__} has no Darknet importer; install opencv-python-headless<5"
            )
        for path in (cfg_path, weights_path):
            if not Path(path).is_file():
                raise ModelUnavailableError(f"model file not found: {path}")

        self.config = config or DetectorConfig()
        try:
            self._net = cv2.dnn.readNetFromDarknet(str(cfg_path), str(weights_path))
        except cv2.error as exc:
            raise ModelUnavailableError(f"cannot load Darknet model: {exc}") from exc
        if device == "cuda":
            self._net.setPreferableBackend(cv2.dnn.DNN_BACKEND_CUDA)
            self._net.setPreferableTarget(cv2.dnn.DNN_TARGET_CUDA)
        self._output_layers = self._net.getUnconnectedOutLayersNames()
        # cv2.dnn.Net is not safe for concurrent forward passes.
        self._lock = threading.Lock()

        sha = file_sha256(weights_path)
        self.info = ModelInfo(
            kind="detector",
            name=name,
            version=sha[:12],
            framework=f"opencv-dnn-darknet/{cv2.__version__}",
            sha256=sha,
            metadata={"device": device, "input_size": str(self.config.input_size)},
        )
        log.info("Detector loaded", extra={"model": self.info.key, "device": device})

    def detect(self, image: np.ndarray) -> list[Detection]:
        height, width = image.shape[:2]
        size = self.config.input_size
        blob = cv2.dnn.blobFromImage(image, 1 / 255.0, (size, size), swapRB=True, crop=False)
        with self._lock:
            self._net.setInput(blob)
            outputs = self._net.forward(self._output_layers)

        boxes: list[BoundingBox] = []
        scores: list[float] = []
        for output in outputs:
            # rows: cx, cy, w, h (relative), objectness, class scores (already × objectness in OpenCV)
            if output.size == 0:
                continue
            class_scores = output[:, 5:].max(axis=1)
            for row, score in zip(
                output[class_scores > self.config.confidence_threshold],
                class_scores[class_scores > self.config.confidence_threshold],
                strict=True,
            ):
                cx, cy, w, h = row[:4] * (width, height, width, height)
                box = validate_box(cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2, width, height, self.config)
                if box is not None:
                    boxes.append(box)
                    scores.append(float(score))
        return non_max_suppression(boxes, scores, self.config)

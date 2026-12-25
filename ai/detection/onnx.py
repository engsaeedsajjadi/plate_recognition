"""YOLO plate detector exported to ONNX, executed with ONNX Runtime (CPU, optionally CUDA).

Supported output layouts (single-class or multi-class; the best class score is used):

- ``yolov8``: one output of shape (1, 4 + C, N) — cx, cy, w, h in input pixels, then class scores
  (no objectness). This is the Ultralytics YOLOv8/YOLO11 export format.
- ``yolov5``: one output of shape (1, N, 5 + C) — cx, cy, w, h in input pixels, objectness, class
  scores. Score = objectness × class score.

Input: RGB, letterboxed to a square ``input_size``, scaled to [0, 1], NCHW float32.
No ONNX plate model ships with this repository; see docs/architecture/AI_PIPELINE.md.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Literal

import cv2
import numpy as np

from ai.detection.base import DetectorConfig, non_max_suppression, validate_box
from ai.errors import ModelUnavailableError
from ai.models import file_sha256
from ai.preprocessing import letterbox
from ai.types import BoundingBox, Detection, ModelInfo

log = logging.getLogger(__name__)

Layout = Literal["yolov8", "yolov5"]


class OnnxYoloDetector:
    def __init__(
        self,
        model_path: Path,
        config: DetectorConfig | None = None,
        *,
        layout: Layout = "yolov8",
        device: Literal["cpu", "cuda"] = "cpu",
        name: str | None = None,
        intra_op_threads: int | None = None,
    ) -> None:
        try:
            import onnxruntime as ort
        except ImportError as exc:  # optional dependency
            raise ModelUnavailableError("onnxruntime is not installed (pip install '.[onnx]')") from exc
        if not Path(model_path).is_file():
            raise ModelUnavailableError(f"model file not found: {model_path}")

        self.config = config or DetectorConfig()
        self.layout = layout
        options = ort.SessionOptions()
        if intra_op_threads:
            options.intra_op_num_threads = intra_op_threads
        providers = ["CPUExecutionProvider"]
        if device == "cuda":
            if "CUDAExecutionProvider" not in ort.get_available_providers():
                raise ModelUnavailableError("CUDA requested but onnxruntime has no CUDAExecutionProvider")
            providers.insert(0, "CUDAExecutionProvider")
        # InferenceSession.run is thread-safe; no lock needed.
        self._session = ort.InferenceSession(str(model_path), options, providers=providers)
        self._input_name = self._session.get_inputs()[0].name

        sha = file_sha256(model_path)
        self.info = ModelInfo(
            kind="detector",
            name=name or Path(model_path).stem,
            version=sha[:12],
            framework=f"onnxruntime/{ort.__version__}",
            sha256=sha,
            metadata={"layout": layout, "device": device, "input_size": str(self.config.input_size)},
        )
        log.info("Detector loaded", extra={"model": self.info.key, "providers": providers})

    def detect(self, image: np.ndarray) -> list[Detection]:
        height, width = image.shape[:2]
        size = self.config.input_size
        boxed, scale, (pad_x, pad_y) = letterbox(image, (size, size), border=cv2.BORDER_CONSTANT)
        tensor = cv2.cvtColor(boxed, cv2.COLOR_BGR2RGB).astype(np.float32).transpose(2, 0, 1)[None] / 255.0
        (output,) = self._session.run(None, {self._input_name: tensor})[:1]
        rows = self._rows(np.asarray(output))

        boxes: list[BoundingBox] = []
        scores: list[float] = []
        for cx, cy, w, h, score in rows[rows[:, 4] > self.config.confidence_threshold]:
            # undo letterbox: input pixels -> original pixels
            x1, y1 = (cx - w / 2 - pad_x) / scale, (cy - h / 2 - pad_y) / scale
            x2, y2 = (cx + w / 2 - pad_x) / scale, (cy + h / 2 - pad_y) / scale
            box = validate_box(x1, y1, x2, y2, width, height, self.config)
            if box is not None:
                boxes.append(box)
                scores.append(float(score))
        return non_max_suppression(boxes, scores, self.config)

    def _rows(self, output: np.ndarray) -> np.ndarray:
        """Return an (N, 5) array of cx, cy, w, h, score."""
        if output.ndim != 3 or output.shape[0] != 1:
            raise ValueError(f"unexpected detector output shape {output.shape}")
        if self.layout == "yolov8":
            preds = output[0].T  # (N, 4 + C)
            score = preds[:, 4:].max(axis=1)
        else:
            preds = output[0]  # (N, 5 + C)
            score = preds[:, 4] * preds[:, 5:].max(axis=1)
        return np.column_stack([preds[:, :4], score])

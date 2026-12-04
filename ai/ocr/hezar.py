"""Hezar CRNN Persian licence-plate recogniser (``hezarai/crnn-fa-64x256-license-plate-recognition``).

Behaviour verified from the hezar 1.0 source: ``Model.predict(list_of_rgb_arrays, return_scores=True)``
returns ``Image2TextOutput(text, score)`` per image, where ``score`` is the mean over time steps of the
max softmax probability (used here as plate-level confidence). Per-character confidences are not exposed.
The model is downloaded from the Hugging Face Hub on first load unless ``model_id`` is a local path.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Sequence
from typing import Any

import numpy as np

from ai.errors import ModelUnavailableError
from ai.ocr.base import OcrConfig, prepare_crop
from ai.types import ModelInfo, OcrResult

log = logging.getLogger(__name__)

DEFAULT_MODEL_ID = "hezarai/crnn-fa-64x256-license-plate-recognition"


def _field(item: Any, name: str) -> Any:
    if isinstance(item, dict):
        return item.get(name)
    return getattr(item, name, None)


class HezarCrnnOcr:
    def __init__(
        self,
        model_id: str = DEFAULT_MODEL_ID,
        config: OcrConfig | None = None,
        *,
        device: str = "cpu",
        cache_dir: str | None = None,
    ) -> None:
        """``cache_dir`` lets offline installations point at a pre-populated model cache."""
        try:
            import hezar
            from hezar.models import Model
        except ImportError as exc:
            raise ModelUnavailableError("hezar is not installed (pip install '.[ocr]')") from exc
        self.config = config or OcrConfig()
        try:
            self._model = Model.load(model_id, device=device, cache_dir=cache_dir)
        except Exception as exc:  # network, missing cache, incompatible version
            raise ModelUnavailableError(f"cannot load OCR model {model_id!r}: {exc}") from exc
        self._lock = threading.Lock()  # torch modules are not guaranteed re-entrant across threads
        self.info = ModelInfo(
            kind="ocr",
            name=model_id,
            version=f"hezar-{hezar.__version__}",
            framework="hezar/torch",
            metadata={"device": device, "resize_mode": self.config.resize_mode},
        )
        log.info("OCR model loaded", extra={"model": self.info.key, "device": device})

    def recognize(self, crops: Sequence[np.ndarray]) -> list[OcrResult]:
        results: list[OcrResult] = []
        for start in range(0, len(crops), self.config.batch_size):
            batch = [prepare_crop(c, self.config) for c in crops[start : start + self.config.batch_size]]
            with self._lock:
                outputs = self._model.predict(batch, return_scores=True)
            if len(outputs) != len(batch):
                raise RuntimeError(f"OCR returned {len(outputs)} results for {len(batch)} crops")
            for output in outputs:
                text = _field(output, "text")
                score = _field(output, "score")
                results.append(
                    OcrResult(
                        text=str(text) if text is not None else "",
                        confidence=float(score) if score is not None else None,
                    )
                )
        return results

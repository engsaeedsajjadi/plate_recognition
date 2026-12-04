"""Hezar adapter contract tests.

The real model cannot be downloaded in CI, so these tests install a stand-in ``hezar`` module that
records what the adapter sends and returns outputs shaped like hezar 1.0's ``Image2TextOutput``.
They verify the adapter's wiring (batching, colour order, sizing, score handling), not OCR quality.
"""

from __future__ import annotations

import os
import sys
import types
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar

import cv2
import numpy as np
import pytest

from ai.errors import ModelUnavailableError
from ai.ocr import OcrConfig, prepare_crop


@dataclass
class Image2TextOutput:
    text: str
    score: float | None = None


class StubModel:
    loaded_with: ClassVar[dict] = {}

    def __init__(self) -> None:
        self.calls: list[tuple[list[np.ndarray], dict]] = []

    @classmethod
    def load(cls, model_id: str, **kwargs):
        cls.loaded_with = {"model_id": model_id, **kwargs}
        if model_id == "broken":
            raise OSError("network unreachable")
        return cls()

    def predict(self, images, **kwargs):
        self.calls.append((images, kwargs))
        outputs = []
        for i, _ in enumerate(images):
            outputs.append(
                {"text": f"12ب3456{i}", "score": 0.9} if i % 2 else Image2TextOutput("64د87112", 0.97)
            )
        return outputs


@pytest.fixture
def stub_hezar(monkeypatch: pytest.MonkeyPatch):
    hezar = types.ModuleType("hezar")
    hezar.__version__ = "1.0.0-stub"
    models = types.ModuleType("hezar.models")
    models.Model = StubModel
    monkeypatch.setitem(sys.modules, "hezar", hezar)
    monkeypatch.setitem(sys.modules, "hezar.models", models)
    return StubModel


def test_prepare_crop_modes() -> None:
    crop = np.zeros((30, 60, 3), np.uint8)
    crop[..., 0] = 255  # blue in BGR
    for mode in ("letterbox", "stretch"):
        out = prepare_crop(crop, OcrConfig(resize_mode=mode))
        assert out.shape == (64, 256, 3)
    unchanged = prepare_crop(crop, OcrConfig(resize_mode="none"))
    assert unchanged.shape == crop.shape
    assert unchanged[0, 0].tolist() == [0, 0, 255]  # converted to RGB


def test_letterbox_does_not_distort_characters() -> None:
    crop = np.zeros((50, 100, 3), np.uint8)
    cv2.circle(crop, (50, 25), 20, (255, 255, 255), -1)
    out = prepare_crop(crop, OcrConfig(resize_mode="letterbox"))
    ys, xs = np.nonzero(out[..., 0] > 127)
    width, height = xs.max() - xs.min() + 1, ys.max() - ys.min() + 1
    assert abs(width - height) <= 2  # the circle is still a circle


def test_hezar_adapter_batches_and_reads_scores(stub_hezar) -> None:
    from ai.ocr.hezar import HezarCrnnOcr

    ocr = HezarCrnnOcr("some/model", OcrConfig(batch_size=2), device="cpu", cache_dir="/models")
    assert stub_hezar.loaded_with == {"model_id": "some/model", "device": "cpu", "cache_dir": "/models"}
    crops = [np.zeros((20, 80, 3), np.uint8) for _ in range(3)]

    results = ocr.recognize(crops)

    assert [len(images) for images, _ in ocr._model.calls] == [2, 1]
    assert all(kwargs == {"return_scores": True} for _, kwargs in ocr._model.calls)
    assert all(img.shape == (64, 256, 3) for images, _ in ocr._model.calls for img in images)
    assert [r.text for r in results] == ["64د87112", "12ب34561", "64د87112"]
    assert [r.confidence for r in results] == pytest.approx([0.97, 0.9, 0.97])
    assert ocr.info.kind == "ocr" and ocr.info.version == "hezar-1.0.0-stub"


def test_hezar_load_failure_is_reported(stub_hezar) -> None:
    from ai.ocr.hezar import HezarCrnnOcr

    with pytest.raises(ModelUnavailableError, match="network unreachable"):
        HezarCrnnOcr("broken")


def test_hezar_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    from ai.ocr.hezar import HezarCrnnOcr

    monkeypatch.setitem(sys.modules, "hezar", None)
    with pytest.raises(ModelUnavailableError, match="not installed"):
        HezarCrnnOcr()


SAMPLES = Path(__file__).resolve().parents[2] / "samples"


@pytest.mark.requires_ocr_model
@pytest.mark.skipif(
    os.environ.get("ANPR_TEST_OCR_MODEL") != "1",
    reason="set ANPR_TEST_OCR_MODEL=1 where the Hezar model is available",
)
def test_real_hezar_reads_text_from_sample_crops() -> None:
    from ai.ocr.hezar import HezarCrnnOcr

    ocr = HezarCrnnOcr()
    image = cv2.imread(str(SAMPLES / "plate_sample_2.jpg"))
    (result,) = ocr.recognize([image])
    assert result.text
    assert result.confidence is not None and 0 <= result.confidence <= 1

"""The legacy Flask demo now runs on the shared ai engine; these tests use fake models."""

from __future__ import annotations

import io

import cv2
import numpy as np
import pytest

pytest.importorskip("flask")

import pelak
from ai.pipelines import RecognitionPipeline
from ai.tests.fakes import FakeDetector, FakeOcr
from ai.types import BoundingBox, Detection, OcrResult


def _jpeg() -> bytes:
    image = np.random.default_rng(0).integers(0, 255, size=(200, 400, 3), dtype=np.uint8)
    return cv2.imencode(".jpg", image)[1].tobytes()


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setattr(pelak, "UPLOAD_DIR", tmp_path)
    return pelak.app.test_client()


def post(client, data: bytes, name: str = "car.jpg"):
    return client.post("/", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")


def test_plate_rendered_with_persian_digits(client, monkeypatch: pytest.MonkeyPatch) -> None:
    pipeline = RecognitionPipeline(
        FakeDetector([Detection(BoundingBox(10, 10, 210, 60), 0.93)]), FakeOcr([OcrResult("64د87112", 0.97)])
    )
    monkeypatch.setattr(pelak, "_pipeline", pipeline)
    html = post(client, _jpeg()).get_data(as_text=True)
    assert "iran-plate" in html and "۶۴" in html and "۸۷۱" in html and "۱۲" in html
    assert "اطمینان تشخیص پلاک: 93" in html


def test_missing_model_shows_clear_error(client, monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    monkeypatch.setattr(pelak, "_pipeline", None)
    monkeypatch.setenv("ANPR_DETECTOR_WEIGHTS", str(tmp_path / "none.weights"))
    monkeypatch.setattr(pelak, "YOLOV3_WEIGHTS", tmp_path / "none.weights")
    monkeypatch.setattr(pelak, "BASE_DIR", tmp_path)
    html = post(client, _jpeg()).get_data(as_text=True)
    assert "مدل تشخیص در دسترس نیست" in html


@pytest.mark.parametrize(
    ("data", "name", "message"), [(b"hello", "a.jpg", "معتبر نیست"), (b"x", "a.txt", "فقط فایل تصویری")]
)
def test_rejects_bad_files(client, data: bytes, name: str, message: str) -> None:
    assert message in post(client, data, name).get_data(as_text=True)

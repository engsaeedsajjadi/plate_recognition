from __future__ import annotations

import numpy as np
import pytest

from ai.pipelines import ConfidencePolicy, RecognitionPipeline
from ai.tests.fakes import FakeDetector, FakeOcr
from ai.types import BoundingBox, Detection, OcrResult
from ai.validation import PlateValidator


@pytest.fixture
def image() -> np.ndarray:
    rng = np.random.default_rng(3)
    return rng.integers(0, 255, size=(300, 600, 3), dtype=np.uint8)


def test_multiple_plates_with_decisions(image: np.ndarray) -> None:
    detector = FakeDetector(
        [
            Detection(BoundingBox(10, 10, 210, 60), 0.98),
            Detection(BoundingBox(300, 100, 500, 150), 0.9),
            Detection(BoundingBox(50, 200, 250, 250), 0.6),
        ]
    )
    ocr = FakeOcr(
        [
            OcrResult("۶۴د۸۷۱۱۲", 0.97),  # valid, high -> auto
            OcrResult("12چ34567", 0.95),  # unregistered letter -> review
            OcrResult("xx", 0.4),  # garbage, low -> reject
        ]
    )
    result = RecognitionPipeline(detector, ocr).run(image)

    assert ocr.batches == [3]  # one batched OCR call
    assert [p.decision for p in result.plates] == ["auto_accept", "review", "reject"]
    first = result.plates[0]
    assert first.raw_text == "۶۴د۸۷۱۱۲"
    assert first.normalized_text == "64د87112"
    assert first.detection_confidence == 0.98
    assert first.ocr_confidence == 0.97
    assert first.confidence == pytest.approx(0.98 * 0.97 * 1.0, abs=1e-4)
    assert first.crop.shape[2] == 3
    assert result.detector.name == "fake-detector" and result.ocr.name == "fake-ocr"
    assert set(result.timings_ms) == {"quality", "detection", "preprocessing", "ocr", "validation"}
    assert result.processing_duration_ms >= 0


def test_no_plates(image: np.ndarray) -> None:
    ocr = FakeOcr([])
    result = RecognitionPipeline(FakeDetector([]), ocr).run(image)
    assert result.plates == []
    assert ocr.batches == []  # OCR not called


def test_valid_plate_with_low_confidence_goes_to_review(image: np.ndarray) -> None:
    pipeline = RecognitionPipeline(
        FakeDetector([Detection(BoundingBox(10, 10, 210, 60), 0.55)]), FakeOcr([OcrResult("12ب34567", 0.6)])
    )
    (plate,) = pipeline.run(image).plates
    assert plate.validation.status == "valid"
    assert plate.decision == "review"  # never silently rejected, never auto-accepted


def test_unknown_ocr_confidence_cannot_auto_accept(image: np.ndarray) -> None:
    pipeline = RecognitionPipeline(
        FakeDetector([Detection(BoundingBox(10, 10, 210, 60), 0.99)]), FakeOcr([OcrResult("12ب34567", None)])
    )
    (plate,) = pipeline.run(image).plates
    assert plate.ocr_confidence is None
    assert plate.decision == "review"


def test_policy_thresholds_are_configurable(image: np.ndarray) -> None:
    pipeline = RecognitionPipeline(
        FakeDetector([Detection(BoundingBox(10, 10, 210, 60), 0.9)]),
        FakeOcr([OcrResult("12ب34567", 0.9)]),
        policy=ConfidencePolicy(auto_accept_at=0.95, review_at=0.5),
        validator=PlateValidator(),
    )
    assert pipeline.run(image).plates[0].decision == "review"
    with pytest.raises(ValueError):
        ConfidencePolicy(auto_accept_at=0.4, review_at=0.5)


def test_empty_ocr_text_is_rejected(image: np.ndarray) -> None:
    pipeline = RecognitionPipeline(
        FakeDetector([Detection(BoundingBox(10, 10, 210, 60), 0.99)]), FakeOcr([OcrResult("", 0.99)])
    )
    assert pipeline.run(image).plates[0].decision == "reject"

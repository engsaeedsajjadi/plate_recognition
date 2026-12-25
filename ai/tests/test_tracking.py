from ai.pipelines.image import PlateRecognition
from ai.tracking import PlateTracker
from ai.types import BoundingBox
from ai.validation import PlateValidator


def read(text: str, confidence: float = 0.9, x: int = 0) -> PlateRecognition:
    validation = PlateValidator().validate(text)
    return PlateRecognition(
        0, BoundingBox(x, 0, x + 100, 40), 0.9, 0.9, validation, confidence, "review", None
    )


def test_majority_reading_wins_and_is_reported_once() -> None:
    tracker = PlateTracker(min_reads=3)
    frames = ["12ب34567", "12ب34561", "12ب34567", "12ب34567", "12ب34567"]
    votes = [v for i, text in enumerate(frames) for v in tracker.update([read(text, x=i * 5)], None, i * 0.5)]
    assert [(v.text, v.reads) for v in votes] == [("12ب34567", 3)]
    assert tracker.update([], None, 100) == []


def test_short_sighting_is_reported_when_the_vehicle_leaves() -> None:
    tracker = PlateTracker(min_reads=3, lost_after_s=2)
    assert tracker.update([read("12ب34567")], None, 0) == []
    assert tracker.update([], None, 1) == []
    votes = tracker.update([], None, 2.5)
    assert [(v.text, v.reads) for v in votes] == [("12ب34567", 1)]
    assert tracker.tracks == []


def test_two_plates_are_tracked_separately() -> None:
    tracker = PlateTracker(min_reads=2)
    both = [read("12ب34567", x=0), read("98ج76543", x=500)]
    tracker.update(both, None, 0)
    assert sorted(v.text for v in tracker.update(both, None, 0.5)) == ["12ب34567", "98ج76543"]

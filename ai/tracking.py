"""Multi-frame voting: follow a plate across frames and report it once, with its most supported reading."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ai.pipelines.image import PlateRecognition
from ai.types import BoundingBox


def iou(a: BoundingBox, b: BoundingBox) -> float:
    w = max(0, min(a.x2, b.x2) - max(a.x1, b.x1))
    h = max(0, min(a.y2, b.y2) - max(a.y1, b.y1))
    union = a.area + b.area - w * h
    return w * h / union if union else 0.0


@dataclass
class Track:
    box: BoundingBox
    first_seen: float
    last_seen: float
    reads: list[PlateRecognition] = field(default_factory=list)
    frame: object = None
    """Frame of the best read, kept as evidence."""
    best: float = -1.0
    emitted: bool = False

    def add(self, plate: PlateRecognition, frame: object, now: float) -> None:
        self.box, self.last_seen = plate.box, now
        if plate.normalized_text:
            self.reads.append(plate)
            if plate.confidence > self.best:
                self.best, self.frame = plate.confidence, frame


@dataclass(frozen=True)
class Vote:
    text: str
    confidence: float
    """Mean confidence of the reads that agree on ``text``."""
    agreement: float
    """Share of all weighted reads that agree."""
    reads: int
    plate: PlateRecognition
    frame: object


def vote(track: Track) -> Vote | None:
    if not track.reads:
        return None
    weights: dict[str, float] = defaultdict(float)
    for read in track.reads:
        weights[read.normalized_text] += read.confidence
    text = max(weights, key=lambda t: weights[t])
    agreeing = [r for r in track.reads if r.normalized_text == text]
    total = sum(weights.values())
    return Vote(
        text=text,
        confidence=sum(r.confidence for r in agreeing) / len(agreeing),
        agreement=weights[text] / total if total else 0.0,
        reads=len(agreeing),
        plate=max(agreeing, key=lambda r: r.confidence),
        frame=track.frame,
    )


class PlateTracker:
    def __init__(self, *, min_reads: int = 3, lost_after_s: float = 2.0, min_iou: float = 0.1) -> None:
        self.min_reads = min_reads
        self.lost_after_s = lost_after_s
        self.min_iou = min_iou
        self.tracks: list[Track] = []

    def update(self, plates: list[PlateRecognition], frame: object, now: float) -> list[Vote]:
        """Add one frame's plates. Returns votes that became final with this frame."""
        free = list(self.tracks)
        for plate in plates:
            match = max(free, key=lambda t: iou(t.box, plate.box), default=None)
            if match is None or iou(match.box, plate.box) < self.min_iou:
                match = Track(plate.box, now, now)
                self.tracks.append(match)
            else:
                free.remove(match)
            match.add(plate, frame, now)

        done: list[Vote] = []
        for track in list(self.tracks):
            lost = now - track.last_seen >= self.lost_after_s
            result = vote(track)
            # Report early once enough reads agree; otherwise when the vehicle leaves the picture.
            ready = result is not None and result.reads >= self.min_reads and result.agreement >= 0.6
            if not track.emitted and result is not None and (ready or lost):
                track.emitted = True
                done.append(result)
            if lost:
                self.tracks.remove(track)
        return done

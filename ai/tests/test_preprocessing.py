from __future__ import annotations

import cv2
import numpy as np
import pytest

from ai.preprocessing import (
    ImageDecodeError,
    assess_quality,
    crop_with_padding,
    decode_image,
    deskew,
    detect_image_type,
    enhance_contrast,
    letterbox,
)
from ai.types import BoundingBox


def encode(image: np.ndarray, ext: str) -> bytes:
    ok, buf = cv2.imencode(ext, image)
    assert ok
    return buf.tobytes()


@pytest.fixture
def photo() -> np.ndarray:
    rng = np.random.default_rng(0)
    return rng.integers(0, 255, size=(120, 200, 3), dtype=np.uint8)


@pytest.mark.parametrize(
    ("ext", "mime"),
    [(".jpg", "image/jpeg"), (".png", "image/png"), (".bmp", "image/bmp"), (".webp", "image/webp")],
)
def test_decode_supported_types(photo: np.ndarray, ext: str, mime: str) -> None:
    data = encode(photo, ext)
    assert detect_image_type(data) == mime
    image, detected = decode_image(data)
    assert detected == mime
    assert image.shape == photo.shape


def test_rejects_non_image_even_with_image_extension() -> None:
    with pytest.raises(ImageDecodeError) as exc:
        decode_image(b"%PDF-1.7 not an image")
    assert exc.value.code == "unsupported_type"


def test_rejects_truncated_image(photo: np.ndarray) -> None:
    data = encode(photo, ".png")[:40]
    with pytest.raises(ImageDecodeError) as exc:
        decode_image(data)
    assert exc.value.code == "corrupt_image"


def test_rejects_empty_and_oversized(photo: np.ndarray) -> None:
    with pytest.raises(ImageDecodeError, match="empty"):
        decode_image(b"")
    data = encode(photo, ".png")
    with pytest.raises(ImageDecodeError) as exc:
        decode_image(data, max_bytes=len(data) - 1)
    assert exc.value.code == "file_too_large"
    with pytest.raises(ImageDecodeError) as exc:
        decode_image(data, max_pixels=100)
    assert exc.value.code == "image_too_large"


def test_quality_flags() -> None:
    dark = np.full((100, 100, 3), 10, dtype=np.uint8)
    q = assess_quality(dark)
    assert {"too_dark", "low_contrast", "blurry"} <= set(q.issues)
    tiny = np.zeros((20, 30, 3), dtype=np.uint8)
    assert "too_small" in assess_quality(tiny).issues


def test_quality_good_image() -> None:
    checker = (np.indices((200, 200)).sum(axis=0) // 10 % 2 * 200 + 25).astype(np.uint8)
    q = assess_quality(cv2.cvtColor(checker, cv2.COLOR_GRAY2BGR))
    assert q.issues == ()
    assert q.as_dict()["width"] == 200


def test_crop_with_padding_clips_to_image() -> None:
    image = np.zeros((100, 200, 3), dtype=np.uint8)
    crop = crop_with_padding(image, BoundingBox(150, 80, 220, 120), pad_ratio=0.1)
    assert crop is not None
    assert crop.shape[:2] == (100 - 76, 200 - 143)
    assert crop_with_padding(image, BoundingBox(300, 300, 310, 310)) is None


def _plate(angle: float) -> np.ndarray:
    canvas = np.zeros((160, 400, 3), dtype=np.uint8)
    cv2.rectangle(canvas, (60, 50), (340, 110), (255, 255, 255), -1)
    matrix = cv2.getRotationMatrix2D((200, 80), angle, 1.0)
    return cv2.warpAffine(canvas, matrix, (400, 160))


@pytest.mark.parametrize("angle", [7.0, -9.0, 15.0, -15.0])
def test_deskew_corrects_rotation(angle: float) -> None:
    rotated = _plate(angle)
    corrected, applied = deskew(rotated)
    assert applied == pytest.approx(-angle, abs=1.0)  # rotation that undoes the tilt
    # After correction the plate's long side is horizontal again: a second pass finds < 1 degree of tilt.
    _, residual = deskew(corrected, min_angle=0.0)
    assert abs(residual) < 1.0


def test_deskew_leaves_straight_or_extreme_crops_alone() -> None:
    _, applied = deskew(_plate(0.0))
    assert applied == 0.0
    _, applied = deskew(_plate(35.0), max_angle=20)
    assert applied == 0.0


def test_letterbox_preserves_aspect_ratio() -> None:
    crop = np.full((40, 100, 3), 200, dtype=np.uint8)  # 2.5:1
    boxed, scale, (left, top) = letterbox(crop, (256, 64))
    assert boxed.shape == (64, 256, 3)
    assert scale == pytest.approx(1.6)
    assert top == 0 and left == (256 - 160) // 2


def test_enhance_contrast_keeps_shape() -> None:
    rng = np.random.default_rng(1)
    image = rng.integers(100, 140, size=(50, 80, 3), dtype=np.uint8)
    out = enhance_contrast(image)
    assert out.shape == image.shape
    assert out.std() > image.std()

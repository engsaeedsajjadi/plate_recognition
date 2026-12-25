"""Image decoding, validation, quality assessment and plate-crop preprocessing (OpenCV, BGR arrays)."""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image

from ai.types import BoundingBox

# Magic-byte signatures; the declared file name / Content-Type is never trusted.
_SIGNATURES: tuple[tuple[str, bytes, int], ...] = (
    ("image/jpeg", b"\xff\xd8\xff", 0),
    ("image/png", b"\x89PNG\r\n\x1a\n", 0),
    ("image/bmp", b"BM", 0),
)

DEFAULT_MAX_BYTES = 15 * 1024 * 1024
DEFAULT_MAX_PIXELS = 40_000_000  # ~ 8000 x 5000


class ImageDecodeError(ValueError):
    """The bytes are not an acceptable image (type, size, corruption)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def detect_image_type(data: bytes) -> str | None:
    for mime, signature, offset in _SIGNATURES:
        if data[offset : offset + len(signature)] == signature:
            return mime
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def decode_image(
    data: bytes, *, max_bytes: int = DEFAULT_MAX_BYTES, max_pixels: int = DEFAULT_MAX_PIXELS
) -> tuple[np.ndarray, str]:
    """Validate and decode an uploaded image. Returns (BGR image, detected MIME type)."""
    if not data:
        raise ImageDecodeError("empty_file", "The file is empty")
    if len(data) > max_bytes:
        raise ImageDecodeError("file_too_large", f"The file exceeds {max_bytes} bytes")
    mime = detect_image_type(data)
    if mime is None:
        raise ImageDecodeError("unsupported_type", "Only JPEG, PNG, WebP and BMP images are accepted")
    # Size from the header: a tiny file can expand to gigabytes once decoded.
    width, height = _header_size(data)
    if width * height > max_pixels:
        raise ImageDecodeError("image_too_large", f"The image exceeds {max_pixels} pixels")
    image = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ImageDecodeError("corrupt_image", "The image could not be decoded")
    return image, mime


def _header_size(data: bytes) -> tuple[int, int]:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)  # we apply our own limit
            with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "BMP")) as header:
                return header.size
    except Image.DecompressionBombError as exc:
        raise ImageDecodeError("image_too_large", "The image has too many pixels") from exc
    except Exception as exc:  # Pillow raises many types for malformed files
        raise ImageDecodeError("corrupt_image", "The image could not be decoded") from exc


@dataclass(frozen=True, slots=True)
class ImageQuality:
    width: int
    height: int
    brightness: float
    """Mean grey level, 0-255."""
    contrast: float
    """Standard deviation of grey levels."""
    sharpness: float
    """Variance of the Laplacian; low values indicate blur."""
    issues: tuple[str, ...] = field(default_factory=tuple)

    def as_dict(self) -> dict[str, object]:
        return {
            "width": self.width,
            "height": self.height,
            "brightness": round(self.brightness, 2),
            "contrast": round(self.contrast, 2),
            "sharpness": round(self.sharpness, 2),
            "issues": list(self.issues),
        }


def assess_quality(
    image: np.ndarray,
    *,
    min_side: int = 64,
    dark_below: float = 40.0,
    bright_above: float = 220.0,
    blur_below: float = 30.0,
    low_contrast_below: float = 15.0,
) -> ImageQuality:
    """Cheap, deterministic quality signals. Issues are warnings; they never block recognition."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    height, width = gray.shape[:2]
    brightness = float(gray.mean())
    contrast = float(gray.std())
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    issues = []
    if min(width, height) < min_side:
        issues.append("too_small")
    if brightness < dark_below:
        issues.append("too_dark")
    if brightness > bright_above:
        issues.append("too_bright")
    if contrast < low_contrast_below:
        issues.append("low_contrast")
    if sharpness < blur_below:
        issues.append("blurry")
    return ImageQuality(width, height, brightness, contrast, sharpness, tuple(issues))


def crop_with_padding(image: np.ndarray, box: BoundingBox, pad_ratio: float = 0.05) -> np.ndarray | None:
    """Crop ``box`` plus a margin so edge characters are not cut. Returns None for an empty crop."""
    height, width = image.shape[:2]
    pad_x, pad_y = int(box.width * pad_ratio), int(box.height * pad_ratio)
    x1, y1 = max(0, box.x1 - pad_x), max(0, box.y1 - pad_y)
    x2, y2 = min(width, box.x2 + pad_x), min(height, box.y2 + pad_y)
    if x2 <= x1 or y2 <= y1:
        return None
    return image[y1:y2, x1:x2].copy()


def deskew(crop: np.ndarray, *, max_angle: float = 20.0, min_angle: float = 1.0) -> tuple[np.ndarray, float]:
    """Correct in-plane rotation of a plate crop.

    Finds the dominant bright/dark plate region (Otsu threshold), fits a rotated rectangle and rotates
    by its angle when it lies in [min_angle, max_angle]. Returns (image, rotation_degrees) where the
    rotation is the counter-clockwise rotation applied (OpenCV convention), 0 when none was applied.
    Full perspective (keystone) correction is not attempted.
    """
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    _, binary = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return crop, 0.0
    largest = max(contours, key=cv2.contourArea)
    if cv2.contourArea(largest) < 0.2 * gray.shape[0] * gray.shape[1]:
        return crop, 0.0

    # Angle of the rectangle's long side, from its corner points (independent of OpenCV's
    # minAreaRect angle convention, which changed between versions). Image y axis points down.
    corners = cv2.boxPoints(cv2.minAreaRect(largest))
    edges = [corners[(i + 1) % 4] - corners[i] for i in range(4)]
    dx, dy = max(edges, key=lambda e: float(np.hypot(*e)))
    angle = float(np.degrees(np.arctan2(dy, dx)))
    while angle > 45:
        angle -= 180 if angle > 135 else 90
    while angle <= -45:
        angle += 180 if angle <= -135 else 90
    if not (min_angle <= abs(angle) <= max_angle):
        return crop, 0.0

    center = (crop.shape[1] / 2, crop.shape[0] / 2)
    matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
    rotated = cv2.warpAffine(
        crop, matrix, (crop.shape[1], crop.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE
    )
    return rotated, float(angle)


def letterbox(
    image: np.ndarray, size: tuple[int, int], *, border: int = cv2.BORDER_REPLICATE
) -> tuple[np.ndarray, float, tuple[int, int]]:
    """Resize to fit ``size`` (width, height) preserving aspect ratio, then pad.

    Returns (image, scale, (pad_left, pad_top)) so coordinates can be mapped back.
    """
    target_w, target_h = size
    height, width = image.shape[:2]
    scale = min(target_w / width, target_h / height)
    new_w, new_h = max(1, round(width * scale)), max(1, round(height * scale))
    interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
    resized = cv2.resize(image, (new_w, new_h), interpolation=interpolation)
    pad_x, pad_y = target_w - new_w, target_h - new_h
    left, top = pad_x // 2, pad_y // 2
    padded = cv2.copyMakeBorder(resized, top, pad_y - top, left, pad_x - left, border, value=(114, 114, 114))
    return padded, scale, (left, top)


def enhance_contrast(image: np.ndarray, clip_limit: float = 2.0) -> np.ndarray:
    """CLAHE on the luminance channel; colours are preserved."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
    lightness, a, b = cv2.split(lab)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=(4, 4))
    return cv2.cvtColor(cv2.merge((clahe.apply(lightness), a, b)), cv2.COLOR_LAB2BGR)

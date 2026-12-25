"""Run the real Persian OCR model on the sample photos (plate boxes marked by hand) and report accuracy.

Needs the OCR model (downloaded from Hugging Face on first use); the detector is not used.
Four photos are a smoke test, not an accuracy measurement.

    python scripts/ocr_check.py samples
"""

from __future__ import annotations

import sys
from pathlib import Path

import cv2

from ai.ocr.base import OcrConfig
from ai.ocr.hezar import HezarCrnnOcr
from ai.preprocessing import crop_with_padding, deskew
from ai.types import BoundingBox
from ai.validation import PlateValidator

SAMPLES = {
    "plate_sample_1.jpg": ((58, 78, 248, 150), "76ج56830"),
    "plate_sample_2.jpg": ((106, 40, 287, 104), "22ق66999"),
    "plate_sample_3.jpg": ((0, 155, 217, 242), "29د72863"),
    "plate_sample_4.jpg": ((33, 270, 577, 373), "87ی16111"),
}


def main(folder: str) -> int:
    ocr, validator = HezarCrnnOcr(), PlateValidator()
    best = 0
    # compare the preprocessing choices; "letterbox + deskew" is the pipeline default
    for mode in ("letterbox", "stretch", "none"):
        for straighten in (True, False):
            ocr.config = OcrConfig(resize_mode=mode)
            correct = 0
            print(f"--- resize={mode} deskew={straighten}")
            for name, (box, expected) in SAMPLES.items():
                image = cv2.imread(str(Path(folder) / name))
                crop = crop_with_padding(image, BoundingBox(*box), 0.02)
                if straighten:
                    crop, _ = deskew(crop)
                result = ocr.recognize([crop])[0]
                read = validator.validate(result.text)
                correct += read.normalized_text == expected
                print(
                    f"{name}: expected={expected} read={read.normalized_text} "
                    f"status={read.status} score={result.confidence:.3f}"
                )
            print(f"exact matches: {correct}/{len(SAMPLES)} (resize={mode} deskew={straighten})")
            best = max(best, correct)
    return 0 if best else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "samples"))

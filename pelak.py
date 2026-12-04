"""پلاک‌یاب: نسخه‌ی نمایشی ساده (Flask) روی همان موتور تشخیص پلتفرم (پکیج ai).

اجرا:  python pelak.py   →  http://127.0.0.1:5000

فایل weights در یکی از این مسیرها جست‌وجو می‌شود (به همین ترتیب):
  1. متغیر محیطی ANPR_DETECTOR_WEIGHTS
  2. ai/models/yolov3-license-plate/yolov3-license-plate.weights
  3. yolov3-license-plate.weights کنار همین فایل (محل قدیمی، برای سازگاری)
"""

from __future__ import annotations

import logging
import os
import time
import uuid
from pathlib import Path

import cv2
from flask import Flask, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

from ai.errors import ModelUnavailableError
from ai.models import YOLOV3_WEIGHTS
from ai.ocr import OcrConfig
from ai.pipelines import EngineSettings, RecognitionPipeline, build_pipeline
from ai.preprocessing import ImageDecodeError, decode_image
from ai.validation import to_persian_digits

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR / "static" / "uploads"
MAX_UPLOAD_MB = 10
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "bmp", "webp"}
UPLOAD_MAX_AGE_S = 60 * 60

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pelak")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


def _weights_path() -> Path:
    candidates = [
        os.environ.get("ANPR_DETECTOR_WEIGHTS"),
        YOLOV3_WEIGHTS,
        BASE_DIR / "yolov3-license-plate.weights",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate)
    return YOLOV3_WEIGHTS  # the engine reports a clear "not found" error


_pipeline: RecognitionPipeline | None = None


def get_pipeline() -> RecognitionPipeline:
    global _pipeline
    if _pipeline is None:
        settings = EngineSettings(
            detector_weights=_weights_path(),
            ocr=OcrConfig(resize_mode=os.environ.get("ANPR_OCR_RESIZE_MODE", "letterbox")),  # type: ignore[arg-type]
        )
        _pipeline = build_pipeline(settings)
    return _pipeline


def process_image(data: bytes, file_id: str) -> tuple[list[dict], str | None]:
    try:
        image, _ = decode_image(data, max_bytes=MAX_UPLOAD_MB * 1024 * 1024)
    except ImageDecodeError:
        return [], "فایل ارسالی یک تصویر معتبر نیست."
    try:
        recognition = get_pipeline().run(image)
    except ModelUnavailableError as exc:
        log.error("مدل در دسترس نیست: %s", exc)
        return [], "مدل تشخیص در دسترس نیست. فایل weights و دسترسی به مدل OCR را بررسی کنید."
    if not recognition.plates:
        return [], "پلاکی در تصویر شناسایی نشد."

    plates = []
    for plate in recognition.plates:
        crop_name = f"{file_id}_plate{plate.index}.jpg"
        cv2.imwrite(str(UPLOAD_DIR / crop_name), plate.crop)
        v = plate.validation
        parts = (
            {k: to_persian_digits(val) for k, val in v.parts.items()} if v.format_name == "standard" else None
        )
        plates.append(
            {
                "image": f"uploads/{crop_name}",
                "confidence": round(plate.detection_confidence * 100),
                "raw": v.display_text if v.normalized_text else plate.raw_text,
                "parts": parts,
            }
        )
    return plates, None


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def cleanup_old_uploads() -> None:
    now = time.time()
    for path in UPLOAD_DIR.iterdir():
        try:
            if path.is_file() and path.name != ".gitkeep" and now - path.stat().st_mtime > UPLOAD_MAX_AGE_S:
                path.unlink()
        except OSError:
            log.warning("could not remove old upload %s", path.name)


@app.errorhandler(RequestEntityTooLarge)
def too_large(_e):
    return render_template(
        "index.html", plates=[], input_image=None, error=f"حجم فایل بیشتر از {MAX_UPLOAD_MB} مگابایت است."
    ), 413


@app.route("/", methods=["GET", "POST"])
def index():
    plates, error, input_image = [], None, None
    if request.method == "POST":
        file = request.files.get("file")
        if file is None or file.filename == "":
            error = "فایلی انتخاب نشده است."
        elif not allowed_file(file.filename):
            error = "فقط فایل تصویری (" + "، ".join(sorted(ALLOWED_EXTENSIONS)) + ") پذیرفته می‌شود."
        else:
            cleanup_old_uploads()
            file_id = uuid.uuid4().hex
            ext = file.filename.rsplit(".", 1)[1].lower()
            data = file.read()
            (UPLOAD_DIR / f"{file_id}_input.{ext}").write_bytes(data)
            input_image = f"uploads/{file_id}_input.{ext}"
            plates, error = process_image(data, file_id)
    return render_template("index.html", plates=plates, input_image=input_image, error=error)


UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

if __name__ == "__main__":
    # debug فقط با متغیر محیطی روشن می‌شود؛ هرگز روی سرور عمومی روشن نکنید
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG", "0") == "1",
    )

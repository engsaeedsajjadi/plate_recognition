"""پلاک‌یاب: تشخیص پلاک خودرو با YOLOv3 و خواندن متن آن با مدل CRNN فارسی Hezar."""

import logging
import os
import re
import threading
import time
import uuid

import cv2
import numpy as np
from flask import Flask, render_template, request
from werkzeug.exceptions import RequestEntityTooLarge

# ---------------------------------------------------------------------------
# تنظیمات و مسیرها (همه نسبت به محل همین فایل، نه پوشه‌ی جاری)
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "yolov3-license-plate.cfg")
WEIGHTS_PATH = os.path.join(BASE_DIR, "yolov3-license-plate.weights")
CLASSES_PATH = os.path.join(BASE_DIR, "license_plate.names")
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOAD_DIR = os.path.join(STATIC_DIR, "uploads")

HEZAR_MODEL_ID = "hezarai/crnn-fa-64x256-license-plate-recognition"
OCR_SIZE = (256, 64)            # (عرض، ارتفاع) ورودی مدل CRNN
YOLO_INPUT_SIZE = int(os.environ.get("YOLO_INPUT_SIZE", 416))  # مضرب ۳۲؛ ۴۱۶ روی نمونه‌ها بهتر از ۶۰۸ جواب داد
CONFIDENCE_THRESHOLD = 0.5
NMS_THRESHOLD = 0.4
CROP_PADDING = 0.05             # کمی حاشیه دور پلاک تا حروف لبه بریده نشوند
MAX_UPLOAD_MB = 10
ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "bmp", "webp"}
UPLOAD_MAX_AGE_S = 60 * 60      # فایل‌های آپلودی قدیمی‌تر از یک ساعت پاک می‌شوند

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("pelak")

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024

# ---------------------------------------------------------------------------
# بارگذاری مدل‌ها فقط یک بار
# ---------------------------------------------------------------------------
with open(CLASSES_PATH, "r", encoding="utf-8") as f:
    CLASSES = [line.strip() for line in f if line.strip()]

if not hasattr(cv2.dnn, "readNetFromDarknet"):
    raise RuntimeError(
        f"OpenCV {cv2.__version__} فایل‌های Darknet (YOLOv3) را پشتیبانی نمی‌کند؛ "
        'نسخه‌ی 4 را نصب کنید:  pip install "opencv-python>=4.8,<5"'
    )
log.info("در حال بارگذاری مدل YOLO ...")
yolo_net = cv2.dnn.readNetFromDarknet(CONFIG_PATH, WEIGHTS_PATH)
yolo_output_layers = yolo_net.getUnconnectedOutLayersNames()

_ocr_model = None
_ocr_load_lock = threading.Lock()
# شبکه‌ی cv2.dnn و مدل torch برای اجرای هم‌زمان از چند thread امن نیستند
_inference_lock = threading.Lock()


def get_ocr_model():
    """مدل Hezar را بار اول (lazy) بارگذاری می‌کند و بعد همان را برمی‌گرداند."""
    global _ocr_model
    if _ocr_model is None:
        with _ocr_load_lock:
            if _ocr_model is None:
                from hezar.models import Model
                log.info("در حال بارگذاری مدل Hezar ...")
                _ocr_model = Model.load(HEZAR_MODEL_ID)
    return _ocr_model


# ---------------------------------------------------------------------------
# OCR
# ---------------------------------------------------------------------------
def preprocess_plate_image(plate_image):
    rgb = cv2.cvtColor(plate_image, cv2.COLOR_BGR2RGB)
    return cv2.resize(rgb, OCR_SIZE)


def extract_text(prediction):
    """متن را از خروجی‌های مختلف Hezar بیرون می‌کشد؛ در هر حالت رشته برمی‌گرداند."""
    while isinstance(prediction, (list, tuple)) and prediction:
        prediction = prediction[0]
    if prediction is None:
        return ""
    if isinstance(prediction, str):
        return prediction
    if hasattr(prediction, "text"):
        return str(prediction.text or "")
    if isinstance(prediction, dict):
        value = prediction.get("text")
        return str(value) if value is not None else ""
    log.warning("خروجی ناشناخته از مدل OCR: %r", prediction)
    return ""


def read_plate_text(plate_image):
    model = get_ocr_model()
    prediction = model.predict(preprocess_plate_image(plate_image))
    return extract_text(prediction)


# ---------------------------------------------------------------------------
# فرمت پلاک ایرانی:  ۲ رقم | حرف | ۳ رقم | ۲ رقم کد استان   مثل 12 ب 345 - 67
# ---------------------------------------------------------------------------
_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_PLATE_RE = re.compile(r"^(\d{2})([^\d]+?)(\d{3})(\d{2})$")
_TO_FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def parse_plate(raw_text):
    """متن خام OCR را به اجزای پلاک تبدیل می‌کند؛ اگر الگو جور نشد None."""
    text = raw_text.translate(_DIGIT_MAP)
    text = re.sub(r"[\s\-_|.]", "", text)
    # اول ترتیب عادی، بعد ترتیب برعکس (اگر متن به‌صورت معکوس خوانده شده باشد)
    for candidate in (text, text[::-1]):
        m = _PLATE_RE.match(candidate)
        if m:
            two, letter, three, region = m.groups()
            return {
                "two": two.translate(_TO_FA),
                "letter": letter,
                "three": three.translate(_TO_FA),
                "region": region.translate(_TO_FA),
            }
    return None


# ---------------------------------------------------------------------------
# تشخیص پلاک
# ---------------------------------------------------------------------------
def detect_plates(image):
    """همه‌ی پلاک‌های تصویر را با YOLO پیدا می‌کند: لیست (x, y, w, h, confidence)."""
    height, width = image.shape[:2]
    blob = cv2.dnn.blobFromImage(image, 1 / 255.0, (YOLO_INPUT_SIZE, YOLO_INPUT_SIZE),
                                 swapRB=True, crop=False)
    yolo_net.setInput(blob)
    outputs = yolo_net.forward(yolo_output_layers)

    boxes, confidences = [], []
    for output in outputs:
        for det in output:
            scores = det[5:]
            class_id = int(np.argmax(scores))
            conf = float(scores[class_id])  # OpenCV امتیاز کلاس را از قبل در objectness ضرب کرده
            if conf > CONFIDENCE_THRESHOLD:
                cx, cy, w, h = det[0:4] * np.array([width, height, width, height])
                boxes.append([int(cx - w / 2), int(cy - h / 2), int(w), int(h)])
                confidences.append(conf)

    indices = cv2.dnn.NMSBoxes(boxes, confidences, CONFIDENCE_THRESHOLD, NMS_THRESHOLD)
    indices = np.array(indices).flatten() if len(indices) else []
    results = [(*boxes[i], confidences[i]) for i in indices]
    results.sort(key=lambda r: r[4], reverse=True)
    return results


def crop_box(image, x, y, w, h):
    height, width = image.shape[:2]
    pad_x, pad_y = int(w * CROP_PADDING), int(h * CROP_PADDING)
    x1, y1 = max(0, x - pad_x), max(0, y - pad_y)
    x2, y2 = min(width, x + w + pad_x), min(height, y + h + pad_y)
    if x2 <= x1 or y2 <= y1:
        return None
    return image[y1:y2, x1:x2]


def process_image(image_path, file_id):
    image = cv2.imread(image_path)
    if image is None:
        return [], "فایل ارسالی یک تصویر معتبر نیست."

    with _inference_lock:
        boxes = detect_plates(image)
        if not boxes:
            return [], "پلاکی در تصویر شناسایی نشد."

        plates = []
        for n, (x, y, w, h, conf) in enumerate(boxes):
            crop = crop_box(image, x, y, w, h)
            if crop is None:
                continue
            crop_name = f"{file_id}_plate{n}.jpg"
            cv2.imwrite(os.path.join(UPLOAD_DIR, crop_name), crop)
            try:
                raw = read_plate_text(crop)
            except Exception:
                log.exception("خطا در خواندن متن پلاک")
                raw = ""
            plates.append({
                "image": f"uploads/{crop_name}",
                "confidence": round(conf * 100),
                "raw": raw,
                "parts": parse_plate(raw),
            })
    log.info("پلاک‌ها: %s", [(p["raw"], p["confidence"]) for p in plates])
    return plates, None


# ---------------------------------------------------------------------------
# مدیریت فایل‌ها
# ---------------------------------------------------------------------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def cleanup_old_uploads():
    now = time.time()
    for name in os.listdir(UPLOAD_DIR):
        path = os.path.join(UPLOAD_DIR, name)
        try:
            if os.path.isfile(path) and now - os.path.getmtime(path) > UPLOAD_MAX_AGE_S:
                os.remove(path)
        except OSError:
            pass


# ---------------------------------------------------------------------------
# وب
# ---------------------------------------------------------------------------
@app.errorhandler(RequestEntityTooLarge)
def too_large(_e):
    return render_template("index.html", plates=[], input_image=None,
                           error=f"حجم فایل بیشتر از {MAX_UPLOAD_MB} مگابایت است."), 413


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
            input_name = f"{file_id}_input.{ext}"
            input_path = os.path.join(UPLOAD_DIR, input_name)
            file.save(input_path)
            input_image = f"uploads/{input_name}"
            plates, error = process_image(input_path, file_id)

    return render_template("index.html", plates=plates, input_image=input_image, error=error)


os.makedirs(UPLOAD_DIR, exist_ok=True)

if __name__ == "__main__":
    # debug فقط با متغیر محیطی روشن می‌شود؛ هرگز روی سرور عمومی روشن نکنید
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", 5000))
    app.run(host=host, port=port, debug=debug)

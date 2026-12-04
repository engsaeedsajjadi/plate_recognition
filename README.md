# پلاک‌یاب

تشخیص پلاک خودروهای ایرانی از روی عکس: YOLOv3 جای پلاک را پیدا می‌کند و مدل CRNN فارسی
[Hezar](https://huggingface.co/hezarai/crnn-fa-64x256-license-plate-recognition) متن آن را می‌خواند.

## نصب

```bash
python -m venv .venv
.venv\Scripts\activate          # در لینوکس/مک: source .venv/bin/activate
pip install -r requirements.txt
```

فایل وزن `yolov3-license-plate.weights` (حدود ۲۴۰ مگابایت) باید کنار `pelak.py` باشد؛ در git نیست.
مدل Hezar بار اول از Hugging Face دانلود می‌شود.

## اجرا

```bash
python pelak.py
```

سپس `http://127.0.0.1:5000` را باز کنید.

متغیرهای محیطی اختیاری:

| متغیر | پیش‌فرض | توضیح |
|---|---|---|
| `HOST` | `127.0.0.1` | برای دسترسی از شبکه `0.0.0.0` |
| `PORT` | `5000` | |
| `FLASK_DEBUG` | `0` | فقط روی سیستم خودتان `1` کنید؛ روی سرور عمومی خطر اجرای کد دارد |
| `YOLO_INPUT_SIZE` | `416` | اندازه‌ی ورودی YOLO (مضرب ۳۲)؛ ۶۰۸ کندتر است و روی یکی از نمونه‌ها پلاک را از دست داد |

## ساختار

- `pelak.py` — برنامه‌ی Flask و منطق تشخیص
- `templates/index.html` — رابط کاربری
- `static/uploads/` — تصاویر آپلودی و برش پلاک‌ها (بعد از یک ساعت خودکار پاک می‌شوند)
- `samples/` — تصاویر نمونه برای تست

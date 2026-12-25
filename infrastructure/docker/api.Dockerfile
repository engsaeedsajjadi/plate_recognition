# Two targets from one file. Build context: repository root.
#   api     FastAPI server (no ML frameworks; never loads models)
#   worker  Celery worker with the recognition engine (OpenCV DNN, ONNX Runtime, Hezar/PyTorch CPU)
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/apps/api

# opencv-python-headless needs only glib (no OpenGL/Mesa stack).
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

# old pip in the base image has published advisories
RUN pip install --upgrade "pip>=26.2"

RUN groupadd --system anpr && useradd --system --gid anpr --home /app anpr
WORKDIR /app

COPY pyproject.toml README.md ./
COPY ai /app/ai

# ---------------------------------------------------------------------------------------------------
FROM base AS api
RUN pip install ".[api]" && python -c "import cv2, ai.pipelines"
COPY apps/api /app/apps/api
RUN mkdir -p /app/var/storage && chown -R anpr:anpr /app/var
USER anpr
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

# ---------------------------------------------------------------------------------------------------
FROM base AS worker
# CPU-only PyTorch keeps the image ~1 GB instead of pulling CUDA libraries. Build a CUDA variant separately.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install ".[api,onnx,ocr]" \
    && python -c "import cv2, onnxruntime, ai.pipelines; from hezar.models import Model; assert hasattr(cv2.dnn, 'readNetFromDarknet')"
COPY apps/api /app/apps/api
RUN mkdir -p /app/var/storage /app/var/hezar-cache && chown -R anpr:anpr /app/var
USER anpr
# Hezar and Hugging Face also write under $HOME: keep every model cache in the writable volume.
ENV HOME=/app/var/hezar-cache \
    ANPR_OCR_CACHE_DIR=/app/var/hezar-cache
CMD ["celery", "-A", "app.worker.celery_app", "worker", "--loglevel=INFO"]

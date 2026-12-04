# API and Celery worker image (the same image runs both; the command differs).
# Build context: repository root.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONPATH=/app/apps/api

# libgl/libglib are required by OpenCV even in headless mode on slim images.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --system anpr && useradd --system --gid anpr --home /app anpr
WORKDIR /app

# Dependencies first for layer caching.
COPY pyproject.toml README.md ./
RUN mkdir -p ai && touch ai/__init__.py \
    && pip install ".[api]" \
    && rm -rf ai

COPY apps/api /app/apps/api

RUN mkdir -p /app/var/storage && chown -R anpr:anpr /app/var
USER anpr

EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/live', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]

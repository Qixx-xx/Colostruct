FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    API_HOST=0.0.0.0 \
    API_PORT=8000 \
    STORAGE_DIR=/app/storage

WORKDIR /app

# ffmpeg is required by pydub/faster-whisper for audio decoding.
# libgomp1 is required by the CTranslate2 runtime.
# curl is only for the container healthcheck.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN python -m pip install --upgrade pip \
    && python -m pip install --no-cache-dir -r requirements.txt

# API runtime only. The Vue frontend is built separately and served by Nginx.
# Model weights are deliberately not baked into this image; mount them at runtime.
COPY api.py ./
COPY core ./core
COPY data/field_rules.yaml data/corrections.csv data/HOTWORDS.csv ./data/

RUN addgroup --system app \
    && adduser --system --ingroup app app \
    && mkdir -p /app/storage \
    && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

CMD ["python", "api.py"]

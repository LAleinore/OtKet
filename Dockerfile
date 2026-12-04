# FireGuard 360 - single-container image: FastAPI serves the API, WebSocket and the built React app.

# ---------- 1. build the frontend ----------
FROM node:20-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json* ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi
COPY frontend/ ./
RUN npm run build

# ---------- 2. python runtime ----------
FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000
WORKDIR /app

# Blueprint recognition: OpenCV runtime libs + Tesseract OCR for room labels (en / ru / kk).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libglib2.0-0 libgl1 tesseract-ocr tesseract-ocr-rus tesseract-ocr-kaz \
 && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt backend/requirements.txt
RUN pip install -r backend/requirements.txt

COPY backend/ backend/
COPY ml/ ml/
COPY --from=frontend /app/frontend/dist frontend/dist

# Train the models at build time if artifacts were not committed (deterministic, seed 42).
RUN cd backend && python -c "from app.ml.model_loader import load_models; load_models()"

RUN useradd --create-home --uid 10001 fireguard && chown -R fireguard /app
USER fireguard
WORKDIR /app/backend
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=4)" || exit 1

# One worker: the sensor simulation runs inside the API process.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers"]

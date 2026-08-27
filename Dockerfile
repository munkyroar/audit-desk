# ── stage 1: build the React dashboard ──────────────────────────────────
FROM node:22-slim AS frontend
WORKDIR /fe
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── stage 2: python runtime (with Tesseract for the OCR path) ───────────
FROM python:3.12-slim
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core curl \
 && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --create-home --shell /bin/bash app
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/ backend/
COPY --from=frontend /fe/dist frontend/dist
RUN chown -R app:app /app
WORKDIR /app/backend
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD curl -fsS http://localhost:${PORT:-8000}/api/health || exit 1
# generate data + seed the database on first boot, then serve API + dashboard.
# This single-container path stays on plain uvicorn (one process) since it's
# meant for small/demo deploys (e.g. Render free tier) -- for a
# multi-worker, multi-container production setup see docker-compose.yml.
CMD ["bash", "-c", "[ -f audit.db ] || python seed.py; uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

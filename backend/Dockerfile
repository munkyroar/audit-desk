# Backend service image -- API only (no frontend bundling, no nginx). Part of
# the multi-container stack in ../docker-compose.yml: nginx serves the built
# frontends and reverse-proxies /api/* to this container.
#
# For the older single-container all-in-one deploy (frontend baked in, no
# nginx/Postgres/Redis), see ../Dockerfile instead.
FROM python:3.12-slim

# Tesseract for the OCR fallback path (scanned receipts); curl for the
# HEALTHCHECK below (no extra Python dep needed for a liveness probe).
RUN apt-get update \
 && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core curl \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --create-home --shell /bin/bash app

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
RUN mkdir -p /app/data/uploads && chown -R app:app /app

USER app

ENV PYTHONUNBUFFERED=1 \
    WEB_CONCURRENCY=4

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/api/health || exit 1

# gunicorn + uvicorn workers: several worker processes share the machine's
# cores instead of the single-process `uvicorn` dev server, and gunicorn
# restarts a worker that dies instead of taking the whole service down.
#
# --preload: import the app (which runs Base.metadata.create_all() + the
# light schema migration -- see app/main.py) ONCE in the master process
# before forking workers. Without it, every worker imports app.main
# independently and they race to create the same tables on first boot --
# harmless (the loser just gets respawned) but noisy, and worth avoiding.
#
# gunicorn.conf.py's post_fork hook disposes of the SQLAlchemy connection
# pool in each worker right after it forks -- required alongside --preload,
# otherwise forked workers inherit and corrupt each other's live Postgres
# connections (see gunicorn.conf.py for the full explanation).
CMD ["sh", "-c", "gunicorn app.main:app -c gunicorn.conf.py -k uvicorn.workers.UvicornWorker --preload --bind 0.0.0.0:8000 --workers ${WEB_CONCURRENCY:-4} --timeout 60 --graceful-timeout 30 --access-logfile - --error-logfile -"]

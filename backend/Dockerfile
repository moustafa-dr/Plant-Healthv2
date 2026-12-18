# Production-ready image for the Plant Health backend.
#
# Build:  docker build -t plant-health-backend ./backend
# Run:    docker run -p 127.0.0.1:8000:8000 -v plant_health_data:/data \
#           -e AI_PROVIDER=mock plant-health-backend
#
# SQLite lives on the /data volume so synced scan metadata survives restarts.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DATABASE_URL=sqlite:////data/plant_health.db

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

RUN useradd --create-home --uid 10001 appuser \
    && mkdir -p /data \
    && chown -R appuser:appuser /app /data

COPY --chown=appuser:appuser app ./app

USER appuser
VOLUME ["/data"]
EXPOSE 8000

# Readiness returns 503 when the SQLite store is unavailable, so a broken
# volume/path is visible to the orchestrator and to the app's Settings card.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health/ready', timeout=4).status == 200 else 1)"]

# --proxy-headers lets uvicorn honour X-Forwarded-* from the TLS reverse proxy.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]

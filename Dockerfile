# syntax=docker/dockerfile:1.7

# ---------- Frontend build ----------
FROM node:20-slim AS frontend-build
WORKDIR /frontend
# The single-origin image exposes the API under /api so SPA routes such as /jobs still work.
ARG VITE_API_URL=/api
ENV VITE_API_URL=${VITE_API_URL}
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---------- Python dependencies ----------
FROM python:3.12-slim AS python-deps
ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
# CPU-only torch keeps the image smaller than the default CUDA wheels.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch
COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt

# ---------- Runtime ----------
FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/opt/venv/bin:$PATH" \
    HOME=/home/fairhire \
    DATA_DIR=/data \
    FRONTEND_DIST=/app/frontend/dist \
    API_PREFIX=/api \
    HF_HOME=/data/hf-cache \
    PORT=8000
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 curl gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 fairhire \
    && mkdir -p /data \
    && chown -R fairhire:fairhire /data

COPY --from=python-deps /opt/venv /opt/venv
WORKDIR /app
COPY backend/ ./backend/
COPY docs/*.json ./docs/
COPY --from=frontend-build /frontend/dist ./frontend/dist
COPY LICENSE README.md ./
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod +x /usr/local/bin/docker-entrypoint.sh \
    && chown -R fairhire:fairhire /app

ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT}/health" || exit 1

# One process serves both the API and the built React app (same origin, no CORS needed).
CMD ["sh", "-c", "uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port ${PORT:-8000}"]

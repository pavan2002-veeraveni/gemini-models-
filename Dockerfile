# syntax=docker/dockerfile:1

# -----------------------------------------------------------------------------
# Stage 1: Build the React + Vite frontend bundle (same-origin API by default)
# -----------------------------------------------------------------------------
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/ ./

ARG VITE_API_URL=""
ENV VITE_API_URL=${VITE_API_URL}
RUN npm run build

# -----------------------------------------------------------------------------
# Stage 2: Build an isolated Python virtual environment for the FastAPI backend
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS backend-builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# -----------------------------------------------------------------------------
# Stage 3: Minimal non-root production runtime (API + built SPA on port 8000)
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="gemini-assessment-lab" \
      org.opencontainers.image.description="Topic 15 Gemini Models Assessment Lab (FastAPI + React/Vite)"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app/backend" \
    ASSESSMENT_DB_PATH="/app/data/assessment.db" \
    STATIC_DIR="/app/static" \
    GEMINI_MODEL="gemini-2.5-flash" \
    GEMINI_TIMEOUT_MS="20000" \
    GEMINI_MAX_ATTEMPTS="3" \
    GEMINI_MAX_HOPS="5" \
    GEMINI_MAX_INPUT_CHARS="12000" \
    GEMINI_MAX_IMAGE_BYTES="8388608"

RUN groupadd --system --gid 10001 appuser \
    && useradd --system --uid 10001 --gid appuser --no-create-home --shell /usr/sbin/nologin appuser

WORKDIR /app

COPY --from=backend-builder /opt/venv /opt/venv
COPY --chown=appuser:appuser backend/app ./backend/app
COPY --chown=appuser:appuser backend/migrations ./backend/migrations
COPY --from=frontend-builder --chown=appuser:appuser /build/frontend/dist ./static

RUN mkdir -p /app/data /app/backend/evidence \
    && chown -R appuser:appuser /app/data /app/backend/evidence

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).read()"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

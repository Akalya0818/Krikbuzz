# Stage 1: build Python wheel dependencies cleanly without shipping build tools
FROM python:3.13-slim AS builder

ARG INSTALL_REDIS=false

ENV PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /build
COPY requirements.txt requirements-optional.txt ./
RUN pip wheel --wheel-dir /wheels -r requirements.txt \
    && if [ "$INSTALL_REDIS" = "true" ]; then pip wheel --wheel-dir /wheels -r requirements-optional.txt; fi

# Stage 2: minimal non-root runtime image
FROM python:3.13-slim AS runtime

ARG INSTALL_REDIS=false

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY --from=builder /wheels /wheels
COPY requirements.txt requirements-optional.txt ./
RUN pip install --no-index --find-links=/wheels -r requirements.txt \
    && if [ "$INSTALL_REDIS" = "true" ]; then pip install --no-index --find-links=/wheels -r requirements-optional.txt; fi \
    && rm -rf /wheels

RUN useradd --create-home --shell /usr/sbin/nologin appuser
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
RUN chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=3s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=2); assert r.status == 200"

# Single worker required while the WebSocket hub runs in-memory (multi-worker scaling is M22 Redis bonus).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--timeout-graceful-shutdown", "15"]

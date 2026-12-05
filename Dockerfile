# syntax=docker/dockerfile:1

# --- Stage 1: Build virtual environment ---
FROM python:3.12-slim-bookworm AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# --- Stage 2: Optional test stage (docker build --target test .) ---
FROM builder AS test

WORKDIR /code
COPY app/ app/
COPY services/ services/
COPY tests/ tests/
COPY pytest.ini .

CMD ["pytest"]

# --- Stage 3: Minimal non-root runtime (default target) ---
FROM python:3.12-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# Create non-root user matching the ffmpeg container's UID/GID (10001)
RUN groupadd --gid 10001 appgroup && \
    useradd --uid 10001 --gid 10001 --no-create-home --shell /sbin/nologin appuser && \
    mkdir -p /code /media && \
    chown -R 10001:10001 /code /media

WORKDIR /code

# Copy pre-installed dependencies from builder
COPY --from=builder --chown=10001:10001 /opt/venv /opt/venv

# Copy only runtime application code
COPY --chown=10001:10001 app/ app/
COPY --chown=10001:10001 services/ services/
# Keep the line below ONLY if any file in services/ still imports first_seminar.py:
# COPY --chown=10001:10001 first_seminar.py .

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
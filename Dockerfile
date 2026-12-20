# --- Stage 1: install dependencies -------------------------------------------
FROM python:3.13.18-slim-trixie AS builder
WORKDIR /build
# Requirements first: this layer is rebuilt only when dependencies change.
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# --- Stage 2: runtime image ---------------------------------------------------
FROM python:3.13.18-slim-trixie AS runtime
# Pick up OS security patches published after the base image was built.
RUN apt-get update \
 && apt-get upgrade -y --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080
WORKDIR /app
COPY --from=builder /install /usr/local
COPY app ./app
# Non-root, numeric so the platform can verify it without /etc/passwd.
USER 65532:65532
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/healthz', timeout=2)"]
# Exec form: python is PID 1 and receives SIGTERM for graceful shutdown.
CMD ["python", "-m", "app"]

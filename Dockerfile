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
# The app never installs packages at runtime, so pip does not belong in this
# image. pip bundles its own copies of msgpack, urllib3 and setuptools, which
# the image scan reports. Remove pip, its launchers, and the pip wheel that the
# standard library keeps for `python -m ensurepip` / `python -m venv`.
RUN rm -rf /usr/local/lib/python3.13/site-packages/pip \
           /usr/local/lib/python3.13/site-packages/pip-*.dist-info \
           /usr/local/lib/python3.13/ensurepip \
           /usr/local/lib/python3.13/test/wheeldata \
           /usr/local/bin/pip*
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080
WORKDIR /app
COPY --from=builder /install /usr/local
COPY app ./app
# Guard: fail the build if any copy of pip, setuptools or wheel (or any .whl
# file) is still in the runtime image, including ones a dependency brought in.
RUN leftovers="$(find /usr /opt /app /root \( -name pip -o -name 'pip-*' -o -name 'pip[0-9]*' -o -name 'setuptools*' -o -name wheel -o -name 'wheel-*' -o -name '*.whl' -o -name pkg_resources -o -name _distutils_hack \) 2>/dev/null || true)"; \
    if [ -n "$leftovers" ]; then echo "packaging tools still in the runtime image:"; echo "$leftovers"; exit 1; fi
# Non-root, numeric so the platform can verify it without /etc/passwd.
USER 65532:65532
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8080') + '/healthz', timeout=2)"]
# Exec form: python is PID 1 and receives SIGTERM for graceful shutdown.
CMD ["python", "-m", "app"]

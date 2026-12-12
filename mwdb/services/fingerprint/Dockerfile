# Image of karton-fingerprint. Build context: this folder.
# Stage "build" installs uv.lock into /opt/venv: Karton and the tool of src/ with its dependencies.
# The final image receives /opt/venv and the Karton wrapper.
ARG PYTHON_IMAGE=python:3.12.14-slim@sha256:78387bc3881b8273120a12ebe6c1ab22b018ccc2c9adf565ae1ac9b536e184ea
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
# py-tlsh has no wheel for this platform: the C++ toolchain stays in this stage.
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake \
    && rm -rf /var/lib/apt/lists/*
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
COPY src/ ./src/
# --frozen: exactly the versions and hashes of uv.lock. --no-dev: without the development tools.
RUN UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never \
    uv sync --frozen --no-dev --no-editable --compile-bytecode --no-cache

FROM ${PYTHON_IMAGE}

LABEL org.opencontainers.image.title="karton-fingerprint" \
      org.opencontainers.image.description="Karton service: hashes and PE section table (static parsing only)"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH

COPY --from=build /opt/venv /opt/venv
COPY karton_fingerprint.py /app/
WORKDIR /app

USER 65534:65534

HEALTHCHECK --interval=15s --timeout=5s --retries=5 --start-period=15s \
    CMD ["python", "-c", "import sys; sys.exit(0 if b'karton_fingerprint' in open('/proc/1/cmdline','rb').read() else 1)"]

CMD ["python", "/app/karton_fingerprint.py"]

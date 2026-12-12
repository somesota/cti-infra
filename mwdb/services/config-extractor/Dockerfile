# One build, two images:
#   target "extractor" -> somesota/karton-config-extractor  (service karton-config-extractor, ROLE=extractor)
#   target "unpacker"  -> somesota/karton-unpacker          (service karton-unpacker, ROLE=unpacker; adds upx and innoextract)
# Same service file (karton_config_extractor.py) in both. Build context: this folder.
# Stage "build" installs the dependencies of uv.lock into /opt/venv; stage "base" receives /opt/venv, the Karton
# wrapper and the two module requirement files.
# Modules are not in the images: they are mounted read-only at run time. A plain `docker build .` gives the extractor.
ARG PYTHON_IMAGE=python:3.12.14-slim@sha256:78387bc3881b8273120a12ebe6c1ab22b018ccc2c9adf565ae1ac9b536e184ea
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af

FROM ${UV_IMAGE} AS uv

FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /build
COPY pyproject.toml uv.lock ./
# --frozen: exactly the versions and hashes of uv.lock. --no-dev: without the development tools.
RUN UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never \
    uv sync --frozen --no-dev --compile-bytecode --no-cache

# ---------------------------------------------------------------------------------------------------------------------
# Stage "base": the service. Not tagged itself.
# ---------------------------------------------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS base

# HOME and TMPDIR on the tmpfs: the root filesystem is read-only.
# uv is a dependency of the library (in /opt/venv/bin): the library builds the environment of each module folder with it
# at service start. UV_OVERRIDE forces versions in those environments.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    HOME=/tmp \
    TMPDIR=/tmp \
    CONFIG_EXTRACTOR_DIRS=/extractors/somesota \
    UV_OVERRIDE=/app/module-overrides.txt

COPY --from=build /opt/venv /opt/venv
COPY karton_config_extractor.py module-requirements.txt module-overrides.txt /app/
WORKDIR /app

# Work folder: the copy of the module folders and their environments (a volume in compose.yaml).
RUN mkdir /work && chown 65534:65534 /work

USER 65534:65534

HEALTHCHECK --interval=15s --timeout=5s --retries=5 --start-period=300s \
    CMD ["test", "-f", "/tmp/ready"]

CMD ["python", "/app/karton_config_extractor.py"]

# ---------------------------------------------------------------------------------------------------------------------
# Stage "upx-download": the official UPX release, version and SHA-256 pinned.
# ---------------------------------------------------------------------------------------------------------------------
FROM ${PYTHON_IMAGE} AS upx-download
ARG UPX_VERSION=5.2.0
ARG UPX_ARCH=amd64
ARG UPX_SHA256=3db5d3294707439db97866feab8d75d800f028f48481a40547411824da4288a1
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates curl xz-utils \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /download
RUN curl --fail --location --silent --show-error --output upx.tar.xz \
        "https://github.com/upx/upx/releases/download/v${UPX_VERSION}/upx-${UPX_VERSION}-${UPX_ARCH}_linux.tar.xz" \
    && echo "${UPX_SHA256}  upx.tar.xz" | sha256sum --check --strict \
    && tar --extract --xz --file upx.tar.xz \
    && install --mode=0755 "upx-${UPX_VERSION}-${UPX_ARCH}_linux/upx" /usr/local/bin/upx

# ---------------------------------------------------------------------------------------------------------------------
# Target "unpacker": base + upx + innoextract. Used by the MACO unpacker modules (upx -d, innoextract --extract; static only).
# ---------------------------------------------------------------------------------------------------------------------
FROM base AS unpacker

LABEL org.opencontainers.image.title="karton-unpacker" \
      org.opencontainers.image.description="Karton unpacker service: MACO unpacker modules via configextractor-py (static, never runs a file)"

USER root
# innoextract: Debian package, version fixed by the pinned base image digest. Legacy Inno installers only.
RUN apt-get update \
    && apt-get install -y --no-install-recommends innoextract \
    && rm -rf /var/lib/apt/lists/*
COPY --from=upx-download /usr/local/bin/upx /usr/local/bin/upx
ENV UPX_BINARY=/usr/local/bin/upx
RUN upx --version | head -1 && innoextract --version | head -1
USER 65534:65534

# ---------------------------------------------------------------------------------------------------------------------
# Target "extractor" (last stage, the default of a plain build): base only.
# ---------------------------------------------------------------------------------------------------------------------
FROM base AS extractor

LABEL org.opencontainers.image.title="karton-config-extractor" \
      org.opencontainers.image.description="Karton wrapper of configextractor-py (static MACO extractors)"

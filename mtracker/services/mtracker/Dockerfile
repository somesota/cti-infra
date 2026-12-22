# Image of the mtracker stack: upstream mtracker at one pinned commit, plus the lab entry point (src/lab_mtracker).
# Build context: this folder. One image for every role: the compose file selects the mode.
# Stage "build" downloads the upstream source archive (checked against its SHA-256) and installs it into /opt/venv.
# The modules are not in the image: MODULES_DIR is mounted read-only at /modules. Their Python dependencies are:
# module-requirements.txt is installed here, because the tracker has no route to a package index at run time.
ARG PYTHON_IMAGE=python:3.11.18-slim@sha256:d53230baf257e695b3d3096b8bfe47bb24ebde171eb74b9d3c5164cf017849cf

FROM ${PYTHON_IMAGE} AS build
# The commit and the checksum change together: sha256sum of the archive at the URL below.
ARG MTRACKER_COMMIT=297aeaa4c378f02d3671f2cccf7d24eee3bc85a9
ADD --checksum=sha256:78fc5495e45dfa9088aae2aecb7d7b58dd8878b959dd238249c818063b1cf1bc \
    https://github.com/CERT-Polska/mtracker/archive/${MTRACKER_COMMIT}.tar.gz /tmp/mtracker.tar.gz
RUN mkdir /upstream && tar -xzf /tmp/mtracker.tar.gz -C /upstream --strip-components=1
COPY requirements-extra.txt module-requirements.txt /build/
# Upstream pins its dependencies by version in requirements.txt (no hash). requirements-extra.txt: see that file.
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check \
       -r /upstream/requirements.txt -r /build/requirements-extra.txt -r /build/module-requirements.txt \
    && cd /upstream && /opt/venv/bin/pip install --no-cache-dir --disable-pip-version-check --no-deps . \
    && /opt/venv/bin/python -m compileall -q /opt/venv

FROM ${PYTHON_IMAGE}

LABEL org.opencontainers.image.title="mtracker" \
      org.opencontainers.image.description="CERT Polska mtracker with a manual-only entry point: no scheduler, tracker worker off by default"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    PATH=/opt/venv/bin:$PATH

COPY --from=build /opt/venv /opt/venv
COPY --from=build /upstream/db /opt/mtracker/db
COPY --from=build /upstream/LICENSE /opt/mtracker/LICENSE
COPY src/lab_mtracker /app/lab_mtracker
# Task logs: a volume mounted here takes this ownership when it is first created.
RUN mkdir /logs && chown 65534:65534 /logs
WORKDIR /app

USER 65534:65534

ENTRYPOINT ["python", "-m", "lab_mtracker"]

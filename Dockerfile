FROM python:3.12-slim-bookworm@sha256:6a0e06f5ba0b373d051aabd3fffb9b873f27f9a2a3a14bcbe37dee6f0e3bbc70 AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WORKFLOW_STATE_DIR=/var/lib/workbench \
    TMPDIR=/var/lib/workbench/tmp
RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.lock.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements.lock.txt
COPY workflow_app/ ./workflow_app/
COPY wsgi.py ./
RUN chmod -R a+rX /app
# ssh refuses to run for a user that is not in /etc/passwd.
ARG UID=10001
ARG GID=10001
RUN groupadd --gid "$GID" workbench && useradd --uid "$UID" --gid "$GID" --no-create-home --home-dir /tmp workbench
# Holds the worker's credential. A new volume takes over this owner.
RUN install -d -m 0700 -o "$UID" -g "$GID" /run/workbench
USER workbench
EXPOSE 8000
CMD ["python", "-m", "gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "2", "--worker-class", "gthread", "--timeout", "90", "--max-requests", "1000", "--max-requests-jitter", "100", "--worker-tmp-dir", "/var/lib/workbench/tmp", "--umask", "0077", "wsgi:app"]

FROM runtime AS test
USER root
COPY requirements-dev.txt requirements.txt ./
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements-dev.txt
COPY tests/ ./tests/
RUN chmod -R a+rX /app
USER workbench
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"]

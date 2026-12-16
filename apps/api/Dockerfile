# AgentForge API / worker image. UNVERIFIED: authored without Docker available (see docs/PROGRESS.md).
# The worker needs the Salesforce CLI; the API image does not, but one image keeps releases simple.
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --create-home --uid 10001 agentforge
WORKDIR /app

# Build context is the REPO ROOT (the template library lives outside apps/api): docker build -f apps/api/Dockerfile .
COPY apps/api/pyproject.toml ./
COPY apps/api/src ./src
COPY apps/api/alembic.ini ./
COPY apps/api/scripts ./scripts
RUN pip install .

# Salesforce CLI (pin the version you verified; this one matches the --help the CLI builders were checked against).
RUN apt-get update && apt-get install -y --no-install-recommends nodejs npm ca-certificates \
    && npm install -g @salesforce/cli@2.152.14 \
    && rm -rf /var/lib/apt/lists/* /root/.npm

# Templates ship with the image (read-only); package storage and CLI workspaces are volumes.
COPY template-library /template-library
ENV TEMPLATE_LIBRARY_PATH=/template-library STORAGE_LOCAL_ROOT=/data/storage CLI_WORKSPACE_ROOT=/data/workspaces
RUN mkdir -p /data/storage /data/workspaces && chown -R agentforge /data
USER agentforge
EXPOSE 8000
CMD ["uvicorn", "agentforge.main:app", "--host", "0.0.0.0", "--port", "8000"]
# worker: command: ["python", "-m", "agentforge.worker"]

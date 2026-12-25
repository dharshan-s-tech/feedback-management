FROM python:3.12-slim-bookworm AS builder
WORKDIR /build
COPY requirements.txt constraints.txt ./
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --no-cache-dir --retries 10 --timeout 30 -r requirements.txt -c constraints.txt

FROM python:3.12-slim-bookworm
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VAULT_STORAGE_DIR=/app/vault_storage
WORKDIR /app
RUN groupadd --gid 10001 opsdesk \
    && useradd --uid 10001 --gid opsdesk --no-create-home --shell /usr/sbin/nologin opsdesk \
    && install -d -o opsdesk -g opsdesk /app/vault_storage
COPY --from=builder /opt/venv /opt/venv
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
USER opsdesk
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=4 \
    CMD ["python", "-c", "import os,urllib.request as u; u.urlopen('http://127.0.0.1:8000'+os.getenv('API_V1_STR','/api/v1')+'/health', timeout=4)"]
# Migrations run in the one-shot "migrate" service. Forwarded headers are interpreted by the app
# itself (TRUSTED_PROXY_COUNT), so uvicorn must not rewrite the client address.
# Set WEB_CONCURRENCY to run several worker processes.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-server-header", "--no-access-log"]

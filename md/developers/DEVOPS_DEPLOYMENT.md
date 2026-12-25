# DevOps & Deployment Guide — Opsdesk v3.0

This guide covers container topology, environment variables, health checks, database persistence, pooling/TTL settings, and production hardening.

---

## 1. Services

| Service | `compose.yaml` (local) | `compose.prod.yaml` | Purpose |
| :--- | :--- | :--- | :--- |
| `postgres` | `127.0.0.1:5439` | internal only | Database |
| `redis` | `127.0.0.1:6379` | internal only, with password | Revoked sessions, rate limits, job queue |
| `migrate` | runs once | runs once | Updates the database before the API starts |
| `backend` | `127.0.0.1:8000` | internal only | FastAPI |
| `worker` | no port | no port | Email delivery, mailbox polling, auto-close, rescans |
| `clamav` | optional, profile `security` | always | Antivirus scan of uploads |
| `frontend` | port `5173` | `127.0.0.1:8080` | Nginx: web app and proxy for `/api` |
| `backup` | not included | always | Encrypted backups |
| `caddy` | not included | optional, profile `tls` | HTTPS certificate |

Host ports can be changed in `.env`.

---

## 2. Commands

```bash
# Local
docker compose up -d --build
docker compose ps
docker compose logs -f backend worker
curl http://localhost:5173/api/v1/health
```

`/api/v1/health` answers 503 while PostgreSQL or Redis is unreachable. `"worker": false` means that the background worker is stopped: the site works, but emails and automatic updates wait. `/api/v1/health/live` only says that the process runs.

Production setup, HTTPS and upgrades: [README](../../README.md#production-deployment).

---

## 3. Settings

[`.env.example`](../../.env.example) explains the settings for a deployment, and `backend/app/core/config.py` holds all of them with their defaults. In production the API refuses to start with missing, weak or example secrets.

Settings for load:

| Setting | Default | Meaning |
| :--- | :--- | :--- |
| `DB_POOL_SIZE` / `DB_MAX_OVERFLOW` | `10` / `10` | Connections per process. Keep the sum over all API and worker processes below `max_connections` of PostgreSQL |
| `DB_POOL_RECYCLE_SECONDS` | `1800` | Replaces older connections |
| `DB_POOL_TIMEOUT_SECONDS` | `15` | How long a request waits for a free connection |
| `DB_STATEMENT_TIMEOUT_MS` | `30000` | PostgreSQL cancels longer statements; `0` = never |
| `REDIS_TIMEOUT_SECONDS` | `5` | Limit for connecting to Redis and for each answer |
| `PASSWORD_HASH_CONCURRENCY` | `6` | Password checks at the same time, per process. Each needs about 64 MB of memory |

---

## 4. Backups and Scaling

- The `backup` service saves the database and the evidence files, encrypted. Commands for backup and restore: [README](../../README.md#backup-and-restore).
- Sessions live in cookies and Redis, so several `backend` containers can run next to each other. They need the same evidence volume.
- Only the `migrate` service changes the database schema. Do not run migrations from several containers at once.

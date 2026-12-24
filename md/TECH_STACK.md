# Technology Stack & Component Guide — Opsdesk v3.0

Opsdesk is a multi-project bug tracking, client feedback, and delivery coordination platform. Rather than relying on automated AI triage, every status transition, team assignment, and client update is tracked manually with strict role boundaries and per-project configurations.

This guide covers every technology in the project, what problem it solves here, and where it sits in the codebase.

---

## Stack Overview

- **Frontend:** React 19, TypeScript, Vite 8, React Router 7, TanStack Query 5, GSAP, Recharts, Lucide React, Nginx
- **Backend:** Python 3.12+, FastAPI, Uvicorn, Pydantic v2, Async SQLAlchemy 2.0, Alembic, ARQ
- **Databases & Cache:** PostgreSQL 16 (`asyncpg`), Redis 7 (`redis.asyncio`)
- **Security, Files & Reporting:** `argon2-cffi`, PyJWT (`HS256` HTTP-only cookies), Evidence Vault (magic-byte MIME validation, ClamAV), OpenPyXL
- **Testing, Linting & Packaging:** Pytest, HTTPX, Oxlint, Docker Compose

---

## How Everything Fits Together

```mermaid
flowchart LR
    User["User Browser"] -->|":5173"| Nginx["Nginx (Frontend Container)"]
    Nginx -->|"Static React Bundle"| React["React 19 + TypeScript + GSAP + Recharts"]
    Nginx -->|"/api/v1/* Reverse Proxy"| FastAPI["FastAPI + Uvicorn (:8000)"]
    FastAPI -->|"Async SQLAlchemy + asyncpg"| PG[("PostgreSQL 16<br/>21 Relational Tables")]
    FastAPI -->|"Revoked Tokens + Email Dedup"| Redis[("Redis 7<br/>In-Memory Store")]
    Worker["ARQ Background Worker"] -->|"Scheduled Jobs"| Redis
    Worker -->|"Auto-Close Transitions"| PG
    FastAPI -->|"Attachments / Signed Downloads"| Vault["Evidence Vault"]
```

When someone opens Opsdesk in a browser on port `5173`, Nginx serves the compiled React application and forwards any `/api/v1/*` call to the FastAPI backend on port `8000`. FastAPI reads and writes permanent project data in PostgreSQL, checks Redis for logged-out session tokens or duplicate webhooks, and leaves scheduled background work (such as automatically closing old released tickets) to the ARQ worker container.

---

## 1. Frontend Stack (`frontend/`)

| Technology | Version | What It Does in Opsdesk | Why It Was Chosen | Key Files |
| :--- | :--- | :--- | :--- | :--- |
| **React** | `^19.2.8` | Renders all role-based dashboards, tables, modals, drawers, and per-project tabs | Component composition makes it straightforward to reuse tables and ticket drawers across Admin, Business Support, Developer, and Client screens | `frontend/src/pages/`, `frontend/src/components/` |
| **TypeScript** | `~6.0.2` | Enforces static types across API responses, user permissions, and ticket form fields | Prevents subtle runtime bugs when multiple developers modify ticket schemas or RBAC structures | `frontend/src/lib/api.ts`, `frontend/tsconfig.app.json` |
| **Vite** | `^8.3.0` | Runs the local dev server (with `/api` proxying) and builds the production bundle | Instant hot reload while developing and fast `tsc -b && vite build` output with hashed static assets | `frontend/vite.config.ts`, `frontend/package.json` |
| **React Router** | `^7.18.8` | Handles client-side navigation (`/admin`, `/projects/:projectSlug`, `/support`, `/dev`, `/client`, `/feedback`, `/people`, `/settings`, `/profile`) | Lets users switch views without reloading the browser and protects role routes based on dashboard archetype | `frontend/src/App.tsx`, `frontend/src/components/AppShell.tsx` |
| **TanStack Query** | `^5.108.7` | Manages API fetching, loading/error states, and automatic cache invalidation | Keeps live ticket tables, project lists, and health metrics current immediately after any edit, creation, or deletion (`staleTime: 0` on live operational queries) | `frontend/src/App.tsx`, `frontend/src/pages/`, `frontend/src/lib/` |
| **GSAP + `@gsap/react`** | `^3.15.1` / `^2.1.2` | Animates card entrances, modal popups, tab transitions, and bulk action bars | GPU-accelerated animations that respect `prefers-reduced-motion` without blocking interactions | `frontend/src/lib/motion.ts` |
| **Recharts** | `^3.11.3` | Renders interactive bar and pie charts for ticket breakdowns | Gives Business Support and clients visual summaries by module, severity, and status | `frontend/src/pages/FeedbackWorkspacePage.tsx` |
| **Lucide React** | `^1.55.0` | Provides crisp vector icons for sidebars, sort arrows, status indicators, and modals | Lightweight and consistent across the Warm Beige & Espresso Brown theme | `frontend/src/` |
| **Nginx** | `1.27-alpine` | Serves static production HTML/JS/CSS and proxies `/api/*` requests to `backend:8000` | Keeps frontend and API on the same origin (`:5173`), allowing secure `HttpOnly` cookies to work without CORS preflight failures | `frontend/nginx.conf`, `frontend/Dockerfile` |

---

## 2. Backend Stack (`backend/`)

| Technology | Version | What It Does in Opsdesk | Why It Was Chosen | Key Files |
| :--- | :--- | :--- | :--- | :--- |
| **Python** | `3.12+` | Powers the REST API, database models, file vault, and cron worker | Clear, readable code with mature async and web security libraries | `backend/app/` |
| **FastAPI** | `>=0.115.0` | Exposes REST endpoints under `/api/v1/*` and generates Swagger API docs at `/docs` | Native `async/await` support for high concurrency plus automatic request/response validation via dependency injection (`get_db`, `require_permission`) | `backend/app/main.py`, `backend/app/modules/*/router.py` |
| **Uvicorn** | `>=0.34.0` | Runs the FastAPI ASGI server inside the backend container | Handles concurrent HTTP connections efficiently across multiple users | `backend/Dockerfile` |
| **Pydantic v2** | `>=2.10.0` | Validates every incoming JSON body and loads `.env` settings (`pydantic-settings`) | Blocks invalid inputs at the boundary with clear `422` error details | `backend/app/core/config.py`, `backend/app/modules/*/router.py` |
| **SQLAlchemy 2.0 Async** | `>=2.0.36` | Maps Python models to 21 PostgreSQL tables and runs parameterized queries | Strong relational safety, foreign-key constraints, and reliable pooling (`pool_pre_ping=True`) | `backend/app/db/session.py`, `backend/app/models/` |
| **`asyncpg` + `psycopg2-binary`** | `>=0.30.0` / `>=2.9.10` | `asyncpg` handles non-blocking runtime queries; `psycopg2` supports synchronous Alembic migrations | High-throughput database access under concurrent load | `backend/app/core/config.py` |
| **Alembic** | `>=1.14.0` | Applies schema migrations in the one-time `migrate` service (`alembic upgrade head`) | Ensures every database instance (local, staging, cloud) matches the exact table schema cleanly | `backend/alembic/versions/` |
| **ARQ** | `>=0.26.1` | Runs the background jobs in the `worker` container: auto-close, email delivery, mailbox polling, rescans | Keeps timed operations (such as closing `Released` tickets after 72 hours) off the HTTP request path | `backend/app/worker.py`, `compose.yaml` |

---

## 3. Why Both PostgreSQL 16 and Redis 7?

Teams often ask why two data stores are needed instead of just PostgreSQL:

| Store | Purpose | What Lives Here | Why Not Use Only One? |
| :--- | :--- | :--- | :--- |
| **PostgreSQL 16** | **Permanent, relational data** | Users, dynamic roles, 31 permissions, projects (with `slug` and `space_type`), exclusive modules/categories, tickets, comments, email routes, and the immutable audit log | Guarantees ACID consistency, relational integrity across `internal`/`external` spaces, server-side sorting/filtering, and `JSONB` flexibility for custom ticket fields and per-user permission grants |
| **Redis 7** | **Short-lived, high-speed state** | 1. `revoked_jti:{jti}` (blacklisted logout tokens until expiry)<br/>2. `email_dedup:{hash}` (60-second webhook deduplication)<br/>3. `arq:*` (background worker queue) | Checking logged-out tokens or 60-second locks in RAM takes sub-millisecond time and auto-expires with TTLs, avoiding extra write/cleanup load on PostgreSQL |

---

## 4. Security, File Storage & Exports

- **Password Hashing (`argon2-cffi`):** Hashes every user password using Argon2id, which protects against brute-force and GPU cracking attacks.
- **Session Management (`PyJWT`):** Issues `HS256`-signed `access_token` (60 min) and `refresh_token` (7 days) tokens stored in `HttpOnly` cookies so JavaScript code cannot read raw credentials.
- **Evidence Vault:** Rejects executable binaries/disguised payloads using magic-byte MIME sniffing (`50 MB` max), scans uploads with ClamAV (required in production), stores attachments privately outside web-accessible folders, and generates short-lived HMAC-signed download URLs.
- **Excel Exports (`OpenPyXL`):** Streams live PostgreSQL ticket lists into formatted `.xlsx` spreadsheets, automatically omitting internal-only notes and fields when requested by a Client user.

---

## 5. Quality Verification & Deployment

| Tool | Role | Command |
| :--- | :--- | :--- |
| **Pytest + HTTPX** | Async API integration suite covering auth, space isolation, project slugs, ticketing, and audit recovery | `cd backend && pytest tests -v` |
| **Oxlint** | Fast Rust static linter validating React hook rules, imports, and TypeScript hygiene | `cd frontend && npm run lint` |
| **Docker Compose** | Starts all services with health checks | `docker compose up -d --build` |

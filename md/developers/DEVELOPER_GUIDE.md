# Developer Onboarding & Architecture Guide — Opsdesk v3.0

Welcome to **Opsdesk v3.0**. The FastAPI backend has one package per domain; the React + TypeScript frontend has pages, shared components and helpers.

---

## 1. Local Development Setup

### Prerequisites
- **Python 3.12 / 3.13** (`backend`)
- **Node.js 20+** & npm (`frontend`)
- **Docker Desktop** (PostgreSQL 16 on host port `5439`, Redis 7 on `6379`)

### Quick Local Commands
Run these from the repository root. No `.env` is needed locally.

```bash
# 1. Start PostgreSQL and Redis
docker compose up -d postgres redis

# 2. Backend API
cd backend
pip install -r requirements.txt
alembic upgrade head
python -m uvicorn app.main:app --port 8000 --reload

# 3. Frontend (second terminal)
cd frontend
npm ci
npm run dev
```

### Verification Commands (Run Before Pushing)
```bash
cd frontend && npm run lint && npm run build
cd backend && python -m pytest tests
```

See [CONTRIBUTING.md](../../CONTRIBUTING.md) for the test database.

---

## 2. Code Map

### Backend (`backend/app/modules/`)

| Module | Responsibility |
| :--- | :--- |
| `auth/router.py`, `auth/two_factor.py` | Setup, sign-up, sign-in, sessions, profile, two-factor sign-in |
| `rbac/router.py` | Roles, permissions, users, personal permissions, teams |
| `projects/router.py` | Projects, modules, categories, statuses, ticket form schema, dashboards |
| `tickets/router.py` | Tickets, bulk triage, comments, meeting notes, charts, Excel export |
| `email_ingestion/` | Inbound webhook, message parsing, thread matching |
| `email_notifications/router.py` | Email rules, mailboxes, delivery log and retries |
| `evidence_vault/` | Uploads, antivirus scan, signed downloads |
| `audit_logging/router.py` | Audit search, integrity check, CSV export, ticket recovery |

### Frontend (`frontend/src/`)

| Location | Content |
| :--- | :--- |
| `pages/` | One file per screen, for example `ProjectDetailPage.tsx` |
| `components/` | Shared parts: forms, tabs, pop-ups, project health and setup |
| `lib/` | API client and types, choices from the API, paging, saving, animation |
| `context/` | Signed-in user and theme |
| `assets/`, `public/` | Logos and favicon |

UI rules and the list of shared parts: [FRONTEND_CHANGES.md](../FRONTEND_CHANGES.md).

---

## 3. Guardrails & Coding Standards

1. **Zero AI Integration**: Never add automated triage/LLM classification; keep `ai_enabled: false` in `/api/v1/health`.
2. **Perspective Isolation**: Always filter `internal` projects, `internal_only` modules/categories, `bs_translated_brief`, and `bs_internal` / `dev_internal` comments out of client responses.
3. **Permission Checks**: Use `core/deps.py` helpers (`require_permission`, `can_user_view_project`, `assert_hierarchy_authority`) — remember `users.granted_permissions` is added to the role's permissions, and clients never get staff permissions.
4. **Lint Hygiene**: Avoid `setState` inside `useEffect` in new React components (initialize state via props + `key` instead) so `oxlint` stays at `0 errors`.
5. **FastAPI Route Ordering**: Static sub-paths like `/tickets/survey-charts` and `/tickets/export.xlsx` must always be included before dynamic `/tickets/{ticket_id}` routes.
6. **Documentation Sync**: Whenever changing schemas, routes, roles, or UI labels, update the corresponding files in `/md` and `README.md`.
7. **Migrations**: Every model change needs an Alembic migration. Keep a single head (`alembic heads`).
8. **Nothing Hardcoded**: Settings belong in `core/config.py`; choices and limits reach the UI through the API.

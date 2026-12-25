# System Architecture — Opsdesk v3.0

Opsdesk v3.0 is built on a **containerized three-tier architecture** pairing a strict TypeScript/React SPA with an asynchronous Python/FastAPI API, PostgreSQL 16 relational persistence, and Redis 7 caching/queueing.

---

## 1. High-Level Topology

```mermaid
flowchart LR
    Browser["Web Browser<br/>(React 19 + GSAP + Recharts)"] -->|HTTP :5173| Nginx["Frontend Nginx Container<br/>(Static SPA + /api Reverse Proxy)"]
    Nginx -->|/api/v1/*| API["Backend FastAPI Container<br/>(Uvicorn ASGI :8000)"]
    API -->|Async SQLAlchemy 2.0| PG[("PostgreSQL 16<br/>Port 5439 -> 5432")]
    API -->|Session Revocation / Dedup / Queue| Redis[("Redis 7<br/>Port 6379")]
    Worker["ARQ Background Worker<br/>(Auto-Close Cron & Jobs)"] --> PG
    Worker --> Redis
    API -->|Private Binary Files| Vault[("Evidence Vault Volume<br/>Signed File Tokens")]
    API -.->|Optional Clamd Stream| ClamAV["ClamAV Scanner<br/>(Security Profile :3310)"]
```

---

## 2. Technology Stack & Rationale

| Layer | Technology | Version / Spec | Purpose in Platform |
| :--- | :--- | :--- | :--- |
| **Frontend UI** | React + TypeScript | React `^19.2.8`, TS `~6.0.2` | Role-scoped portals, strict typing across schemas and ticket forms |
| **Build & Proxy** | Vite + Nginx | Vite `^8.3.0`, Nginx `1.27-alpine` | Fast bundling (`tsc -b && vite build`) and unified same-origin `/api/v1` proxy |
| **Routing & Data** | React Router + TanStack Query | Router `^7.18.8`, Query `^5.108.7` | Guarded portal routes, automatic cache invalidation after mutations |
| **Motion & Charts** | GSAP + Recharts + Lucide | `@gsap/react ^2.1.2`, `recharts ^3.11.3` | Subtle staggered card/drawer motion (`useStaggerEntrance`) & survey analytics |
| **Backend API** | FastAPI + Pydantic v2 | FastAPI `>=0.115.0`, Python `3.12` | High-throughput async REST endpoints with OpenAPI schemas |
| **ORM & Migrations** | SQLAlchemy Async + Alembic | SQLAlchemy `>=2.0.36`, `asyncpg` | Strongly-typed async relational queries and schema versioning |
| **Database** | PostgreSQL | `postgres:16-alpine` | ACID transactions, JSONB custom fields/preferences, relational RBAC |
| **Cache & Worker** | Redis + ARQ | `redis:7-alpine`, `arq >=0.26.1` | JWT JTI revocation, rate limits, outbound email dedup, worker for email delivery, auto-close and evidence rescans |
| **Security & Export** | Argon2-cffi, PyJWT, OpenPyXL | `HS256` HTTP-only cookies | Password hashing, short-lived access + refresh rotation, `.xlsx` exports |

---

## 3. Backend Modular Structure

Located under `backend/app/`:

```text
backend/app/
├── main.py                  # FastAPI app, lifespan bootstrap seeding, security headers
├── worker.py                # ARQ worker (auto_close_released_tickets cron)
├── core/
│   ├── config.py            # Environment settings (PostgreSQL, Redis, JWT, SMTP, ClamAV)
│   ├── deps.py              # Auth dependencies, effective project role & hierarchy authority checks
│   ├── sanitizer.py         # Text sanitization & email thread quote stripping
│   └── security.py          # Argon2 hashing, JWT creation/decoding, signed file tokens, Redis client
├── db/
│   ├── base.py              # Declarative SQLAlchemy Base
│   ├── session.py           # AsyncEngine & AsyncSessionLocal
│   └── seed.py              # Idempotent role presets, 31 permission keys, 9 default workflow statuses
├── models/
│   ├── rbac.py              # Role, Permission, RolePermission, User, Team, TeamMembership
│   ├── project.py           # Project, ProjectTeam, ProjectMembership, ProjectModule, ProjectCategory, WorkflowStatus
│   └── ticket.py            # Ticket, TicketComment, MeetingNote, Attachment, EmailDeliveryLog, EmailRoute, SourceMailbox, AuditLog
├── services/
│   ├── audit_service.py     # Cryptographic/structured audit trail writer + recovery helpers
│   ├── mailbox_providers.py # Mailbox types and the settings each one needs
│   ├── mailbox_client.py    # IMAP over TLS and OAuth tokens
│   ├── mailbox_poller.py    # Scheduled and on-demand mailbox checks (run by the worker)
│   └── email_service.py     # Pluggable email dispatcher (mock, console, SMTP/Gmail/Office365/SendGrid)
└── modules/
    ├── auth/router.py               # Setup, registration, login, refresh, logout, profile, password, preferences
    ├── auth/two_factor.py           # Authenticator app: enrolment, sign-in check, recovery codes
    ├── rbac/router.py               # Dynamic roles, permission catalog, user hierarchy CRUD, team rosters
    ├── projects/router.py           # Spaces/projects, exclusive taxonomies, statuses, ticket schemas, BS hub stats
    ├── tickets/router.py            # Manual ticket CRUD, bulk updates, survey charts, Excel export, comments, meetings
    ├── email_ingestion/router.py    # Deterministic webhook ingestion & thread tracker
    ├── email_notifications/router.py# Per-project email routing, source mailboxes, delivery logs & retries
    ├── evidence_vault/router.py     # Signed attachment uploads/downloads + MIME/ClamAV scanner
    └── audit_logging/router.py      # Audit filter, ID trace, CSV export & soft-delete recovery
```

---

## 4. Core Data Model Architecture

```mermaid
erDiagram
    ROLES ||--o{ USERS : assigns
    ROLES ||--o{ ROLE_PERMISSIONS : grants
    PERMISSIONS ||--o{ ROLE_PERMISSIONS : defines
    USERS ||--o{ USERS : "reports_to / backup"
    TEAMS ||--o{ TEAM_MEMBERSHIPS : contains
    USERS ||--o{ TEAM_MEMBERSHIPS : belongs

    PROJECTS ||--o{ PROJECT_MODULES : "exclusive modules"
    PROJECTS ||--o{ PROJECT_CATEGORIES : "exclusive categories"
    PROJECTS ||--o{ PROJECT_TEAMS : links
    PROJECTS ||--o{ PROJECT_MEMBERSHIPS : grants
    PROJECTS ||--o{ WORKFLOW_STATUSES : "optional overrides"

    PROJECTS ||--o{ TICKETS : scopes
    WORKFLOW_STATUSES ||--o{ TICKETS : tracks
    TICKETS ||--o{ TICKET_COMMENTS : discusses
    TICKETS ||--o{ ATTACHMENTS : stores
    PROJECTS ||--o{ MEETING_NOTES : documents
```

---

## 5. Frontend Architecture & Navigation

Located under `frontend/src/`:

| Route | Component | Audience / Guard | Purpose |
| :--- | :--- | :--- | :--- |
| `/login` | `LoginPage.tsx` | Public | Initial Super Admin setup, Sign In, and Self-Registration |
| `/admin` | `AdminConsolePage.tsx` | `admin`, `business_support` | Projects & Spaces card grid: create, edit, open, delete |
| `/projects/:projectSlug` | `ProjectDetailPage.tsx` | Members of the project; tabs by permission | One project: Tickets, Project Health, Modules & Categories, People & Teams, Email Alerts |
| `/support` | `BusinessSupportHubPage.tsx` | `admin`, `business_support` | Cross-project portfolio metrics, workload cards & project health overview |
| `/dev` | `DeveloperWorkspacePage` (`RoleHomePages.tsx`) | `developer` | Assigned Internal & External projects + personal assigned ticket queue |
| `/client` | `ClientPortalPage` (`RoleHomePages.tsx`) | `client` | Assigned External projects only + Send Feedback CTA |
| `/feedback` | `FeedbackWorkspacePage.tsx` | All Authenticated | Filterable ticket grid, bulk triage, survey charts, meeting notes & Excel export |
| `/people` | `PeopleAndTeamsPage.tsx` | `admin` | Staff approval queue, User hierarchy table & Team roster management |
| `/settings` | `SettingsAndLogsPage.tsx` | `admin`, `business_support` | Workflow Statuses, Dynamic Roles & Permissions, Connected Email Inboxes, Activity & Email Log |
| `/profile` | `ProfilePage.tsx` | All Authenticated | Availability selector, editable profile & shift info, password change, team/project summary |

### Visual Theme System (`index.css`)
- **Default Light Theme**: Warm Beige (`#F5EFE6` canvas, `#FCF9F4` cards, `#2C1E16` espresso sidebar, `#8B5A2B` saddle brown primary actions).
- **Dark Theme**: Espresso Dark (`#19110C` canvas, `#231912` cards, `#B88655` warm tan accents).

---

## 6. Security Controls

1. **HTTP-Only Cookie Auth + Redis Revocation**: JWT `access_token` (60 min) and `refresh_token` (7 days) include unique `jti` claims; logout revokes JTIs in Redis for their remaining TTL.
2. **Hierarchy Rank Enforcement (`assert_hierarchy_authority`)**: Users cannot create, elevate, or assign permissions/projects equal to or above their own `hierarchy_rank` unless holding `super_admin` (`rank = 100`).
3. **Hard Space Boundary**: Client accounts (`dashboard_archetype = client`) are rejected at the API layer if assigned to `internal` projects, and cannot view `internal_only` modules, categories, or internal comments.
4. **Evidence Vault Controls**: Rejects dangerous executable extensions/MIME types, streams optional ClamAV antivirus inspection, and issues time-limited signed download URLs (`evidence/{id}/file?token=...`).
5. **Personal Permissions**: `users.granted_permissions` adds to the role of a staff member. Only permissions the granting administrator holds can be added, and clients never receive staff permissions.
6. **Deleting**: Anything still in use (statuses, roles) is refused. Deleting a project needs its own permission, `project:delete`, and is recorded in the audit log.

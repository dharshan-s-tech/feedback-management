<div align="center">

# Opsdesk v3.0 — Multi-Space Feedback & Delivery Platform

**100% Manual Bug Tracking · Dynamic Per-Project Taxonomies · Role-Scoped Portals**

![Python](https://img.shields.io/badge/Python-3.12%2B-2563EB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-Async-6E451F?style=for-the-badge&logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-19%20%2B%20TypeScript-0F172A?style=for-the-badge&logo=react&logoColor=F8FAFC)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-563C2D?style=for-the-badge&logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-7%20%2B%20ARQ-2563EB?style=for-the-badge&logo=redis&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-3D2B20?style=for-the-badge&logo=docker&logoColor=white)
![License: MIT](https://img.shields.io/badge/License-MIT-6E451F?style=for-the-badge)

*Built as an operational bridge between **Clients**, **Business Support**, **Developer Teams**, and **Admins** — with zero AI automation and strict Internal vs. External project isolation.*

</div>

---

## Why Opsdesk?

Generic issue trackers flatten internal engineering tasks and external client projects into rigid shared workflows. **Opsdesk v3.0** separates **Internal Spaces** (R&D, DSA, DevOps, QA) from **External Spaces** (client portals & delivery products), allowing each project to define its **own exclusive modules, categories, email routes, and role overrides** — while **Business Support** maintains live cross-project health and translates client feedback into actionable engineering briefs.

---

## Core Architecture & Flow

```mermaid
flowchart LR
    Client["Client Portal<br/>(External Projects Only)"] -->|New Ticket| BS["Business Support Hub<br/>(Translate + Route + Health)"]
    Dev["Developer Workspace<br/>(Assigned Internal & External)"] <-->|Manual Status + Brief| BS
    Admin["Projects & People<br/>(Spaces + Dynamic RBAC)"] -->|Configure & Assign| BS
    BS --> API["FastAPI + PostgreSQL 16 + Redis 7"]
    Dev --> API
    Client --> API
    API -->|Auto-Close Cron| ARQ["ARQ Worker"]
    API -->|Signed URLs + ClamAV| Vault["Evidence Vault"]
```

---

## Role-Scoped Portals

| Role Archetype | Dedicated Route | Primary Capabilities | Isolation & Guardrails |
| :--- | :--- | :--- | :--- |
| **Admin / Super Admin** | `/admin`, `/people`, `/settings` | Create Internal/External projects, configure modules, categories, people and alerts on each project's own page, approve pending staff registrations, define dynamic roles & reporting hierarchy | Hierarchy rank enforcement (`1–100`); full audit & recovery access |
| **Business Support** | `/support`, `/admin`, `/feedback` | Monitor live open/blocked/closed health across all projects & dev teams, write **BS Translated Briefs**, set deadlines/owners, curate client updates | Cross-space visibility; keeps internal engineering briefs hidden from clients |
| **Developer Teams** | `/dev`, `/feedback` | View assigned Internal & External projects, track personal ticket queue, post internal engineering notes, raise blockers, upload resolution proof | Scoped strictly to assigned projects & teams |
| **Client Stakeholders** | `/client`, `/feedback` | Self-register with instant portal access, submit observations on project-specific modules, track simplified status labels, export Excel (`.xlsx`) | Blocked from `internal` spaces, `internal_only` modules, and internal comments |
| **All Users** | `/profile` | Open Profile in-app or in a new tab, configure **Availability** (`Available`, `On Break`, `Offline`, `On Leave`), edit shift/contact/backup info, change password | Click-to-cycle removed from sidebar footer to prevent accidental status flips |

---

## Key Capabilities

- **Multi-Space Project Isolation**: Hard boundary between `internal` team projects and `external` client engagements.
- **Per-Project Dynamic Taxonomies**: Every project has its own modules, categories, default severities, visibility scopes (`all` / `internal_only`), and module-level `To`/`CC` email routes.
- **100% Manual Bug & Feedback Tracking**: Deterministic workflow statuses (`requires_deadline`, `requires_remarks`, `client_label`, and `auto_close_hours`) with **zero AI inference** (`ai_enabled: false`).
- **Evidence Vault & Inbound Email**: Private file storage with MIME validation, signed download tokens, optional ClamAV scanning, Redis-deduplicated email webhooks, and outbound delivery retries.
- **Audit Trail & Soft-Delete Recovery**: Searchable, trace-by-ID activity logs, CSV export, and one-click ticket recovery.
- **Slate & Cobalt UI**: Clean, distraction-free interface in slate (`#F8FAFC`, `#0F172A`) and cobalt (`#2563EB`), with a dark mode and smooth GSAP motion.

---

## Documentation Hub (`/md`)

Documentation is organized into two folders: **Developer & Technical Docs** ([`md/developers/`](md/developers/README.md)) and **Client & Stakeholder Docs** ([`md/clients/`](md/clients/README.md)).

### For Developers, Architects & Operations ([`md/developers/`](md/developers/))
| Document | Audience | Description | Link |
| :--- | :--- | :--- | :--- |
| **Database Schema & Migrations** | Devs, DBAs, Architects | All 21 PostgreSQL tables, Alembic migration changelog, pool/TTL settings & Redis wiring | [md/developers/DATABASE_SCHEMA.md](md/developers/DATABASE_SCHEMA.md) |
| **Tech Stack & Roles** | Leadership, Devs, Architects | Every frontend, backend, database, security & DevOps tool and its exact role | [md/developers/TECH_STACK.md](md/developers/TECH_STACK.md) |
| **System Architecture** | Architects, Tech Leads | Stack breakdown, modular backend/frontend layout, security & concurrency model | [md/developers/ARCHITECTURE.md](md/developers/ARCHITECTURE.md) |
| **Developer Onboarding Guide** | Engineers | Local setup, tests, parallel module ownership map & coding guardrails | [md/developers/DEVELOPER_GUIDE.md](md/developers/DEVELOPER_GUIDE.md) |
| **DevOps & Deployment Guide** | DevOps, SRE | Docker Compose topology, `.env` config, pooling, backups & scaling | [md/developers/DEVOPS_DEPLOYMENT.md](md/developers/DEVOPS_DEPLOYMENT.md) |
| **Internal Operations Playbook** | Business Support, Devs, QA | Triage workflow, BS Translated Briefs, SLA alerts, blockers & meetings | [md/developers/INTERNAL_OPERATIONS_PLAYBOOK.md](md/developers/INTERNAL_OPERATIONS_PLAYBOOK.md) |
| **Admin & Manager Governance** | Managers, Admins, Super Admins | Internal/External spaces, custom roles matrix, SLA timers & audit recovery | [md/developers/ADMIN_GOVERNANCE_GUIDE.md](md/developers/ADMIN_GOVERNANCE_GUIDE.md) |
| **FRD** | Engineering, QA, PMs | Detailed functional specifications (`FR-1` through `FR-6`) | [md/developers/FRD.md](md/developers/FRD.md) |
| **Security & Feature Evaluation** | Tech Leads, Admins | Review of external branch fixes (required vs. optional/deferred changes) | [md/developers/SECURITY_AND_FEATURE_EVALUATION_REPORT.md](md/developers/SECURITY_AND_FEATURE_EVALUATION_REPORT.md) |

### For Clients & Stakeholders ([`md/clients/`](md/clients/))
| Document | Audience | Description | Link |
| :--- | :--- | :--- | :--- |
| **Client User Guide** | Client Stakeholders, SPOCs | Registration, raising feedback, client status labels, sorting & Excel exports | [md/clients/CLIENT_USER_GUIDE.md](md/clients/CLIENT_USER_GUIDE.md) |
| **Project Flow** | All Stakeholders, Faculty | End-to-end onboarding, ticket lifecycle, SLA rules, and role workflows | [md/clients/PROJECT_FLOW.md](md/clients/PROJECT_FLOW.md) |
| **Target Audience** | Product, Leadership | Internal/External spaces, stakeholder personas, and dynamic role hierarchy | [md/clients/TARGET_AUDIENCE.md](md/clients/TARGET_AUDIENCE.md) |
| **BRD** | Business Sponsors, PMs | Business objectives, problem statement, scope boundaries, and governance | [md/clients/BRD.md](md/clients/BRD.md) |

More: [Production readiness](md/PRODUCTION_READINESS.md) (what was fixed, launch checklist, known limits) and [UI changes](md/FRONTEND_CHANGES.md).

---

## Quick Start (Docker Compose)

```bash
docker compose up -d --build
curl http://localhost:5173/api/v1/health
```

- **Web portal**: `http://localhost:5173`
- **API docs**: `http://localhost:8000/docs` (development only)
- **PostgreSQL / Redis**: `127.0.0.1:5439` / `127.0.0.1:6379`, reachable from this machine only

No `.env` is needed for a local trial. The database starts empty: the first visit asks you to create the **Super Admin**. There are no default accounts or passwords.

---

## Production Deployment

You need a server with Docker, about 4 GB of RAM (ClamAV uses roughly 2 GB) and a domain name pointing at it.

```bash
cp .env.example .env
for key in SECRET_KEY WEBHOOK_SECRET POSTGRES_PASSWORD REDIS_PASSWORD BACKUP_ENCRYPTION_KEY SETUP_TOKEN; do
  echo "$key=$(openssl rand -hex 32)" >> .env
done
```

Then edit `.env`:

1. Set `FRONTEND_BASE_URL=https://support.example.com` and `DOMAIN=support.example.com`.
2. Configure email (`EMAIL_PROVIDER`, `EMAIL_FROM_ADDRESS`, `SMTP_*`), **or** close public sign-up with `ALLOW_PUBLIC_CLIENT_SIGNUP=false` and `ALLOW_PUBLIC_STAFF_SIGNUP=false`. The API refuses to start with open sign-up and no way to verify addresses.
3. Store a copy of `BACKUP_ENCRYPTION_KEY` outside the server.

Start it with **one** of these:

```bash
# Bundled Caddy obtains the TLS certificate and serves ports 80/443
docker compose -f compose.prod.yaml --profile tls up -d --build

# Or: bring your own TLS proxy and forward it to 127.0.0.1:8080
docker compose -f compose.prod.yaml up -d --build
```

Open the site and create the Super Admin with the `SETUP_TOKEN` from `.env`. HTTPS is required: session cookies are `Secure` in production, so signing in over plain HTTP does not work.

`TRUSTED_PROXY_COUNT` is the number of proxies that append to `X-Forwarded-For`, including the bundled Nginx. The default of 2 fits both commands above. Add one if a CDN sits in front.

**Upgrades**: take a backup, then `git pull`, `docker compose -f compose.prod.yaml build --pull --no-cache` and the same `up -d` command. The `migrate` service updates the database before the API starts. Rebuild once a month even without a new version, to get the security updates of the base images; `docker compose -f compose.prod.yaml pull --ignore-buildable` does the same for PostgreSQL, Redis, ClamAV and Caddy.

**Check a server** before the first launch: `sh deploy/smoke-test.sh` starts the stack with throw-away data, tests HTTPS, sign-in, virus scan, backup and restore, and removes it again.

**Monitoring**: point an uptime service at `/api/v1/health`. It answers 503 while the database or Redis is unreachable, and `"worker": false` means that emails and automatic updates wait.

### Backup and restore

The `backup` service writes an encrypted copy of the database and evidence files to `./backups` (`BACKUP_DIR`) every 24 hours and keeps 14 days. Every backup is decrypted and read back before it counts. Copy the folder to another machine regularly; a backup on the same server does not survive losing that server.

```bash
# Back up now
docker compose -f compose.prod.yaml exec backup sh /scripts/backup.sh once

# Restore (replaces the current database contents)
docker compose -f compose.prod.yaml stop backend worker
docker compose -f compose.prod.yaml exec backup sh /scripts/restore.sh opsdesk-<timestamp>
docker compose -f compose.prod.yaml up -d
```

### Inbound email

`POST /api/v1/webhooks/email/inbound` accepts mail from your gateway. Send the Unix time in `X-Webhook-Timestamp` and the hex HMAC-SHA256 of `<timestamp>.<raw body>`, keyed with `WEBHOOK_SECRET`, in `X-Webhook-Signature`:

```bash
ts=$(date +%s)
sig=$(printf '%s.%s' "$ts" "$body" | openssl dgst -sha256 -hmac "$WEBHOOK_SECRET" | awk '{print $NF}')
```

Opsdesk can also read mailboxes itself. Connect them under *Settings → Connected Email Inboxes*:

| Provider | You need |
| :--- | :--- |
| IMAP over SSL | Server, user name and an app password |
| Gmail / Google Workspace | OAuth client ID, client secret and a refresh token |
| Microsoft 365 | Tenant ID, client ID and client secret of an app allowed to read the mailbox over IMAP |
| Inbound webhook | Nothing; mail arrives through the signed webhook above |

**Unknown senders**: an email from somebody without an account does not become a ticket at once. It waits under *Settings → Activity & Email Log* until somebody accepts or discards it; after the first accepted email the sender is known. Emails that the mail server marks as forged wait too. Change this with `INBOUND_UNKNOWN_SENDERS`, `INBOUND_APPROVED_DOMAINS` and `INBOUND_MAX_EMAILS_PER_SENDER_PER_HOUR`.

**Cost**: a free mailbox is enough. Several addresses (aliases) can deliver into one mailbox. No paid email service is needed.

The `worker` service checks each mailbox at its own interval, and *Check Now* checks it at once. The first check marks where to start, so mail that is already in the folder is not imported. Credentials are encrypted in the database and never shown again. The limits are the `MAILBOX_*` settings.

### Two-factor sign-in

Everyone can turn on an authenticator app under *Profile → Security & Preferences*. Set `TWO_FACTOR_REQUIRED_FOR` to `admin`, `staff` or `all` to make it mandatory; affected people must then set it up before they can do anything else. An administrator can reset it for somebody who lost their device under *People & Teams*.

See [SECURITY.md](SECURITY.md) for the security checklist and [.env.example](.env.example) for all common settings.

---

## Local Development & Testing

```bash
docker compose up -d postgres redis

cd backend
pip install -r requirements-dev.txt
pytest tests          # uses its own database, opsdesk_test

cd ../frontend
npm ci
npm run lint
npm run build
```

---

## Repository Layout

```text
.
├── backend/                # FastAPI async API, Alembic migrations, ARQ worker & pytest suite
├── frontend/               # React 19 + TypeScript + Vite SPA + Nginx reverse proxy
├── deploy/                 # Encrypted backup and restore
├── md/                     # Product, architecture and production-readiness docs
├── compose.yaml            # Local stack
├── compose.prod.yaml       # Production stack
└── README.md
```

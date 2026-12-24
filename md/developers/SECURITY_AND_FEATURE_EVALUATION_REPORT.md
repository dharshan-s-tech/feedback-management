# Engineering Evaluation Report — Security Fixes & Proposed Features Review

**Context:** Evaluation of proposed changes documented in [CODEBASE_COMPARISON_AND_CHANGES.md](CODEBASE_COMPARISON_AND_CHANGES.md) (branched from older baseline `bf4299b`) against the current Opsdesk v3.0 `Dev` / `main` branch.

---

## Executive Decision

**Recommendation: Do NOT merge the external branch wholesale. Selectively cherry-pick only the high-value security, privacy, and export-safety fixes onto `Dev`.**

Why:
- **Architectural & Schema Divergence:** The external branch diverged from `bf4299b` before Opsdesk was modularized into domain routers (`backend/app/modules/*`), feature-sliced React directories (`frontend/src/features/*`), readable project-name URL slugs (`/projects/:projectSlug`, migration `c3f9e1a48b21`), and configurable severity SLA timers & `BREACHED` alerts (migration `d7a4c2e91f05`). Merging it directly would cause widespread conflicts and competing Alembic migration heads.
- **Selective Adoption Protects Production Performance:** The genuine security bugs identified in that report can be patched in ~50 lines with **zero measurable latency impact**, whereas heavy background polling (IMAP/OAuth) and forced 2FA would introduce unnecessary failure points, worker overhead, and user friction.

---

## 1. Required & Beneficial Changes (Adopt Now)

These items solve real, verified vulnerabilities in our current `Dev` code without slowing down production traffic:

| # | Proposed Change | Verified Gap in Current `Dev` Codebase | Why We Need It (Technical Defense) | Production Performance Impact |
| :--- | :--- | :--- | :--- | :--- |
| **1** | **Validate `project_role_id` Hierarchy Rank** | `POST /projects/{project_id}/members` in `projects_router.py` checks `target.role.hierarchy_rank`, not the rank of `payload.project_role_id`. | Without this check, a Lead/Admin who holds `project:assign_members` can grant any user `super_admin` permissions inside a project via `project_role_id`, bypassing `assert_hierarchy_authority`. | **Zero** (single indexed primary-key lookup on role assignment). |
| **2** | **Strip Staff Emails & Internal Roster from Clients** | `GET /projects/{project_id}/members` in `projects_router.py` returns `direct_members` and `team_members` (including staff emails and internal roles) to any project member, including `client` accounts. | Clients are supposed to be strictly isolated from internal engineering structures, developer identities, and direct staff emails. Keeping internal emails hidden closes a privacy/isolation leak. | **Zero** (simple role-archetype check in serializer). |
| **3** | **Evidence Vault Deleted & Internal-Ticket Guard** | `GET /evidence/{attachment_id}/download-url` in `evidence_vault/router.py` checks project access but does not verify `ticket.is_deleted is False` or `ticket.is_client_visible` for Client users. | Prevents Clients from generating signed download URLs for attachments belonging to internal-only tickets or soft-deleted tickets. | **Zero** (`Ticket` row is already loaded in the same handler). |
| **4** | **Remove `"Opsdesk@2026"` Default Password & Add Prod Secret Guard** | `UserCreate.password` in `rbac/router.py` still defaults to `"Opsdesk@2026"`, and `config.py` allows booting in production with dev `SECRET_KEY` / `WEBHOOK_SECRET`. | Eliminates predictable backdoor credentials if someone forgets to enter a password during user creation, and prevents accidentally deploying to cloud with public dev signing secrets. | **Zero** (runs once at app startup / user creation). |
| **5** | **Excel & CSV Formula Injection Sanitization (`spreadsheet_safe`)** | Ticket subjects/descriptions starting with `=`, `+`, `-`, `@` are exported raw to `.xlsx` / `.csv` (`analytics_export_router.py`, `audit_logging/router.py`). | Standard defensive practice (OWASP CSV injection): prefixing formula triggers stops untrusted ticket text from executing spreadsheet formulas when opened in Excel. | **Negligible** (string prefix check during export generation only). |
| **6** | **Redis IP Rate Limiting on `/auth/login` & `/auth/register`** | `security.py` bounds Argon2 concurrency via `asyncio.Semaphore(6)` per worker (protecting RAM/CPU), but does not rate-limit repeated failed logins from a single IP. | Throttles brute-force login bots at the Redis layer before expensive Argon2id verification runs. **Requirement:** Rate limiter must fail open cleanly if Redis disconnects so a cache blip never breaks logins. | **< 0.5 ms** on auth/public routes only (standard ticket reads untouched). |
| **7** | **Session `token_version` & Refresh Replay Check** | Current access tokens remain valid up to `60m` until natural expiry unless the user logs out explicitly (`revoked_jti`). | Incrementing `token_version` on password reset, deactivation, or role downgrade immediately invalidates stolen/old tokens across all Uvicorn workers without waiting 60 minutes. | **Negligible** (`User` row is already queried inside `get_current_user`). |
| **8** | **Header-Based `BodySizeLimit` & Non-Root Docker Container** | Nginx already caps uploads at `55M`, while direct `:8000` hits lack an app-level limit; Docker images run as root by default. | Enforces defense-in-depth at the FastAPI layer against oversized payload DoS and follows container least-privilege best practices. **Constraint:** Check `Content-Length` without buffering `50 MB` upload streams twice in RAM. | **Zero** when reading headers / streaming cleanly. |

---

## 2. Optional / Conditional Features (Defer Until Needed)

These features are well-intentioned, but **not required for our current phase**, and deferring them keeps the system simpler and more predictable:

| # | Proposed Feature | Why We Don't Need It Right Now (Defense) | When It Should Be Revisited |
| :--- | :--- | :--- | :--- |
| **1** | **Email Verification & Self-Service Password Reset UI (`VerifyEmailPage`, `ResetPasswordPage`)** | Right now Opsdesk defaults to `EMAIL_PROVIDER=mock` in `compose.yaml` with empty SMTP credentials in `.env`. Shipping password reset and email-verification gates before verified production SMTP (`587`/`465` + SPF/DKIM) is connected would **block users** who never receive the email, forcing manual DB intervention. | Re-enable once DevOps provides live SMTP relay credentials and a verified sender domain. |
| **2** | **TOTP 2FA + 10 Recovery Codes** | Adds extra database schema (`two_factor` migration), login friction for non-technical external clients, and account-lockout support tickets whenever users switch phones or lose recovery codes. Current HTTP-only JWT + Argon2id + Redis revocation + hierarchy RBAC already covers operational security needs cleanly. | Only add if enterprise compliance or government client policy formally mandates MFA. |
| **3** | **Duplicate Audit Search / Edit Modal Refactors & `module_detail` Field** | Our current `Dev` branch already includes `custom_fields` (used dynamically for project-specific inputs like `affected_office_or_url`), dedicated Project Workspace tabs (`/projects/:projectSlug`), and Audit Log ID-tracing (`Settings -> Audit & Email Logs`). Adding parallel modal components or extra schema columns would duplicate existing functionality. | Cherry-pick targeted responsive CSS tweaks if mobile tablet usage becomes a priority. |

---

## 3. Not Recommended / Rejected Changes (Risks & Slowdown Defense)

| # | Proposed Change | Technical & Production Risk (Why We Should Skip It) |
| :--- | :--- | :--- |
| **1** | **Direct Mailbox Polling (`imap_ssl`, `gmail_oauth`, `ms_graph` in `worker.py`)** | **Why skip:**<br/>1. **Redundant intake path:** Opsdesk already supports deterministic inbound email ingestion via `POST /api/v1/webhooks/email/inbound` (with HMAC verification, secret redaction, and subaddress threading) without polling.<br/>2. **Production worker bottleneck:** Running continuous IMAP/OAuth polling loops inside the same `worker` container that runs `auto_close_released_tickets` opens long-lived external sockets, consumes worker RAM/CPU parsing raw MIME attachments, and introduces OAuth token-expiry & SSRF risks.<br/>3. **Slow external mail servers stall queues:** A slow or hung IMAP connection can delay scheduled jobs unless isolated onto separate workers. |
| **2** | **Blanket Merge of `c4e7b2...` / `d5f1a9...` / `e6a2b4...` Migrations** | **Why skip:** Our live database and Alembic chain (`16f3f2... -> a8d3c9... -> c3f9e1a48b21 (project slug) -> d7a4c2e91f05 (ticket SLA)`) already power production-ready capabilities not present in the external `bf4299b` branch. Merging divergent migrations risks broken `alembic upgrade head` deployments. |

---

## 4. Why Current `Dev` Already Meets Production Concurrency Needs

In addition to cherry-picking Section 1's security fixes, our current `Dev` branch already includes production hardening specifically tuned for concurrent usage (and **absent** from the older `bf4299b` baseline):

1. **Non-Blocking Async Password Hashing (`security.py`):** Offloads CPU/memory-heavy Argon2id checks into `asyncio.to_thread` bounded by `asyncio.Semaphore(6)` per worker so simultaneous logins never freeze the event loop or trigger ~64 MB/hash OOM crashes.
2. **PostgreSQL Pool Sizing & Connection TTL (`session.py`, `compose.yaml`):** Configured `pool_recycle=1800` (30-minute DB connection TTL), `pool_size=20`, `max_overflow=20`, `pool_timeout=15s`, `statement_timeout=30000ms`, `UVICORN_WORKERS=2`, advisory-locked multi-worker seeding, and Postgres `max_connections=200`.
3. **Lightweight Footprint (ClamAV Removed):** Magic-byte MIME inspection (`EvidenceFileValidator`) blocks disguised executables in microseconds without running a heavy ClamAV daemon or suffering 2-second socket timeouts.
4. **DB-Driven Queries & Dynamic SLA System:** All workspace filtering executes in SQL, project cards route by clean slugs (`/projects/:projectSlug`), and Admins configure per-severity SLA timers with live `BREACHED` alerts for developers and admins.

---

## Action Checklist for Next Step

1. Keep our current **`Dev`** / **`main`** architecture intact.
2. Apply **Items 1–8 from Section 1** as clean, isolated commits on `Dev`.
3. Keep **Mailbox Polling** and **2FA** out of scope until DevOps/compliance explicitly requests them.

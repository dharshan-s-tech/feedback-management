# Functional Requirements Document (FRD) — Opsdesk v3.0

## 1. Authentication, Registration & Profile (FR-1)

| Req ID | Feature | Functional Specification |
| :--- | :--- | :--- |
| **FR-1.1** | First-Time Workspace Setup | When `GET /api/v1/auth/setup-status` returns `needs_setup: true`, the UI displays a one-time Super Admin setup flow (`POST /auth/setup-admin`), issuing HTTP-only auth cookies on completion. |
| **FR-1.2** | Public Self-Registration | `POST /auth/register` supports **Client** (`is_active = true`, instant sign-in with zero projects until assigned) and **Developer / Business Support** (`is_active = false`, queued in Admin approval banner). |
| **FR-1.3** | Session Management & Revocation | `POST /auth/login` and `/auth/refresh` issue JWT access/refresh cookies; `POST /auth/logout` revokes `jti` tokens in Redis. |
| **FR-1.4** | Self-Service Profile Page (`/profile`) | Clicking the sidebar user footer opens `/profile` (or opens `/profile` in a new tab). Users update availability (`available`, `on_break`, `offline`, `on_leave`), name, initials, job title, phone, timezone, shift, backup assignee, status note, notification toggles (`PATCH /auth/profile`), and password (`POST /auth/change-password`). |

---

## 2. Dynamic RBAC, Hierarchy & Teams (FR-2)

| Req ID | Feature | Functional Specification |
| :--- | :--- | :--- |
| **FR-2.1** | Granular Permission Matrix | System maintains `31` permission keys across roles, users, projects, tickets, comms, audit, and analytics (`GET /rbac/permissions`). |
| **FR-2.2** | Dynamic Roles | Super Admin creates/updates roles (`POST/PATCH /rbac/roles`) binding custom `name`, `slug`, `dashboard_archetype`, `ticket_form_mode`, `hierarchy_rank`, and permission subset. |
| **FR-2.3** | Hierarchy Authority | User creation, updates, approvals, and project assignment enforce `assert_hierarchy_authority`, preventing lower-ranked users from managing peers/superiors. |
| **FR-2.4** | Teams & Rosters | Admins create multi-discipline teams (`developer`, `business_support`, `admin`, `qa`, `mixed`) and update team leads and members (`POST /rbac/teams`, `PUT /rbac/teams/{id}/members`). |
| **FR-2.5** | Personal Permissions | `PATCH /rbac/users/{id}` accepts `granted_permissions` for staff, limited to what the administrator holds. |
| **FR-2.6** | Deleting Users & Roles | `DELETE /rbac/users/{id}` (not oneself or the last Super Admin), `DELETE /rbac/roles/{id}` (only unused custom roles). |

---

## 3. Multi-Space Projects & Exclusive Taxonomies (FR-3)

| Req ID | Feature | Functional Specification |
| :--- | :--- | :--- |
| **FR-3.1** | Internal & External Spaces | Projects declare `space_type` (`internal` or `external`), optional `client_org_name`, `code`, `status`, and `health_summary` (`POST/PATCH /projects`). |
| **FR-3.2** | Scoped Project Assignments | Projects attach teams (`POST /projects/{id}/teams`) and individual users with optional `project_role_id` override (`POST /projects/{id}/members`). Clients are rejected (`400`) on internal projects. |
| **FR-3.3** | Exclusive Modules & Categories | Each project maintains isolated `project_modules` and `project_categories` with `visibility` (`all` or `internal_only`), default team/assignee, default severity, and `active`/`archived` status. |
| **FR-3.4** | Dynamic Ticket Form Schema | `GET /projects/{id}/ticket-schema` returns only the project's active modules, categories, valid workflow statuses, assignable staff/teams, and role-appropriate `form_mode`, filtering out `internal_only` items for clients. |
| **FR-3.5** | Project Page | `/projects/{slug}` in the app. `GET /projects/{id or slug}` returns statistics, teams, recent meetings and the caller's permissions. The slug follows the project name. Clients do not receive `space_type`. |
| **FR-3.6** | Deleting | `DELETE` for projects (`project:delete`; includes tickets and files), modules and categories (tickets keep existing), and statuses (refused while in use). |

---

## 4. Manual Ticketing & Status Engine (FR-4)

| Req ID | Feature | Functional Specification |
| :--- | :--- | :--- |
| **FR-4.1** | Multi-Perspective Ticket Creation | `POST /tickets` creates sequential tickets (`<CODE>-<SERIAL>` + random `ticket_token`), automatically capturing `source`, `raised_by_perspective`, and `is_client_visible` (forced `true` when raised by clients). |
| **FR-4.2** | Triage, Translation & Bulk Actions | `PATCH /tickets/{id}` and `POST /tickets/bulk-update` allow staff to update `bs_translated_brief`, `remarks`, `client_status_note`, `action_owner_id`, `assigned_team_id`, `deadline_date`, `is_blocked`, and `blocker_reason`. |
| **FR-4.3** | Deterministic Status Enforcement | Custom `workflow_statuses` enforce `requires_deadline` and `requires_remarks` before saving transitions, and project client views substitute `client_label` and `client_status_note`. |
| **FR-4.4** | Scoped Comment Threads | `POST /tickets/{id}/comments` supports `client_public`, `bs_internal`, and `dev_internal` visibilities; client endpoints strip non-public comments, and developers cannot read or write `bs_internal` ones. Email replies of staff accounts are stored as `dev_internal`. |
| **FR-4.5** | Background Auto-Close Cron | ARQ worker periodically evaluates `auto_close_hours` (e.g., `Released -> Closed @ 72h`), transitions matching tickets, writes an `Automatic update` audit record, and dispatches status emails. |
| **FR-4.6** | Configurable SLA Timers & Breach Alerts | People with `project:configure` set a time per severity for each project (`sla_minutes`). They and people with `ticket:triage` can start, change or remove the timer of a ticket. Open tickets past their time show **BREACHED** and appear in `GET /tickets/sla-alerts` for all staff of the project. The first closing status decides whether a ticket was in time. Clients never see timers. The longest timer is `SLA_MAX_MINUTES`. |

---

## 5. Business Support Hub, Analytics & Meetings (FR-5)

| Req ID | Feature | Functional Specification |
| :--- | :--- | :--- |
| **FR-5.1** | Business Support Dashboard | `GET /dashboards/business-support` aggregates internal vs. external project counts, per-project open/blocked/closed stats, and developer/BS staff availability & active ticket counts. |
| **FR-5.2** | Survey Charts & Excel Export | `GET /tickets/survey-charts` drives Recharts module/status/severity breakdowns; `GET /tickets/export.xlsx` generates styled OpenPyXL workbooks honoring filters and client-safe columns. |
| **FR-5.3** | Project Meeting Notes | Staff create structured meeting minutes (`POST /projects/{id}/meeting-notes`) linked to affected ticket IDs via `meeting_note_tickets`. |

---

## 6. Email Routing, Evidence Vault & Audit Recovery (FR-6)

| Req ID | Feature | Functional Specification |
| :--- | :--- | :--- |
| **FR-6.1** | Module Email Routing & Logs | Per-project `email_routes` store module `leader_name`, `to_emails`, `cc_emails`, and trigger toggles; all sends log to `email_delivery_logs` with manual retry (`POST /notifications/email-logs/{id}/retry`). |
| **FR-6.2** | Inbound Email Webhook | `POST /webhooks/email/inbound` verifies an HMAC over timestamp and body, deduplicates by `Message-ID`, resolves project/thread, strips quoted email history, and creates tickets/comments. |
| **FR-6.3** | Evidence Vault | `POST /evidence/upload` validates file MIME/size (`50 MB` max), runs optional ClamAV scan, stores binaries in private storage, and serves files via HMAC-signed URLs (`GET /evidence/{id}/download-url`). |
| **FR-6.4** | Audit Trail & Soft-Delete Recovery | `GET /audit-logs` supports ID tracing (`e.g. 101, 102`), action/module/date filtering, CSV export (`/audit-logs/export.csv`), integrity check (`/audit-logs/verify`), and ticket restore (`POST /audit-logs/recover/{ticket_id}`). |
| **FR-6.5** | Mailbox Polling | The worker reads each mailbox in `source_mailboxes` over IMAP (password, Google or Microsoft OAuth) at its own interval or on request (`POST /notifications/mailboxes/{id}/sync`), and feeds the same ingestion as FR-6.2. Credentials are stored encrypted and never returned. |

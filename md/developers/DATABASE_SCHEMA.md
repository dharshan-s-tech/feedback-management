# Database Mapping & API Schemas — Opsdesk v3.0

Opsdesk uses **PostgreSQL 16** (via async SQLAlchemy 2.0 + `asyncpg`) as its system of record across **21 normalized relational tables**, paired with **Redis 7** for ephemeral JWT revocation, inbound webhook deduplication, and ARQ background task queues.

---

## 1. Entity-Relationship Overview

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
    TEAMS ||--o{ PROJECT_TEAMS : assigned_to
    PROJECTS ||--o{ PROJECT_MEMBERSHIPS : grants
    USERS ||--o{ PROJECT_MEMBERSHIPS : member_of
    ROLES ||--o{ PROJECT_MEMBERSHIPS : "optional project_role_id"
    PROJECTS ||--o{ WORKFLOW_STATUSES : "optional overrides"
    PROJECTS ||--o{ EMAIL_ROUTING_RULES : routes
    PROJECTS ||--o{ SOURCE_MAILBOXES : ingests

    PROJECTS ||--o{ TICKETS : scopes
    PROJECT_MODULES ||--o{ TICKETS : categorizes
    PROJECT_CATEGORIES ||--o{ TICKETS : classifies
    WORKFLOW_STATUSES ||--o{ TICKETS : tracks
    USERS ||--o{ TICKETS : "raised_by / action_owner"
    TEAMS ||--o{ TICKETS : assigned_team
    TICKETS ||--o{ TICKET_COMMENTS : discusses
    TICKETS ||--o{ ATTACHMENTS : stores
    PROJECTS ||--o{ MEETING_NOTES : documents
    MEETING_NOTES ||--o{ MEETING_NOTE_TICKETS : links
    TICKETS ||--o{ MEETING_NOTE_TICKETS : linked_in
    TICKETS ||--o{ EMAIL_DELIVERY_LOGS : notifies
    TICKETS ||--o{ AUDIT_LOGS : traces
```

---

## 2. RBAC & Identity Tables (`backend/app/models/rbac.py`)

### `roles`
| Column | Type | Constraints / Default | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Auto-generated UUIDv4 |
| `slug` | `VARCHAR(64)` | `UNIQUE, NOT NULL, INDEX` | e.g. `super_admin`, `admin`, `business_support`, `lead_dev`, `junior_dev`, `client` |
| `name` | `VARCHAR(120)` | `NOT NULL` | Display label |
| `description` | `TEXT` | `NULL` | Role description |
| `dashboard_archetype` | `VARCHAR(32)` | `NOT NULL, default='developer'` | `admin` \| `business_support` \| `developer` \| `client` |
| `ticket_form_mode` | `VARCHAR(32)` | `NOT NULL, default='developer'` | Controls ticket submission/detail form fields |
| `hierarchy_rank` | `INTEGER` | `NOT NULL, default=20` | `1–100` authority rank (`super_admin = 100`) |
| `is_system_default` | `BOOLEAN` | `NOT NULL, default=False` | Protected preset role flag |
| `is_active` | `BOOLEAN` | `NOT NULL, default=True` | Active flag |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, server_default=now()` | Creation timestamp |

### `permissions` & `role_permissions`
- **`permissions`**: `id (UUID PK)`, `key (VARCHAR(80) UNIQUE INDEX)`, `category (VARCHAR(40))`, `description (TEXT NULL)`. Holds **31** canonical permission keys (`role:manage`, `project:view_all`, `project:view_internal`, `project:view_external`, etc.).
- **`role_permissions`**: Composite PK `(role_id FK -> roles.id CASCADE, permission_id FK -> permissions.id CASCADE)`.

### `users`
| Column | Type | Constraints / Default | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Auto-generated UUIDv4 |
| `name` | `VARCHAR(120)` | `NOT NULL` | Full display name |
| `username` | `VARCHAR(64)` | `UNIQUE, NULL, INDEX` | Optional username for login (`email` or `username` accepted) |
| `email` | `VARCHAR(180)` | `UNIQUE, NOT NULL, INDEX` | Work email login identifier |
| `initials` | `VARCHAR(8)` | `NOT NULL, default='US'` | Legacy/internal compact initials |
| `password_hash` | `VARCHAR(255)` | `NOT NULL` | Argon2 password hash |
| `role_id` | `UUID` | `FK -> roles.id (RESTRICT), NOT NULL` | Primary global role |
| `seniority` | `VARCHAR(24)` | `NOT NULL, default='na'` | `lead` \| `senior` \| `junior` \| `na` |
| `reports_to_id` | `UUID` | `FK -> users.id (SET NULL), NULL` | Reporting hierarchy manager |
| `availability` | `VARCHAR(24)` | `NOT NULL, default='available'` | `available` \| `on_break` \| `offline` \| `on_leave` |
| `shift` | `VARCHAR(80)` | `NOT NULL, default='Standard'` | Working shift schedule |
| `backup_assignee_id` | `UUID` | `FK -> users.id (SET NULL), NULL` | Backup coverage user when on leave |
| `preferences` | `JSONB` | `NOT NULL, default={}` | Stores UI prefs, `theme`, `job_title`, `phone`, `timezone`, `status_note`, `column_filters` |
| `granted_permissions` | `JSONB` | `NOT NULL, default=[]` | Permissions of this person on top of the role; ignored for clients |
| `project_flags` | `JSONB` | `NOT NULL, default=[]` | Cached sorted integer list of assigned `projects.project_flag` values (from `project_memberships` and `team_memberships -> project_teams`) |
| `is_active` | `BOOLEAN` | `NOT NULL, default=True` | `False` for pending self-registered staff awaiting admin approval |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Managed timestamps |

### `teams` & `team_memberships`
- **`teams`**: `id (UUID PK)`, `name (VARCHAR(120) UNIQUE NOT NULL)`, `team_type (VARCHAR(32))` (`developer | business_support | admin | qa | mixed`), `description (TEXT NULL)`, `lead_user_id (FK -> users.id SET NULL)`, `project_flags (JSONB NOT NULL default=[])` (cached sorted `projects.project_flag` list from `project_teams`), `is_active (BOOLEAN)`, `created_at`.
- **`team_memberships`**: Composite PK `(team_id FK -> teams.id CASCADE, user_id FK -> users.id CASCADE)`, `team_role (VARCHAR(32), default='member')`, `added_at`, unique constraint `uq_team_user`.

---

## 3. Projects, Taxonomies & Email Routing Tables (`backend/app/models/project.py`)

### `projects`
| Column | Type | Constraints / Default | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Project identifier |
| `project_flag` | `INTEGER` | `Identity(start=1), UNIQUE, NOT NULL, INDEX` | Sequential numeric project flag (`1`, `2`, `3`...) mirrored into `users.project_flags` and `teams.project_flags` for fast SQL lookup |
| `code` | `VARCHAR(24)` | `UNIQUE, NOT NULL, INDEX` | Short prefix e.g. `CAG`, `DSA` |
| `slug` | `VARCHAR(160)` | `UNIQUE, NOT NULL, INDEX` | URL slug derived from `name` e.g. `cag_v2`, `dsa_v1` |
| `name` | `VARCHAR(140)` | `NOT NULL` | Project title e.g. `CAG_v2` |
| `space_type` | `VARCHAR(24)` | `NOT NULL, default='external', INDEX` | `internal` \| `external` |
| `client_org_name` | `VARCHAR(140)` | `NULL` | Client organization label |
| `description` | `TEXT` | `NULL` | Project description |
| `status` | `VARCHAR(32)` | `NOT NULL, default='active'` | `active` \| `at_risk` \| `on_hold` \| `completed` \| `archived` |
| `health_summary` | `TEXT` | `NULL` | Business Support status narrative |
| `custom_settings` | `JSONB` | `NOT NULL, default={}` | Extensible project metadata |
| `created_by_id` | `UUID` | `FK -> users.id (SET NULL), NULL` | Creator |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Audit timestamps |

### Project Access & Exclusive Taxonomy Tables
- **`project_teams`**: Composite PK `(project_id FK CASCADE, team_id FK CASCADE)`, `assigned_by_id (FK users SET NULL)`, `assigned_at`.
- **`project_memberships`**: `id (UUID PK)`, `project_id (FK CASCADE INDEX)`, `user_id (FK CASCADE INDEX)`, `project_role_id (FK roles SET NULL NULL)`, `assigned_by_id (FK users SET NULL)`, `assigned_at`, unique `uq_project_user`.
- **`project_modules`**: `id (UUID PK)`, `project_id (FK CASCADE INDEX)`, `name (VARCHAR(120))`, `description`, `visibility` (`all` \| `internal_only`), `default_team_id (FK teams SET NULL)`, `default_assignee_id (FK users SET NULL)`, `sort_order`, `status` (`active` \| `archived`), `created_at`, unique `uq_project_module_name`.
- **`project_categories`**: `id (UUID PK)`, `project_id (FK CASCADE INDEX)`, `name (VARCHAR(120))`, `description`, `visibility` (`all` \| `internal_only`), `default_severity` (`medium`), `sort_order`, `status`, `created_at`, unique `uq_project_category_name`.

### Columns and tables for news, quick replies and activity
- **`users.last_active_at`**: last sign-in or renewed session. **`users.updates_seen_at`**: when a client last marked the news as read.
- **`tickets.sla_alerted_at`**: when the owner and the team lead were told that the ticket is late; cleared when the time limit changes.
- **`tickets.reopened_by_client`**: set when the client reopens a ticket, cleared when staff change its status.
- **`tickets.client_updated_at`**: last time staff changed something the client can see.
- **`quick_replies`**: `id (UUID PK)`, `title (VARCHAR(80) UNIQUE)`, `content`. Reusable texts for client updates.

### `workflow_statuses`, `email_routing_rules` & `source_mailboxes`
- **`workflow_statuses`**: `id (UUID PK)`, `project_id (FK projects CASCADE NULL INDEX)` (`NULL` = global template), `name`, `description`, `client_label`, `tone` (`info` \| `neutral` \| `warning` \| `danger` \| `success`, the color of the status), `is_closed`, `is_aging`, `requires_deadline`, `requires_remarks`, `applies_to_feedback`, `auto_close_hours (INT NULL)`, `auto_target_status_name`, `sort_order`, `status`, `created_at`.
- **`email_routing_rules`**: `id (UUID PK)`, `project_id (FK CASCADE INDEX)`, `module_id (FK project_modules CASCADE NULL)`, `leader_user_id (FK users SET NULL NULL)`, `leader_name`, `to_emails (JSONB list)`, `cc_emails (JSONB list)`, `notify_on_new_feedback`, `notify_on_status_change`, `notify_on_assignment`, `is_active`, `updated_at`.
- **`source_mailboxes`**: `id (UUID PK)`, `project_id (FK SET NULL NULL)`, `provider` (`imap` \| `gmail_oauth` \| `ms_graph` \| `webhook`), `mailbox_address (UNIQUE)`, `polling_interval_seconds`, `is_active`, `last_sync_at`, `last_sync_status`.

---

## 4. Ticketing, Evidence, Meetings & Audit Tables (`backend/app/models/ticket.py`)

### `tickets`
| Column | Type | Constraints / Default | Notes |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PK` | Ticket UUID |
| `serial_no` | `INTEGER` | `Identity(start=1), UNIQUE, NOT NULL` | Display number, counted across all projects |
| `ticket_number` | `VARCHAR(32)` | `UNIQUE, NOT NULL, INDEX` | Format `<CODE>-<5-digit token>` e.g. `CAG-41892` |
| `ticket_token` | `VARCHAR(32)` | `UNIQUE, NOT NULL, INDEX` | Reply tracking token for email threading |
| `project_id` | `UUID` | `FK -> projects.id (CASCADE), NOT NULL, INDEX` | Owning project |
| `module_id` | `UUID` | `FK -> project_modules.id (SET NULL), NULL, INDEX` | Project module |
| `category_id` | `UUID` | `FK -> project_categories.id (SET NULL), NULL, INDEX` | Project category |
| `status_id` | `UUID` | `FK -> workflow_statuses.id (RESTRICT), NOT NULL, INDEX` | Current status |
| `severity` | `VARCHAR(24)` | `NOT NULL, default='medium'` | `critical` \| `high` \| `medium` \| `low` |
| `source` | `VARCHAR(32)` | `NOT NULL, default='client_portal'` | Intake channel (`client_portal`, `business_support_portal`, `developer_portal`, `email`, etc.) |
| `raised_by_perspective` | `VARCHAR(32)` | `NOT NULL, default='client'` | `client` \| `developer` \| `business_support` \| `admin` |
| `subject` | `VARCHAR(240)` | `NOT NULL` | Concise issue summary |
| `original_description` | `TEXT` | `NOT NULL` | Raw reporter description |
| `bs_translated_brief` | `TEXT` | `NULL` | Internal technical brief authored by Business Support (hidden from clients) |
| `remarks` | `TEXT` | `NULL` | Internal triage/closure remarks |
| `client_status_note` | `TEXT` | `NULL` | Curated status update displayed to clients |
| `is_client_visible` | `BOOLEAN` | `NOT NULL, default=True` | Controls visibility on Client Portal |
| `is_blocked` / `blocker_reason` | `BOOLEAN` / `TEXT` | `default=False` / `NULL` | Escalation flag for Project Pulse |
| `deadline_date` | `DATE` | `NULL` | Target due date |
| `sla_minutes` / `sla_due_at` / `sla_breached_at` | `INT` / `TIMESTAMPTZ` / `TIMESTAMPTZ` | `NULL` / `NULL (INDEX)` / `NULL` | Admin-configured severity SLA duration, countdown due timestamp, and historical breach timestamp |
| `raised_by_id` / `raised_by_name` | `UUID FK` / `VARCHAR(120)` | `SET NULL` / `NOT NULL` | Reporter identity |
| `assigned_team_id` | `UUID` | `FK -> teams.id (SET NULL), NULL` | Assigned team |
| `action_owner_id` | `UUID` | `FK -> users.id (SET NULL), NULL, INDEX` | Responsible individual assignee |
| `custom_fields` | `JSONB` | `NOT NULL, default={}` | Project-specific extra metadata (e.g. `affected_office`) |
| `status_changed_at` / `aging_minutes` | `TIMESTAMPTZ` / `INT` | `now()` / `0` | SLA / auto-close timing |
| `is_deleted` / `deleted_at` / `deleted_by_id` | `BOOLEAN` / `TIMESTAMPTZ` / `UUID FK` | `default=False, INDEX` | Soft-delete state for audit recovery |
| `created_at` / `updated_at` | `TIMESTAMPTZ` | `NOT NULL` | Audit timestamps |

### Supporting Ticket Tables
- **`ticket_comments`**: `id (UUID PK)`, `ticket_id (FK CASCADE INDEX)`, `author_id (FK users SET NULL)`, `author_name`, `author_role_label`, `visibility` (`client_public | bs_internal | dev_internal`), `content`, `is_clarification_request`, `created_at`.
- **`meeting_notes`** & **`meeting_note_tickets`**: `meeting_notes` (`id`, `project_id`, `title`, `meeting_date`, `attendees JSONB`, `summary`, `action_items JSONB`, `created_by_id`, `created_at`) linked many-to-many with `tickets` via `meeting_note_tickets (meeting_note_id, ticket_id)`.
- **`attachments`**: `id (UUID PK)`, `ticket_id (FK CASCADE INDEX)`, `uploaded_by_id (FK SET NULL)`, `file_name`, `mime_type`, `size_bytes`, `storage_key` (empty for a link), `link_url` (address of a file kept elsewhere, e.g. OneDrive), `scan_verdict` (`pending | clean | not_scanned | infected | unavailable | rejected_mime | link`), `is_resolution_proof`, `created_at`.
- **`email_delivery_logs`**: `id`, `project_id`, `ticket_id`, `direction`, `event_type`, `message_id (INDEX)`, `sender_email (INDEX)`, `sender_name`, `to_emails (JSONB)`, `cc_emails (JSONB)`, `subject`, `body_text`, `status`, `error_message`, `attempts`, `created_at`.
- **`audit_logs`**: `id`, `project_id`, `ticket_id`, `ticket_serial_no (INDEX)`, `actor_id`, `actor_name`, `actor_role`, `action (INDEX)`, `module_name`, `entity_type`, `entity_id`, `what_changed`, `details_json (JSONB)`, `chain_hash (VARCHAR(64))`, `created_at (INDEX)`.

---

## 5. Redis Key Layout & TTLs

| Key Pattern | TTL | Purpose |
| :--- | :--- | :--- |
| `revoked_jti:{jti}` | Remaining JWT lifetime | Immediate access/refresh token invalidation upon `POST /auth/logout` |
| `email_dedup:{hash}` | `60s` (`EMAIL_DEDUPLICATION_WINDOW_SECONDS`) | Prevents duplicate ticket/comment creation on webhook retries |
| `rotated_jti:{jti}` | Remaining refresh token lifetime | Detects a refresh token that is used twice |
| `rl:{scope}:{hash}` | Length of the limit window | Rate limits |
| `arq:*` | Managed by ARQ | Background jobs |

---

## 6. Request and Connection Code

- Request models are defined next to their routes in `backend/app/modules/*/router.py`; the frontend types are in `frontend/src/lib/api.ts`.
- `core/config.py` builds the connection addresses from the `POSTGRES_*` and `REDIS_*` settings, or takes `DATABASE_URL` and `REDIS_URL`.
- `db/session.py` holds the connection pool, `core/security.py` the Redis client. Limits: [DEVOPS_DEPLOYMENT.md](DEVOPS_DEPLOYMENT.md#3-settings).
- The schema changes only through Alembic (`backend/alembic/versions/`). Startup adds missing roles, permissions and default statuses.

This page lists the main columns; the models in `backend/app/models/` are authoritative.

---

## 7. Database Migration & Schema Changelog (Alembic)

The `migrate` service runs `alembic upgrade head` before the application starts:

| Revision ID | File | Parent | Schema / Data Changes |
| :--- | :--- | :--- | :--- |
| **`16f3f2f04733`** | `16f3f2f04733_initial_dynamic_platform.py` | — | Creates all 21 initial Opsdesk v3.0 tables (`roles`, `permissions`, `role_permissions`, `users`, `teams`, `team_memberships`, `projects`, `project_teams`, `project_memberships`, `project_modules`, `project_categories`, `workflow_statuses`, `tickets`, `ticket_comments`, `meeting_notes`, `meeting_note_tickets`, `attachments`, `email_routing_rules`, `source_mailboxes`, `email_delivery_logs`, `audit_logs`). |
| **`a8d3c9f12b40`** | `a8d3c9f12b40_add_user_username.py` | `16f3f2f04733` | Adds unique indexed `users.username` (`VARCHAR(64)`) to support dual **Work Email or Username** authentication and backfills existing users cleanly. |
| **`c3f9e1a48b21`** | `c3f9e1a48b21_add_project_slug.py` | `a8d3c9f12b40` | Adds unique indexed `projects.slug` (`VARCHAR(160)`) generated from `projects.name` (e.g., `CAG_v2` -> `cag_v2`), enabling readable `/projects/:projectSlug` URLs while preserving UUID backwards compatibility. |
| **`d7a4c2e91f05`** | `d7a4c2e91f05_add_ticket_sla_fields.py` | `c3f9e1a48b21` | Adds `tickets.sla_minutes` (`INT NULL`), indexed `tickets.sla_due_at` (`TIMESTAMPTZ NULL`), and `tickets.sla_breached_at` (`TIMESTAMPTZ NULL`) to support per-ticket SLA countdowns, live `BREACHED` alerts, and historical breach retention on close. Per-project severity SLA timers are stored inside `projects.custom_settings["sla_minutes"]` (`JSONB`). |
| **`e4b8c1f29a10`** | `e4b8c1f29a10_add_project_flags.py` | `d7a4c2e91f05` | Adds `projects.project_flag` (`Identity(start=1)`, unique integer `1, 2...`), `users.project_flags` (`JSONB`), and `teams.project_flags` (`JSONB`), backfilling all existing rows and keeping `users`/`teams` flags automatically synchronized in PostgreSQL via `services/project_flag_service.py` whenever project or team memberships change. |
| **`c4e7b2d91a55`** | `c4e7b2d91a55_production_hardening.py` | `a8d3c9f12b40` | Email verification, session versions, approval state, email outbox and the hash chain of the audit log. |
| **`d5f1a93e7c28`** | `d5f1a93e7c28_two_factor_and_mailbox_sync.py` | `c4e7b2d91a55` | Two-factor sign-in and mailbox polling. |
| **`e6a2b4c8d013`** | `e6a2b4c8d013_module_detail_field.py` | `d5f1a93e7c28` | One extra detail field per module. |
| **`f7b3c5d9e024`** | `f7b3c5d9e024_merge_slug_and_extra_permissions.py` | `e6a2b4c8d013`, `c3f9e1a48b21` | Joins both branches and moves personal permissions from `users.preferences` to `users.granted_permissions`. |
| **`a9c4e6f8b035`** | `a9c4e6f8b035_merge_ticket_sla.py` | `f7b3c5d9e024`, `d7a4c2e91f05` | Joins both branches, no schema change. |
| **`b5d7f9a1c246`** | `b5d7f9a1c246_merge_project_flags.py` | `a9c4e6f8b035`, `e4b8c1f29a10` | Joins both branches, no schema change. |
| **`c6e8a0b2d357`** | `c6e8a0b2d357_status_tone.py` | `b5d7f9a1c246` | Color of ticket statuses. |
| **`d8f0b2c4e679`** | `d8f0b2c4e679_client_updates_quick_replies.py` | `c6e8a0b2d357` | News for clients, quick replies and last activity. |
| **`e9a1c3d5f780`** | `e9a1c3d5f780_log_indexes.py` | `d8f0b2c4e679` | Indexes on `tickets.raised_by_id` and `email_delivery_logs.created_at`. |
| **`f0b2d4e6a891`** | `f0b2d4e6a891_reopened_by_client.py` | `e9a1c3d5f780` | Column `tickets.reopened_by_client`. |
| **`a1c3e5f7b902`** | `a1c3e5f7b902_late_ticket_alerts.py` | `f0b2d4e6a891` | Column `tickets.sla_alerted_at`. Tickets that are already late count as announced. |
| **`b3d5f7a9c124`** | `b3d5f7a9c124_attachment_links.py` | `a1c3e5f7b902` | Column `attachments.link_url`; `attachments.storage_key` may be empty. |
| **`c4e6a8b0d235`** | `c4e6a8b0d235_email_review.py` | `b3d5f7a9c124` | Columns `email_delivery_logs.sender_email` and `sender_name`. |
| **`d5f7b9c1e346`** | `d5f7b9c1e346_status_colours.py` | `c4e6a8b0d235` | No new columns. Statuses with the old default colour: Open becomes red, other open ones yellow. |

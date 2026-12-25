# Admin, Super Admin & Manager Governance Guide — Opsdesk v3.0

This guide is for **Super Admins**, **Platform Admins**, and **Engineering/Delivery Managers** configuring spaces, projects, dynamic taxonomies, user hierarchies, and audit compliance.

---

## 1. Space Governance: Internal vs. External

Opsdesk enforces a strict boundary between two project spaces:
- **External Space (`external`)**: Client-facing products (e.g., `CAG_v2`). Clients can only be assigned to External projects, and the Client UI suppresses internal/external space labels.
- **Internal Space (`internal`)**: Engineering, R&D, DSA, or QA initiatives (e.g., `DSA_v1`). Strictly inaccessible to `client` accounts (rejected by API with HTTP `400`).

---

## 2. Creating & Configuring Projects (**Projects** `/admin`)

1. Click **+ New Project** to create an Internal or External project with a unique `code` (e.g., `CAG`, `DSA`), `name`, and optional `client_org_name` — or use the **Delete** button on a project card (needs `project:delete`). It permanently removes the project with its tickets and files, and asks for the project code first. To keep the data, set the status to archived instead.
2. Click **Open** on a project card to open its dedicated **Project Workspace (`/projects/:projectSlug`, e.g., `/projects/cag_v2`)**. It has up to 5 tabs, depending on your permissions. **Tickets** and **Project Pulse** in the menu still show all projects together:
   - **Tickets**: Project-exclusive ticket workspace (filtered strictly to this project, with module/severity/status filters, Survey Charts, Meeting Notes, Excel export, and bulk triage).
   - **Project Health**: Live Open, Blocked, Needs Brief, and Closed metrics, blocked/translation warnings, assigned teams, recent meetings, and editable `status` + External Projects Status Summary (`PATCH /projects/{id}`).
   - **Time Limits (SLA)** (on the Project Health tab): how long a ticket may stay open, per severity. A timer runs only on tickets where someone starts it.
   - **Modules & Categories**: Add or delete project-exclusive modules and categories with custom `visibility` (`all` vs. `internal_only`), default team/assignee, and default severity (deleting a module/category keeps historical tickets intact by clearing only the reference).
   - **People & Teams**: Add or remove Dev/BS teams and individual users directly. Assign per-project role overrides (`project_role_id`) when someone acts as a Lead on one project and a contributor on another.
   - **Email Alerts (`email_routing_rules`)**: Add, update, or delete module-specific `Leader`, `To`, and `CC` email alert rules.

---

## 3. Dynamic RBAC, Hierarchy & Direct Access Overrides (**People & Teams** & **Settings**)

### Approving Registrations, Users & Teams (`/people`)
- New self-registered **Developers** and **Business Support** users enter a **Pending Staff Registrations** queue (`is_active = false`). Review and click **Approve & Activate** before they can sign in.
- Create users with both **Work Email** and an optional **username** (`username`), update access overrides, deactivate/activate, or **Delete** accounts below your rank (`DELETE /rbac/users/{id}`; not your own, and never the last Super Admin).
- Filter both **Users** and **Teams** by **Project Flag** (`#1`, `#2`, ...) directly in the UI or via `?project_flag=<n>` API queries (`users.project_flags` and `teams.project_flags` mirror `projects.project_flag` in PostgreSQL).
- Create, **Edit** (`PATCH /rbac/teams/{id}` — name, type, description, team lead, and member roster), or **Delete** multi-discipline teams (`DELETE /rbac/teams/{id}`) under the **Teams** tab.
- Set `seniority` (`lead`, `senior`, `junior`, `na`) and `reports_to` chains.

### Hierarchy Rank Guardrail (`1–100`)
- Every role carries a `hierarchy_rank` (`Super Admin = 100`, `Admin = 80`, `Business Support = 60`, `Lead Dev = 40`, `Junior Dev = 20`, `Client = 10`).
- Managers cannot create, modify, deactivate, or assign permissions to users or roles with rank **>=** their own unless they hold `super_admin` (`100`).

### Granting Internal / External Space Access Dynamically
Super Admins control visibility at **two levels**:
1. **Role Matrix (`Settings -> Roles & Permissions`)**: Create custom roles or click **Edit** to toggle any of the **31** permission keys — including:
   - `project:view_all` — view both Internal and External projects without explicit membership.
   - `project:view_internal` — view all Internal Space projects.
   - `project:view_external` — view all External Space projects.
2. **Personal permissions (`People & Teams -> Edit`)**: Grant or remove individual permissions for one staff member (`users.granted_permissions`). You can only grant what you hold yourself, clients cannot receive any, and every change is in the audit log. Useful for example for granting a trusted developer `project:view_internal` or `project:view_external` without changing everyone else in their role.

---

## 4. Workflow Statuses, Mailboxes & Audit Recovery (**Settings** `/settings`)

- **Ticket Statuses**: Create or delete workflow statuses (`DELETE /statuses/{id}` is refused while tickets or another status use it), configuring `client_label` mappings, `is_closed`, `is_aging`, `requires_remarks`, `requires_deadline`, and `auto_close_hours` (e.g., `Released -> Closed` after `72h` via the ARQ worker).
- **Roles & Permissions**: Create, edit, or delete custom roles (`DELETE /rbac/roles/{id}` protects system preset roles and in-use roles).
- **Quick Replies**: Reusable texts for the status update of a ticket. Everybody who may write client updates can use and change them.
- **View as** (Super Admin, on the roles list): shows the menus and buttons of a role. Nothing can be saved during the preview, and the data stays that of your own account.
- **Connected Email Inboxes**: Add or delete IMAP, Gmail, Microsoft 365 or webhook mailboxes (`DELETE /notifications/mailboxes/{id}`).
- **Activity & Email Log**:
  - Inspect recent audit events with tamper-evident `chain_hash` integrity checks (`/audit-logs/verify`), trace selected ticket serial numbers, export CSV reports, and **Recover** soft-deleted tickets with one click.
  - Monitor outbound/inbound email delivery statuses and retry failed notifications.

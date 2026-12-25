# Business Requirements Document (BRD) — Opsdesk v3.0

## 1. Executive Summary

Organizations managing simultaneous **external client deliveries** and **internal engineering workstreams** struggle with generic issue trackers that force every project into identical categories, blur the boundary between internal engineering chatter and external client visibility, and hide overall project health across teams.

**Opsdesk v3.0** solves this by providing a **100% manual, human-driven multi-space project & feedback management platform** where Business Support acts as the operational bridge between Clients and Developer Teams, governed by dynamic project taxonomies and hierarchy-scoped access control.

---

## 2. Business Problem Statement

1. **Lack of Space Isolation**: Mixing internal engineering bugs/tasks with external client projects risks exposing internal discussions, internal-only modules, or unrelated client projects.
2. **Rigid One-Size-Fits-All Categories**: Different projects have distinct domain modules (e.g., *Flight Tracking* or *Satellite Imagery* for one project vs. *Auth Flow* or *Checkout* for another); static global categories break down quickly.
3. **Communication Gap Between Clients and Developers**: Clients describe symptoms in business terms, while developers need technical action items, deadlines, and owners—requiring a dedicated Business Support translation layer.
4. **Fragmented Visibility for Support Leads**: Business Support and leadership lack a real-time view of project open/blocked counts, team workload, and developer availability across all active projects.
5. **Over-Reliance on Unwanted AI Triage**: Organizations handling sensitive or contractual feedback require deterministic, 100% manual priority, routing, and status tracking rather than opaque AI scoring.

---

## 3. Business Objectives

| ID | Objective | Measurable Outcome |
| :--- | :--- | :--- |
| **BO-1** | Establish strict **Internal vs. External Space Separation** | Zero client access to internal projects, internal-only modules, or internal comments; client UI hides internal/external space indicators. |
| **BO-2** | Support **Dynamic Per-Project Taxonomies** | Admins and Business Support can configure unique modules and categories per project in under 2 minutes. |
| **BO-3** | Empower **Business Support as the Client-Dev Bridge** | Support staff can inspect live cross-project health, translate requirements into technical briefs, and publish client-safe updates. |
| **BO-4** | Enforce **100% Manual Bug & Feedback Tracking** | Zero AI inference, zero automated severity guessing; deterministic routing and explicit human ownership (`ai_enabled: false`). |
| **BO-5** | Provide **Hierarchy-Scoped & Space-Dynamic Governance** | Super Admins/Admins assign projects down the hierarchy (`hierarchy_rank`), configure custom role permissions (`project:view_internal` / `project:view_external` / `project:view_all`), and grant per-user access overrides. |
| **BO-6** | Maintain **Accountability & Recovery** | Every ticket change, role update, profile edit, and email notification is logged with soft-delete recovery. |

---

## 4. Project Scope

### In Scope (Implemented in v3.0)
- Clean-slate bootstrap (initial Super Admin creation), Email or Username login, and public Client/Staff self-registration with approval workflow for staff.
- Internal and External spaces with multi-team, hierarchical per-user project assignments, and dynamic role/user space visibility grants.
- Project-exclusive modules, categories, default severity mappings, and visibility controls (`all` vs `internal_only`).
- Dynamic custom roles (`31` permission keys), per-user direct permission grants, reporting hierarchy (`reports_to`), shifts, backup assignees, and self-service profile management.
- Deterministic manual ticket lifecycle with sequential numbering, server-side column sorting, and configurable workflow status flags (`requires_deadline`, `requires_remarks`, `client_label`, `auto_close_hours`).
- Project Pulse hub (`/support`) showing portfolio metrics, project health table, and developer team/staff workload.
- Survey analytics charts (`Recharts`), Excel exports (`.xlsx`), and project meeting notes linked to tickets.
- Module-level email routing (`To`/`CC`), deterministic inbound email webhook ingestion, and outbound delivery logs/retries.
- Private Evidence Vault with magic-byte MIME validation, ClamAV scanning (required in production) and HMAC-signed download URLs.
- Audit log viewer, ID tracing, CSV export, and soft-delete ticket recovery.

### Out of Scope / Deferred
- **AI / LLM Auto-Triaging or Auto-Priority**: Explicitly excluded by business requirement.
- **RTM Management (Requirements Traceability Matrix)**: Deferred to a future milestone as an optional compliance add-on.
- **External Billing / Invoice Generation**: Outside ticketing & delivery tracking scope.

---

## 5. Business Rules & Constraints

1. **Zero Pre-Seeded Sample Data**: Clean deployments start with system roles, permissions, and base statuses only—zero dummy projects, users, or tickets.
2. **Client Space Restriction**: Client-archetype accounts can only belong to `external` projects and must not see internal/external space labels.
3. **Seniority/Hierarchy Guardrail**: A user cannot create or modify a user/role whose `hierarchy_rank` is greater than or equal to their own (except `super_admin`).
4. **Manual Ownership & Deadlines**: Tickets transition cleanly under explicit human edits, with optional ARQ background auto-close exclusively for statuses explicitly configured with `auto_close_hours` (e.g., `Released -> Closed @ 72h`).
5. **Visual Brand Identity**: Consistent Warm Brown & Beige theme (`#F5EFE6` canvas, `#2C1E16` sidebar, `#8B5A2B` primary) with Espresso Dark mode support.

# Target Audience & Role Model — Opsdesk v3.0

Opsdesk is designed for **multi-project software delivery agencies, IT product teams, managed services groups, and client support operations** that need structured, manual human triage across both **internal engineering initiatives** and **external client engagements**.

---

## 1. Two-Space Model: Who Uses Which Space?

| Space Type | Intended Projects | Who Has Access | Key Confidentiality Guarantee |
| :--- | :--- | :--- | :--- |
| **Internal Space** | Internal R&D, DSA tooling, DevOps sprints, QA infrastructure | Admins, Business Support, Internal Developer Teams (and users granted `project:view_internal` / `project:view_all`) | **Strictly hidden from Client accounts** (`client` users cannot be assigned or query internal projects). |
| **External Space** | Client portals & customer products (e.g., CAG Website, Fortress) | Admins, Business Support, Assigned Dev Teams (plus `project:view_external` holders), Assigned Client SPOCs | External clients see only their assigned projects, `visibility = all` modules, curated status notes, and `client_public` replies, with space classification labels suppressed in Client UI. |

---

## 2. Primary User Personas

### 1. Super Admin & Platform Admins (`admin` archetype)
- **Who they are**: Engineering Directors, CTOs, PMO Leads, System Administrators.
- **Goals**:
  - Maintain strict isolation between Internal and External spaces while granting dynamic cross-space visibility (`project:view_internal`, `project:view_external`, `project:view_all`) per role or per user when needed.
  - Launch new projects quickly with project-exclusive modules and categories (without forcing every project into a rigid shared template).
  - Delegate project assignments down the hierarchy without losing governance.
  - Define custom dynamic roles (`hierarchy_rank` 1–99) and approve self-registered staff.
- **Primary Views**: **Projects (`/admin`)** -> opens `/projects/:projectSlug` (e.g., `/projects/cag_v2`) (**Tickets**, **Project Health**, **Modules & Categories**, **People & Teams**, **Email Alerts**), **People & Teams (`/people`)**, **Settings (`/settings`)**, **Project Pulse (`/support`)**.

### 2. Business Support / Delivery SPOCs (`business_support` archetype)
- **Who they are**: Client Delivery Managers, Business Analysts, Functional Support Leads, Account Coordinators.
- **Goals**:
  - Answer *"What is the live status of every project and developer team right now?"* in one view.
  - Translate non-technical client observations into clear engineering briefs (**BS Translated Brief**).
  - Route tickets to the right developer team or specialist and set realistic deadlines.
  - Keep clients informed with clean, curated client-visible status notes while keeping internal dev discussions private.
- **Primary Views**: **Project Pulse (`/support`)**, **Projects (`/admin`)**, **Tickets (`/feedback`)**.

### 3. Lead & Junior Developers (`developer` archetype)
- **Who they are**: Frontend/Backend Engineers, QA Engineers, Tech Leads, DevOps Specialists.
- **Goals**:
  - Focus solely on assigned projects (and any Super Admin–granted Internal/External spaces) without administrative clutter.
  - Read translated Business Support briefs, ask internal clarifications, and track blockers.
  - Move tickets through technical workflow stages (*Fixing in Progress*, *Testing in progress*, *Released*) and upload proof screenshots/documents.
  - Communicate shift/break/leave availability and backup handoff via their Profile.
- **Primary Views**: **Workspace (`/dev`)**, **Tickets (`/feedback`)**, **Profile (`/profile`)**.

### 4. Client Stakeholders & SPOCs (`client` archetype)
- **Who they are**: External Customer Representatives, Product Owners, UAT Reviewers, Enterprise SPOCs.
- **Goals**:
  - Submit observations/bugs against the exact modules relevant to their product (with file/screenshot attachments).
  - Track progress in plain language (`Open`, `In Progress`, `Needs Clarification`, `In Testing`, `Released`, `Closed`).
  - Export filtered feedback logs to Excel (`.xlsx`) for internal stakeholder reviews.
- **Primary Views**: **Dashboard (`/client`)**, **My Feedback (`/feedback`)**, **Profile (`/profile`)**.

---

## 3. Dynamic Role & Hierarchy Matrix

Rather than hardcoding fixed capabilities forever, Opsdesk binds **31 granular permissions** to dynamic roles (`roles` table) plus optional direct user overrides (`users.granted_permissions`), anchored by 6 seeded system presets:

| Preset Role | Rank | Portal Archetype | Form Mode | Core Scope |
| :--- | :--- | :--- | :--- | :--- |
| **Super Admin** | `100` | `admin` | `admin` | Full governance, role matrix creation, hierarchy override, all spaces |
| **Admin** | `80` | `admin` | `admin` | Space/project creation, taxonomies, statuses, user onboarding, all spaces |
| **Business Support** | `60` | `business_support` | `business_support` | Cross-project hub, brief translation, triage, client updates, all spaces |
| **Lead Developer** | `40` | `developer` | `developer` | Assigned projects (plus granted spaces), team workload view, junior delegation, dev updates |
| **Junior Developer** | `20` | `developer` | `developer` | Assigned internal/external tickets (plus granted spaces), dev status, internal comments |
| **Client** | `10` | `client` | `client` | Assigned external projects only, feedback creation, Excel export |

Admins with `role:manage` can create additional domain-specific roles (such as *QA Lead*, *Regional Support*, or *External Auditor*) and grant individual users extra space/feature permissions via **People & Teams -> Edit**.

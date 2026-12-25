# Project Flow — Opsdesk v3.0

Opsdesk is a **100% manual, multi-space feedback, bug, and project operations platform** connecting **Clients**, **Business Support**, **Developer Teams**, and **Administrators** without AI automation or black-box prioritization.

---

## 1. End-to-End Platform Flow

```mermaid
flowchart TD
    Boot["1. Clean Start & Setup<br/>First user creates Super Admin"] --> Space["2. Space & Project Setup<br/>External (Client) or Internal (Team)"]
    Space --> Tax["3. Exclusive Taxonomy<br/>Project Modules, Categories & Email Routes"]
    Tax --> Assign["4. Hierarchy & Team Assignment<br/>Teams + Users assigned per project"]
    Assign --> Raise["5. Manual Ticket Creation<br/>Portal Form, Staff Desk, or Email Webhook"]
    Raise --> Triage["6. Business Support Triage<br/>Translate Brief + Route Team/Owner + Set Deadline"]
    Triage --> Dev["7. Developer Resolution<br/>Internal Notes + Status Flags + Evidence Proof"]
    Dev --> Release["8. Client Publishing<br/>Curated Client Status Note + Export"]
    Release --> Audit["9. Audit Trail & Recovery<br/>Immutable Diffs + Soft-Delete Restore"]
```

---

## 2. Authentication, Onboarding & Profile Flow

1. **First-Time Workspace Bootstrap (`/auth/setup-status` & `/auth/setup-admin`)**:
   - When the database contains zero users, the login screen opens a **Super Admin Setup** form (`hierarchy_rank = 100`).
2. **Self-Registration (`/auth/register`)**:
   - **Client accounts** are activated immediately (`is_active = true`) with zero project visibility until explicitly assigned to one or more External projects.
   - **Developer** (`junior_dev`) and **Business Support** registrations enter a **Pending Staff Approval** queue (`is_active = false`) until approved by an Admin/Super Admin in **People & Teams**.
3. **Self-Service Profile (`/profile`)**:
   - Clicking the sidebar footer profile block opens `/profile` (or opens in a new tab via the external-link button).
   - Users configure **Availability** (`Available`, `On Break`, `Offline`, `On Leave`), **Profile Details** (Name, Initials, Job Title, Phone, Timezone, Shift, Backup Assignee, Status Note), **Password Change**, and **Notification Preferences**.
   - Clicking the sidebar footer no longer cycles availability accidentally.

---

## 3. Ticket Lifecycle & Cross-Role Collaboration

```mermaid
sequenceDiagram
    autonumber
    participant C as Client Stakeholder
    participant BS as Business Support
    participant D as Developer Team
    participant API as FastAPI + ARQ Worker

    C->>API: New Ticket (Client-visible Project & Module)
    API-->>BS: Audit Log + Outbound Module Email (To / CC)
    BS->>API: Review Observation, Write Technical Brief, Set Deadline & Owner
    Note over BS,D: Internal brief & bs_internal comments stay hidden from Client
    D->>API: Move Status -> Fixing in Progress / Testing in progress
    D->>API: Upload Resolution Proof (Evidence Vault + ClamAV check)
    BS->>API: Publish Client Status Note & Move Status -> Released
    API-->>C: Client sees Client Status Label ("Released") & Curated Note
    Note over API: ARQ Cron evaluates auto_close_hours (e.g. Released -> Closed @ 72h)
```

### Key Perspective Isolation Rules

| Perspective | Sees Projects | Sees Modules & Categories | Sees Comments | Ticket Form Mode |
| :--- | :--- | :--- | :--- | :--- |
| **Client** | Assigned `external` projects only | `visibility = all` only | `client_public` only | Simplified Client Portal form (no internal brief/remarks) |
| **Developer** | Assigned `internal` + `external` projects | `all` + `internal_only` | `client_public` + `dev_internal` | Technical creation + dev status & blocker controls |
| **Business Support** | All `internal` + `external` projects | `all` + `internal_only` | All visibilities | Full translation brief, action owner, team & deadline |
| **Admin / Super Admin** | All `internal` + `external` projects | Full configuration + archive | All visibilities + recovery | Full governance & audit visibility |

---

## 4. Workflow Status Flag Mechanics

Every workflow status (`workflow_statuses`) enforces deterministic operational rules:

| Flag | System Behavior |
| :--- | :--- |
| `requires_deadline` | Blocks status transition unless a target `deadline_date` is set on the ticket. |
| `requires_remarks` | Requires triage/closing remarks (e.g., for *Clarification Raised*, *Released*, *Not in Scope*, *Duplicate*). |
| `is_closed` | Counts ticket toward closed metrics and halts active open tracking. |
| `is_aging` | Controls whether open aging minutes continue accumulating. |
| `client_label` | Maps internal engineering states (e.g., *Fixing in Progress*) to clear client wording (e.g., *In Progress*). |
| `auto_close_hours` | Configures background ARQ auto-transition (such as `Released -> Closed` after `72h`). |

**SLA timers** are set per severity under *Project Health* and started per ticket. Staff see the time left, and a **BREACHED** alert when a ticket is still open afterwards. Saving other changes does not restart the timer; changing its duration does.

---

## 5. Inbound Email & Notification Routing Flow

1. **Per-Project Email Routes**: Admins/Business Support bind `To` and `CC` email lists per project module (`PUT /projects/{id}/email-routes`), choosing triggers for **New Feedback** and/or **Status Changes**.
2. **Inbound Email Webhook (`POST /webhooks/email/inbound`)**:
   - Subaddressed aliases (`support+<project_or_token>@domain`) automatically match existing ticket threads (by ticket token, or by a ticket number in the subject when the sender is already involved) or create new tickets in the resolved project.
   - Replies are scrubbed of quoted chains before attaching comments.
   - A database lock on the `Message-ID` prevents duplicate ingestion, even when a gateway redelivers in parallel.
   - The mail server's own checks (SPF, DKIM, DMARC) are read. Emails that fail them, emails from people who are not known here, and too many emails from one address wait under **Settings -> Activity & Email Log**, where staff **Accept** or **Discard** them. Known are people with an account, `INBOUND_APPROVED_DOMAINS`, and everybody whose earlier email became a ticket.
   - Files in polled mailboxes pass the same type, size and virus checks as uploads. Files in emails of staff are not added, because clients see the files of a ticket.
   - The sender gets a confirmation with the ticket number and is asked not to send passwords by email.
   - Unmatched mail goes to `INBOUND_DEFAULT_PROJECT_CODE`, or is refused when that is unset.
3. **Delivery Ledger**: Outbound and inbound deliveries are recorded in `email_delivery_logs` with retry actions in **Settings -> Activity & Email Log**.

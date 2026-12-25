# Internal Operations Playbook (Business Support & Engineering) — Opsdesk v3.0

This playbook explains day-to-day manual ticketing, requirement translation, escalation, and delivery tracking for **Business Support**, **Lead/Junior Developers**, and **QA**.

---

## 1. Business Support Workflow (**Project Pulse** & **Tickets**)

Business Support acts as the operational bridge between external client SPOCs and internal engineering squads:

1. **Monitor Portfolio Health (`/support` — Project Pulse)**:
   - Track live **Open**, **Blocked**, and **Closed** ticket counts per project (Internal and External spaces).
   - Inspect live **Team & Staff Availability** (`Available`, `On Break`, `Offline`, `On Leave`) and active ticket load before routing work.
   - Update project `status` (`active`, `at_risk`, `on_hold`, `completed`) and `health_summary` narratives visible to authorized stakeholders.

2. **Triage Incoming Observations (`/feedback` — Tickets)**:
   - Click any row in **Tickets** to open the Ticket Detail Drawer.
   - **BS Translated Brief (`bs_translated_brief`)**: Convert client descriptions into technical reproduction steps, root-cause hypotheses, and acceptance criteria. Clients **never** see this field.
   - **Assign Team & Action Owner**: Route to the relevant specialist or team and set a target `deadline_date`.
   - **Bulk Triage**: Select multiple ticket checkboxes to assign an owner, change workflow status, or apply a deadline across rows at once via the bottom bulk bar.

3. **Keep Clients Informed Safely**:
   - Write plain-language status updates in **Client Status Note (`client_status_note`)**.
   - Use **Internal Notes** (`bs_internal`, `dev_internal`) for engineering clarifications and **Client Public Reply** (`client_public`) only when messaging the client.

4. **Survey Charts, Meeting Notes & Excel Export**:
   - Toggle **Survey Charts** on **Tickets** to inspect live module, severity, and status distributions across current filters.
   - Click **Meeting Notes** to record weekly sync summaries (automatically linking checked ticket rows) or delete obsolete meeting notes.
   - Export filtered views cleanly to `.xlsx` via **Export Excel**.

---

## 2. Developer & QA Workflow (**Workspace** & **Tickets**)

1. **Developer Home (`/dev` — Workspace)**:
   - Displays projects you belong to (via team or individual membership), plus any spaces granted to you dynamically (`project:view_internal`, `project:view_external`, or `project:view_all`).
   - Shows your personal active ticket queue sorted by priority/sequence.

2. **Working a Ticket**:
   - Review the **BS Translated Brief** and internal notes before starting work.
   - Transition workflow statuses manually (`Fixing in Progress` -> `Testing in progress` -> `Released`).
   - Note enforced workflow guards:
     - Some statuses require `deadline_date` (`requires_deadline`).
     - Statuses like *Clarification Raised*, *Released*, *Not in Scope*, or *Duplicate* require written **Remarks** (`requires_remarks`).
   - **Flag Blockers**: Check `Blocked` and enter `blocker_reason` so the issue surfaces immediately in **Project Pulse**.
   - **Upload Evidence Proof**: Attach screenshots, logs, or verification PDFs in the ticket drawer (`50 MB` max; dangerous executables are blocked).

3. **Raising Internal Engineering Tickets**:
   - Click **+ New Ticket** in the top bar to log internal bugs or cross-team tasks under Internal Space projects (`internal` visibility) or mark `Client Visible = false` on External projects so internal items stay hidden from clients.

---

## 3. Managing Availability & Profile (`/profile`)

- Click your name card in the bottom-left sidebar footer to open **Profile**.
- Set your availability explicitly (`Available`, `On Break`, `Offline`, `On Leave`) and nominate a **Backup Assignee** when going on leave.
- Switch between **Light Mode** and **Dark Mode** with the sun/moon button in the top bar, or under **Security & Preferences**.

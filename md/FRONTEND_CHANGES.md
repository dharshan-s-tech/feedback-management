# Frontend and UI Change Log

What changed in the interface, why, and how to get an earlier version back.
Add a new entry at the top of [Changes](#changes) whenever the frontend changes.

## Rules for UI work

1. **Reuse the existing look.** No new design, colors, fonts or layouts.
2. Use the existing classes (`ops-card`, `ops-table`, `ops-input`, `ops-select`, `ops-label`, `btn-primary`, `btn-secondary`, `badge`, `modal-overlay`, `modal-content`) and the color variables in `frontend/src/index.css`.
3. Reuse the shared parts below before writing new ones.
4. Nothing hardcoded: option lists, labels and limits come from the API (`useOptions`, `useAuthConfig`).

| Shared part | Use it for |
| :--- | :--- |
| `components/Modal.tsx` (`Modal`, `FormModal`, `Field`, `CheckField`) | Any pop-up or form in a pop-up |
| `components/ListControls.tsx`, `lib/usePagedList.ts` | Search box, page size and paging of a list |
| `components/Feedback.tsx` (`FormError`, `TableNote`, `QueryCard`, `SpaceBadge`) | Errors, loading and empty states |
| `components/Tabs.tsx` | Tabs and filter buttons |
| `components/PermissionPicker.tsx` | Choosing permissions, for a role or a person |
| `components/ProjectHealth.tsx` | Ticket counts and client status of a project |
| `components/SlaControls.tsx`, `lib/sla.ts` | SLA timer badge, alerts, duration input and settings |
| `lib/useSubmit.ts` | Saving with a busy state and an error message |
| `lib/useDialog.ts` | Keyboard behavior of a pop-up that does not use `Modal` |
| `lib/options.ts`, `lib/authConfig.ts` | Choices and limits from the API |
| `lib/people.ts` | Showing people so that equal names can be told apart |

## Versions and backups

| Version | Git commit | Backup file in `backups/` |
| :--- | :--- | :--- |
| 1. Original UI, before this work | `bf4299b` (`main`) | `frontend-1-original.zip` |
| 2. After the production hardening | `b289ef5` (`production-hardening`) | `frontend-2-hardening.zip` |
| 3. With edit screens, two-factor sign-in and mailboxes | `75db89e` (`opsdesk-v3`) | `frontend-3-v3.zip` |
| 4. With the fixes of 2026-12-24 below | `d4a6fe1` | `frontend-4-current.zip` |
| 5. With the project page merged from the `Dev` branch | `8b16960` | `frontend-5-merged.zip` |
| 6. With the SLA timers merged from the `Dev` branch | `069eac9` | `frontend-6-sla.zip` |
| 7. With the project flags merged from the `Dev` branch | the third merge commit of `origin/Dev` | `frontend-7-flags.zip` |

`backups/` is ignored by Git, so the zip files exist only on this computer. The commits are the lasting copy.

Get an earlier version back, from the repository root:

```bash
# Look at one file as it was
git show b289ef5:frontend/src/pages/ProfilePage.tsx

# Put one file back (replaces its current contents)
git restore --source=b289ef5 -- frontend/src/pages/ProfilePage.tsx
```

Going back to version 1 or 2 as a whole also removes the screens for features the backend still has, such as entering a two-factor code. People with two-factor sign-in could then no longer sign in.

## Changes

### 2026-12-24: Project flags, merged from the `Dev` branch (version 7)

| Screen | Change |
| :--- | :--- |
| Projects, Project Pulse, developer home, project page | "Flag n" badge next to the project code |
| People & Teams | Filter by project flag, and a Project Flags column for users and teams |

Their new "Edit Team" window is not added a second time: our team window already changes the name, type, description, lead and members. It now uses their address `PATCH /rbac/teams/{id}`. Clients do not see flags.

### 2026-12-24: SLA timers, merged from the `Dev` branch (version 6)

The feature and the look of its unit switch come from the other developer.

| Screen | Change |
| :--- | :--- |
| Projects, Tickets, developer home | Alert with the overdue tickets; number of overdue tickets on project cards |
| Tickets | Time left or overdue below the status, "SLA breached" filter, SLA Timers button |
| Project Health | Timers per severity, with an edit form |
| Raise Ticket, ticket details | Start, change or remove the timer |

Differences from their version: the colors are the existing red and brown of the theme, switching between days, hours and minutes keeps the exact duration, and saving a ticket no longer restarts its timer.

### 2026-12-24: Project page and delete buttons, merged from the `Dev` branch (version 5)

Another developer built these on their branch. The ideas, styles and logos are theirs; the screens use our existing parts.

| Screen | Change |
| :--- | :--- |
| Project page (new, `/projects/<name>`) | Tickets, Project Health, Modules & Categories, People & Teams and Email Alerts as tabs. The setup tabs are the content of the former Manage pop-up |
| Projects | **Open** replaces **Manage**; Delete asks for the project code |
| Client, developer and Business Support home | Projects open their own page |
| Tickets | Can show a single project; meeting notes can be deleted |
| Modules, categories, email rules, statuses, roles, mailboxes, users, comments | Delete buttons |
| People & Teams | Personal permissions for one staff member, in the edit form |
| Sidebar and sign in | IITM Pravartak logo; menu entries are named Workspace and Dashboard |
| `index.css`, `lib/motion.ts` | Tab style, card hover and entrance animations; less motion if the system asks for it |

Files: new `ProjectDetailPage`, `ProjectHealth`, `Tabs`, `PermissionPicker`; `ProjectManageModal` became `ProjectSetup`.

Not taken over: hiding Project Pulse and Tickets from administrators, and the split into `api/` and `features/` folders.

### 2026-12-24: Fixes after the v3 screens (version 4)

No new screens and no change to the design.

| Where | Problem | Change |
| :--- | :--- | :--- |
| All pop-ups (`lib/useDialog.ts`, new) | Escape did nothing and Tab moved into the page behind | Escape closes the top pop-up, Tab stays inside, focus returns to the button that opened it |
| Meeting Notes (`FeedbackWorkspacePage`) | Had its own copy of the pop-up markup; stray "·" when a meeting had no attendees | Uses the shared `Modal`; the "·" is gone |
| Raise Ticket, Profile | Some labels were not linked to their field | Clicking the label selects the field, and screen readers announce it |
| Bulk action bar (Tickets) | Its last button wrapped onto a second line | The two lists in it are narrower |
| Project Pulse, client and developer home, ticket details, charts | Bright green, orange and red that did not belong to the theme and were hard to read on beige | Use the theme's existing colors for the same meaning |
| Dark theme | The calendar icon in date fields was black on dark brown | The browser's own controls use their dark version |
| Tickets page (`App.tsx`, `main.tsx`) | The chart library was loaded on every page, even for sign-in | It loads when the ticket list is opened. Tabs left open during an update reload once by themselves |

### 2026-12-24: Edit screens, two-factor sign-in, mailboxes (version 3)

**New files**

| File | Purpose |
| :--- | :--- |
| `components/Modal.tsx`, `components/ListControls.tsx` | Shared pop-up, form and list parts, in the existing style |
| `components/PeopleModals.tsx` | Add or edit a user or team |
| `components/ProjectFormModal.tsx`, `components/TaxonomyModal.tsx` | Add or edit a project, module or category |
| `components/SettingsModals.tsx` | Add or edit a status, role or mailbox |
| `components/TwoFactorPanel.tsx` | Two-factor setup in Profile, and the page shown when it is mandatory |
| `lib/options.ts`, `people.ts`, `refresh.ts`, `useDebounced.ts`, `usePagedList.ts` | Shared logic without any markup |

**Changed screens**

| Screen | Change |
| :--- | :--- |
| Sign in | Two-factor code step; sign-up types come from the API; switching forms clears what was typed |
| Navigation (`AppShell`) | Menu button on phones; version number comes from the API |
| Projects | Edit button, using the same form as New Project |
| Project setup | Edit modules, categories, people, teams and email rules |
| People & Teams | Edit users and teams, reset two-factor, search and paging; the user ID is shown below the name |
| Settings | Edit statuses, roles and mailboxes; Sync Now and live status; log filters and integrity check |
| Tickets | Clear filters, fewer requests while typing, and only the actions a person may use |
| Ticket details | Only changed and permitted fields are saved; client-visible switch |
| Raise Ticket | A module can ask for one extra detail; severity is no longer preselected |
| Profile | Two-factor panel; clients see only the fields that apply to them |
| Business Support, client and developer home | Labels from the API; correct ticket counts; recent meetings |
| `index.css` | Form grid and layout for screens up to 860 px wide; existing colors unchanged |

New dependency: `qrcode.react` 4.2.0, which draws the two-factor QR code in the browser.

### 2026-12-24: Production hardening (version 2)

- New pages for resetting a password and confirming an email address.
- New `components/Feedback.tsx` and `lib/useSubmit.ts`: failed saves and failed loading now show an error, and buttons cannot be pressed twice.
- Security headers in `nginx.conf`, fonts served locally, and development addresses moved from `vite.config.ts` to settings.

## Known, left as designed

Changing these would alter the existing colors:

- Small grey text in the light theme has a contrast of 3.7 to 4.5 to 1. The accessibility guideline (WCAG AA) asks for 4.5.
- Light text on the dark theme's buttons has a contrast of 3 to 1.

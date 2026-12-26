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
| `lib/confirm.ts` (`useConfirm`) | Asking before a deletion, or for a reason. Replaces the browser's own pop-ups |
| `components/Feedback.tsx` (`StatusBadge`, `EmptyState`) | A ticket status in its color; a friendly empty page |
| `components/Modal.tsx` (`AdvancedOptions`) | Rarely used fields, folded away. Opens by itself when a field inside is wrong |
| `lib/text.ts` (`readable`) | Showing a technical code as words |
| `lib/access.ts` (`PAGE_NAMES`, `ticketsLink`) | Page names; links to the ticket list with filters set |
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
| 8. Plain language and shortcuts per role | not committed yet | `frontend-8-plain-language.zip` |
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

### 2026-12-26: Top bar, links, voice to text and wording

| Where | Change |
| :--- | :--- |
| Top bar | Light/dark button (sun or moon). Profile and "Sign out" moved here from the bottom of the menu. On phones only the icons show |
| Attach button (`AttachMenu.tsx`), new ticket and ticket window | Opens a choice: a file from this device, or a link, for example from OneDrive. Links open in a new tab |
| "Voice to Text" (`SpeechButton.tsx`), description and message box | The browser writes what people say, in the language of the browser. Chrome and Edge send the sound to their own service for this; browsers without this function do not show the button |
| Microphone | The security header of the site blocked it, so "Record Voice Note" could not work either. Now allowed for the site itself |
| Words | "Client-Facing" is "External Projects", "Internal Team Only" is "Internal Projects", "Send Feedback" is "New Ticket". Theme names are "Light Mode" and "Dark Mode"; status colors are named as they look now |

### 2026-12-26: Slate & Cobalt colors

Only colors changed: no names, labels, layout or functions. The previous brown and beige theme is in commit `39ad69c`.

| Where | Change |
| :--- | :--- |
| `index.css` | New values for the existing color variables, light and dark. New variables: `--medium-*` (severity Medium is blue), `--focus-ring`, `--overlay`, `--login-glow` |
| `index.css`, login page, ticket comments, chart | Colors that were written into the code now come from these variables |
| Tags without a rank (visibility, team type, flag) | Use `badge-normal` (grey), so that they do not look like severity Medium |
| Emails | Same palette. Mail programs do not know CSS variables, so the values are in `email_service.py` |

### 2026-12-25: Plain language and shortcuts per role (version 8)

Goal: people without technical knowledge can use every screen. Nothing was removed; colors and layout parts are the existing ones.

| Screen | Change |
| :--- | :--- |
| Everywhere | Everyday words instead of technical ones; the labels come from the API. Form errors name the field in words. Pop-ups in the style of the site instead of the browser's own |
| Ticket list | Less used filters moved into a "Filters" panel; active ones are shown as removable chips. New filters: open/closed, blocked, under review, my active queue. Links can open the list with filters set |
| Ticket details | Status, owner, deadline and Save stay in view at the top. "Blocked / Needs Info" and "Reopen" ask for a reason. Quick replies for client updates. Files show their kind and size; recordings can be played |
| New ticket, project, user, status, role and inbox forms | Rarely used fields folded into "Optional details" or "Advanced options" |
| Project cards | The ticket counts are links to the matching list |
| Project page | Breadcrumb instead of a Back button |
| Client dashboard | "What changed since your last visit" with "Mark all as read" |
| Developer workspace | "My active queue" hides closed tickets |
| Settings | Color per ticket status, warning about equal names, Quick Replies tab, "View as" a role (Super Admin only, read-only) |
| People & Teams | "Last Active" column |
| Sign-in, reset password, profile | Checklist of the password rules while typing; the two-factor key is folded under the QR code; permissions are described in words |

"View as" changes the menus and buttons only. The data is still what the administrator may see, and saving is switched off meanwhile.

Module, Category, "Visible to the client" and the attachments stay outside the folded parts of the ticket form: the first two decide who receives the ticket, and the others are easily forgotten.

#### Fixes from the full code audit (also version 8)

No new screens and no change to colors.

| Where | Problem | Change |
| :--- | :--- | :--- |
| All pop-ups | Selecting text and releasing the mouse outside closed the window; typed text was lost without a question | Only a click that starts outside closes it, and unsaved text is asked about first |
| Pop-ups opened right after switching a tab | Drawn over a part of the page for a moment, then jumped | Drawn over the whole page at once |
| Project status label | "On Hold" was orange on one page and green on others; "Archived" was green | Same colour on every page: Active and Completed green, On Hold orange, At Risk red, Archived neutral |
| My Feedback (client) | The text said "Everything you reported", but the list also has tickets others raised in the project | The text says what the list shows; "Only mine" still narrows it |
| Tickets and Workspace | Deadlines looked like 2026-12-30, all other dates like 12/30/2026 | Deadlines use the same date format as the other dates |
| Tickets (staff) | The text promised assigning and Excel export, also to roles without them | The text only says what everyone can do; the buttons show the rest |
| Ticket and search box (client) | Said "Your feedback" also for tickets others raised | Says "Feedback"; who raised it is shown above |
| Client pages | Technical field names | Clients read Area, Priority and Summary, "General" when no area is chosen, and "Latest update" on the project card; also in their Excel export. Staff keep the usual names |
| Client dashboard | Recent feedback could not be filtered | All / Open / Closed buttons (existing tab style) and a "View all feedback" link |
| Ticket (client) | A finished ticket could only be reopened | "Confirm Solved" closes it at once, for statuses that close by themselves later |
| Ticket (staff) | Asking the client took a comment and a status change | "Ask Client" does both; it uses the first open status that does not count open time |
| Workspace, Tickets, ticket | Staff did not see that a client had reopened a ticket | "Reopened by client" label until the status is changed |
| Project status text | It was not clear that clients read it | Label "Status text for the client" with a hint to use plain language |
| Add / edit person | The role list did not say which projects a role sees | Each role shows it, e.g. "All projects" or "Assigned projects only"; the text comes from the permissions of the role |
| Ticket details | Text typed while a save or a comment was still being sent was lost | It stays in the form and can be saved next |
| Tickets (staff) | All 11 columns were shown, so Status was outside the screen on a laptop | Category, Date, Raised By and Deadline are off until chosen under Columns. Saved column choices stay as they are |
| Whole site | Ticket search needed several clicks | "/" or Ctrl+K goes to the ticket search from any page |
| Tickets, My Feedback | An empty result gave no way back | "Show all" button when filters are set, otherwise "No tickets yet." |
| Top bar (staff) | Changes on own tickets were only visible by looking or by email | Bell with the news about tickets a person owns or raised, and late tickets of the teams they lead |
| Tickets (staff) | Only a table | "Board" button: tickets as cards per status; dragging a card changes the status |
| Ticket panel (staff) | Time limit, email recipients and meeting notes always took space | Folded under "Time limit, emails and notes"; open when a time limit or a meeting note exists |
| Project Pulse | Opening a second status form, or Cancel, threw away the typed text | Several forms can be open; Cancel asks first, as other forms do |
| New Ticket | Text typed while the ticket was being sent was lost | The form is locked until the answer is there |
| Forms in a window | On a phone an error could be above the visible part | The window scrolls to the message |
| Ticket window | "Unassigned" was offered to people who may not choose it | It is greyed out for them |
| Charts | "By Priority" showed only numbers, in colours without meaning | Name and number per slice, empty ones left out, colours of the priority badges, whole numbers on the axes |
| Tickets, cards | A long project name squeezed the search box or ran out of its card | The box keeps its width, long names wrap |
| Whole site | An expired session left the page open with error messages | The sign-in page opens |
| Ticket tables | Rows and column sorting only worked with the mouse | Tab and Enter work; screen readers hear the sort order |
| Ticket list and logs | The list went blank between pages, or stayed on a page that no longer exists | The old rows stay until the new ones arrive; the last existing page is shown |
| Ticket list | A status that needs remarks could not be set for several tickets; column choice came back after leaving the page; chart notes were unreadable in the dark theme | Remarks field in the bar for selected tickets; the choice is kept; theme colors |
| New ticket | One wrong file could not be removed; sending during a recording lost it | Files are removable; "Stop the recording first" |
| Ticket details on phones | Only a small part scrolled | The whole window scrolls |
| Ticket details | Developers were offered "Support team only" comments; comment form shown without the permission | Only the kinds of comments the server allows |
| Tickets of "Internal Team Only" projects | Offered "Visible to the client" and client updates, although no client can open them | These fields are hidden there |
| Project page, ticket form | "New Ticket" and team choice shown without the permission | Hidden |
| Modules | A module whose default person had left could not be edited | Shown as "(inactive)" and left alone |
| Roles | The Super Admin role could not be saved because of its access level | The level is fixed and not sent |
| Two-factor codes, sign-in, profile | Copy gave no answer; messages were not announced | "Copied", and messages are read out |
| People & Teams | | Two-factor, last activity and ticket counts show "—" without the permission to see them |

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

## 2026-12-26: ticket wording and emails waiting for review

| Place | Before | Now |
| --- | --- | --- |
| Client menu and page | "My Feedback" | "My Tickets" |
| Client dashboard | "Recent Feedback", "View all feedback" | "Recent Tickets", "View all tickets" |
| Client list, ticket window, profile, sign-in page | "Search feedback", "Feedback", "View Feedback", "Feedback & ticket tracking" | "Search tickets", "Your Request", "View Tickets", "Ticket tracking" |
| Settings, Activity & Email Log | Emails from anybody became tickets | Emails from unknown senders show their text, the reason, and the buttons "Accept" and "Discard"; a button above the table shows how many wait. Same table, badges and buttons as before |

The page addresses did not change.

## 2026-12-26: simpler ticket table and ticket window

| Place | Before | Now |
| --- | --- | --- |
| Status colours | Blue for everything open | Open red, in progress yellow, finished green. Still editable per status in Settings |
| Ticket table | 7 to 8 columns, up to four lines per ticket | Order: ID, Project, Module, Status, Priority, Assigned To, Category, Summary, Date, Deadline, Raised By. One line per ticket. Category, Date and Raised By are under "Columns" |
| All table headers | Light | Dark bar. In the ticket table it stays in view while scrolling |
| Sorting and filters | Arrows, and a filter card with two rows of fields | One menu behind each column name, and all filters together under "Filters". Active filters are small tags above the table, with "Clear all" |
| Toolbar | Three rows of buttons and filters | List, Board and Charts next to the title; Meeting Notes and Time Limits under "More". Below it one row: Search, Project, Filters, Columns, Export Excel. Page size and number of entries are under the table |
| Status, Assigned To | Only in the ticket window | Can also be changed in the row |
| Deadline | Date | "2d left", "Due today" or "Overdue 1d" when it is near |
| Ticket number | | Copy icon |
| Loading | "Loading..." | Grey rows |
| Columns menu | | "Compact rows" |
| Ticket window, header | Tags and up to five buttons | Number, title, Close. Ask Client, Blocked, Reopen and Delete are in the "..." menu |
| Ticket window, side | All fields at once | Status, Assigned To, Priority, Deadline, Save. The rest is under "More details", which opens by itself for blocked tickets. A remark that a status needs is shown at once |
| Comments | One button per audience | "Visible to" list and a larger text box |
| Staff wording | "Severity", "Action Owner" | "Priority", "Assigned To" |

New files: `components/Popover.tsx` (small menus) and `components/TicketCells.tsx`.

## 2026-12-26: Projects page as slim rows

Changed files: `pages/AdminConsolePage.tsx`, `index.css` (`.project-row`).

- One row on top: search, All / External Projects / Internal Projects, New Project.
- One slim row per project instead of cards: code, name and client, teams, Open / Blocked / Closed (still links to the tickets), "Open" and a "..." menu with Edit and Delete. A click anywhere in the row opens the project.
- The left edge is cobalt for external and slate for internal projects.
- The forms and the delete question are unchanged.

## 2026-12-26: ticket numbers on one line

- `pages/RoleHomePages.tsx`: ticket numbers on the client and developer home pages no longer break over two lines.

## 2026-12-26: open stages, clearer filters, boxed counters

- `StatusBadge`: a status that does not close a ticket shows as "Open › In Progress". It follows the "closed" setting of the status. Applies wherever a status badge is shown: client and developer home, tickets list and board, ticket window, "What changed", Settings > Ticket Statuses.
- Tabs and filters: the chosen one is solid cobalt with white text (`--primary`, `--on-primary`), in all pages.
- Client and developer home: Open, Closed and Blocked on the project cards are small boxed buttons (`CountLink`, `.count-link`) instead of underlined links.

## 2026-12-26: profile menu in the top bar

- New `components/ProfileMenu.tsx`: moving the mouse (or the keyboard) onto the name in the top bar shows name, role, availability, "Open Profile" and "Log Out". A click on the name still opens the profile, and so does a tap on a touch screen.
- The availability options come from the server and are saved at once.
- `pages/ProfilePage.tsx` reads the availability from the signed-in user, so both places always show the same.

## 2026-12-26: description on hover, priority colours

- New `components/TicketPreview.tsx`: resting the mouse on a ticket's summary shows a small card with the description, the latest update and, for staff, the internal remarks. Used in the tickets list and board and on the client and developer home pages. Very long texts are shortened; the ticket window has all of it. Not on touch screens.
- `index.css`: priorities are red (Critical), orange (High), yellow (Medium) and green (Low), in light and dark mode. Medium was blue, High was amber. Other tags that use the High colour, e.g. "Reopened by client", are orange too.

## 2026-12-26: Project Pulse, cards and table

- `pages/BusinessSupportHubPage.tsx`: cards of equal height with a shorter header and a one-line footer. New switch "Cards / Table" next to the search. The table has one row per project; resting the mouse on the name or the status shows the full text.
- `components/ProjectHealth.tsx` (also on the project page): the four counts are one bar, still links to these tickets. The lines "blocked ticket(s) need attention", "client ticket(s) under support review" and "Nothing is waiting or blocked" are gone, because the counts show the same. "Past the time limit" stays, it is not in the counts.
- New `components/HoverCard.tsx`: the hover card of the tickets, now shared with the projects. New `lib/projectCounts.ts`: the counts and their links.

## 2026-12-26: Charts of the tickets

- New `components/TicketCharts.tsx`, taken out of `pages/FeedbackWorkspacePage.tsx`. "Charts" shows only the diagrams, no table below. Search, Project, Filters and Export Excel stay; active filters are above the diagrams.
- Priority is a ring with the total in the middle and a legend below. Modules and statuses have their number on the bar; statuses have the colour from Settings and the order of the workflow.
- A click on a module, priority or status opens the list with exactly these tickets. For that the server has two new filters, `module_name` and `status_name`.
- Changing between List, Board and Charts clears the ticked rows.

## 2026-12-26: People & Teams

- `pages/PeopleAndTeamsPage.tsx`: new role filter next to the search. In each row "Edit" stays, and Deactivate, Reset password, Reset two-factor and Delete are in the "..." menu.

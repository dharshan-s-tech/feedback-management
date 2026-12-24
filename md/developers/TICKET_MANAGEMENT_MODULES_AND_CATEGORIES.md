# CAG_v2 Ticket Management System — Modules & Categories Specification

This taxonomy is tailored for the **Raise Manual Ticket** workflow in `[EXTERNAL] CAG_v2 (CAG)`, supporting both **Clients / Business Support** and **Internal QA / Engineering Teams**.

---

## 1. Project Modules (`Project Module` Dropdown)

Modules drive **team auto-assignment** (`Assign Team: Module Default`) and organize tickets across the main CAG portal, 148 subsites, Admin CMS, and platform compliance.

### A. Public Website Modules *(Visible to Clients, Business Support & QA)*

| Module Name | Scope in `CAG_v2` | Suggested `Module Default` Team |
| :--- | :--- | :--- |
| **Homepage & Banners** | Hero slider, What's New, Quick Links, Tab Strips, Leadership / CAG desk cards | Frontend / CMS |
| **Reports & Accounts** | Audit Reports, State Accounts, Combined Accounts, SFAR, Budget, Guidance Notes, PDF viewers | Backend / Reports |
| **About & Mandate** | About CAG, Constitutional Provisions, Vision & Mission, Former CAGs, Organisation Chart, History | Frontend / Content |
| **News, Events & Notices** | News & Events, Press Releases, Notifications, Circulars, Tenders, Recruitment Notices, Newsletter, RSS | Frontend / CMS |
| **Resources & Journals** | Resources library, Manthan Journal Portal, Publications, Photo/Video Galleries, Foreign Tours | Frontend / Media |
| **Subsites – State AG & A&E** | All State `ag` & `ae` portals (GPF, Pension, Accounts at a Glance, PAG profiles, state tenders) | Subsites Team |
| **Subsites – Central, Defence, Railway & Overseas** | `cen`, `mab`, `pt`, `defense`, `rly`, `pda` (overseas missions) portals | Subsites Team |
| **Subsites – Training Institutes** | `cdma`, iCISA, iCED, NAAA, RCBKI (training calendars, courses, institute pages) | Institutes Team |
| **Employee, Career & RTI** | Employee Corner/Portal, Examinations, Career Engagement, Staff Associations/JCM, RTI & RTI Applications | Portal / Integration |
| **Search, Navigation & Footer** | Global/Office Search, Header Megamenu, Sitemap, Contact Us, FAQs, Help, Footer & Policies | Frontend / Core |

### B. Admin Panel & Content Operations *(Visible to Business Support, Content Admins & QA)*

| Module Name | Scope in `CAG_v2` | Suggested `Module Default` Team |
| :--- | :--- | :--- |
| **Admin – Homepage Studio & Live Edit** | WYSIWYG Homepage Replica Studio, `live-edit`, `live-page`, Visual Document Editor | Admin / CMS |
| **Admin – Pages & Menu Manager** | Website Pages tree, Admin/Website Menu configurator, `menu-item` / `menu-link` | Admin / CMS |
| **Admin – Masters, Media & Uploads** | Offices, States, Designations, Officers, Media Library, PDF/Image S3/CDN uploads | Backend / Storage |
| **Admin – Users, Roles & Audit Logs** | RBAC, User Management, Office Scoping, IP Allowlist, Audit Log, Feedback Inbox | Security / Auth |

### C. Platform, Compliance & Internal-Only *(Simplified/hidden for Clients; full access for QA/Support)*

| Module Name | Scope in `CAG_v2` | Suggested `Module Default` Team |
| :--- | :--- | :--- |
| **Hindi / Bilingual Localization** | `/en` vs `/hi` switching, Missing Hindi content, `ops/translations`, bilingual PDFs/labels | Localization / Content |
| **GIGW, Accessibility & SEO** | WCAG/a11y (screen reader, skip-to-main, contrast, font resize), GIGW policy compliance, `sitemap.xml`, broken links | QA / Accessibility |
| **Performance, Security & Infra** *(Internal QA / Dev)* | Page load/latency, API errors, CAPTCHA/rate-limiting, caching/CDN, Jenkins/Docker deployment, `ops/*` monitoring | DevOps / Backend |
| **General / Unclassified** | Cross-module issues or client requests where the user is unsure which module applies | Business Support / Triage |

---

## 2. Project Categories (`Project Category` Dropdown)

Categories adapt dynamically based on the logged-in user's role.

### A. Client & Business Support Categories
*Outcome-focused labels for non-technical reporters:*

1. **Pain Point** *(Default)* — UX friction, confusing workflows, or slow processes
2. **Bug / Broken Feature** — Feature does not load, 404/broken PDF, or non-working action
3. **Content / Data Correction** — Wrong report PDF, outdated officer bio, typo, or missing Hindi content
4. **New Requirement / Change Request** — New section, layout adjustment, or new subsite menu item
5. **Access & Account Issue** — Admin login, RBAC permission, office mapping, or password/CAPTCHA issue
6. **GIGW / Compliance / Accessibility** — Contrast, screen reader, or statutory footer/RTI link requirement
7. **Support / How-To Question** — Guidance or clarification on using the Admin Panel

### B. Internal Testing & Engineering Categories
*Shown to QA, Dev, and Business Support (for triaging/translating tickets):*

1. **Functional Defect** — Logic bug, CRUD failure, or state/office routing mismatch
2. **UI / Responsive Defect** — Alignment, mobile/tablet overflow, or theme mismatch
3. **Data / DB / Sync Issue** — Live-edit not syncing to public frontend, stale cache, or missing DB record
4. **Performance / Latency** — Slow query, large unoptimized PDF/image, or SSR timeout
5. **Security / RBAC Vulnerability** — Unauthorized route access, XSS/sanitization, or session/IP bypass
6. **Localization / Bilingual Defect** — Missing `/hi` fallback or English text leaking into Hindi view
7. **Test Blocker / Environment Issue** — Staging downtime, missing seed data, or broken build pipeline
8. **Tech Debt / Refactoring** — Internal engineering cleanup *(auto-unchecks "Visible in Client Portal")*

---

## 3. Recommended Dynamic Form Rules

1. **Role-Based Category Filtering:**
   - **Clients:** Show Client categories only.
   - **Internal QA / Dev:** Show Engineering categories (plus `Pain Point` if needed).
   - **Business Support:** Show both sets, using **Business Support Translation for Dev Team (Optional)** to convert client pain points into acceptance criteria.
2. **Auto-Toggle `Visible in Client Portal`:**
   - Automatically uncheck when an internal user selects an internal-only module (*Performance, Security & Infra*) or internal category (*Tech Debt / Refactoring*, *Test Blocker / Environment Issue*).
3. **Conditional Subsite / Office Field:**
   - When any **Subsites – ...** module is selected, reveal a conditional **Affected Office / State / URL** field so tickets immediately identify which of the 148 offices is impacted.

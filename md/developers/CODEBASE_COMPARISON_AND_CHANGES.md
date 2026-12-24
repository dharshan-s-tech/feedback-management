# Opsdesk v3.0 — Codebase Comparison & Backend Changes Summary

**Baseline:** Previous developer's branch (`bf4299b` / `origin/Dev`)  
**Current:** Hardened & expanded `main` codebase (`140/140` passing `pytest` tests, `0` `oxlint` errors)

---

## 1. Branch Comparison: Previous Baseline vs. Current Codebase

**Our current `main` codebase has significantly more extra features, stronger security, and cleaner dynamic configuration** than the previous developer's branch (`bf4299b` / `origin/Dev`).

### Hardcoded Values Removed
- **Env Templates:** Removed hardcoded `trycloudflare.com` URLs and private LAN IPs (`10.10.183.9`) from `.env.example` and `frontend/.env.example`.
- **Backend Defaults:** Removed the hardcoded `"Opsdesk@2026"` default user password (`rbac/router.py`), hardcoded `900s` presigned URL TTL, and hardcoded `2000` export row limit—all moved to env-driven `Settings` (`backend/app/core/config.py`).
- **Production Fail-Fast:** `ENVIRONMENT=production` refuses to start if default `SECRET_KEY`, `WEBHOOK_SECRET`, or weak DB passwords are left unchanged.

### Security Enhancements
- **Authorization & Isolation:** Fixed `project_role_id` privilege escalation, `dashboard_archetype` escalation, `GET /projects/{id}/members` staff-email leak to clients, `GET /statuses` IDOR, and `evidence_vault` client IDOR / deleted-ticket downloads.
- **Session & Input Protection:** Added `token_version` global revocation, refresh-token replay detection, `BodySizeLimitMiddleware` (anti-OOM DoS), Redis rate limiting (`rate_limit.py`), mandatory webhook HMAC+timestamp, CSV/Excel formula neutralization (`spreadsheet_safe`), and non-root Docker containers (`compose.prod.yaml`).

### New Extra Features Added (Not in Old Branch)
1. **TOTP 2FA + 10 Recovery Codes** (`two_factor.py`, `TwoFactorPanel.tsx`)
2. **Direct Mailbox Polling (`imap_ssl`, `gmail_oauth`, `ms_graph`)** with SSRF IP-pinning & lease locks (`mailbox_poller.py`, `mailbox_client.py`, `mime_parser.py`)
3. **Email Verification & Password Reset Flows** (`VerifyEmailPage.tsx`, `ResetPasswordPage.tsx`)
4. **Full Edit Modals** (`ProjectFormModal.tsx`, `TaxonomyModal.tsx`, `PeopleModals.tsx`, `SettingsModals.tsx`)
5. **Mobile Responsive Drawer**, **Audit Search/Trace-by-ID UI**, **`module_detail` field**, and **140 automated tests** (`test_01`–`test_12`, up from ~12).

---

## 2. Backend Code-Level Changes Made (`backend/app/`)

- **Core (`backend/app/core/`):**
  - Added `rate_limit.py`, `body_limit.py`, `crypto.py`, `options.py`, `logging.py`.
  - Hardened `config.py` (production fail-fast validation & dynamic limits), `deps.py` (`CLIENT_PERMISSIONS`, `client_escape`, hierarchy/grant checks), `security.py` (`token_version` revocation & refresh replay detection), and `sanitizer.py` (`spreadsheet_safe`).
- **Routers & Services (`backend/app/modules/`, `services/`, `worker.py`):**
  - Added TOTP 2FA (`auth/two_factor.py`, `services/two_factor.py`), IMAP/OAuth2 mailbox polling (`mailbox_poller.py`, `mailbox_client.py`, `mailbox_providers.py`, `mime_parser.py`), and outbox draining in `worker.py`.
  - Fixed IDOR, privilege-escalation, upload, and webhook bugs across `auth`, `rbac`, `projects`, `tickets`, `evidence_vault`, `email_ingestion`, `email_notifications`, and `audit_logging`.
- **Migrations & Tests:**
  - Added 3 Alembic migrations (`c4e7b2d91a55_production_hardening.py`, `d5f1a93e7c28_two_factor_and_mailbox_sync.py`, `e6a2b4c8d013_module_detail_field.py`).
  - Expanded `backend/tests/` from `test_01`–`test_04` to `test_01`–`test_12` (`140` passing tests).

# Production Readiness

What was found while preparing Opsdesk for public release, what changed, and what is left. IDs such as B-01 come from the internal QA report.

## Findings and fixes

| Area | Finding | Now |
| :--- | :--- | :--- |
| **Roles** | B-01, B-02: project overrides and role edits could raise privileges | Overrides obey rank and held permissions. Roles cannot switch between client and staff, and client roles ignore staff permissions |
| **Client isolation** | B-03, B-04, B-05: staff directory, internal statuses, hidden and deleted evidence were readable | Every ticket, comment and evidence route uses the same access check |
| **Bulk updates** | Updated tickets without checking project access | Same per-field checks as a single edit; all or nothing |
| **Uploads** | B-06: file names decided the type; whole files were read before the size check | Content decides the type, size is limited while reading, unscanned files are quarantined and rescanned |
| **Email** | B-07: no reliable delivery with SMTP | Outbox in the database, delivered and retried by the worker |
| **Inbound webhook** | B-08: weak signature, guessable threading, mail filed under an arbitrary project | Signature covers time and body, only involved senders can thread by subject, explicit default project |
| **Accounts** | B-09: email change without password; no recovery; no address check | Password required, new addresses confirmed by email, password reset, sessions end on password or email change |
| **Sessions** | Refresh tokens could be reused | Rotated on use; a replayed token ends all sessions of that user |
| **Audit log** | Parallel writes could break the hash chain; logs crossed projects | Ordered, locked chain; logs limited to accessible projects |
| **Interface** | F-01 to F-05: hidden errors, duplicate tickets, open microphone, endless loading | Fixed; errors without their own form message appear as a notification |
| **Configuration** | Default password in the UI, tunnel host names in the Vite config, sample secrets accepted | All settings come from the environment; production refuses unsafe values |
| **Privacy** | Fonts loaded from Google on every visit | Fonts are bundled; the app makes no third-party requests |

## Launch checklist

| Item | Required? | Status |
| :--- | :--- | :--- |
| HTTPS | Yes | Bundled Caddy (`--profile tls`) or your own proxy |
| Email verification | Yes, with public sign-up | On by default in production; needs SMTP settings |
| Redis password, non-root containers | Yes | In `compose.prod.yaml` and the images |
| Database backups | Yes | Encrypted, daily, 14 days. **You** must copy them off the server |
| ClamAV | Yes, with untrusted uploads | Runs by default and fails closed |
| Domain, SMTP account, server | Yes | **You** must provide these |

Setup steps are in the [README](../README.md#production-deployment).

## Known limits

- Mailboxes are not polled. Incoming mail needs a gateway that calls the signed webhook.
- These still need the API because the interface has no screen for them: editing projects, users, teams, statuses and roles after creation, and deleting email routes.
- The interface ships as one 957 kB script (275 kB compressed).
- One server only: evidence files live on a local volume.
- Security limits are listed in [SECURITY.md](../SECURITY.md#known-limits).

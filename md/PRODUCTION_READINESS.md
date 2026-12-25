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
| **Interface** | F-01 to F-05: hidden errors, duplicate tickets, open microphone, endless loading | Fixed; every form shows its own error and blocks a second submit |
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
| Monitoring | Yes | Watch `/api/v1/health` with an uptime service: alert on anything but 200, and on `"worker": false` |
| Domain, SMTP account, server | Yes | **You** must provide these |

Setup steps are in the [README](../README.md#production-deployment).

## Proven on the production stack

`sh deploy/smoke-test.sh` starts `compose.prod.yaml` with throw-away secrets and data, checks it and removes it again. CI runs it for every pull request. It needs Docker, about 3 GB of memory and free ports 80 and 443. Run it on a new server before the first launch, not next to a running site.

| Checked | Result |
| :--- | :--- |
| All services start healthy, HTTP leads to HTTPS, security headers | Yes, by the script |
| First administrator only with the setup token, nothing readable without signing in | Yes, by the script |
| ClamAV accepts a normal file and blocks the EICAR test virus | Yes, by the script |
| Encrypted backup, then restore of database and files | Yes, by the script |
| Known critical vulnerabilities in the images | None; CI scans them with Trivy |
| No service process runs as root (API, worker, Nginx, Redis) | Yes, by the script |
| Email over STARTTLS with a login: sign-up, confirmation, password reset | Yes, once by hand against a test mail server |
| Mail server down: the message waits and is sent later | Yes, once by hand |
| PostgreSQL, Redis or worker restarted | The site recovers by itself, people stay signed in after a Redis restart |
| 50 requests at the same time on a laptop, 2 API processes, 300 tickets | No errors; ticket list about 48 per second, new tickets about 60 per second |

## Known limits

- Not tested: a public domain with a Let's Encrypt certificate, and delivery through a real mail provider. Send a test email under Settings after the setup.

- Mailbox polling was tested against an IMAP server over TLS. Google and Microsoft sign-in need your own accounts and were tested only against simulated token servers.
- The interface loads 560 kB of script (166 kB compressed), and another 450 kB (126 kB compressed) for the ticket list with its charts.
- One server only: evidence files live on a local volume.
- Security limits are listed in [SECURITY.md](../SECURITY.md#known-limits).

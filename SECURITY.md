# Security Policy

## Reporting a Vulnerability

If you discover a security vulnerability in **Opsdesk**, please do **not** open a public GitHub issue.

Instead, report it privately to the maintainers using GitHub Security Advisories (or by emailing the repository maintainers directly) with:
- A clear description of the vulnerability and its potential impact
- Steps to reproduce or a minimal proof of concept
- Any suggested remediation if known

We will acknowledge receipt within 48 hours and work with you on a coordinated disclosure.

## Production Security Checklist

`ENVIRONMENT=production` (always set by `compose.prod.yaml`) makes the API refuse to start with weak or placeholder secrets, a weak database password, wildcard CORS, or open sign-up without email. It also turns on `Secure` cookies, HSTS, signed webhooks, address verification and fail-closed virus scanning, and hides the API docs.

You still need to:

1. **Serve it over HTTPS**, with the bundled Caddy (`--profile tls`) or your own proxy.
2. **Generate every secret separately** (`openssl rand -hex 32`) and keep `.env` readable by its owner only.
3. **Decide who may sign up**: `ALLOW_PUBLIC_CLIENT_SIGNUP`, `ALLOW_PUBLIC_STAFF_SIGNUP`, `AUTO_APPROVE_CLIENT_SIGNUP`. Staff always need an administrator's approval.
4. **Leave `CLAMAV_POLICY` at `required`** if people you do not trust can upload files. Files wait in quarantine while the scanner is unavailable.
5. **Set `TRUSTED_PROXY_COUNT` correctly.** Too high lets clients forge their address and dodge rate limits; too low makes all users share one limit.
6. **Require two-factor sign-in** for staff with `TWO_FACTOR_REQUIRED_FOR=staff`.
7. **Set `DATA_ENCRYPTION_KEY`** before connecting mailboxes. Without it the key is derived from `SECRET_KEY`, so changing `SECRET_KEY` also makes stored mailbox credentials and authenticator secrets unreadable.
8. **Copy backups off the server** and test a restore before real data goes in.

## Lost Authenticator

Recovery codes work once each in place of the app's code. Otherwise a more senior administrator can use *Reset 2FA* under *People & Teams*. If the only Super Admin has lost both, reset the account in the database:

```sql
UPDATE users SET totp_enabled = false, totp_secret_enc = NULL, totp_last_step = NULL, recovery_code_hashes = '[]'
WHERE email = 'admin@example.com';
```

## Known Limits

- Too many wrong passwords lock an account's sign-in for `LOGIN_LOCKOUT_WINDOW_SECONDS`. Someone who knows an email address can trigger this on purpose; existing sessions keep working.
- Sign-up tells the visitor when an email is already registered.
- There is no single sign-on.
- The sender of an email can be forged. Opsdesk does not check SPF, DKIM or DMARC itself, so let your mail provider reject or quarantine mail that fails them.
- The audit log's hash chain reveals edits, but somebody with full database access could rewrite the whole chain. Export it regularly if you need stronger evidence.

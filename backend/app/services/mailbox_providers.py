"""How Opsdesk can receive mail, and which connection details each way needs. The UI builds its form from this."""
from __future__ import annotations
import json
import re
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple

from app.core.config import settings
from app.core.crypto import encrypt_secret

_MAX_VALUE = 4096


@dataclass(frozen=True)
class ConnectionField:
    name: str
    label: str
    secret: bool = False
    required: bool = True
    default: str = ""
    pattern: str = ""  # full match, enforced on the server
    help: str = ""


@dataclass(frozen=True)
class MailboxProvider:
    key: str
    label: str
    polled: bool
    help: str
    fields: Tuple[ConnectionField, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


_HOST = r"[A-Za-z0-9]([A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?"
_PORT = r"[0-9]{1,5}"
_PLAIN = r"[^\x00-\x1f\x7f]+"  # no control characters: these values end up in protocol commands
_FOLDER = ConnectionField("folder", "Folder", default="INBOX", pattern=_PLAIN, help="Only mail in this folder is imported.")


def _catalogue() -> Dict[str, MailboxProvider]:
    providers = [
        MailboxProvider(
            key="imap",
            label="Other email provider (IMAP)",
            polled=True,
            help="Any mail server that accepts a user name and password. Use an app password where possible.",
            fields=(
                ConnectionField("host", "Server", pattern=_HOST, help="For example imap.example.com"),
                ConnectionField("port", "Port", default="993", pattern=_PORT),
                ConnectionField("username", "User name", pattern=_PLAIN),
                ConnectionField("password", "Password", secret=True, pattern=_PLAIN),
                _FOLDER,
            ),
        ),
        MailboxProvider(
            key="gmail_oauth",
            label="Google / Gmail",
            polled=True,
            help="Set up by your IT team. Needs an OAuth client and a refresh token with the scope https://mail.google.com/.",
            fields=(
                ConnectionField("client_id", "Client ID", pattern=_PLAIN),
                ConnectionField("client_secret", "Client secret", secret=True, pattern=_PLAIN),
                ConnectionField("refresh_token", "Refresh token", secret=True, pattern=_PLAIN),
                _FOLDER,
            ),
        ),
        MailboxProvider(
            key="ms_graph",
            label="Microsoft 365 / Outlook",
            polled=True,
            help="Set up by your IT team. Needs an Entra app registration with the application permission IMAP.AccessAsApp and access to this mailbox.",
            fields=(
                ConnectionField("tenant_id", "Tenant ID", pattern=_HOST),
                ConnectionField("client_id", "Client ID", pattern=_PLAIN),
                ConnectionField("client_secret", "Client secret", secret=True, pattern=_PLAIN),
                _FOLDER,
            ),
        ),
        MailboxProvider(
            key="webhook",
            label="Mail gateway (sends emails to Opsdesk)",
            polled=False,
            help="Your mail gateway sends messages to Opsdesk. Nothing is fetched.",
        ),
    ]
    return {p.key: p for p in providers}


CATALOGUE = _catalogue()


def available_providers() -> List[MailboxProvider]:
    return [CATALOGUE[key] for key in dict.fromkeys(settings.MAILBOX_PROVIDERS)]


def build_connection(
    provider: MailboxProvider, values: Dict[str, str], stored: Optional[Dict[str, Any]], stored_credentials: Optional[str]
) -> Tuple[Dict[str, str], Optional[str]]:
    """
    Validates submitted values. Returns (public part, encrypted secrets). Raises ValueError.

    Empty secrets keep the stored ones, but only while everything else stays the same. Otherwise
    somebody could point the mailbox at their own server and be sent the stored password.
    """
    unknown = set(values) - {f.name for f in provider.fields}
    if unknown:
        raise ValueError(f"Unknown connection settings: {', '.join(sorted(unknown))}")

    public: Dict[str, str] = {}
    secrets: Dict[str, str] = {}
    missing_secrets: List[str] = []
    for field in provider.fields:
        value = str(values.get(field.name) or "").strip() or field.default
        if not value:
            if field.secret:
                missing_secrets.append(field.label)
            elif field.required:
                raise ValueError(f"{field.label} is required")
            continue
        if len(value) > _MAX_VALUE or (field.pattern and not re.fullmatch(field.pattern, value)):
            raise ValueError(f"{field.label} is not valid")
        (secrets if field.secret else public)[field.name] = value

    if "port" in public and not 1 <= int(public["port"]) <= 65535:
        raise ValueError("Port is not valid")
    if not provider.polled:
        return {}, None
    if missing_secrets:
        same_target = {k: v for k, v in public.items() if k != "folder"} == {
            k: v for k, v in (stored or {}).items() if k != "folder"
        }
        if secrets or not stored_credentials or not same_target:
            raise ValueError(f"Enter {' and '.join(missing_secrets)}")
        return public, stored_credentials
    return public, encrypt_secret(json.dumps(secrets))

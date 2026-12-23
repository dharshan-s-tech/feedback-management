import hashlib
from typing import Optional
from app.core.config import settings

TOKEN_PREFIX = "tk-"

def build_reply_to_address(ticket_token: str) -> str:
    """Builds subaddressed reply-to email address"""
    return f"{settings.SUPPORT_EMAIL_LOCAL}+{ticket_token}@{settings.SUPPORT_DOMAIN}"

def parse_ticket_token(to_address: str) -> Optional[str]:
    """
    Parses ticket token from recipient address.
    E.g. support+tk-a7b9c1d2e3f4@example.com -> tk-a7b9c1d2e3f4
    """
    if not to_address or "@" not in to_address:
        return None
    local_part = to_address.split("@")[0]
    if "+" not in local_part:
        return None
    token = local_part.split("+")[1].lower()
    if token.startswith(TOKEN_PREFIX):
        return token
    return None

def compute_message_hash(message_id: str, sender_email: str) -> str:
    """Computes SHA-256 idempotency hash for RFC 2822 Message-ID and sender"""
    normalized = f"{message_id.strip()}:{sender_email.strip().lower()}"
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()

"""Two-factor sign-in: time-based codes (RFC 6238) plus single-use recovery codes."""
from __future__ import annotations
import hashlib
import hmac
import logging
import secrets
import time
from typing import Any, Dict, List, Literal, Optional

import pyotp

from app.core.config import settings
from app.core.crypto import DecryptionError, decrypt_secret, encrypt_secret
from app.models import User

logger = logging.getLogger("opsdesk.two_factor")

_STEP_SECONDS = 30
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no look-alike characters
_RECOVERY_LENGTH = 16  # 80 random bits, so a fast hash is enough


def is_required(user: User) -> bool:
    policy = settings.TWO_FACTOR_REQUIRED_FOR
    archetype = user.role.dashboard_archetype
    return (
        policy == "all"
        or (policy == "staff" and archetype != "client")
        or (policy == "admin" and archetype == "admin")
    )


def must_enrol(user: User) -> bool:
    return is_required(user) and not user.totp_enabled


def status_of(user: User) -> Dict[str, Any]:
    return {
        "available": settings.TWO_FACTOR_ENABLED,
        "enabled": user.totp_enabled,
        "required": is_required(user),
        "setup_required": must_enrol(user),
        "recovery_codes_left": len(user.recovery_code_hashes) if user.totp_enabled else 0,
    }


def begin_enrolment(user: User) -> Dict[str, str]:
    """Stores a new, not yet active secret and returns what the authenticator app needs."""
    secret = pyotp.random_base32()
    user.totp_secret_enc = encrypt_secret(secret)
    user.totp_last_step = None
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.TWO_FACTOR_ISSUER)
    return {"secret": secret, "otpauth_uri": uri}


def _hash_recovery_code(code: str) -> str:
    return hashlib.sha256(code.encode("ascii")).hexdigest()


def issue_recovery_codes(user: User) -> List[str]:
    """Replaces all recovery codes. Only hashes are stored, so the result can be shown once."""
    codes = [
        "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(_RECOVERY_LENGTH))
        for _ in range(settings.TWO_FACTOR_RECOVERY_CODES)
    ]
    user.recovery_code_hashes = [_hash_recovery_code(c) for c in codes]
    return ["-".join(c[i : i + 4] for i in range(0, _RECOVERY_LENGTH, 4)) for c in codes]


def clear(user: User) -> None:
    user.totp_enabled = False
    user.totp_secret_enc = None
    user.totp_last_step = None
    user.recovery_code_hashes = []


def _check_totp(user: User, code: str) -> bool:
    if not user.totp_secret_enc:
        return False
    try:
        totp = pyotp.TOTP(decrypt_secret(user.totp_secret_enc))
    except DecryptionError:
        logger.error("Authenticator secret of user %s cannot be decrypted: was the encryption key changed?", user.id)
        return False
    now = int(time.time()) // _STEP_SECONDS
    for step in (now - 1, now, now + 1):  # tolerates a clock that is up to 30 seconds off
        # A step that was used already is refused, so an observed code cannot be replayed
        if step > (user.totp_last_step or 0) and hmac.compare_digest(totp.at(step * _STEP_SECONDS), code):
            user.totp_last_step = step
            return True
    return False


def use_code(user: User, raw_code: str) -> Optional[Literal["totp", "recovery"]]:
    """
    Checks and consumes a code. The caller must hold a row lock on the user and commit afterwards,
    otherwise two parallel requests could spend the same code.
    """
    code = "".join(ch for ch in raw_code if ch.isascii() and ch.isalnum()).upper()
    if len(code) == 6 and code.isdigit():
        return "totp" if _check_totp(user, code) else None
    if len(code) == _RECOVERY_LENGTH and user.totp_enabled:
        digest = _hash_recovery_code(code)
        if digest in user.recovery_code_hashes:
            user.recovery_code_hashes = [h for h in user.recovery_code_hashes if h != digest]
            return "recovery"
    return None

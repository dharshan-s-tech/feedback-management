"""Encryption of secrets that must be readable again: authenticator secrets and mailbox credentials."""
from __future__ import annotations
import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import settings


class DecryptionError(Exception):
    """The stored value was encrypted with a different key."""


@lru_cache(maxsize=4)
def _fernet(key_material: str) -> Fernet:
    # HKDF gives this purpose its own key, even when it starts from SECRET_KEY
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"opsdesk-data-encryption-v1").derive(
        key_material.encode("utf-8")
    )
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt_secret(value: str) -> str:
    return _fernet(settings.data_encryption_key).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_secret(value: str) -> str:
    try:
        return _fernet(settings.data_encryption_key).decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeError) as exc:
        raise DecryptionError("Stored secret cannot be decrypted with the current key") from exc

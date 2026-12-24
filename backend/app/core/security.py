from __future__ import annotations
import asyncio
import datetime
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Annotated, Any, Dict, Optional

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error, InvalidHashError
from fastapi import HTTPException, status
from pydantic import AfterValidator
from redis.asyncio import Redis

from app.core.config import settings

logger = logging.getLogger("opsdesk.security")

ph = PasswordHasher()
# Verified when the account does not exist, so response time does not reveal valid emails
_DUMMY_HASH = ph.hash("opsdesk-timing-equaliser")

# How long a just-rotated refresh token stays usable, for tabs that refresh simultaneously
REFRESH_REUSE_GRACE_SECONDS = 20

_redis_client: Optional[Redis] = None


def get_redis() -> Redis:
    """Returns a shared async Redis client."""
    global _redis_client
    if _redis_client is None:
        _redis_client = Redis.from_url(
            settings.REDIS_URL,
            decode_responses=True,
            socket_timeout=settings.REDIS_TIMEOUT_SECONDS,
            socket_connect_timeout=settings.REDIS_TIMEOUT_SECONDS,
        )
    return _redis_client


PASSWORD_MIN_DISTINCT = 4


def _check_new_password(value: str) -> str:
    if len(value) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters")
    if len(value) > 128:
        raise ValueError("Password must be at most 128 characters")
    if len(set(value)) < PASSWORD_MIN_DISTINCT:
        raise ValueError(f"Password must contain at least {PASSWORD_MIN_DISTINCT} different characters")
    return value


# Use for every field that sets a password, so the policy lives in one place
NewPassword = Annotated[str, AfterValidator(_check_new_password)]


def hash_password(password: str) -> str:
    """Hashes a plaintext password with Argon2id."""
    return ph.hash(password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verifies a plaintext password against an Argon2id hash."""
    try:
        return ph.verify(password_hash, plain_password)
    except (Argon2Error, InvalidHashError):
        return False


# Argon2 is deliberately slow and memory-hungry: run it off the event loop, a few at a time
_hash_pool = ThreadPoolExecutor(max_workers=settings.PASSWORD_HASH_CONCURRENCY, thread_name_prefix="argon2")


async def hash_password_async(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_hash_pool, hash_password, password)


async def verify_password_async(plain_password: str, password_hash: Optional[str]) -> bool:
    matched = await asyncio.get_running_loop().run_in_executor(
        _hash_pool, verify_password, plain_password, password_hash or _DUMMY_HASH
    )
    return matched and password_hash is not None


def create_token(
    subject: str,
    token_type: str,
    expires_delta: datetime.timedelta,
    extra_claims: Optional[Dict[str, Any]] = None,
) -> tuple[str, str]:
    """Creates a signed JWT and returns (encoded_jwt, jti)."""
    now = datetime.datetime.now(datetime.timezone.utc)
    jti = str(uuid.uuid4())
    payload: Dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "jti": jti,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    if extra_claims:
        payload.update(extra_claims)

    encoded = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return encoded, jti


def decode_token(token: str) -> Dict[str, Any]:
    """Decodes and validates a JWT token."""
    return jwt.decode(
        token,
        settings.SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub", "jti", "type"]},
    )


def _handle_redis_failure(operation: str, exc: Exception) -> None:
    """Continues in fail-open mode, otherwise answers 503 so revoked sessions are never honoured."""
    if settings.redis_fail_open:
        logger.warning("Redis unavailable during %s: %s", operation, exc)
        return
    logger.error("Redis unavailable during %s: %s", operation, exc)
    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Service temporarily unavailable. Please try again shortly.",
    ) from exc


async def revoke_token_jti(jti: str, ttl_seconds: int) -> None:
    """Stores a revoked token JTI in Redis until its natural expiry."""
    if ttl_seconds <= 0:
        return
    try:
        await get_redis().setex(f"revoked_jti:{jti}", ttl_seconds, "1")
    except Exception as exc:
        _handle_redis_failure("token revocation", exc)


async def is_token_revoked(jti: str) -> bool:
    """Checks Redis to see whether a JWT JTI has been revoked."""
    try:
        return bool(await get_redis().exists(f"revoked_jti:{jti}"))
    except Exception as exc:
        _handle_redis_failure("revocation check", exc)
        return False


async def consume_refresh_jti(jti: str, ttl_seconds: int) -> bool:
    """
    Marks a refresh token as rotated. Returns False when it was already rotated and the short
    grace window for concurrent tabs has passed, i.e. the token is being replayed.
    """
    now = int(datetime.datetime.now(datetime.timezone.utc).timestamp())
    try:
        r = get_redis()
        if await r.set(f"rotated_jti:{jti}", now, ex=max(ttl_seconds, 1), nx=True):
            return True
        first_used = int(await r.get(f"rotated_jti:{jti}") or 0)
        return now - first_used <= REFRESH_REUSE_GRACE_SECONDS
    except Exception as exc:
        _handle_redis_failure("refresh rotation", exc)
        return True

from __future__ import annotations
import hashlib
import logging
from typing import Callable, Union

from fastapi import HTTPException, Request, status

from app.core.config import settings
from app.core.security import get_redis

logger = logging.getLogger("opsdesk.rate_limit")

Limit = Union[int, Callable[[], int]]


def client_ip(request: Request) -> str:
    """
    Resolves the caller IP without trusting client-supplied X-Forwarded-For entries.

    Every trusted proxy appends the address it saw, so with N trusted proxies the real client is
    the N-th entry from the right. Anything further left was sent by the client and is ignored.
    """
    peer = request.client.host if request.client else "unknown"
    hops = settings.TRUSTED_PROXY_COUNT
    if hops <= 0:
        return peer
    chain = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
    if len(chain) < hops:
        return peer
    return chain[-hops]


def _key(scope: str, identity: str) -> str:
    # Hash the identity so emails / IPs are not stored in Redis in clear text
    return f"rl:{scope}:{hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]}"


async def clear_limit(scope: str, identity: str) -> None:
    """Resets a counter, e.g. after a successful sign-in."""
    try:
        await get_redis().delete(_key(scope, identity))
    except Exception as exc:
        logger.warning("Could not clear rate limit for scope=%s: %s", scope, exc)


async def enforce_limit(scope: str, identity: str, max_requests: int, window_seconds: int = 60) -> None:
    """Fixed-window counter in Redis. Raises 429 once the window budget is spent."""
    if not settings.RATE_LIMIT_ENABLED or max_requests <= 0:
        return
    key = _key(scope, identity)
    try:
        r = get_redis()
        async with r.pipeline(transaction=True) as pipe:
            pipe.set(key, 0, ex=window_seconds, nx=True)
            pipe.incr(key)
            pipe.ttl(key)
            _, current, ttl = await pipe.execute()
    except Exception as exc:
        if settings.redis_fail_open:
            logger.warning("Rate limiter skipped for scope=%s: %s", scope, exc)
            return
        logger.error("Rate limiter unavailable for scope=%s: %s", scope, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Service temporarily unavailable. Please try again shortly.",
        ) from exc

    if int(current) > max_requests:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please slow down and try again shortly.",
            headers={"Retry-After": str(max(int(ttl), 1))},
        )


def rate_limit(scope: str, max_requests: Limit, window_seconds: int = 60):
    """Per-IP limiter dependency. Pass a callable so the limit is read from settings per request."""

    async def _limiter(request: Request) -> None:
        limit = max_requests() if callable(max_requests) else max_requests
        await enforce_limit(scope, client_ip(request), limit, window_seconds)

    return _limiter

import time
from typing import Optional

from fastapi import HTTPException, Request, status

from .config import settings
from .db import get_redis


async def _hit(key: str, limit: int, window_seconds: int = 60) -> None:
    """Sliding-window rate limiter via Redis sorted set.

    Each request adds a (now, unique-id) entry, drops entries older than the
    window, and rejects when the remaining count exceeds `limit`.
    """
    r = get_redis()
    if r is None:
        # Cache/limiter unavailable — fail open. Production would prefer fail-closed
        # for a critical limiter; for a local dev shim, fail-open is more useful.
        return

    now = time.time()
    cutoff = now - window_seconds
    pipe = r.pipeline()
    pipe.zremrangebyscore(key, 0, cutoff)
    pipe.zadd(key, {f"{now}:{id(object())}": now})
    pipe.zcard(key)
    pipe.expire(key, window_seconds)
    _, _, count, _ = await pipe.execute()

    if count > limit:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Try again shortly.",
            headers={"Retry-After": str(window_seconds)},
        )


def _client_id(request: Request, user: Optional[dict]) -> str:
    if user:
        return f"user:{user['_id']}"
    # Best-effort client identification for anon traffic
    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")
    return f"ip:{ip}"


async def limit_create(request: Request, user: Optional[dict]) -> None:
    cid = _client_id(request, user)
    limit = settings.rate_limit_user_per_min if user else settings.rate_limit_anon_per_min
    await _hit(f"rl:create:{cid}", limit)


async def limit_redirect(request: Request) -> None:
    cid = _client_id(request, None)
    await _hit(f"rl:redirect:{cid}", settings.rate_limit_redirect_per_min)

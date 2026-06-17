from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError

from ..blocklist import assert_url_safe
from ..config import settings
from ..db import get_db, get_redis
from ..id_generator import next_short_code
from ..models import LinkResponse, ShortenRequest

CACHE_TTL = 3600  # seconds


def _cache_ttl(expires_at: Optional[datetime]) -> int:
    """Cap the Redis TTL so we never serve a cached URL past its expiry."""
    if expires_at is None:
        return CACHE_TTL
    remaining = int((expires_at - datetime.now(timezone.utc)).total_seconds())
    return max(1, min(CACHE_TTL, remaining))


def _short_url(code: str) -> str:
    return f"{settings.app_base_url.rstrip('/')}/{code}"


def _to_response(doc: dict) -> LinkResponse:
    return LinkResponse(
        short_code=doc["_id"],
        short_url=_short_url(doc["_id"]),
        long_url=doc["long_url"],
        custom=doc.get("custom", False),
        created_at=doc["created_at"],
        expires_at=doc.get("expires_at"),
        click_count=doc.get("click_count", 0),
    )


async def create_link(req: ShortenRequest, user: Optional[dict]) -> LinkResponse:
    db = get_db()
    long_url = str(req.long_url)
    app_host = (urlparse(settings.app_base_url).hostname or "").lower()
    await assert_url_safe(long_url, app_host)

    if req.expires_at and req.expires_at <= datetime.now(timezone.utc):
        raise HTTPException(status_code=400, detail="expires_at must be in the future.")

    custom = req.custom_alias is not None
    if custom:
        code = req.custom_alias
        # Reserve to prevent collisions with auto-generated codes.
        if await db.links.find_one({"_id": code}):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Alias '{code}' is taken.",
            )
    else:
        code = await next_short_code(db)

    doc = {
        "_id": code,
        "long_url": long_url,
        "user_id": str(user["_id"]) if user else None,
        "custom": custom,
        "created_at": datetime.now(timezone.utc),
        "expires_at": req.expires_at,
        "click_count": 0,
    }

    try:
        await db.links.insert_one(doc)
    except DuplicateKeyError:
        # Race on a custom alias, or astronomically unlikely counter dup.
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Code already in use.")

    r = get_redis()
    if r is not None:
        await r.setex(f"link:{code}", _cache_ttl(req.expires_at), long_url)

    return _to_response(doc)

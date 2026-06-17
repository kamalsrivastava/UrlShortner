from datetime import datetime, timezone
from typing import Literal, Optional, Tuple

from ..db import get_db, get_redis

CACHE_TTL = 3600
NEG_CACHE_TTL = 60  # short TTL for misses to absorb scrapers

ResolveStatus = Literal["ok", "missing", "expired"]
_MISSING_MARKER = "__missing__"
_EXPIRED_MARKER = "__expired__"


async def resolve(short_code: str) -> Tuple[ResolveStatus, Optional[str]]:
    """Return (status, long_url). long_url is only set when status == 'ok'.

    Status maps to HTTP at the router boundary:
      - "ok"      → 302 redirect
      - "missing" → 404
      - "expired" → 410 Gone
    """
    r = get_redis()

    if r is not None:
        cached = await r.get(f"link:{short_code}")
        if cached == _MISSING_MARKER:
            return ("missing", None)
        if cached == _EXPIRED_MARKER:
            return ("expired", None)
        if cached:
            return ("ok", cached)

    db = get_db()
    doc = await db.links.find_one({"_id": short_code}, {"long_url": 1, "expires_at": 1})

    if not doc:
        if r is not None:
            await r.setex(f"link:{short_code}", NEG_CACHE_TTL, _MISSING_MARKER)
        return ("missing", None)

    expires_at = doc.get("expires_at")
    if expires_at and expires_at.replace(tzinfo=timezone.utc) <= datetime.now(timezone.utc):
        # Brief negative cache; Mongo's TTL sweeper will delete the doc shortly.
        if r is not None:
            await r.setex(f"link:{short_code}", NEG_CACHE_TTL, _EXPIRED_MARKER)
        return ("expired", None)

    long_url = doc["long_url"]
    if r is not None:
        if expires_at is not None:
            remaining = int(
                (expires_at.replace(tzinfo=timezone.utc) - datetime.now(timezone.utc)).total_seconds()
            )
            ttl = max(1, min(CACHE_TTL, remaining))
        else:
            ttl = CACHE_TTL
        await r.setex(f"link:{short_code}", ttl, long_url)
    return ("ok", long_url)

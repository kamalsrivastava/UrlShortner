from datetime import datetime, timezone
from urllib.parse import urlparse

from fastapi import HTTPException, status

from .db import get_db

# Seed list — production would integrate with Google Safe Browsing or similar.
DEFAULT_BLOCKED = {
    "malware-test.com",
    "phishing-test.com",
    "evil.example",
}

# Disallow shortening URLs that point back at us, otherwise infinite redirects.
SELF_HOSTS = {"localhost", "127.0.0.1"}


async def seed_blocklist():
    db = get_db()
    for d in DEFAULT_BLOCKED:
        await db.blocked_domains.update_one(
            {"_id": d},
            {"$setOnInsert": {"reason": "seed", "added_at": datetime.now(timezone.utc)}},
            upsert=True,
        )


async def assert_url_safe(url: str, app_host: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only http(s) URLs are supported.",
        )
    host = (parsed.hostname or "").lower()
    if not host:
        raise HTTPException(status_code=400, detail="URL must have a host.")

    if host == app_host.lower() or host in SELF_HOSTS:
        raise HTTPException(status_code=400, detail="Cannot shorten URLs pointing to this service.")

    db = get_db()
    # Block exact host or any parent domain (e.g. "evil.example" blocks "a.b.evil.example")
    parts = host.split(".")
    candidates = [".".join(parts[i:]) for i in range(len(parts))]
    hit = await db.blocked_domains.find_one({"_id": {"$in": candidates}})
    if hit:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Destination domain is blocked: {hit['_id']}",
        )

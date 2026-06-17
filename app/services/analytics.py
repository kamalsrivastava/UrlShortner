import logging
from datetime import datetime, timezone
from typing import Optional

from ..db import get_db

log = logging.getLogger(__name__)


async def record_click(
    short_code: str,
    ip: Optional[str],
    user_agent: Optional[str],
    referer: Optional[str],
) -> None:
    """Fire-and-forget click recorder.

    Called from a FastAPI BackgroundTask after the redirect response is queued,
    so it never blocks the redirect path. Errors here must not propagate.
    """
    try:
        db = get_db()
        now = datetime.now(timezone.utc)
        await db.clicks.insert_one(
            {
                "short_code": short_code,
                "ts": now,
                "ip": ip,
                "user_agent": user_agent,
                "referer": referer,
            }
        )
        await db.links.update_one({"_id": short_code}, {"$inc": {"click_count": 1}})
    except Exception:
        log.exception("Failed to record click for %s", short_code)


async def stats(short_code: str, recent_limit: int = 20) -> dict:
    db = get_db()
    link = await db.links.find_one({"_id": short_code}, {"click_count": 1})
    if not link:
        return None  # type: ignore

    cursor = db.clicks.find({"short_code": short_code}).sort("ts", -1).limit(recent_limit)
    last_clicks = [
        {
            "ts": d["ts"],
            "ip": d.get("ip"),
            "user_agent": d.get("user_agent"),
            "referer": d.get("referer"),
        }
        async for d in cursor
    ]

    pipeline = [
        {"$match": {"short_code": short_code}},
        {"$group": {
            "_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$ts"}},
            "count": {"$sum": 1},
        }},
        {"$sort": {"_id": -1}},
        {"$limit": 30},
    ]
    by_day = [{"day": d["_id"], "count": d["count"]} async for d in db.clicks.aggregate(pipeline)]

    return {
        "short_code": short_code,
        "click_count": link.get("click_count", 0),
        "last_clicks": last_clicks,
        "by_day": by_day,
    }

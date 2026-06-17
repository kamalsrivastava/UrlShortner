import logging
from typing import Optional

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, DESCENDING
from redis.asyncio import Redis, from_url as redis_from_url

from .config import settings

log = logging.getLogger(__name__)


class _State:
    mongo_client: Optional[AsyncIOMotorClient] = None
    db: Optional[AsyncIOMotorDatabase] = None
    redis: Optional[Redis] = None


state = _State()


async def connect():
    state.mongo_client = AsyncIOMotorClient(settings.mongo_url)
    state.db = state.mongo_client[settings.mongo_db]
    await _ensure_indexes(state.db)

    try:
        state.redis = redis_from_url(settings.redis_url, decode_responses=True)
        await state.redis.ping()
    except Exception as e:
        log.warning("Redis unavailable, running without cache: %s", e)
        state.redis = None


async def disconnect():
    if state.mongo_client:
        state.mongo_client.close()
    if state.redis:
        await state.redis.aclose()


async def _ensure_indexes(db: AsyncIOMotorDatabase):
    # links: _id is the short_code, so primary lookup is already O(1)
    await db.links.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    # TTL index — Mongo will auto-delete expired links
    await db.links.create_index("expires_at", expireAfterSeconds=0)

    await db.users.create_index("email", unique=True)

    await db.clicks.create_index([("short_code", ASCENDING), ("ts", DESCENDING)])

    # blocked_domains uses the domain string as _id, so no extra index needed.


def get_db() -> AsyncIOMotorDatabase:
    assert state.db is not None, "DB not initialized"
    return state.db


def get_redis() -> Optional[Redis]:
    return state.redis

from typing import List

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ..auth import current_user_required
from ..db import get_db, get_redis
from ..models import LinkResponse, StatsResponse
from ..services.analytics import stats as compute_stats
from ..services.write import _to_response

router = APIRouter(prefix="/api/links", tags=["links"])


_OWNED_RESPONSES = {
    401: {"description": "Missing or invalid token."},
    403: {"description": "You are not the owner of this link."},
    404: {"description": "Link not found."},
}


@router.get(
    "",
    response_model=List[LinkResponse],
    responses={
        200: {"description": "List of links you own (newest first)."},
        401: {"description": "Missing or invalid token."},
    },
)
async def list_my_links(
    user: dict = Depends(current_user_required),
    limit: int = Query(default=50, ge=1, le=200),
    skip: int = Query(default=0, ge=0),
):
    db = get_db()
    cursor = (
        db.links.find({"user_id": str(user["_id"])})
        .sort("created_at", -1)
        .skip(skip)
        .limit(limit)
    )
    return [_to_response(d) async for d in cursor]


async def _load_owned(short_code: str, user: dict, projection: dict = None) -> dict:
    db = get_db()
    doc = await db.links.find_one({"_id": short_code}, projection)
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found.")
    if doc.get("user_id") != str(user["_id"]):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not your link.")
    return doc


@router.get("/{short_code}", response_model=LinkResponse, responses=_OWNED_RESPONSES)
async def get_link(short_code: str, user: dict = Depends(current_user_required)):
    return _to_response(await _load_owned(short_code, user))


@router.get("/{short_code}/stats", response_model=StatsResponse, responses=_OWNED_RESPONSES)
async def link_stats(short_code: str, user: dict = Depends(current_user_required)):
    await _load_owned(short_code, user, projection={"user_id": 1})
    return StatsResponse(**(await compute_stats(short_code)))


@router.delete(
    "/{short_code}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={
        204: {"description": "Link deleted."},
        **_OWNED_RESPONSES,
    },
)
async def delete_link(short_code: str, user: dict = Depends(current_user_required)):
    await _load_owned(short_code, user, projection={"user_id": 1})
    db = get_db()
    await db.links.delete_one({"_id": short_code})
    r = get_redis()
    if r is not None:
        await r.delete(f"link:{short_code}")

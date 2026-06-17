from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, status

from ..auth import current_user_optional
from ..models import BulkResponse, BulkResultItem, LinkResponse, ShortenBulkRequest, ShortenRequest
from ..rate_limit import limit_create
from ..services.write import create_link

router = APIRouter(prefix="/api", tags=["shorten"])


@router.post(
    "/shorten",
    response_model=LinkResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "Short link created."},
        400: {"description": "Invalid URL (blocked domain, self-target, or expiry in past)."},
        409: {"description": "Custom alias already taken."},
        422: {"description": "Validation error."},
        429: {"description": "Rate limit exceeded."},
    },
)
async def shorten(
    req: ShortenRequest,
    request: Request,
    user: Optional[dict] = Depends(current_user_optional),
):
    await limit_create(request, user)
    return await create_link(req, user)


@router.post(
    "/shorten/bulk",
    response_model=BulkResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "Bulk processed; per-item success/error in `results`."},
        422: {"description": "Validation error (empty list or > 100 items)."},
        429: {"description": "Rate limit exceeded."},
    },
)
async def shorten_bulk(
    req: ShortenBulkRequest,
    request: Request,
    user: Optional[dict] = Depends(current_user_optional),
):
    await limit_create(request, user)

    results = []
    for i, item in enumerate(req.items):
        try:
            link = await create_link(item, user)
            results.append(BulkResultItem(index=i, success=True, link=link))
        except HTTPException as e:
            results.append(BulkResultItem(index=i, success=False, error=str(e.detail)))
        except Exception as e:
            results.append(BulkResultItem(index=i, success=False, error=f"unexpected: {e}"))
    return BulkResponse(results=results)

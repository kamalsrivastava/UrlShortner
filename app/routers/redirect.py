from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, status
from fastapi.responses import RedirectResponse

from ..rate_limit import limit_redirect
from ..services.analytics import record_click
from ..services.read import resolve

router = APIRouter(tags=["redirect"])

_RESERVED = {"api", "auth", "docs", "redoc", "openapi.json", "health", "favicon.ico"}


@router.api_route(
    "/{short_code}",
    methods=["GET", "HEAD"],
    responses={
        302: {"description": "Redirect to destination URL."},
        404: {"description": "Short link not found."},
        410: {"description": "Short link has expired."},
        429: {"description": "Rate limit exceeded."},
    },
)
async def redirect(short_code: str, request: Request, background: BackgroundTasks):
    if short_code in _RESERVED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    await limit_redirect(request)

    result, long_url = await resolve(short_code)
    if result == "missing":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Short link not found.")
    if result == "expired":
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="Short link has expired.")

    fwd = request.headers.get("x-forwarded-for")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else None)
    background.add_task(
        record_click,
        short_code=short_code,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
        referer=request.headers.get("referer"),
    )

    # 302 (not 301) so analytics aren't poisoned by browser-cached redirects.
    return RedirectResponse(url=long_url, status_code=status.HTTP_302_FOUND)

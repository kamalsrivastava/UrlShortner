from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pymongo.errors import DuplicateKeyError

from ..auth import create_token, current_user_required, hash_password, verify_password
from ..db import get_db
from ..models import LoginRequest, RegisterRequest, TokenResponse, UserPublic

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "Account created; access token returned."},
        409: {"description": "Email already registered."},
        422: {"description": "Validation error (bad email or weak password)."},
    },
)
async def register(req: RegisterRequest):
    db = get_db()
    doc = {
        "email": req.email.lower(),
        "password_hash": hash_password(req.password),
        "created_at": datetime.now(timezone.utc),
    }
    try:
        result = await db.users.insert_one(doc)
    except DuplicateKeyError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email already registered.",
        )
    return TokenResponse(access_token=create_token(str(result.inserted_id)))


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={
        200: {"description": "Authenticated; access token returned."},
        401: {"description": "Invalid email or password."},
        422: {"description": "Validation error."},
    },
)
async def login(req: LoginRequest):
    db = get_db()
    user = await db.users.find_one({"email": req.email.lower()})
    if not user or not verify_password(req.password, user["password_hash"]):
        # Same response for unknown email vs bad password — don't leak which.
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
        )
    return TokenResponse(access_token=create_token(str(user["_id"])))


@router.get(
    "/me",
    response_model=UserPublic,
    responses={
        200: {"description": "Current user profile."},
        401: {"description": "Missing or invalid token."},
    },
)
async def me(user: dict = Depends(current_user_required)):
    return UserPublic(id=str(user["_id"]), email=user["email"], created_at=user["created_at"])

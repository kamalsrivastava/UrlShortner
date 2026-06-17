from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserPublic(BaseModel):
    id: str
    email: EmailStr
    created_at: datetime


class ShortenRequest(BaseModel):
    long_url: HttpUrl
    custom_alias: Optional[str] = Field(default=None, min_length=3, max_length=32)
    expires_at: Optional[datetime] = None

    @field_validator("custom_alias")
    @classmethod
    def _alias_charset(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not all(c.isalnum() or c in "-_" for c in v):
            raise ValueError("custom_alias may only contain letters, digits, '-', '_'")
        return v


class ShortenBulkRequest(BaseModel):
    items: List[ShortenRequest] = Field(min_length=1, max_length=100)


class LinkResponse(BaseModel):
    short_code: str
    short_url: str
    long_url: str
    custom: bool
    created_at: datetime
    expires_at: Optional[datetime]
    click_count: int


class BulkResultItem(BaseModel):
    index: int
    success: bool
    link: Optional[LinkResponse] = None
    error: Optional[str] = None


class BulkResponse(BaseModel):
    results: List[BulkResultItem]


class StatsResponse(BaseModel):
    short_code: str
    click_count: int
    last_clicks: List[dict]
    by_day: List[dict]

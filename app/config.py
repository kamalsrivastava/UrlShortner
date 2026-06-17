from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_base_url: str = "http://localhost:8000"
    jwt_secret: str = "dev-only-secret"
    jwt_expires_minutes: int = 1440
    jwt_algorithm: str = "HS256"

    mongo_url: str = "mongodb://localhost:27017"
    mongo_db: str = "url_shortener"

    redis_url: str = "redis://localhost:6379/0"

    rate_limit_anon_per_min: int = 20
    rate_limit_user_per_min: int = 120
    rate_limit_redirect_per_min: int = 600

    short_code_min_len: int = 6
    # 62**6 = 56,800,235,584 — starting here ensures all counter-based codes are ≥6 chars
    counter_start: int = 56_800_235_584


settings = Settings()

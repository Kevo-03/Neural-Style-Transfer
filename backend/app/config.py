from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    secret_key: str
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 30

    env_name: str = "development"
    cookie_domain: str | None = None
    cookie_secure: bool = True

    redis_url: str
    frontend_url: str

    # ── Local file storage ────────────────────────────────────────────────
    # Directory where uploads and generated results are written. The API and
    # the Celery worker must both see the same directory (shared volume /
    # same machine).
    storage_dir: str = "media"
    # Public base URL of this API, used to build absolute file links
    # (e.g. https://api.example.com). If unset, it is derived from the
    # incoming request.
    public_api_url: str | None = None
    # Lifetime of signed file URLs handed to the frontend.
    file_url_expire_seconds: int = 3600
    # Anonymous ("try it") uploads/results are purged after this many hours.
    public_file_ttl_hours: int = 24

    postgres_user: str
    postgres_password: str
    postgres_db: str
    database_url: str

    # extra="ignore" so leftover variables in an old .env (e.g. DO_SPACE_*)
    # don't prevent startup.
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()

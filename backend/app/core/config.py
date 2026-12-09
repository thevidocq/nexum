"""Application settings, read from environment variables (prefix NEXUM_)."""

from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Built-in secret for local development only: refused outside NEXUM_ENV=development/test.
DEV_SECRET_KEY = "dev-only-change-me-dev-only"  # noqa: S105 - refused in production
PLACEHOLDER = "CHANGE_ME"
NON_PRODUCTION_ENVS = {"development", "test"}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="NEXUM_", env_file=".env", extra="ignore")

    # "production" refuses placeholder secrets at startup; "development" and "test" allow them.
    env: str = "production"
    version: str = "0.3.0-alpha.13"  # also in backend/pyproject.toml and frontend/package.json (tests/test_version.py)
    service: str = "api"

    # The API connects as the application role (row-level security applies to it).
    database_url: str = "postgresql+psycopg://nexum_app:nexum_app@localhost:5432/nexum"
    # Migrations run as the owner role.
    migration_database_url: str = "postgresql+psycopg://nexum:nexum@localhost:5432/nexum"
    # Name of the application role, granted privileges by the migrations.
    app_db_role: str = "nexum_app"
    db_pool_size: int = 10
    db_max_overflow: int = 5
    # A statement waits at most this long for a lock, then fails, instead of holding a connection.
    db_lock_timeout: str = "10s"
    db_statement_timeout: str = "30s"

    redis_url: str = "redis://localhost:6379/0"

    # Source simulator (development and demo, docs/SIMULATOR.md). Off: simulated connectors do not run,
    # `sim load` refuses, and no connector can read anything but its vendor's official endpoints.
    simulator_enabled: bool = False
    simulator_url: str = "http://simulator:8090"

    # Signs MFA challenges and derives the key that encrypts stored secrets. Long and random in production.
    secret_key: str = Field(default=DEV_SECRET_KEY, min_length=24)
    # Previous secret keys (comma separated): stored secrets encrypted with them still decrypt.
    secret_key_previous: str = ""

    session_cookie_name: str = "nexum_session"
    session_ttl_hours: int = 12
    cookie_secure: bool = True
    mfa_challenge_ttl_seconds: int = 300
    totp_issuer: str = "Nexum"

    # Requests per minute per client IP to endpoints usable without a session. 0 turns the limit off.
    auth_rate_per_minute: int = 30
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    invitation_ttl_hours: int = 72
    password_reset_ttl_minutes: int = 60

    # Public base URL, used to build invitation and reset links.
    public_url: str = "http://localhost:8080"

    log_level: str = "info"
    api_docs: bool = False

    @model_validator(mode="after")
    def _refuse_placeholders(self) -> "Settings":
        if self.env not in NON_PRODUCTION_ENVS:
            if self.secret_key == DEV_SECRET_KEY or PLACEHOLDER in self.secret_key:
                raise ValueError("NEXUM_SECRET_KEY must be set to a long random value in production")
            for url in (self.database_url, self.migration_database_url):
                if PLACEHOLDER in url:
                    raise ValueError("Database passwords still contain CHANGE_ME: set them in .env")
        return self

    @property
    def is_production(self) -> bool:
        return self.env not in NON_PRODUCTION_ENVS


@lru_cache
def get_settings() -> Settings:
    return Settings()

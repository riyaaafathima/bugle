from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables and `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Bugle"
    app_env: str = "development"
    debug: bool = False
    database_url: str = "postgresql+psycopg://bugle:bugle@localhost:5432/bugle"
    frontend_origin: str = "http://127.0.0.1:5173"
    clone_timeout_seconds: int = 120
    clone_max_bytes: int = 524_288_000
    clone_workspace_root: Path | None = None
    celery_broker_url: str = "redis://localhost:6379/0"
    republish_batch_size: int = Field(default=50, ge=1)
    republish_grace_period_seconds: int = Field(default=60, ge=0)
    republish_dispatch_cooldown_seconds: int = Field(default=300, ge=1)
    # Conservative provisional default: clone is capped at 120s, Redis visibility
    # is 3600s, and later stages have no measured healthy duration yet. 30 minutes
    # sits above the Git budget and below visibility, so a crashed worker is
    # failed without treating a still-heartbeating long stage as lost. Lower it
    # only after healthy stage durations are measured.
    stale_running_threshold_seconds: int = Field(default=1800, ge=1)
    stale_running_recovery_batch_size: int = Field(default=50, ge=1)


@lru_cache
def get_settings() -> Settings:
    return Settings()

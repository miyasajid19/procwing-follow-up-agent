"""Central application settings loaded from environment and backend .env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Single source of truth for database, model, and worker configuration."""

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str | None = None

    openai_base_url: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    openai_model_name: str | None = None
    llm_timeout_seconds: int = Field(default=45, gt=0)

    # Production-safe fallback; backend/.env overrides this for local simulation.
    followup_simulated_day_seconds: int = Field(default=86400, gt=0)
    followup_worker_interval_seconds: int = Field(default=15, gt=0)
    decision_maker_batch_size: int = Field(default=100, gt=0)
    decision_maker_worker_interval_seconds: int = Field(default=15, gt=0)
    auto_workers_enabled: bool = True

    @property
    def resolved_openai_model(self) -> str | None:
        """Support both historical model variable names."""
        return self.openai_model or self.openai_model_name

    def require_database_url(self) -> str:
        """Return the configured database URL or raise a safe configuration error."""
        if not self.database_url:
            raise RuntimeError("DATABASE_URL is not set")
        return self.database_url

    def require_llm_settings(self) -> tuple[str, str, str]:
        """Return model endpoint credentials without ever logging their values."""
        missing = []
        if not self.openai_base_url:
            missing.append("OPENAI_BASE_URL")
        if not self.openai_api_key:
            missing.append("OPENAI_API_KEY")
        if not self.resolved_openai_model:
            missing.append("OPENAI_MODEL or OPENAI_MODEL_NAME")
        if missing:
            raise RuntimeError(
                "Missing LLM environment variable(s): " + ", ".join(missing)
            )
        return (
            self.openai_base_url.rstrip("/"),
            self.openai_api_key,
            self.resolved_openai_model,
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide cached settings instance."""
    return Settings()

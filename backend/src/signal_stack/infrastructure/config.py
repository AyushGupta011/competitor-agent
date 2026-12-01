from __future__ import annotations

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+asyncpg://signalstack:signalstack@localhost:5432/signalstack"
    sync_database_url: str = "postgresql+psycopg://signalstack:signalstack@localhost:5432/signalstack"

    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    openrouter_site_url: str = "http://localhost:3000"
    openrouter_app_name: str = "signal-stack"

    llm_config_path: str = str(Path(__file__).resolve().parents[3] / "config" / "llm_chains.yaml")
    llm_cache_enabled: bool = True
    llm_cache_ttl_seconds: int = 86400

    cron_secret: str = "dev-cron-secret-change-me"
    enable_local_scheduler: bool = True


def get_settings() -> Settings:
    return Settings()

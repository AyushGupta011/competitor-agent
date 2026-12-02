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
    openrouter_site_url: str = ""
    openrouter_app_name: str = "signal-stack"
    frontend_url: str = ""
    cors_origins: str = ""
    cors_origin_regex: str = ""

    llm_config_path: str = str(Path(__file__).resolve().parents[3] / "config" / "llm_chains.yaml")
    llm_cache_enabled: bool = True
    llm_cache_ttl_seconds: int = 86400

    cron_secret: str = "dev-cron-secret-change-me"
    enable_local_scheduler: bool = True

    def get_cors_origins(self) -> list[str]:
        """Return allowed CORS origins from env config plus local development defaults."""
        candidates = [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            *(o.strip() for o in self.cors_origins.split(",") if o.strip()),
            self.frontend_url.strip(),
        ]
        seen: set[str] = set()
        origins: list[str] = []
        for item in candidates:
            normalized = item.rstrip("/")
            if normalized and normalized not in seen:
                seen.add(normalized)
                origins.append(normalized)
        return origins


def get_settings() -> Settings:
    return Settings()

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


ROOT_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    app_name: str = "Motora API"
    app_version: str = "1.0.0"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4.1-mini"
    supabase_url: str | None = None
    supabase_service_role_key: str | None = None
    allowed_origins: str = "http://localhost:5173"
    use_local_data: bool = False
    local_data_path: Path = Field(
        default=ROOT_DIR / "backend" / "data" / "seed_cars.json"
    )

    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]

    @property
    def has_supabase(self) -> bool:
        return bool(self.supabase_url and self.supabase_service_role_key)

    @property
    def has_openai(self) -> bool:
        return bool(self.openai_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()

"""Application configuration loaded from environment / .env file."""
from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DB_URL = "postgresql+psycopg2://fba_app:CHANGEME@localhost:5432/fba_intelligence"


class Settings(BaseSettings):
    """Top-level settings container. Use get_settings() for the shared singleton."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = _DEFAULT_DB_URL
    keepa_api_key: str = ""
    keepa_live_mode: bool = False
    keepa_token_budget: int = 0
    keepa_plan_rate: int = 20
    keepa_domain: int = 1
    store_raw_payloads: bool = False
    raw_payload_retention_days: int = 90
    default_currency: str = "USD"
    default_marketplace: str = "amazon.com"
    log_level: str = "INFO"
    app_env: str = "development"
    streamlit_server_address: str = "127.0.0.1"
    streamlit_server_port: int = 8501

    @field_validator("keepa_api_key", mode="before")
    @classmethod
    def _reject_placeholder(cls, v: str) -> str:
        if v == "YOUR_KEEPA_API_KEY_HERE":
            return ""
        return v or ""

    @field_validator("database_url", mode="before")
    @classmethod
    def _ensure_psycopg2_driver(cls, v: str) -> str:
        """Ensure the DATABASE_URL uses the psycopg2 driver prefix."""
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+psycopg2://", 1)
        return v

    @property
    def keepa_has_credentials(self) -> bool:
        return bool(self.keepa_api_key)

    @property
    def keepa_live_permitted(self) -> bool:
        """Live requests require: explicit flag + budget > 0 + valid key."""
        return self.keepa_live_mode and self.keepa_token_budget > 0 and self.keepa_has_credentials


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the application-wide settings singleton."""
    return Settings()

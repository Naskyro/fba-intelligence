"""Application configuration loaded from environment / .env file."""
from __future__ import annotations

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_DEFAULT_DB_URL = "postgresql+psycopg2://fba_app:CHANGEME@localhost:5432/fba_intelligence"


class Settings(BaseSettings):
    """Top-level settings container. Use get_settings() for the shared singleton."""
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Database
    database_url: str = _DEFAULT_DB_URL

    # Keepa
    keepa_api_key: str = ""
    keepa_live_mode: bool = False
    keepa_token_budget: int = 0
    keepa_plan_rate: int = 20
    keepa_domain: int = 1
    store_raw_payloads: bool = False
    raw_payload_retention_days: int = 90

    # Marketplace defaults
    default_currency: str = "USD"
    default_marketplace: str = "amazon.com"

    # Application
    log_level: str = "INFO"
    app_env: str = "development"
    streamlit_server_address: str = "127.0.0.1"
    streamlit_server_port: int = 8501

    # SP-API credentials (Amazon Selling Partner API)
    sp_api_refresh_token: str = ""
    sp_api_lwa_app_id: str = ""
    sp_api_lwa_client_secret: str = ""
    sp_api_aws_access_key: str = ""
    sp_api_aws_secret_key: str = ""
    sp_api_role_arn: str = ""
    sp_api_seller_id: str = ""
    sp_api_marketplace_id: str = "ATVPDKIKX0DER"  # US default

    # Cash available for inventory and how the buy plan spreads it
    inventory_budget: float = 700.0
    max_sku_share: float = 0.35        # no single product gets more than 35% of the budget
    sales_tax_rate: float = 0.08       # counted in cost of goods
    price_min: float = 20.0            # Amazon Buy Box sell-price band
    price_max: float = 50.0
    # "starter" = looser margins to build the first ~200 sales; "strict" = full thresholds
    scan_mode: str = "starter"
    # SerpApi Google Shopping (real store prices). Free tier ~100 searches/month.
    serpapi_key: str = ""
    serpapi_max_per_scan: int = 10

    # Retail arbitrage
    ra_min_roi_pct: float = 30.0
    ra_min_contribution: float = 2.00
    ra_max_fba_sellers: int = 15
    ra_price_history_days: int = 90
    ra_avoid_amazon_on_listing: bool = True

    # Seller Amp integration
    seller_amp_integration_token: str = ""

    @field_validator("keepa_api_key", mode="before")
    @classmethod
    def _reject_placeholder(cls, v: str) -> str:
        if v == "YOUR_KEEPA_API_KEY_HERE":
            return ""
        return v or ""

    @field_validator("database_url", mode="before")
    @classmethod
    def _ensure_psycopg2_driver(cls, v: str) -> str:
        # Railway provides postgres:// — SQLAlchemy needs postgresql+psycopg2://
        if v.startswith("postgres://"):
            v = "postgresql://" + v[len("postgres://"):]
        if v.startswith("postgresql://"):
            return v.replace("postgresql://", "postgresql+psycopg2://", 1)
        return v

    @property
    def keepa_has_credentials(self) -> bool:
        return bool(self.keepa_api_key)

    @property
    def keepa_live_permitted(self) -> bool:
        return self.keepa_live_mode and self.keepa_token_budget > 0 and self.keepa_has_credentials

    @property
    def sp_api_configured(self) -> bool:
        return all([
            self.sp_api_refresh_token,
            self.sp_api_lwa_app_id,
            self.sp_api_lwa_client_secret,
            self.sp_api_seller_id,
        ])


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the application-wide settings singleton."""
    return Settings()

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    app_name: str = "CardFlow"
    environment: str = "development"
    secret_key: str = "dev-only-change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    card_encryption_key: str = ""
    database_url: str = "postgresql+psycopg2://cardflow:cardflow@localhost:5432/cardflow"
    cors_origins: str = "http://localhost:8000"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    cookie_domain: str | None = None
    payment_provider: str = "internal"
    receipt_hmac_secret: str = "dev-only-receipt-hmac"
    frontend_dir: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.lower() == "production"

    @property
    def resolved_frontend_dir(self) -> Path:
        if self.frontend_dir:
            return Path(self.frontend_dir)
        return Path(__file__).resolve().parents[2]


@lru_cache
def get_settings() -> Settings:
    return Settings()

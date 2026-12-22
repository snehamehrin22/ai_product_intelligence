"""Runtime settings loaded from environment variables (Infisical / Railway)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""
    supabase_service_role_key: str = ""
    service_api_key: str = ""
    mcp_path_token: str = ""
    playwright_timeout_ms: int = 60000


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

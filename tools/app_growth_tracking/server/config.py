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

    openai_api_key: str = ""
    gemini_api_key: str = ""
    google_api_key: str = ""
    default_llm_model: str = ""

    @property
    def effective_gemini_key(self) -> str:
        return (self.gemini_api_key or self.google_api_key or "").strip()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

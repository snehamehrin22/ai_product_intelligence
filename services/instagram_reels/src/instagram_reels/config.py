"""Runtime configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DROPBOX_LOCAL_ROOT = Path(
    "/Users/snehamehrin/Library/CloudStorage/Dropbox-Signaltogrowth/Sneha Mehrin/Instagram Reference"
)


class Settings(BaseSettings):
    """Service configuration.

    All fields default cleanly so tests can instantiate Settings without
    requiring live API keys in the environment.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    apify_api_key: str = ""
    openai_api_key: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    service_api_key: str = ""

    dropbox_mode: Literal["local", "api"] = "local"
    dropbox_local_root: Path = Field(default=DEFAULT_DROPBOX_LOCAL_ROOT)
    dropbox_root_path: str = "/Sneha Mehrin/Instagram Reference"
    dropbox_app_key: str = ""
    dropbox_app_secret: str = ""
    dropbox_refresh_token: str = ""

    min_apify_budget_usd: float = 0.50
    whisper_model: str = "whisper-1"
    vision_model: str = "gpt-4o"
    auto_classify_on_ingest: bool = True

    notion_api_key: str = ""
    notion_reference_database_id: str = "ce3543c8-bf3e-4c49-9c13-ec3d336edb41"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()

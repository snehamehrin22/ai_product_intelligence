"""Runtime configuration loaded from environment variables (Infisical-injected)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DROPBOX_LOCAL_ROOT = Path(
    "/Users/snehamehrin/Library/CloudStorage/Dropbox-Signaltogrowth/Sneha Mehrin/Instagram Reference"
)


class Settings(BaseSettings):
    """Service configuration.

    All fields default cleanly so tests can instantiate Settings without live secrets.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    gemini_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("GEMINI_API", "GEMINI_API_KEY", "gemini_api_key"),
    )
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    service_api_key: str = ""
    app_username: str = ""
    app_password: str = ""
    session_secret: str = ""
    auth_disabled: bool = False

    dropbox_mode: Literal["local", "api"] = "local"
    dropbox_local_root: Path = Field(default=DEFAULT_DROPBOX_LOCAL_ROOT)
    dropbox_root_path: str = "/Sneha Mehrin/Instagram Reference"
    dropbox_app_key: str = ""
    dropbox_app_secret: str = ""
    dropbox_refresh_token: str = ""

    supabase_storage_bucket: str = "taste-studio-media"
    signed_url_ttl_seconds: int = 3600

    gemini_embedding_model: str = "gemini-embedding-2"
    gemini_embedding_dims: int = 1024
    openai_embedding_model: str = "text-embedding-3-small"
    openai_embedding_dims: int = 1536
    openai_vision_model: str = "gpt-4o-mini"
    openai_profile_model: str = "gpt-4o"
    openai_whisper_model: str = "whisper-1"

    session_cookie_name: str = "ts_session"
    session_max_age_seconds: int = 60 * 60 * 24 * 14  # 14 days

    frontend_dist_dir: Path = Field(
        default_factory=lambda: Path(__file__).resolve().parents[2] / "frontend" / "dist"
    )

    @property
    def effective_session_secret(self) -> str:
        return (
            self.session_secret
            or self.service_api_key
            or self.supabase_service_role_key
            or "local-dev-taste-studio-secret"
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()

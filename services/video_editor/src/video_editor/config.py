"""Runtime configuration loaded from environment variables."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DROPBOX_LOCAL_ROOT = Path(
    "/Users/snehamehrin/Library/CloudStorage/Dropbox-Signaltogrowth/Sneha Mehrin"
)
DEFAULT_WORK_DIR = Path("/tmp/video_editor_work")
DEFAULT_REMOTION_DIR = Path(__file__).resolve().parents[2] / "renderer"


class Settings(BaseSettings):
    """Service configuration.

    All fields default cleanly so tests can instantiate Settings without
    requiring live API keys in the environment.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str = ""
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    service_api_key: str = ""

    dropbox_mode: Literal["local", "api"] = "local"
    dropbox_local_root: Path = Field(default=DEFAULT_DROPBOX_LOCAL_ROOT)
    dropbox_root_path: str = "/Sneha Mehrin"
    dropbox_app_key: str = ""
    dropbox_app_secret: str = ""
    dropbox_refresh_token: str = ""

    render_backend: Literal["remotion", "ffmpeg"] = "remotion"
    work_dir: Path = Field(default=DEFAULT_WORK_DIR)
    remotion_dir: Path = Field(default=DEFAULT_REMOTION_DIR)

    vision_model: str = "gpt-4o"
    planner_model: str = "gpt-4o"
    whisper_model: str = "whisper-1"
    image_model: str = "gpt-image-2"

    asset_provider: Literal["higgsfield", "openai"] = "higgsfield"
    hf_key: str = ""
    hf_api_key_id: str = ""
    hf_api_key_secret: str = ""
    hf_api_base_url: str = "https://api.higgsfield.ai"
    hf_image_model: str = "higgsfield-ai/soul/v2/standard"
    hf_video_model: str = "kling-video/v2.6/pro/text-to-video"
    hf_audio_model: str = ""

    default_raw_folder: str = "Content Creation/01_Raw"
    default_reference_folder: str = "Content Creation/03_References"
    default_broll_folder: str = "Content Creation/04_My Footage/B-Roll"
    default_sfx_folder: str = "Content Creation/04_My Footage/SFX"
    default_exports_folder: str = "Content Creation/02_Edited"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings."""
    return Settings()

"""Runtime configuration and tiered model resolution."""

from dataclasses import dataclass
from functools import lru_cache
from typing import Optional, Tuple

from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class ModelSpec:
    provider: str  # "gemini" | "openai"
    model: str

    @property
    def label(self) -> str:
        return f"{self.provider}:{self.model}"


@dataclass(frozen=True)
class ResolvedModels:
    cheap: ModelSpec
    embedding: ModelSpec
    frontier: ModelSpec


class Settings(BaseSettings):
    """Service configuration. All fields default cleanly for offline testing."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    supabase_url: str = ""
    supabase_service_role_key: str = ""

    gemini_api_key: str = ""
    google_api_key: str = ""
    openai_api_key: str = ""

    si_cheap_model: str = ""
    si_embedding_model: str = ""
    si_frontier_model: str = ""

    service_api_key: str = ""
    mcp_path_token: str = ""

    @property
    def effective_gemini_key(self) -> str:
        return (self.gemini_api_key or self.google_api_key or "").strip()

    @property
    def effective_openai_key(self) -> str:
        return (self.openai_api_key or "").strip()


def _parse_model_override(raw: str, settings: Settings) -> ModelSpec:
    cleaned = raw.strip()
    if ":" in cleaned:
        provider, model = cleaned.split(":", 1)
        provider = provider.strip().lower()
        model = model.strip()
        if provider not in {"gemini", "openai"}:
            raise ValueError(f"Unsupported model provider {provider!r}; expected 'gemini' or 'openai'")
        if not model:
            raise ValueError(f"Empty model name in override {raw!r}")
        return ModelSpec(provider=provider, model=model)

    lower = cleaned.lower()
    if lower.startswith("gemini") or lower.startswith("models/gemini"):
        return ModelSpec(provider="gemini", model=cleaned)
    if lower.startswith(("gpt-", "o1", "o3", "o4", "text-embedding")):
        return ModelSpec(provider="openai", model=cleaned)

    if settings.effective_gemini_key and not settings.effective_openai_key:
        return ModelSpec(provider="gemini", model=cleaned)
    if settings.effective_openai_key:
        return ModelSpec(provider="openai", model=cleaned)
    raise ValueError(f"Cannot infer provider for model override {raw!r}; use 'gemini:...' or 'openai:...'")


def _require_key(spec: ModelSpec, settings: Settings) -> None:
    if spec.provider == "gemini" and not settings.effective_gemini_key:
        raise RuntimeError(f"Model {spec.label} requires GEMINI_API_KEY or GOOGLE_API_KEY")
    if spec.provider == "openai" and not settings.effective_openai_key:
        raise RuntimeError(f"Model {spec.label} requires OPENAI_API_KEY")


def resolve_model_config(
    settings: Settings,
    cheap_override: Optional[str] = None,
    embedding_override: Optional[str] = None,
    frontier_override: Optional[str] = None,
) -> ResolvedModels:
    """Resolve provider+model for cheap, embedding, and frontier tiers."""
    has_gemini = bool(settings.effective_gemini_key)
    has_openai = bool(settings.effective_openai_key)

    if not has_gemini and not has_openai:
        raise RuntimeError(
            "No LLM API key configured. Set GEMINI_API_KEY (or GOOGLE_API_KEY) and/or OPENAI_API_KEY."
        )

    cheap_raw = cheap_override or settings.si_cheap_model
    if cheap_raw:
        cheap = _parse_model_override(cheap_raw, settings)
    elif has_gemini:
        cheap = ModelSpec(provider="gemini", model="gemini-2.5-flash")
    else:
        cheap = ModelSpec(provider="openai", model="gpt-4.1-mini")

    frontier_raw = frontier_override or settings.si_frontier_model
    if frontier_raw:
        frontier = _parse_model_override(frontier_raw, settings)
    elif has_gemini:
        frontier = ModelSpec(provider="gemini", model="gemini-2.5-pro")
    else:
        frontier = ModelSpec(provider="openai", model="gpt-4.1")

    emb_raw = embedding_override or settings.si_embedding_model
    if emb_raw:
        embedding = _parse_model_override(emb_raw, settings)
    elif has_openai:
        embedding = ModelSpec(provider="openai", model="text-embedding-3-small")
    else:
        embedding = ModelSpec(provider="gemini", model="gemini-embedding-001")

    for spec in (cheap, embedding, frontier):
        _require_key(spec, settings)

    return ResolvedModels(cheap=cheap, embedding=embedding, frontier=frontier)


def available_providers(settings: Settings) -> Tuple[str, ...]:
    providers = []
    if settings.effective_gemini_key:
        providers.append("gemini")
    if settings.effective_openai_key:
        providers.append("openai")
    return tuple(providers)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()

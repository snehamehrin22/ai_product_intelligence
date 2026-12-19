"""Provider-agnostic LLM & embedding clients with validation retry loops."""

import json
import re
import time
from typing import Callable, List, Optional, Protocol, Sequence, Tuple, Type, TypeVar

from pydantic import BaseModel, ValidationError

from .config import ModelSpec, ResolvedModels, Settings, resolve_model_config

T = TypeVar("T", bound=BaseModel)

_CODE_FENCE_RE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)


class JSONLLMClient(Protocol):
    """Protocol for structured JSON completion with optional post-validation."""

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T: ...

    def complete_text(
        self,
        system_prompt: str,
        user_prompt: str,
    ) -> str: ...


class EmbeddingClient(Protocol):
    """Protocol for batched text embedding generation."""

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]: ...


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    match = _CODE_FENCE_RE.match(text)
    if match:
        return match.group(1).strip()
    return text


def _is_transient_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        token in msg
        for token in (
            "429",
            "rate limit",
            "quota",
            "resource_exhausted",
            "500",
            "502",
            "503",
            "504",
            "unavailable",
            "timeout",
            "timed out",
            "connection reset",
        )
    )


def _call_with_retry(fn: Callable[[], str], max_attempts: int = 4) -> str:
    for attempt in range(1, max_attempts + 1):
        try:
            return fn()
        except Exception as exc:
            if attempt >= max_attempts or not _is_transient_error(exc):
                raise
            time.sleep(min(12.0, 1.5 * (2 ** (attempt - 1))))
    raise RuntimeError("Unreachable retry loop exit")


def _parse_and_validate(
    raw_text: str,
    response_model: Type[T],
    validator: Optional[Callable[[T], None]] = None,
) -> T:
    cleaned = _strip_json_fences(raw_text)
    parsed = response_model.model_validate_json(cleaned)
    if validator is not None:
        validator(parsed)
    return parsed


class GeminiJSONClient:
    """Google GenAI (Gemini) implementation of JSONLLMClient."""

    def __init__(self, api_key: str, model: str, max_validation_retries: int = 3) -> None:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is required for GeminiJSONClient")
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._max_validation_retries = max_validation_retries

    def _invoke(self, system_prompt: str, user_prompt: str, json_mode: bool) -> str:
        from google.genai import types

        cfg_kwargs = {
            "system_instruction": system_prompt,
            "temperature": 0.2 if json_mode else 0.3,
        }
        if json_mode:
            cfg_kwargs["response_mime_type"] = "application/json"

        def _do() -> str:
            resp = self._client.models.generate_content(
                model=self.model,
                contents=user_prompt,
                config=types.GenerateContentConfig(**cfg_kwargs),
            )
            return resp.text or ""

        return _call_with_retry(_do)

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T:
        prompt = user_prompt
        last_error: Optional[Exception] = None
        for attempt in range(1, self._max_validation_retries + 1):
            raw = self._invoke(system_prompt, prompt, json_mode=True)
            try:
                return _parse_and_validate(raw, response_model, validator)
            except (ValidationError, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= self._max_validation_retries:
                    break
                prompt = (
                    f"{user_prompt}\n\n"
                    f"PREVIOUS ATTEMPT FAILED VALIDATION:\n{exc}\n"
                    "Fix every issue above and return ONLY the corrected valid JSON object."
                )
        raise ValueError(
            f"Gemini ({self.model}) failed validation after {self._max_validation_retries} attempts: {last_error}"
        )

    def complete_text(self, system_prompt: str, user_prompt: str) -> str:
        return self._invoke(system_prompt, user_prompt, json_mode=False).strip()


class OpenAIJSONClient:
    """OpenAI Chat Completions implementation of JSONLLMClient."""

    def __init__(self, api_key: str, model: str, max_validation_retries: int = 3) -> None:
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIJSONClient")
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)
        self.model = model
        self._max_validation_retries = max_validation_retries

    def _invoke(self, system_prompt: str, user_prompt: str, json_mode: bool) -> str:
        kwargs = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if not self.model.startswith(("o1", "o3", "o4")):
            kwargs["temperature"] = 0.2 if json_mode else 0.3
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        def _do() -> str:
            resp = self._client.chat.completions.create(**kwargs)
            return resp.choices[0].message.content or ""

        return _call_with_retry(_do)

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T:
        prompt = user_prompt
        last_error: Optional[Exception] = None
        for attempt in range(1, self._max_validation_retries + 1):
            raw = self._invoke(system_prompt, prompt, json_mode=True)
            try:
                return _parse_and_validate(raw, response_model, validator)
            except (ValidationError, ValueError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= self._max_validation_retries:
                    break
                prompt = (
                    f"{user_prompt}\n\n"
                    f"PREVIOUS ATTEMPT FAILED VALIDATION:\n{exc}\n"
                    "Fix every issue above and return ONLY the corrected valid JSON object."
                )
        raise ValueError(
            f"OpenAI ({self.model}) failed validation after {self._max_validation_retries} attempts: {last_error}"
        )

    def complete_text(self, system_prompt: str, user_prompt: str) -> str:
        return self._invoke(system_prompt, user_prompt, json_mode=False).strip()


class OpenAIEmbeddingClient:
    """OpenAI batched embedding client."""

    def __init__(self, api_key: str, model: str = "text-embedding-3-small", batch_size: int = 100) -> None:
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIEmbeddingClient")
        from openai import OpenAI

        self._client = OpenAI(api_key=api_key)
        self.model = model
        self._batch_size = batch_size

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        if not texts:
            return []
        vectors: List[List[float]] = []
        for i in range(0, len(texts), self._batch_size):
            batch = list(texts[i : i + self._batch_size])

            def _do() -> List[List[float]]:
                resp = self._client.embeddings.create(model=self.model, input=batch)
                ordered = sorted(resp.data, key=lambda d: d.index)
                return [list(d.embedding) for d in ordered]

            for attempt in range(1, 5):
                try:
                    vectors.extend(_do())
                    break
                except Exception as exc:
                    if attempt >= 4 or not _is_transient_error(exc):
                        raise
                    time.sleep(min(12.0, 1.5 * (2 ** (attempt - 1))))
        return vectors


class GeminiEmbeddingClient:
    """Google GenAI (Gemini) batched embedding client."""

    def __init__(self, api_key: str, model: str = "gemini-embedding-001", batch_size: int = 100) -> None:
        if not api_key:
            raise RuntimeError("GEMINI_API_KEY / GOOGLE_API_KEY is required for GeminiEmbeddingClient")
        from google import genai

        self._client = genai.Client(api_key=api_key)
        self.model = model
        self._batch_size = batch_size

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        if not texts:
            return []
        vectors: List[List[float]] = []
        for i in range(0, len(texts), self._batch_size):
            batch = list(texts[i : i + self._batch_size])

            def _do() -> List[List[float]]:
                resp = self._client.models.embed_content(model=self.model, contents=batch)
                return [list(e.values) for e in resp.embeddings]

            for attempt in range(1, 5):
                try:
                    vectors.extend(_do())
                    break
                except Exception as exc:
                    if attempt >= 4 or not _is_transient_error(exc):
                        raise
                    time.sleep(min(12.0, 1.5 * (2 ** (attempt - 1))))
        return vectors


def _make_json_client(spec: ModelSpec, settings: Settings) -> JSONLLMClient:
    if spec.provider == "gemini":
        return GeminiJSONClient(api_key=settings.effective_gemini_key, model=spec.model)
    return OpenAIJSONClient(api_key=settings.effective_openai_key, model=spec.model)


def _make_embedding_client(spec: ModelSpec, settings: Settings) -> EmbeddingClient:
    if spec.provider == "gemini":
        return GeminiEmbeddingClient(api_key=settings.effective_gemini_key, model=spec.model)
    return OpenAIEmbeddingClient(api_key=settings.effective_openai_key, model=spec.model)


def build_clients(
    settings: Settings,
    cheap_override: Optional[str] = None,
    embedding_override: Optional[str] = None,
    frontier_override: Optional[str] = None,
) -> Tuple[JSONLLMClient, JSONLLMClient, EmbeddingClient, ResolvedModels]:
    resolved = resolve_model_config(
        settings,
        cheap_override=cheap_override,
        embedding_override=embedding_override,
        frontier_override=frontier_override,
    )
    cheap_client = _make_json_client(resolved.cheap, settings)
    frontier_client = _make_json_client(resolved.frontier, settings)
    embedding_client = _make_embedding_client(resolved.embedding, settings)
    return cheap_client, frontier_client, embedding_client, resolved

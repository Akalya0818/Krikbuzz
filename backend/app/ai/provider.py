from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

import httpx
from pydantic import BaseModel, ValidationError

if TYPE_CHECKING:
    from app.core.config import Settings

logger = logging.getLogger(__name__)


class LLMError(RuntimeError):
    """Base error for all LLM provider failures."""


class LLMTimeoutError(LLMError):
    """Raised when a provider request exceeds its strict timeout."""


class LLMUnavailableError(LLMError):
    """Raised on missing credentials, network errors, or HTTP 429/5xx outages."""


class LLMResponseFormatError(LLMError):
    """Raised when the provider returns malformed or non-object JSON."""


class LLMValidationError(LLMError):
    """Raised when JSON output fails strict Pydantic schema validation."""


@dataclass(frozen=True, slots=True)
class LLMUsage:
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    latency_ms: float


@dataclass(frozen=True, slots=True)
class LLMResult[TModel: BaseModel]:
    parsed: TModel
    provider: str
    model: str
    usage: LLMUsage


class LLMProvider(Protocol):
    name: str
    model: str

    def generate_structured[TModel: BaseModel](
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> LLMResult[TModel]: ...


def _parse_and_validate[TModel: BaseModel](raw_text: str, schema: type[TModel]) -> TModel:
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise LLMResponseFormatError("Empty LLM response payload.")
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise LLMResponseFormatError("Malformed JSON returned by LLM provider.") from exc
    if not isinstance(data, dict):
        raise LLMResponseFormatError("Expected a JSON object from LLM provider.")
    try:
        return schema.model_validate(data)
    except ValidationError as exc:
        raise LLMValidationError("LLM JSON failed schema validation.") from exc


def _retry_sleep(attempt: int) -> None:
    time.sleep(min(0.15 * (2**attempt), 0.6))


class GroqProvider:
    """OpenAI-compatible Groq REST adapter using httpx (no extra SDK dependency)."""

    name = "groq"
    _ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "openai/gpt-oss-20b",
        timeout_seconds: float = 5.0,
        max_retries: int = 1,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.model = model
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._transport = transport

    def generate_structured[TModel: BaseModel](
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> LLMResult[TModel]:
        if not self._api_key:
            raise LLMUnavailableError("Groq API key is not configured.")

        timeout = self._timeout if timeout_seconds is None else timeout_seconds
        retries = self._max_retries if max_retries is None else max(0, max_retries)
        body = {
            "model": self.model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout, transport=self._transport) as client:
                    resp = client.post(self._ENDPOINT, headers=headers, json=body)
                latency_ms = (time.perf_counter() - t0) * 1000.0
            except httpx.TimeoutException as exc:
                last_exc = LLMTimeoutError("Groq request timed out.")
                if attempt < retries:
                    _retry_sleep(attempt)
                    continue
                raise last_exc from exc
            except httpx.HTTPError as exc:
                last_exc = LLMUnavailableError("Groq network request failed.")
                if attempt < retries:
                    _retry_sleep(attempt)
                    continue
                raise last_exc from exc

            if resp.status_code in (429, 500, 502, 503, 504):
                last_exc = LLMUnavailableError(f"Groq returned transient HTTP {resp.status_code}.")
                if attempt < retries:
                    _retry_sleep(attempt)
                    continue
                raise last_exc
            if resp.status_code >= 400:
                raise LLMUnavailableError(f"Groq returned HTTP {resp.status_code}.")

            try:
                payload = resp.json()
                raw_text = payload["choices"][0]["message"]["content"]
                usage_raw = payload.get("usage") or {}
            except Exception as exc:
                raise LLMResponseFormatError("Invalid Groq response envelope.") from exc

            parsed = _parse_and_validate(raw_text, schema)
            usage = LLMUsage(
                prompt_tokens=usage_raw.get("prompt_tokens"),
                completion_tokens=usage_raw.get("completion_tokens"),
                total_tokens=usage_raw.get("total_tokens"),
                latency_ms=round(latency_ms, 2),
            )
            return LLMResult(parsed=parsed, provider=self.name, model=self.model, usage=usage)

        raise last_exc or LLMUnavailableError("Groq request failed.")


class GeminiProvider:
    """Google Gemini REST adapter using httpx with API key passed via header (never URL)."""

    name = "gemini"
    _BASE_URL = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(
        self,
        *,
        api_key: str | None,
        model: str = "gemini-3.5-flash-lite",
        timeout_seconds: float = 5.0,
        max_retries: int = 1,
        thinking_budget: int | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._api_key = api_key.strip() if isinstance(api_key, str) and api_key.strip() else None
        self.model = model
        self._timeout = timeout_seconds
        self._max_retries = max(0, max_retries)
        self._thinking_budget = thinking_budget
        self._transport = transport

    def generate_structured[TModel: BaseModel](
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> LLMResult[TModel]:
        if not self._api_key:
            raise LLMUnavailableError("Gemini API key is not configured.")

        timeout = self._timeout if timeout_seconds is None else timeout_seconds
        retries = self._max_retries if max_retries is None else max(0, max_retries)
        url = f"{self._BASE_URL}/{self.model}:generateContent"
        gen_cfg: dict[str, Any] = {
            "temperature": 0.0,
            "responseMimeType": "application/json",
        }
        if self._thinking_budget is not None:
            gen_cfg["thinkingConfig"] = {"thinkingBudget": self._thinking_budget}

        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_cfg,
        }
        headers = {
            "x-goog-api-key": self._api_key,
            "Content-Type": "application/json",
        }

        last_exc: Exception | None = None
        for attempt in range(retries + 1):
            t0 = time.perf_counter()
            try:
                with httpx.Client(timeout=timeout, transport=self._transport) as client:
                    resp = client.post(url, headers=headers, json=body)
                latency_ms = (time.perf_counter() - t0) * 1000.0
            except httpx.TimeoutException as exc:
                last_exc = LLMTimeoutError("Gemini request timed out.")
                if attempt < retries:
                    _retry_sleep(attempt)
                    continue
                raise last_exc from exc
            except httpx.HTTPError as exc:
                last_exc = LLMUnavailableError("Gemini network request failed.")
                if attempt < retries:
                    _retry_sleep(attempt)
                    continue
                raise last_exc from exc

            if resp.status_code in (429, 500, 502, 503, 504):
                last_exc = LLMUnavailableError(
                    f"Gemini returned transient HTTP {resp.status_code}."
                )
                if attempt < retries:
                    _retry_sleep(attempt)
                    continue
                raise last_exc
            if resp.status_code >= 400:
                raise LLMUnavailableError(f"Gemini returned HTTP {resp.status_code}.")

            try:
                payload = resp.json()
                raw_text = payload["candidates"][0]["content"]["parts"][0]["text"]
                meta = payload.get("usageMetadata") or {}
            except Exception as exc:
                raise LLMResponseFormatError("Invalid Gemini response envelope.") from exc

            parsed = _parse_and_validate(raw_text, schema)
            usage = LLMUsage(
                prompt_tokens=meta.get("promptTokenCount"),
                completion_tokens=meta.get("candidatesTokenCount"),
                total_tokens=meta.get("totalTokenCount"),
                latency_ms=round(latency_ms, 2),
            )
            return LLMResult(parsed=parsed, provider=self.name, model=self.model, usage=usage)

        raise last_exc or LLMUnavailableError("Gemini request failed.")


_FAKE_ABUSIVE_TERMS = (
    "idiot",
    "moron",
    "kill you",
    "shut up",
    "trash",
    "hate you",
    "slur",
    "abuse",
)


class FakeLLMProvider:
    """Deterministic offline provider for tests (FORBIDDEN in production)."""

    name = "fake"

    def __init__(
        self,
        *,
        model: str = "deterministic-fake-v1",
        responder: Callable[[str, str], str] | None = None,
        fault: str | None = None,
    ) -> None:
        self.model = model
        self._responder = responder
        self.fault = fault
        self.call_count = 0

    def generate_structured[TModel: BaseModel](
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        schema: type[TModel],
        timeout_seconds: float | None = None,
        max_retries: int | None = None,
    ) -> LLMResult[TModel]:
        self.call_count += 1
        t0 = time.perf_counter()

        if self.fault == "timeout":
            raise LLMTimeoutError("Simulated fake timeout.")
        if self.fault == "outage":
            raise LLMUnavailableError("Simulated fake outage.")
        if self.fault == "malformed_json":
            return LLMResult(
                parsed=_parse_and_validate("{not valid json", schema),
                provider=self.name,
                model=self.model,
                usage=LLMUsage(10, 0, 10, 0.1),
            )
        if self.fault == "invalid_schema":
            bad = json.dumps({"decision": "approved", "category": "hate_speech", "reason": "bad"})
            return LLMResult(
                parsed=_parse_and_validate(bad, schema),
                provider=self.name,
                model=self.model,
                usage=LLMUsage(10, 5, 15, 0.1),
            )

        if self._responder is not None:
            raw = self._responder(system_prompt, user_prompt)
        else:
            lowered = user_prompt.lower()
            flagged = any(term in lowered for term in _FAKE_ABUSIVE_TERMS)
            if flagged:
                raw = json.dumps(
                    {
                        "decision": "rejected",
                        "category": "harassment",
                        "reason": "Abusive or harassing language detected.",
                    }
                )
            else:
                raw = json.dumps(
                    {
                        "decision": "approved",
                        "category": "clean",
                        "reason": "Safe cricket fan message.",
                    }
                )

        parsed = _parse_and_validate(raw, schema)
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return LLMResult(
            parsed=parsed,
            provider=self.name,
            model=self.model,
            usage=LLMUsage(
                prompt_tokens=20,
                completion_tokens=12,
                total_tokens=32,
                latency_ms=latency_ms,
            ),
        )


def build_llm_provider(settings: Settings) -> LLMProvider:
    if settings.llm_provider == "fake":
        return FakeLLMProvider()
    if settings.llm_provider == "gemini":
        return GeminiProvider(
            api_key=settings.gemini_api_key,
            model=settings.llm_model or "gemini-3.5-flash-lite",
            timeout_seconds=settings.llm_timeout_seconds,
            max_retries=settings.llm_max_retries,
        )
    return GroqProvider(
        api_key=settings.groq_api_key,
        model=settings.llm_model or "openai/gpt-oss-20b",
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )

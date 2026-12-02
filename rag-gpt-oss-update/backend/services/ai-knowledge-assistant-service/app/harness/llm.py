"""The model side: a tiny interface, the Claude implementation and build_llm (which picks the provider).

The OpenAI-compatible client (gpt-oss-20b etc.) lives in openai_compat.py. Only ClaudeClient imports the Anthropic SDK.

No sampling parameters are sent: the current SDK/API does not expose temperature or top_p. Consistent output
comes from the strict system prompt, the JSON schema and the output guard instead.

Reliability: per-call timeout; the SDK retries 429/5xx/overloaded a bounded number of times with backoff; if the
primary model still fails (or is unknown), one attempt with the fallback model; then the caller degrades to an
extractive answer. There is no unbounded retry loop anywhere.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Protocol

log = logging.getLogger(__name__)


class LlmUnavailable(Exception):
    """The model could not produce a usable answer (timeouts, provider errors, refusals, invalid JSON)."""


@dataclass
class LlmResult:
    data: dict[str, Any]
    model: str
    input_tokens: int | None
    output_tokens: int | None
    elapsed_ms: int


class LlmClient(Protocol):
    async def generate(self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]) -> LlmResult: ...


class ClaudeClient:
    def __init__(
        self,
        api_key: str,
        model: str,
        fallback_model: str | None,
        *,
        max_tokens: int,
        timeout_s: float,
        max_retries: int,
        http_client: Any = None,  # tests pass an httpx client with a mock transport
    ) -> None:
        import anthropic

        self._anthropic = anthropic
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=timeout_s, max_retries=max_retries, http_client=http_client
        )
        self.models = [m for m in (model, fallback_model) if m]
        self.max_tokens = max_tokens

    async def generate(self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]) -> LlmResult:
        last_error: Exception | None = None
        for model in self.models:
            started = time.perf_counter()
            try:
                kwargs: dict[str, Any] = {
                    "model": model,
                    "max_tokens": self.max_tokens,
                    "system": system,
                    "messages": messages,
                    # Structured outputs: the reply's text block is JSON matching the schema.
                    "output_config": {"format": {"type": "json_schema", "schema": schema}},
                }
                response = await self._client.messages.create(**kwargs)
            except (self._anthropic.APITimeoutError, self._anthropic.APIConnectionError) as exc:
                last_error = exc
                log.warning("Claude %s unreachable or timed out; trying fallback if configured", model)
                continue
            except self._anthropic.APIStatusError as exc:
                last_error = exc
                if exc.status_code in (404, 429, 500, 502, 503, 529):
                    log.warning("Claude %s returned %s; trying fallback if configured", model, exc.status_code)
                    continue
                raise LlmUnavailable(f"Claude request rejected ({exc.status_code})") from exc
            if response.stop_reason == "refusal":
                raise LlmUnavailable("The model declined to answer")
            text = "".join(getattr(block, "text", "") for block in response.content)
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise LlmUnavailable("The model returned invalid JSON") from exc
            return LlmResult(
                data=data,
                model=response.model,
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                elapsed_ms=int((time.perf_counter() - started) * 1000),
            )
        raise LlmUnavailable("No model available") from last_error


def build_llm(settings: Any) -> LlmClient | None:
    """Pick the model client from RAG_LLM_PROVIDER. None = no model configured: the service then answers in
    extractive mode (relevant passages only, no generation)."""
    provider = (settings.rag_llm_provider or "anthropic").strip().lower()
    common = {
        "max_tokens": settings.rag_llm_max_tokens,
        "timeout_s": settings.rag_llm_timeout_s,
        "max_retries": settings.rag_llm_max_retries,
    }

    if provider in ("openai_compatible", "openai", "gpt-oss"):
        from app.harness.openai_compat import OpenAICompatClient

        base_url = (settings.llm_base_url or "").strip()
        if not base_url:
            log.warning("RAG_LLM_PROVIDER=%s but LLM_BASE_URL is not set: passages-only mode", provider)
            return None
        key = settings.llm_api_key.get_secret_value().strip() if settings.llm_api_key else ""
        if not key and "localhost" not in base_url and "host.docker.internal" not in base_url:
            log.warning("LLM_API_KEY is not set for %s: requests will probably be rejected (401)", base_url)
        log.info("LLM: OpenAI-compatible API at %s, model %s", base_url, settings.rag_llm_model)
        return OpenAICompatClient(
            base_url,
            key or None,
            settings.rag_llm_model,
            settings.rag_llm_fallback_model,
            reasoning_effort=settings.rag_llm_reasoning_effort,
            **common,
        )

    if provider != "anthropic":
        log.warning("Unknown RAG_LLM_PROVIDER %r: passages-only mode", provider)
        return None
    key = settings.anthropic_api_key.get_secret_value() if settings.anthropic_api_key else ""
    if not key.strip():
        log.warning("ANTHROPIC_API_KEY is not set: the assistant will return relevant passages without generation")
        return None
    log.info("LLM: Anthropic Claude, model %s", settings.rag_llm_model)
    return ClaudeClient(key.strip(), settings.rag_llm_model, settings.rag_llm_fallback_model, **common)

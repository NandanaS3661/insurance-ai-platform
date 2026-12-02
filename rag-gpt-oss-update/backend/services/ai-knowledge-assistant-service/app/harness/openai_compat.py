"""OpenAI-compatible chat client — for gpt-oss-20b (or any model) served behind a /chat/completions API.

Works with any provider that speaks the OpenAI Chat Completions format, chosen by LLM_BASE_URL:
  OpenRouter  https://openrouter.ai/api/v1        model "openai/gpt-oss-20b"
  Groq        https://api.groq.com/openai/v1       model "openai/gpt-oss-20b"
  Ollama      http://host.docker.internal:11434/v1 model "gpt-oss:20b"   (local, no key needed)

It implements the same LlmClient interface as ClaudeClient, so the rest of the harness (prompt, guards,
citations, fallbacks) is unchanged.

Structured output: providers differ in what they accept, so the request is tried in up to three shapes and the
next one is used only when the provider rejects the previous one as a bad request (400/422):
  1. response_format json_schema (strict)  + reasoning_effort, if configured
  2. response_format json_object
  3. no response_format (the system prompt still demands JSON; the reply is parsed leniently)
The schema is also written into the system prompt, so every shape asks for exactly the same JSON.
The output guard checks the result afterwards either way.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any

import httpx

from app.harness.llm import LlmResult, LlmUnavailable

log = logging.getLogger(__name__)

_RETRYABLE = {408, 409, 429, 500, 502, 503, 504, 529}
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


def parse_json_reply(text: str) -> dict[str, Any]:
    """Parse a JSON object from the model's text, tolerating ```json fences or a short lead-in sentence."""
    cleaned = _FENCE.sub("", text.strip()).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise LlmUnavailable("The model returned no JSON object") from None
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LlmUnavailable("The model returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise LlmUnavailable("The model returned JSON that is not an object")
    return data


class OpenAICompatClient:
    def __init__(
        self,
        base_url: str,
        api_key: str | None,
        model: str,
        fallback_model: str | None,
        *,
        max_tokens: int,
        timeout_s: float,
        max_retries: int,
        reasoning_effort: str | None = None,
        http_client: httpx.AsyncClient | None = None,  # tests pass a client with a mock transport
    ) -> None:
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.models = [m for m in (model, fallback_model) if m]
        self.max_tokens = max_tokens
        self.max_retries = max(0, max_retries)
        self.reasoning_effort = reasoning_effort or None
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self._http = http_client or httpx.AsyncClient(timeout=timeout_s)
        self._headers = headers

    def _shapes(self, schema: dict[str, Any]) -> list[dict[str, Any]]:
        first: dict[str, Any] = {
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": schema},
            }
        }
        if self.reasoning_effort:
            first["reasoning_effort"] = self.reasoning_effort
        return [first, {"response_format": {"type": "json_object"}}, {}]

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        """POST with a bounded number of retries (backoff 0.5s, 1s, 2s…) for rate limits and server errors."""
        attempt = 0
        while True:
            try:
                response = await self._http.post(self.url, json=payload, headers=self._headers)
            except (httpx.TimeoutException, httpx.TransportError):
                if attempt >= self.max_retries:
                    raise
            else:
                if response.status_code not in _RETRYABLE or attempt >= self.max_retries:
                    return response
            await asyncio.sleep(0.5 * 2**attempt)
            attempt += 1

    async def generate(self, system: str, messages: list[dict[str, Any]], schema: dict[str, Any]) -> LlmResult:
        system_text = (
            f"{system}\n\nReply with ONLY one JSON object (no markdown fences, no other text) that matches this "
            f"JSON schema:\n{json.dumps(schema)}"
        )
        chat = [{"role": "system", "content": system_text}, *messages]
        last_error: Exception | None = None

        for model in self.models:
            for shape in self._shapes(schema):
                payload = {"model": model, "max_tokens": self.max_tokens, "messages": chat, **shape}
                started = time.perf_counter()
                try:
                    response = await self._post(payload)
                except (httpx.TimeoutException, httpx.TransportError) as exc:
                    last_error = exc
                    log.warning("LLM %s unreachable or timed out; trying fallback if configured", model)
                    break  # next model
                status = response.status_code
                if status in (400, 422):
                    log.info("LLM %s rejected request shape %s (%s); trying a simpler one", model, list(shape), status)
                    last_error = LlmUnavailable(f"Bad request ({status}): {response.text[:200]}")
                    continue  # next shape, same model
                if status in (401, 403):
                    raise LlmUnavailable(f"LLM request not authorised ({status}) — check LLM_API_KEY")
                if status == 404 or status in _RETRYABLE:
                    log.warning("LLM %s returned %s; trying fallback if configured", model, status)
                    last_error = LlmUnavailable(f"Provider returned {status}")
                    break  # next model
                if status >= 400:
                    raise LlmUnavailable(f"LLM request rejected ({status})")

                body = response.json()
                choice = (body.get("choices") or [{}])[0]
                message = choice.get("message") or {}
                text = message.get("content") or ""
                if not text.strip():
                    reason = choice.get("finish_reason")
                    if reason == "length":
                        raise LlmUnavailable(
                            "The model used all its tokens before answering — raise RAG_LLM_MAX_TOKENS "
                            "or set RAG_LLM_REASONING_EFFORT=low"
                        )
                    if message.get("refusal"):
                        raise LlmUnavailable("The model declined to answer")
                    raise LlmUnavailable("The model returned an empty reply")
                usage = body.get("usage") or {}
                return LlmResult(
                    data=parse_json_reply(text),
                    model=body.get("model") or model,
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                    elapsed_ms=int((time.perf_counter() - started) * 1000),
                )
        raise LlmUnavailable("No model available") from last_error

"""The OpenAI-compatible client (gpt-oss-20b) against a simulated /chat/completions API (no network)."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.harness.llm import ClaudeClient, LlmUnavailable, build_llm
from app.harness.openai_compat import OpenAICompatClient, parse_json_reply
from app.harness.prompts import ANSWER_SCHEMA

ANSWER = {
    "answer_markdown": "30 days [S1].",
    "cited_sources": ["S1"],
    "insufficient_context": False,
    "needs_human": False,
}


def completion(model: str, content: str | None, finish: str = "stop") -> dict[str, Any]:
    return {
        "id": "chatcmpl-1",
        "model": model,
        "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 150, "completion_tokens": 40},
    }


def client_with(handler: Any, **kwargs: Any) -> tuple[OpenAICompatClient, list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []

    def record(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append({"body": body, "headers": dict(request.headers), "url": str(request.url)})
        return handler(body)

    options: dict[str, Any] = {"max_tokens": 4000, "timeout_s": 5, "max_retries": 0}
    options.update(kwargs)
    llm = OpenAICompatClient(
        "https://llm.example.test/api/v1/",
        "test-key",
        "openai/gpt-oss-20b",
        options.pop("fallback", None),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(record)),
        **options,
    )
    return llm, seen


async def test_request_shape_and_parsing() -> None:
    llm, seen = client_with(
        lambda body: httpx.Response(200, json=completion(body["model"], json.dumps(ANSWER))),
        reasoning_effort="low",
    )
    result = await llm.generate("system rules", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)
    call = seen[0]
    assert call["url"] == "https://llm.example.test/api/v1/chat/completions"
    assert call["headers"]["authorization"] == "Bearer test-key"
    body = call["body"]
    assert body["model"] == "openai/gpt-oss-20b" and body["max_tokens"] == 4000
    assert body["messages"][0]["role"] == "system" and body["messages"][0]["content"].startswith("system rules")
    assert '"answer_markdown"' in body["messages"][0]["content"]  # schema written into the prompt too
    assert body["messages"][1] == {"role": "user", "content": "q"}
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"] == ANSWER_SCHEMA
    assert body["reasoning_effort"] == "low"
    assert result.data == ANSWER and result.model == "openai/gpt-oss-20b"
    assert (result.input_tokens, result.output_tokens) == (150, 40)


async def test_falls_back_to_simpler_request_shapes_on_400() -> None:
    def handler(body: dict[str, Any]) -> httpx.Response:
        if "response_format" in body:
            return httpx.Response(400, json={"error": {"message": "response_format not supported"}})
        return httpx.Response(200, json=completion(body["model"], "```json\n" + json.dumps(ANSWER) + "\n```"))

    llm, seen = client_with(handler)
    result = await llm.generate("s", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)
    assert [c["body"].get("response_format", {}).get("type") for c in seen] == ["json_schema", "json_object", None]
    assert result.data == ANSWER


async def test_uses_fallback_model_on_server_error() -> None:
    def handler(body: dict[str, Any]) -> httpx.Response:
        if body["model"] == "openai/gpt-oss-20b":
            return httpx.Response(503, json={"error": "overloaded"})
        return httpx.Response(200, json=completion(body["model"], json.dumps(ANSWER)))

    llm, seen = client_with(handler, fallback="openai/gpt-oss-120b")
    result = await llm.generate("s", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)
    assert [c["body"]["model"] for c in seen] == ["openai/gpt-oss-20b", "openai/gpt-oss-120b"]
    assert result.model == "openai/gpt-oss-120b"


async def test_bad_key_is_reported_clearly() -> None:
    llm, _ = client_with(lambda body: httpx.Response(401, json={"error": "invalid key"}))
    with pytest.raises(LlmUnavailable, match="LLM_API_KEY"):
        await llm.generate("s", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)


async def test_reasoning_used_all_tokens() -> None:
    llm, _ = client_with(lambda body: httpx.Response(200, json=completion(body["model"], "", finish="length")))
    with pytest.raises(LlmUnavailable, match="RAG_LLM_MAX_TOKENS"):
        await llm.generate("s", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)


def test_lenient_json_parsing() -> None:
    assert parse_json_reply('Here you go: {"a": 1} ') == {"a": 1}
    assert parse_json_reply('```json\n{"a": 2}\n```') == {"a": 2}
    with pytest.raises(LlmUnavailable):
        parse_json_reply("no json here")
    with pytest.raises(LlmUnavailable):
        parse_json_reply("[1, 2]")


def settings(**overrides: Any) -> SimpleNamespace:
    base: dict[str, Any] = {
        "rag_llm_provider": "anthropic",
        "anthropic_api_key": None,
        "llm_api_key": None,
        "llm_base_url": None,
        "rag_llm_model": "m",
        "rag_llm_fallback_model": None,
        "rag_llm_reasoning_effort": None,
        "rag_llm_max_tokens": 1000,
        "rag_llm_timeout_s": 5.0,
        "rag_llm_max_retries": 0,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_build_llm_picks_the_provider() -> None:
    assert build_llm(settings()) is None  # Claude without a key → passages only
    assert isinstance(build_llm(settings(anthropic_api_key=SecretStr("k"))), ClaudeClient)
    assert build_llm(settings(rag_llm_provider="openai_compatible")) is None  # no base URL
    llm = build_llm(
        settings(
            rag_llm_provider="openai_compatible",
            llm_base_url="https://openrouter.ai/api/v1",
            llm_api_key=SecretStr("k"),
            rag_llm_model="openai/gpt-oss-20b",
        )
    )
    assert isinstance(llm, OpenAICompatClient) and llm.url == "https://openrouter.ai/api/v1/chat/completions"
    assert build_llm(settings(rag_llm_provider="something-else")) is None

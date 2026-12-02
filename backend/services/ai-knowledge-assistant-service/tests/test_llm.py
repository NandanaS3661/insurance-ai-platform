"""The Claude client against a simulated Messages API (no network): request shape, parsing, fallback model."""

from __future__ import annotations

import json
from typing import Any

import httpx2 as httpx  # the Anthropic SDK uses httpx2
import pytest

from app.harness.llm import ClaudeClient, LlmUnavailable
from app.harness.prompts import ANSWER_SCHEMA

ANSWER = {
    "answer_markdown": "30 days [S1].",
    "cited_sources": ["S1"],
    "insufficient_context": False,
    "needs_human": False,
}


def message(model: str, text: str, stop: str = "end_turn") -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }


def client_with(handler: Any) -> tuple[ClaudeClient, list[dict[str, Any]]]:
    seen: list[dict[str, Any]] = []

    def record(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append({"body": body, "headers": dict(request.headers)})
        return handler(body)

    http = httpx.AsyncClient(transport=httpx.MockTransport(record))
    llm = ClaudeClient(
        "test-key",
        "claude-sonnet-5-5",
        "claude-haiku-5-5",
        max_tokens=800,
        timeout_s=5,
        max_retries=0,
        http_client=http,
    )
    return llm, seen


async def test_request_uses_structured_output_and_parses_json() -> None:
    llm, seen = client_with(lambda body: httpx.Response(200, json=message(body["model"], json.dumps(ANSWER))))
    result = await llm.generate("system rules", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)
    body = seen[0]["body"]
    assert body["model"] == "claude-sonnet-5-5" and body["max_tokens"] == 800 and body["system"] == "system rules"
    assert body["output_config"] == {"format": {"type": "json_schema", "schema": ANSWER_SCHEMA}}
    assert "tool_choice" not in body and "tools" not in body  # forced tools are rejected by newer models
    headers = {k.lower(): v for k, v in seen[0]["headers"].items()}
    assert "test-key" in (headers.get("x-api-key", "") + headers.get("authorization", ""))  # key sent, never logged
    assert result.data == ANSWER and result.input_tokens == 120 and result.model == "claude-sonnet-5-5"


async def test_overloaded_primary_falls_back_once() -> None:
    def handler(body: dict[str, Any]) -> httpx.Response:
        if body["model"] == "claude-sonnet-5-5":
            return httpx.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}})
        return httpx.Response(200, json=message(body["model"], json.dumps(ANSWER)))

    llm, seen = client_with(handler)
    result = await llm.generate("s", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)
    assert [s["body"]["model"] for s in seen] == ["claude-sonnet-5-5", "claude-haiku-5-5"]
    assert result.model == "claude-haiku-5-5"


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json=message("m", "not json")),
        httpx.Response(200, json=message("m", "", stop="refusal")),
        httpx.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": "bad"}}),
        httpx.Response(503, json={"type": "error", "error": {"type": "api_error", "message": "down"}}),
    ],
)
async def test_unusable_responses_raise_llm_unavailable(response: httpx.Response) -> None:
    llm, _ = client_with(lambda body: response)
    with pytest.raises(LlmUnavailable):
        await llm.generate("s", [{"role": "user", "content": "q"}], ANSWER_SCHEMA)

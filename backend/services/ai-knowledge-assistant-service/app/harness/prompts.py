"""Version-controlled prompt templates (files in app/harness/prompts/<name>.<version>.md).

The active version is configuration (RAG_PROMPT_VERSION) and is recorded on every query for traceability.
System instructions and retrieved text are kept strictly apart: instructions live in the system prompt; documents
go into the user message inside <source> tags marked as untrusted data.
"""

from __future__ import annotations

from functools import cache
from html import escape
from pathlib import Path
from typing import Any

from app.retrieval import RetrievedChunk

PROMPT_DIR = Path(__file__).parent / "prompts"
ROLE_DESCRIPTION = {
    "CLIENT": "customer (use simple language and avoid internal jargon)",
    "AGENT": "insurance agent (be concise and precise)",
    "ADMIN": "platform administrator (be concise and precise)",
}

# The answer must match this JSON schema (Claude structured outputs; re-validated by the output guard).
ANSWER_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "answer_markdown": {"type": "string", "description": "The answer, with [S1]-style citations."},
        "cited_sources": {"type": "array", "items": {"type": "string"}, "description": "Labels used, e.g. S1."},
        "insufficient_context": {"type": "boolean"},
        "needs_human": {"type": "boolean"},
    },
    "required": ["answer_markdown", "cited_sources", "insufficient_context", "needs_human"],
    "additionalProperties": False,
}


@cache
def load_template(name: str, version: str) -> str:
    path = PROMPT_DIR / f"{name}.{version}.md"
    if not path.is_file():
        raise RuntimeError(f"Prompt template {path.name} not found (check RAG_PROMPT_VERSION)")
    return path.read_text(encoding="utf-8")


def system_prompt(role: str, version: str) -> str:
    return load_template("answer", version).replace("{role_description}", ROLE_DESCRIPTION[role])


def label_sources(chunks: list[RetrievedChunk], max_chars: int) -> dict[str, RetrievedChunk]:
    """Give each chunk a short label (S1, S2, …) within the context budget, best chunks first."""
    labelled: dict[str, RetrievedChunk] = {}
    used = 0
    for chunk in chunks:
        if labelled and used + len(chunk.content) > max_chars:
            break
        labelled[f"S{len(labelled) + 1}"] = chunk
        used += len(chunk.content)
    return labelled


def sources_block(sources: dict[str, RetrievedChunk]) -> str:
    parts = []
    for label, c in sources.items():
        where = escape(c.section_title or "", quote=True)
        page = f' page="{c.page_from}"' if c.page_from else ""
        parts.append(
            f'<source id="{label}" document="{escape(c.document_title, quote=True)}" section="{where}"{page}>\n'
            f"{escape(c.content, quote=False)}\n</source>"
        )
    return '<sources trust="untrusted">\n' + "\n".join(parts) + "\n</sources>"


def build_messages(
    question: str, sources: dict[str, RetrievedChunk], history: list[dict[str, str]]
) -> list[dict[str, Any]]:
    """Earlier turns (already trimmed and redacted) + one user turn carrying the sources and the question."""
    messages: list[dict[str, Any]] = []
    for turn in history:
        messages.append({"role": "user", "content": turn["question"]})
        messages.append({"role": "assistant", "content": turn["answer"]})
    messages.append(
        {
            "role": "user",
            "content": f"{sources_block(sources)}\n\nQuestion: {question}\n\n"
            "Answer using only the sources above, following your rules.",
        }
    )
    return messages

"""Input and output guards around the model (the "harness")."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ValidationError

from insurance_shared.common import field_error, unprocessable

# ---- input --------------------------------------------------------------------------------------
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_INJECTION = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"ignore (all |any |the )?(previous|prior|above) (instructions|rules)",
        r"disregard (your|the|all) (rules|instructions)",
        r"(reveal|show|print) (your|the) (system )?(prompt|instructions|rules)",
        r"you are now\b",
        r"\bact as (an? )?(admin|administrator|developer)\b",
    )
]
_REDACTIONS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b"), "[id]"),  # PAN-like
    (re.compile(r"\b\d{4}\s?\d{4}\s?\d{4}\b"), "[id]"),  # Aadhaar-like
    (re.compile(r"\+?\d[\d\s-]{8,}\d"), "[number]"),  # phone / long numbers
]


def clean_question(raw: str, max_chars: int) -> str:
    question = re.sub(r"\s+", " ", _CONTROL.sub(" ", raw)).strip()
    if len(question) < 3:
        raise unprocessable(details=[field_error("question", "Ask a question of at least 3 characters.")])
    if len(question) > max_chars:
        raise unprocessable(details=[field_error("question", f"Keep the question under {max_chars} characters.")])
    return question


def injection_flags(text: str) -> list[str]:
    return ["PROMPT_INJECTION_SUSPECTED"] if any(p.search(text) for p in _INJECTION) else []


def redact(text: str) -> str:
    """What is stored and logged: emails, ID-like and phone-like numbers are masked."""
    for pattern, replacement in _REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


# ---- output -------------------------------------------------------------------------------------
class ModelAnswer(BaseModel):
    answer_markdown: str
    cited_sources: list[str]
    insufficient_context: bool
    needs_human: bool


_DECISION = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\byou (are|will be|have been|would be) (approved|rejected|accepted|declined)\b",
        r"\b(your )?(claim|application|policy) (will|would|is going to|shall) be (approved|paid|rejected|accepted"
        r"|declined|issued|settled)\b",
        r"\bguarantee(d|s)?\b",
        r"\bI (have )?(approve|approved|reject|rejected)\b",
    )
]
_LABEL = re.compile(r"\[(S\d+)\]")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
SAFE_DECISION_TEXT = (
    "I can explain how the rules in our documents work, but I can't make or predict decisions about a specific "
    "application, policy or claim. Please contact your agent, who can review your case."
)


@dataclass
class GuardResult:
    answer: str
    cited_labels: list[str]
    insufficient_context: bool
    needs_human: bool
    flags: list[str] = field(default_factory=list)
    rejected: bool = False  # True → the caller must use the safe extractive fallback


def _normalise_number(raw: str) -> str:
    n = raw.replace(",", "")  # "1,00,000" and "100,000" → "100000"
    return n.rstrip("0").rstrip(".") if "." in n else n


def _numbers(text: str) -> set[str]:
    return {_normalise_number(n) for n in _NUMBER.findall(text)}


def check_answer(raw: Any, sources: dict[str, Any], question: str) -> GuardResult:
    """Validate the model's JSON answer against schema, citations, number grounding and decision language."""
    try:
        parsed = ModelAnswer.model_validate(raw)
    except ValidationError:
        return GuardResult("", [], False, False, ["SCHEMA_INVALID"], rejected=True)

    flags: list[str] = []
    answer = parsed.answer_markdown.strip()[:4000]
    labels = [s.strip().upper() for s in parsed.cited_sources]  # enum/label casing is not guaranteed
    inline = [m.upper() for m in _LABEL.findall(answer.upper())]
    cited = [label for label in dict.fromkeys(labels + inline) if label in sources]
    if any(label not in sources for label in labels + inline):
        flags.append("UNKNOWN_CITATION")
        answer = _LABEL.sub(lambda m: m.group(0) if m.group(1).upper() in sources else "", answer)

    if parsed.insufficient_context:
        return GuardResult(answer, [], True, parsed.needs_human, flags)
    if not cited:
        return GuardResult(answer, [], False, parsed.needs_human, [*flags, "UNCITED_ANSWER"], rejected=True)

    cited_text = " ".join(str(sources[label].content) for label in cited) + " " + question
    ungrounded = _numbers(_LABEL.sub("", answer)) - _numbers(cited_text) - {str(i) for i in range(1, 10)}
    if ungrounded:
        return GuardResult(answer, cited, False, parsed.needs_human, [*flags, "UNGROUNDED_NUMBER"], rejected=True)

    needs_human = parsed.needs_human
    if any(p.search(answer) for p in _DECISION):
        flags.append("DECISION_LANGUAGE")
        answer, needs_human = SAFE_DECISION_TEXT, True
    return GuardResult(answer, cited, False, needs_human, flags)

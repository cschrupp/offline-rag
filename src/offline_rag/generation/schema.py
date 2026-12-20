"""grounded-answer-v1 parsing and invariant validation."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from offline_rag.generation.contracts import OUTPUT_CONTRACT


@dataclass(frozen=True)
class GroundedAnswerModelOutput:
    abstain: bool
    answer: str | None
    citation_ids: list[str]


@dataclass(frozen=True)
class ParseOutcome:
    ok: bool
    output: GroundedAnswerModelOutput | None = None
    failure_reason: str | None = None
    failure_detail: str | None = None


def _fail(reason: str, detail: str) -> ParseOutcome:
    return ParseOutcome(
        ok=False,
        failure_reason=reason,
        failure_detail=detail,
    )


def _is_ev_id(value: str) -> bool:
    return value.startswith("ev_") and len(value) > 3


def parse_grounded_answer_v1(raw: str) -> ParseOutcome:
    """Strictly parse raw model text into grounded-answer-v1."""
    text = raw if isinstance(raw, str) else ""
    stripped = text.strip()
    if not stripped:
        return _fail("response_parse_error", "empty_response")
    if stripped.startswith("```"):
        return _fail("response_parse_error", "fenced_response")
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return _fail("response_parse_error", "invalid_json")
    if not isinstance(payload, dict):
        return _fail("output_schema_invalid", "top_level_not_object")
    if set(payload.keys()) != {"abstain", "answer", "citation_ids"}:
        return _fail("output_schema_invalid", "unexpected_or_missing_top_level_keys")
    abstain = payload["abstain"]
    answer = payload["answer"]
    citation_ids = payload["citation_ids"]
    if not isinstance(abstain, bool):
        return _fail("output_schema_invalid", "abstain_not_boolean")
    if answer is not None and not isinstance(answer, str):
        return _fail("output_schema_invalid", "answer_not_string_or_null")
    if not isinstance(citation_ids, list) or any(
        not isinstance(item, str) for item in citation_ids
    ):
        return _fail("output_schema_invalid", "citation_ids_not_string_array")
    if len(citation_ids) != len(set(citation_ids)):
        return _fail("output_schema_invalid", "duplicate_citation_ids")
    if abstain:
        if answer is not None or citation_ids:
            return _fail(
                "output_schema_invalid", "abstention_contains_answer_or_citations"
            )
        return ParseOutcome(
            ok=True,
            output=GroundedAnswerModelOutput(
                abstain=True, answer=None, citation_ids=[]
            ),
        )
    if answer is None or not answer.strip():
        return _fail("output_schema_invalid", "answer_missing_or_empty")
    if not citation_ids:
        return _fail("output_schema_invalid", "citations_missing")
    if any(not _is_ev_id(item) for item in citation_ids):
        return _fail("output_schema_invalid", "citation_id_syntax_invalid")
    return ParseOutcome(
        ok=True,
        output=GroundedAnswerModelOutput(
            abstain=False,
            answer=answer,
            citation_ids=list(citation_ids),
        ),
    )


def grounded_answer_schema_metadata() -> dict[str, Any]:
    return {"output_contract": OUTPUT_CONTRACT}

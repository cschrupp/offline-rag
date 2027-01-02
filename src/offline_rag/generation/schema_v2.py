"""grounded_answer_v2 parsing and invariant validation (A2-D12)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from offline_rag.generation.contracts import OUTPUT_CONTRACT_V2_SCHEMA_R2
from offline_rag.generation.evidence_handles import is_valid_handle_syntax

MODEL_ABSTENTION_REASONS = frozenset(
    {"insufficient_support", "conflicting_evidence", "model_declined"}
)
APPLICATION_ONLY_ABSTENTION_REASONS = frozenset({"no_evidence", "ambiguous_request"})
ANSWERED_RESPONSE_CANONICALIZATION = (
    "insert_null_abstention_reason_for_answered_response_v1"
)
_ANSWERED_KEYS_WITHOUT_REASON = {"abstain", "blocks"}
_GROUNDED_ANSWER_KEYS = {"abstain", "blocks", "abstention_reason"}


@dataclass(frozen=True)
class GroundedAnswerV2Block:
    text: str
    evidence_handles: list[str]


@dataclass(frozen=True)
class GroundedAnswerV2ModelOutput:
    abstain: bool
    blocks: list[GroundedAnswerV2Block]
    abstention_reason: str | None


@dataclass(frozen=True)
class ResponseContractIssue:
    code: str
    path: tuple[str | int, ...]
    missing_fields: tuple[str, ...] = ()
    unexpected_fields: tuple[str, ...] = ()
    expected_type: str | None = None
    invalid_handle: str | None = None


@dataclass(frozen=True)
class ParseV2Outcome:
    ok: bool
    output: GroundedAnswerV2ModelOutput | None = None
    failure_reason: str | None = None
    failure_detail: str | None = None
    canonicalization_applied: bool = False
    issue: ResponseContractIssue | None = None

    @property
    def canonicalization_operation(self) -> str | None:
        if self.canonicalization_applied:
            return ANSWERED_RESPONSE_CANONICALIZATION
        return None


def _fail(
    detail: str,
    *,
    reason: str = "output_schema_invalid",
    canonicalization_applied: bool = False,
) -> ParseV2Outcome:
    return ParseV2Outcome(
        ok=False,
        failure_reason=reason,
        failure_detail=detail,
        canonicalization_applied=canonicalization_applied,
    )


def parse_grounded_answer_v2(
    raw: str,
    *,
    allowed_handles: set[str],
) -> ParseV2Outcome:
    """Strictly parse raw model text into grounded_answer_v2."""
    text = raw if isinstance(raw, str) else ""
    stripped = text.strip()
    if not stripped:
        return _fail("empty_response", reason="response_parse_error")
    if stripped.startswith("```"):
        return _fail("fenced_response", reason="response_parse_error")
    try:
        payload = json.loads(stripped)
    except json.JSONDecodeError:
        return _fail("invalid_json", reason="response_parse_error")
    if not isinstance(payload, dict):
        return _fail("top_level_not_object")

    canonicalization_applied = (
        set(payload.keys()) == _ANSWERED_KEYS_WITHOUT_REASON
        and payload.get("abstain") is False
    )
    if canonicalization_applied:
        payload = {**payload, "abstention_reason": None}

    def fail(
        detail: str,
        *,
        reason: str = "output_schema_invalid",
    ) -> ParseV2Outcome:
        return _fail(
            detail,
            reason=reason,
            canonicalization_applied=canonicalization_applied,
        )

    if set(payload.keys()) != _GROUNDED_ANSWER_KEYS:
        return fail("unexpected_or_missing_top_level_keys")

    abstain = payload["abstain"]
    blocks_raw = payload["blocks"]
    reason = payload["abstention_reason"]
    if not isinstance(abstain, bool):
        return fail("abstain_not_boolean")
    if not isinstance(blocks_raw, list):
        return fail("blocks_not_array")
    if reason is not None and not isinstance(reason, str):
        return fail("abstention_reason_not_string_or_null")

    if abstain:
        if blocks_raw:
            return fail("abstention_contains_answer_blocks")
        if reason is None:
            return fail("abstention_reason_missing")
        if reason in APPLICATION_ONLY_ABSTENTION_REASONS:
            return fail("application_only_abstention_reason")
        if reason not in MODEL_ABSTENTION_REASONS:
            return fail("unknown_model_abstention_reason")
        return ParseV2Outcome(
            ok=True,
            output=GroundedAnswerV2ModelOutput(
                abstain=True, blocks=[], abstention_reason=reason
            ),
            canonicalization_applied=canonicalization_applied,
        )

    if reason is not None:
        return fail("answer_contains_abstention_reason")
    if not blocks_raw:
        return fail("answer_blocks_empty")

    blocks: list[GroundedAnswerV2Block] = []
    for index, item in enumerate(blocks_raw):
        if not isinstance(item, dict):
            return fail("answer_block_not_object")
        if set(item.keys()) != {"text", "evidence_handles"}:
            fields = {"text", "evidence_handles"}
            return ParseV2Outcome(
                ok=False,
                failure_reason="output_schema_invalid",
                failure_detail="answer_block_keys_invalid",
                canonicalization_applied=canonicalization_applied,
                issue=ResponseContractIssue(
                    code="answer_block_keys_invalid",
                    path=("blocks", index),
                    missing_fields=tuple(sorted(fields - item.keys())),
                    unexpected_fields=tuple(sorted(item.keys() - fields)),
                    expected_type="object",
                ),
            )
        block_text = item["text"]
        handles = item["evidence_handles"]
        if not isinstance(block_text, str) or not block_text.strip():
            return fail("answer_block_text_empty_or_invalid")
        if not isinstance(handles, list) or not handles:
            return fail("evidence_handles_empty_or_invalid")
        if any(not isinstance(h, str) for h in handles):
            return fail("evidence_handle_not_string")
        if len(handles) != len(set(handles)):
            return fail("duplicate_evidence_handle")
        for handle_index, handle in enumerate(handles):
            if not is_valid_handle_syntax(handle):
                return fail("evidence_handle_syntax_invalid")
            if handle not in allowed_handles:
                return ParseV2Outcome(
                    ok=False,
                    failure_reason="citation_invalid",
                    failure_detail="evidence_handle_not_in_prompt",
                    issue=ResponseContractIssue(
                        code="evidence_handle_not_in_prompt",
                        path=("blocks", index, "evidence_handles", handle_index),
                        expected_type="string",
                        invalid_handle=handle,
                    ),
                    canonicalization_applied=canonicalization_applied,
                )
        blocks.append(
            GroundedAnswerV2Block(text=block_text, evidence_handles=list(handles))
        )

    return ParseV2Outcome(
        ok=True,
        output=GroundedAnswerV2ModelOutput(
            abstain=False, blocks=blocks, abstention_reason=None
        ),
        canonicalization_applied=canonicalization_applied,
    )


def grounded_answer_v2_schema_metadata() -> dict[str, Any]:
    return {"output_contract": OUTPUT_CONTRACT_V2_SCHEMA_R2}

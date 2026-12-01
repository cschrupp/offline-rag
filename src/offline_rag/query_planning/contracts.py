"""Strict QueryPlanV1 contracts and deterministic application binding."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

QUERY_PLAN_CONTRACT_V1 = "query-plan-v1"
QUERY_PLAN_PROMPT_V2 = "semantic-query-planner-v2"
QueryPlanDecisionV1 = Literal["single_query", "decompose"]


class QueryPlanningError(ValueError):
    """A planner proposal failed the strict QueryPlanV1 contract."""


class QueryPlanRequirementDraftV1(BaseModel):
    """One model-proposed information requirement, before app IDs are assigned."""

    model_config = ConfigDict(extra="forbid", strict=True)

    question_span: str = Field(min_length=1, max_length=500)
    requirement: str = Field(min_length=1, max_length=500)
    retrieval_query: str = Field(min_length=1, max_length=1000)


class QueryPlanningProposalV1(BaseModel):
    """Strict provider output; it contains no source or publication controls."""

    model_config = ConfigDict(extra="forbid", strict=True)

    requirements: list[QueryPlanRequirementDraftV1] = Field(min_length=1, max_length=5)

    @property
    def decision(self) -> QueryPlanDecisionV1:
        """Derive plan shape from requirements; the model cannot veto recovery."""
        return "single_query" if len(self.requirements) == 1 else "decompose"

    @model_validator(mode="after")
    def _validate_requirements(self) -> QueryPlanningProposalV1:
        normalized = [_normalize(item.requirement) for item in self.requirements]
        if len(normalized) != len(set(normalized)):
            raise ValueError("duplicate requirements are not allowed")
        normalized_queries = [
            _normalize(item.retrieval_query) for item in self.requirements
        ]
        if len(normalized_queries) != len(set(normalized_queries)):
            raise ValueError("duplicate retrieval queries are not allowed")
        return self


class QueryPlanRequirementV1(BaseModel):
    """Application-identified requirement with its independent query."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    requirement_id: str = Field(pattern=r"^req-[1-5]$")
    question_span: str = Field(min_length=1, max_length=500)
    requirement: str = Field(min_length=1, max_length=500)
    retrieval_query: str = Field(min_length=1, max_length=1000)


class QueryPlanBindingV1(BaseModel):
    """Immutable server-derived workspace, snapshot, and source-scope binding."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_id: str = Field(min_length=1, max_length=128)
    workspace_revision: int = Field(ge=0)
    snapshot_id: str = Field(min_length=1, max_length=128)
    scope_mode: Literal["all_active", "selected"]
    source_ids: tuple[str, ...]
    document_ids: tuple[str, ...]
    source_scope_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class QueryPlanV1(BaseModel):
    """Validated plan bound to the exact user turn and immutable publication."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    contract_id: Literal["query-plan-v1"] = QUERY_PLAN_CONTRACT_V1
    original_question_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    resolved_context_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    binding: QueryPlanBindingV1
    requirements: tuple[QueryPlanRequirementV1, ...] = Field(min_length=1, max_length=5)


def _normalize(value: str) -> str:
    return " ".join(value.casefold().split())


def _sha256(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _contains_normalized(haystack: str, needle: str) -> bool:
    normalized_haystack = _normalize(haystack)
    normalized_needle = _normalize(needle)
    return bool(normalized_needle) and normalized_needle in normalized_haystack


def parse_query_plan_proposal(
    content: str,
    *,
    max_requirements: int,
    original_question: str,
    resolved_context: str,
) -> QueryPlanningProposalV1:
    """Parse and validate one bounded plan against the bound user language."""
    try:
        raw = json.loads(content)
        proposal = QueryPlanningProposalV1.model_validate(raw)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise QueryPlanningError("malformed_query_plan") from exc
    if len(proposal.requirements) > max_requirements:
        raise QueryPlanningError("query_plan_requirement_limit_exceeded")
    for requirement in proposal.requirements:
        if not (
            _contains_normalized(original_question, requirement.question_span)
            or _contains_normalized(resolved_context, requirement.question_span)
        ):
            raise QueryPlanningError("query_plan_question_span_not_present")
        if not re.search(r"[a-z0-9]", requirement.requirement, re.IGNORECASE):
            raise QueryPlanningError("query_plan_requirement_not_meaningful")
    if proposal.decision == "decompose":
        compound_question = _normalize(original_question)
        resolved_question = _normalize(resolved_context)
        for requirement in proposal.requirements:
            retrieval_query = _normalize(requirement.retrieval_query)
            if retrieval_query in {compound_question, resolved_question}:
                raise QueryPlanningError("compound_query_repeats_overall_question")
    return proposal


def bind_query_plan(
    proposal: QueryPlanningProposalV1,
    *,
    original_question: str,
    resolved_context: str,
    workspace_id: str,
    workspace_revision: int,
    snapshot_id: str,
    source_scope: dict,
) -> QueryPlanV1:
    """Assign stable-in-plan IDs and bind server-owned immutable identities."""
    canonical_scope = json.dumps(source_scope, sort_keys=True, separators=(",", ":"))
    binding = QueryPlanBindingV1(
        workspace_id=workspace_id,
        workspace_revision=workspace_revision,
        snapshot_id=snapshot_id,
        scope_mode=source_scope["mode"],
        source_ids=tuple(sorted(source_scope["source_ids"])),
        document_ids=tuple(sorted(source_scope["document_ids"])),
        source_scope_sha256=_sha256(canonical_scope),
    )
    requirements = tuple(
        QueryPlanRequirementV1(
            requirement_id=f"req-{index}",
            question_span=item.question_span,
            requirement=item.requirement,
            retrieval_query=item.retrieval_query,
        )
        for index, item in enumerate(proposal.requirements, start=1)
    )
    return QueryPlanV1(
        original_question_sha256=_sha256(original_question),
        resolved_context_sha256=_sha256(resolved_context),
        binding=binding,
        requirements=requirements,
    )

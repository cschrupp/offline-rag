"""One-call provider adapter for bounded semantic query planning."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from offline_rag.config.models import AppSettings
from offline_rag.generation.openai_compatible import OpenAICompatibleGeneratorError
from offline_rag.generation.protocol import ChatMessage, Generator, GeneratorRequest
from offline_rag.query_planning.contracts import (
    QUERY_PLAN_PROMPT_V2,
    QueryPlanningError,
    QueryPlanningProposalV1,
    parse_query_plan_proposal,
)

_PLANNER_SYSTEM = """\
You are Seneca's bounded retrieval planner. You do not answer questions and do
not assert source facts. Identify only independently answerable requirements
that the user actually requested. A single focused request stays one query.
The application has already authorized this planning operation. Return only a
requirements array; the application derives whether it contains one or several
requirements. Always represent the requested information as one or more
requirements; do not decide whether another retrieval is warranted. Never add
a topic, source, or requirement not present in the user question or supplied
resolved context.
Keep the semantic requirement description separate from question_span:
question_span must be an exact, contiguous phrase copied from the user
question or resolved context. For each requirement, write an independently
useful retrieval query targeting that requirement. For a multi-requirement
plan, do not repeat the overall compound question as a constituent retrieval
query. When the requested answer compares two or more subjects, represent the
information needed about each subject as a separate requirement with its own
focused query; do not return one comparison-only requirement or retrieve only
one side. For example, "How do Alpha and Beta differ?" needs a focused
requirement for Alpha and another for Beta. Do not recurse, request tools, or
emit anything except the required JSON object. Keep retrieval queries concise.
Preserve distinctive named terms exactly as they appear in the question or
resolved context. When a requirement centers on an unusual name or acronym,
use that exact name or acronym by itself as retrieval_query. Do not expand,
split, paraphrase, or append generic category words to that query. Keep the
semantic retrieval need in requirement, separately from the concise search
query. Example: for "How do Alpha and Beta differ in what they teach?", use
one requirement with question_span "Alpha" and retrieval_query "Alpha", and a
second with question_span "Beta" and retrieval_query "Beta". The requirement
text can state the meaning to retrieve; the search query stays concise.
"""


@dataclass(frozen=True, slots=True)
class QueryPlanningCall:
    proposal: QueryPlanningProposalV1
    latency_ms: int
    provider_http_status: int | None
    prompt_chars: int
    prompt_tokens: int | None
    completion_tokens: int | None
    finish_reason: str | None


class QueryPlanningProviderError(RuntimeError):
    """Provider or response-validation failure from one planning operation."""

    def __init__(self, reason: str, *, safe_detail: str | None = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.safe_detail = safe_detail


def _response_format(max_requirements: int) -> dict[str, Any]:
    return {
        "type": "json_schema",
        "json_schema": {
            "name": QUERY_PLAN_PROMPT_V2,
            "strict": True,
            "schema": {
                "type": "object",
                "additionalProperties": False,
                "required": ["requirements"],
                "properties": {
                    "requirements": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": max_requirements,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": [
                                "question_span",
                                "requirement",
                                "retrieval_query",
                            ],
                            "properties": {
                                "question_span": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 500,
                                },
                                "requirement": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 500,
                                },
                                "retrieval_query": {
                                    "type": "string",
                                    "minLength": 1,
                                    "maxLength": 1000,
                                },
                            },
                        },
                    },
                },
            },
        },
    }


def build_planner_request(
    *,
    settings: AppSettings,
    original_question: str,
    resolved_context: str,
    prior_turns: tuple[tuple[str, str], ...] = (),
    insufficient_support: bool = False,
) -> GeneratorRequest:
    """Build one bounded plan request; source scope and evidence are excluded."""
    history = "\n".join(f"{role.upper()}: {text}" for role, text in prior_turns)
    user = {
        "original_question": original_question,
        "resolved_context": resolved_context,
        "prior_turns": history,
        "trigger": "insufficient_support"
        if insufficient_support
        else "context_resolution",
    }
    gen = settings.generation
    return GeneratorRequest(
        messages=(
            ChatMessage(role="system", content=_PLANNER_SYSTEM),
            ChatMessage(
                role="user",
                content=json.dumps(user, ensure_ascii=False, separators=(",", ":")),
            ),
        ),
        model=gen.model,
        temperature=0.0,
        max_output_tokens=min(
            int(settings.query_planning.max_output_tokens), int(gen.max_output_tokens)
        ),
        response_format=_response_format(settings.query_planning.max_requirements),
        metadata={"prompt_contract": QUERY_PLAN_PROMPT_V2},
    )


def run_query_planner(
    generator: Generator,
    settings: AppSettings,
    *,
    original_question: str,
    resolved_context: str,
    prior_turns: tuple[tuple[str, str], ...] = (),
    insufficient_support: bool = False,
    checkpoint: Callable[[str], None] | None = None,
    remaining_seconds: Callable[[], float] | None = None,
) -> QueryPlanningCall:
    """Invoke and validate exactly one bounded planning request."""
    request = build_planner_request(
        settings=settings,
        original_question=original_question,
        resolved_context=resolved_context,
        prior_turns=prior_turns,
        insufficient_support=insufficient_support,
    )
    prompt_chars = sum(len(message.content) for message in request.messages)
    started = time.perf_counter()
    try:
        if checkpoint is not None:
            checkpoint("before_query_planning")
        timeout = float(settings.generation.timeout_seconds)
        if remaining_seconds is not None:
            timeout = min(timeout, float(remaining_seconds()))
            if timeout <= 0:
                raise QueryPlanningProviderError("deadline_exhausted")
        generate_with_timeout = getattr(generator, "generate_with_timeout", None)
        if callable(generate_with_timeout):
            response = generate_with_timeout(request, timeout_seconds=timeout)
        else:
            response = generator.generate(request)
        if checkpoint is not None:
            checkpoint("after_query_planning")
    except QueryPlanningProviderError:
        raise
    except OpenAICompatibleGeneratorError as exc:
        raise QueryPlanningProviderError(
            exc.failure_reason,
            safe_detail=exc.safe_detail,
        ) from exc
    except Exception as exc:
        raise QueryPlanningProviderError(type(exc).__name__) from exc
    latency_ms = int((time.perf_counter() - started) * 1000)
    try:
        proposal = parse_query_plan_proposal(
            response.content,
            max_requirements=settings.query_planning.max_requirements,
            original_question=original_question,
            resolved_context=resolved_context,
        )
    except QueryPlanningError as exc:
        raise QueryPlanningProviderError("invalid_plan", safe_detail=str(exc)) from exc
    usage = response.usage if isinstance(response.usage, dict) else {}
    prompt_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
    completion_tokens = usage.get("completion_tokens", usage.get("output_tokens"))
    return QueryPlanningCall(
        proposal=proposal,
        latency_ms=latency_ms,
        provider_http_status=response.http_status,
        prompt_chars=prompt_chars,
        prompt_tokens=prompt_tokens if type(prompt_tokens) is int else None,
        completion_tokens=(
            completion_tokens if type(completion_tokens) is int else None
        ),
        finish_reason=response.finish_reason,
    )

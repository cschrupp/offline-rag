"""Provider-neutral execution for the SP02 semantic task contracts.

Task schedulers may choose fixed or tool-assisted preparation, but both submit
the resulting calls through this bounded executor and the existing enrichment
checkpoint/attempt ledger. This module does not own a provider client or profile
store.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from itertools import pairwise
from typing import Any

from pydantic import BaseModel, ValidationError

from offline_rag.generation.protocol import ChatMessage, Generator, GeneratorRequest
from offline_rag.ingestion import semantic_profile_tasks as tasks
from offline_rag.ingestion.semantic_enrichment import (
    SemanticEnrichmentCallBudgetExceeded,
    SemanticEnrichmentOutputTruncatedError,
    _decode_structured_response,
    _EnrichmentCheckpointStore,
)

SP02_EXECUTION_CONTRACT = "semantic-profile-shared-task-execution-v2"
SP02_TASK_CACHE_CONTRACT = "semantic-profile-task-cache-key-v2"
_SAFE_PROVIDER_LABEL = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


class SemanticProfileExecutionError(RuntimeError):
    """One SP02 task could not produce a validated, source-bound response."""


class SemanticProfileExecutionCancelled(SemanticProfileExecutionError):
    """Cancellation was observed before a new provider submission."""


class SemanticProfileContextBudgetExceeded(SemanticProfileExecutionError):
    """The fully framed task request exceeds its declared context budget."""


class SemanticProfileInvalidOutput(SemanticProfileExecutionError):
    """The response failed structured-output or task-binding validation."""


# The input type owns the response schema. The scheduler supplies only stage
# instructions and runtime settings, never independent messages or allowlists.
_TASKS = {
    tasks.DocumentDiscoveryWholeTaskInputV2: tasks.DocumentDiscoveryWholeResponseV2,
    tasks.DocumentTopicPartitionTaskInputV2: tasks.DocumentTopicPartitionResponseV2,
    tasks.DocumentTopicRollupTaskInputV2: tasks.DocumentTopicRollupResponseV2,
    tasks.DocumentDiscoverySynthesisTaskInputV2: tasks.DocumentDiscoverySynthesisResponseV2,
    tasks.NavigationTaskInputV2: tasks.NavigationTaskResponseV2,
    tasks.TerminologyTaskInputV2: tasks.TerminologyTaskResponseV2,
}


@dataclass(frozen=True)
class SemanticProfileTaskSpec:
    """Canonical task payload and provider configuration."""

    task_id: str
    input_model: BaseModel
    instructions: str
    model: str
    max_output_tokens: int
    execution_identity: Mapping[str, str]
    temperature: float = 0
    response_model: type[BaseModel] | None = None
    response_validator: Callable[[BaseModel], None] | None = None
    response_validator_identity: str | None = None
    additional_messages: tuple[ChatMessage, ...] = ()
    tool_interaction_ids: tuple[str, ...] = ()


def build_task_request(spec: SemanticProfileTaskSpec) -> GeneratorRequest:
    """Render the same canonical request for planning and execution."""
    stage_response_model = _TASKS.get(type(spec.input_model))
    if stage_response_model is None:
        raise ValueError("unknown SP02 task contract")
    response_model = spec.response_model or stage_response_model
    if spec.response_model is not None and (
        spec.response_validator is None or not spec.response_validator_identity
    ):
        raise ValueError("custom SP02 response models require an identified validator")
    if spec.response_model is None and (
        spec.response_validator is not None
        or spec.response_validator_identity is not None
    ):
        raise ValueError("custom SP02 validators require a custom response model")
    if spec.additional_messages:
        roles = [message.role for message in spec.additional_messages]
        if (
            spec.response_model is None
            or any(role not in {"assistant", "user"} for role in roles)
            or roles[0] != "assistant"
            or roles[-1] != "user"
            or any(left == right for left, right in pairwise(roles))
        ):
            raise ValueError("SP02 interaction history must be a validated turn pair")
    if not spec.instructions.strip() or not spec.model or spec.max_output_tokens <= 0:
        raise ValueError(
            "SP02 instructions, model and positive output limit are required"
        )
    task_input = type(spec.input_model).model_validate_json(
        spec.input_model.model_dump_json()
    )
    if (
        isinstance(
            task_input,
            (
                tasks.DocumentDiscoveryWholeTaskInputV2,
                tasks.DocumentTopicPartitionTaskInputV2,
                tasks.TerminologyTaskInputV2,
            ),
        )
        and not task_input.source_contexts
    ):
        raise ValueError("SP02 source inspection requires source contexts")
    schema = response_model.model_json_schema()
    return GeneratorRequest(
        messages=(
            ChatMessage("system", spec.instructions),
            ChatMessage("user", task_input.model_dump_json()),
            *spec.additional_messages,
        ),
        model=spec.model,
        temperature=spec.temperature,
        max_output_tokens=spec.max_output_tokens,
        response_format={
            "type": "json_schema",
            "json_schema": {"name": schema["title"], "schema": schema, "strict": True},
        },
    )


def response_model_for_task_input(task_input: BaseModel) -> type[BaseModel]:
    """Return the canonical strict response model for one SP02 task input."""
    response_model = _TASKS.get(type(task_input))
    if response_model is None:
        raise ValueError("unknown SP02 task contract")
    return response_model


def validate_semantic_profile_response(
    task_input: BaseModel,
    response: BaseModel,
) -> None:
    """Apply canonical task bindings to a parsed SP02 response."""
    if type(task_input) not in _TASKS or not isinstance(
        response, _TASKS[type(task_input)]
    ):
        raise ValueError("SP02 response type does not match its task input")
    contexts, candidates = tasks.task_references(task_input)
    tasks.validate_task_context_references(
        response,
        allowed_context_ids=contexts,
        allowed_candidate_ids=candidates,
    )
    for field in ("partition_id", "rollup_id"):
        if hasattr(task_input, field) and getattr(task_input, field) != getattr(
            response, field
        ):
            raise ValueError("SP02 response task identity differs from the request")
    if isinstance(response, tasks.NavigationTaskResponseV2):
        sections = {
            item.section_candidate_id
            for item in getattr(task_input, "section_candidates", ())
        }
        decided = {
            item.section_candidate_id
            for item in (
                *response.section_descriptions,
                *response.omitted_section_descriptions,
            )
        }
        if decided != sections:
            raise ValueError("navigation response differs from supplied sections")
        rows = {
            item.row_candidate_id: item
            for item in getattr(task_input, "source_rows", ())
        }
        for reference in response.source_navigation_references:
            row = rows.get(reference.source_row_candidate_id)
            if row is None or reference.label not in row.raw_row:
                raise ValueError("navigation label is outside supplied rows")
            if (
                reference.printed_page_label is not None
                and reference.printed_page_label not in row.raw_row
            ):
                raise ValueError("navigation page label is outside supplied rows")
    if isinstance(response, tasks.DocumentTopicRollupResponseV2):
        tasks.validate_topic_rollup_bindings(
            response,
            expected_rollup_id=task_input.rollup_id,
            input_observations=task_input.topic_observations,
            allowed_context_ids=contexts,
        )


@dataclass(frozen=True)
class SemanticProfileTaskObservation:
    """Private, content-free account of one cached or submitted task."""

    task_id: str
    stage: str
    call_key: str
    request_sha256: str
    cache_hit: bool
    submitted: bool
    status: str
    input_tokens: int
    output_reservation_tokens: int
    output_tokens: int | None
    elapsed_ms: int
    http_status: int | None
    finish_reason: str | None
    usage: dict[str, Any]


@dataclass(frozen=True)
class SemanticProfileTaskResult:
    """Validated typed response paired with its execution observation."""

    observation: SemanticProfileTaskObservation
    _input_json: str
    _response_json: str
    _input_type: type[BaseModel]
    _response_type: type[BaseModel]
    model: str
    execution_identity: tuple[tuple[str, str], ...]

    @property
    def task_input(self) -> BaseModel:
        return self._input_type.model_validate_json(self._input_json)

    @property
    def response(self) -> BaseModel:
        return self._response_type.model_validate_json(self._response_json)


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _response_usage(usage: dict[str, Any]) -> dict[str, Any]:
    # Retain only numeric counters and safe field names; never copy provider
    # strings that could contain prompts, responses, or credential material.
    return {
        key: value
        for key, value in usage.items()
        if isinstance(key, str)
        and _SAFE_PROVIDER_LABEL.fullmatch(key)
        and isinstance(value, (int, float))
        and not isinstance(value, bool)
        and value >= 0
    }


def _safe_provider_label(value: Any) -> str | None:
    if isinstance(value, str) and _SAFE_PROVIDER_LABEL.fullmatch(value):
        return value
    return None


def _http_status(response: Any) -> int | None:
    status = getattr(response, "http_status", None)
    if status is None:
        status = getattr(response, "status_code", None)
    return status if isinstance(status, int) and not isinstance(status, bool) else None


def _count_or_none(usage: Mapping[str, Any], *keys: str) -> int | None:
    for key in keys:
        value = usage.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            return value
    return None


def _validation_diagnostics(exc: Exception) -> list[dict[str, Any]]:
    """Return useful validation detail without copying rejected field values."""
    if isinstance(exc, ValidationError):
        return [
            {
                "type": str(issue.get("type", "validation_error"))[:120],
                "location": [
                    str(part)[:120] if isinstance(part, str) else part
                    for part in issue.get("loc", ())
                    if isinstance(part, (str, int))
                ],
                "message": str(issue.get("msg", "validation failed"))[:1000],
            }
            for issue in exc.errors(
                include_url=False,
                include_context=False,
                include_input=False,
            )
        ]
    if isinstance(exc, json.JSONDecodeError):
        message = exc.msg
    else:
        message = str(exc)
    return [
        {
            "type": type(exc).__name__[:120],
            "location": [],
            "message": message[:1000],
        }
    ]


def execute_semantic_profile_task(
    spec: SemanticProfileTaskSpec,
    *,
    generator: Generator,
    checkpoint_store: _EnrichmentCheckpointStore,
    measure_input_tokens: Callable[[GeneratorRequest], int],
    tokenizer_identity: str,
    planned_input_tokens: int | None = None,
    effective_context_tokens: int,
    safety_margin_tokens: int,
    maximum_provider_calls: int,
    cancelled: Callable[[], bool] | None = None,
    maximum_stage_calls: int | None = None,
) -> SemanticProfileTaskResult:
    """Run or resume one source-bound task under shared token and call budgets.

    Provider requests remain synchronous because the canonical Generator
    protocol is synchronous. Cancellation is checked before submission; a
    provider call already in progress is allowed to finish and its validated
    response is checkpointed for safe resumption.
    """
    if not spec.task_id:
        raise ValueError("SP02 task identity and stage are required")
    if not tokenizer_identity:
        raise ValueError("SP02 tokenizer identity is required")
    identity = dict(spec.execution_identity)
    if not {
        "provider",
        "model_digest",
        "configuration_sha256",
        "arm",
    } <= identity.keys() or any(
        not isinstance(key, str) or not key or not isinstance(value, str) or not value
        for key, value in identity.items()
    ):
        raise ValueError("SP02 task requires a complete execution identity")
    if effective_context_tokens <= 0 or safety_margin_tokens < 0:
        raise ValueError("SP02 context limits are invalid")
    if maximum_provider_calls < 0:
        raise ValueError("SP02 provider-call ceiling cannot be negative")
    request = build_task_request(spec)
    task_input = type(spec.input_model).model_validate_json(
        spec.input_model.model_dump_json()
    )
    canonical_response_model = response_model_for_task_input(task_input)
    response_model = spec.response_model or canonical_response_model
    stage = str(task_input.schema_version)
    contexts, _ = tasks.task_references(task_input)
    if isinstance(task_input, tasks.TerminologyTaskInputV2):
        direct_contexts = {context.context_id for context in task_input.source_contexts}
        if contexts != direct_contexts:
            raise ValueError("terminology handles require supplied source context")
    # Sections and navigation rows use distinct handle fields.
    request_bytes = _canonical_bytes(asdict(request))
    input_tokens = measure_input_tokens(request)
    if _canonical_bytes(asdict(request)) != request_bytes:
        raise ValueError("measurement changed the outbound request")
    if type(input_tokens) is not int or input_tokens <= 0:
        raise ValueError("SP02 requires positive rendered input measurement")
    if planned_input_tokens is not None and input_tokens != planned_input_tokens:
        raise ValueError("SP02 rendered input differs from planned measurement")
    if (
        input_tokens + request.max_output_tokens + safety_margin_tokens
        > effective_context_tokens
    ):
        raise SemanticProfileContextBudgetExceeded(
            "SP02 task exceeds its framed model-context budget"
        )
    request_hash = hashlib.sha256(request_bytes).hexdigest()
    call_key = hashlib.sha256(
        _canonical_bytes(
            {
                "contract": SP02_TASK_CACHE_CONTRACT,
                "task_id": spec.task_id,
                "request": request_hash,
                "response_validator_identity": (
                    spec.response_validator_identity
                    or "canonical-semantic-profile-response-v1"
                ),
                "execution": identity,
                "tokenizer": tokenizer_identity,
                "input_tokens": input_tokens,
                "context": effective_context_tokens,
                "margin": safety_margin_tokens,
            }
        )
    ).hexdigest()

    def validate_payload(payload: dict[str, Any]) -> BaseModel:
        parsed = response_model.model_validate_json(_canonical_bytes(payload))
        if spec.response_validator is not None:
            spec.response_validator(parsed)
            return parsed
        validate_semantic_profile_response(task_input, parsed)
        return parsed

    def result_from(
        parsed: BaseModel,
        usage: dict[str, Any],
        *,
        submitted: bool,
        elapsed_ms: int,
    ) -> SemanticProfileTaskResult:
        return SemanticProfileTaskResult(
            SemanticProfileTaskObservation(
                task_id=spec.task_id,
                stage=stage,
                call_key=call_key,
                request_sha256=request_hash,
                cache_hit=not submitted,
                submitted=submitted,
                status="completed_validated" if submitted else "validated_cache_reuse",
                input_tokens=input_tokens,
                output_reservation_tokens=request.max_output_tokens,
                output_tokens=_count_or_none(
                    usage, "completion_tokens", "output_tokens"
                ),
                elapsed_ms=elapsed_ms,
                http_status=_count_or_none(usage, "http_status"),
                finish_reason=_safe_provider_label(usage.get("finish_reason")),
                usage=_response_usage(usage),
            ),
            task_input.model_dump_json(),
            parsed.model_dump_json(),
            type(task_input),
            response_model,
            request.model,
            tuple(sorted(identity.items())),
        )

    cached = checkpoint_store.load(call_key)
    if cached is not None:
        if not checkpoint_store.has_request_for_call(call_key, request_hash):
            raise ValueError("SP02 cached response has no retained request custody")
        for interaction_id in spec.tool_interaction_ids:
            checkpoint_store.bind_tool_interaction_to_request(
                interaction_id,
                call_key=call_key,
                request_sha256=request_hash,
            )
        payload, usage = cached
        return result_from(
            validate_payload(payload), usage, submitted=False, elapsed_ms=0
        )

    if cancelled is not None and cancelled():
        raise SemanticProfileExecutionCancelled(
            "SP02 execution cancelled before provider submission"
        )
    try:
        generation_contracts = {
            "execution_contract": SP02_EXECUTION_CONTRACT,
            "response_validator_identity": (
                spec.response_validator_identity
                or "canonical-semantic-profile-response-v1"
            ),
            "tokenizer_identity": tokenizer_identity,
            "request_sha256": request_hash,
            "execution_identity_sha256": hashlib.sha256(
                _canonical_bytes(identity)
            ).hexdigest(),
        }
        run_configuration_sha256 = getattr(
            checkpoint_store, "execution_configuration_sha256", None
        )
        if isinstance(run_configuration_sha256, str):
            generation_contracts["run_configuration_sha256"] = run_configuration_sha256
        attempt_path = checkpoint_store.start_attempt(
            call_key=call_key,
            stage=f"sp02.{stage}",
            attempt_number=1,
            maximum_attempts=maximum_provider_calls,
            section_index=None,
            output_reservation_tokens=request.max_output_tokens,
            additional_context_margin_tokens=safety_margin_tokens,
            request_configuration_id=SP02_EXECUTION_CONTRACT,
            generation_contracts=generation_contracts,
            normalization_policy=None,
            record_job_state=False,
            maximum_stage_attempts=maximum_stage_calls,
        )
    except SemanticEnrichmentCallBudgetExceeded as exc:
        raise SemanticProfileExecutionError(
            "SP02 shared provider-call budget is exhausted"
        ) from exc

    checkpoint_store.persist_request_for_attempt(
        attempt_path,
        call_key=call_key,
        request_bytes=request_bytes,
        request_sha256=request_hash,
    )
    for interaction_id in spec.tool_interaction_ids:
        checkpoint_store.bind_tool_interaction_to_request(
            interaction_id,
            call_key=call_key,
            request_sha256=request_hash,
        )

    started = time.perf_counter()
    try:
        generated = generator.generate(request)
    except Exception as exc:
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        checkpoint_store.finish_attempt(
            attempt_path,
            status="provider_error",
            provider_error={"class": type(exc).__name__[:80]},
            provider_observation={
                "elapsed_ms": elapsed_ms,
                "input_tokens": input_tokens,
                "output_reservation_tokens": request.max_output_tokens,
                "http_status": _http_status(exc),
            },
        )
        raise SemanticProfileExecutionError(
            f"SP02 provider failed during {stage}"
        ) from exc

    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    usage = _response_usage(generated.usage)
    http_status = _http_status(generated)
    finish_reason = _safe_provider_label(generated.finish_reason)
    provider_observation = {
        "elapsed_ms": elapsed_ms,
        "input_tokens": input_tokens,
        "output_reservation_tokens": request.max_output_tokens,
        "output_tokens": _count_or_none(usage, "completion_tokens", "output_tokens"),
        "http_status": http_status,
        "finish_reason": finish_reason,
        "usage": usage,
    }
    try:
        decoded = _decode_structured_response(
            generated,
            output_limit_reasons=frozenset(
                {"length", "max_tokens", "max_output_tokens"}
            ),
        )
        parsed = validate_payload(decoded)
    except SemanticEnrichmentOutputTruncatedError as exc:
        invalid_response_artifact = (
            checkpoint_store.persist_invalid_response_for_attempt(
                attempt_path,
                response_content=generated.content,
                finish_reason=finish_reason,
                http_status=http_status,
                usage=usage,
                validation_diagnostics=_validation_diagnostics(exc),
            )
        )
        checkpoint_store.finish_attempt(
            attempt_path,
            status="incomplete_output",
            provider_error={"class": "OutputLimitFinishReason"},
            provider_observation=provider_observation,
            invalid_response_artifact=invalid_response_artifact,
        )
        raise SemanticProfileInvalidOutput(
            "SP02 provider response ended at its output limit"
        ) from exc
    except (json.JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
        invalid_response_artifact = (
            checkpoint_store.persist_invalid_response_for_attempt(
                attempt_path,
                response_content=generated.content,
                finish_reason=finish_reason,
                http_status=http_status,
                usage=usage,
                validation_diagnostics=_validation_diagnostics(exc),
            )
        )
        failures = (
            [
                {"type": code}
                for code in sorted(
                    {
                        issue["type"]
                        for issue in exc.errors(include_url=False, include_input=False)
                    }
                )
            ]
            if isinstance(exc, ValidationError)
            else [{"type": type(exc).__name__}]
        )
        checkpoint_store.finish_attempt(
            attempt_path,
            status="invalid_output",
            failure_codes=failures,
            raw_schema_conformance=False,
            provider_observation=provider_observation,
            invalid_response_artifact=invalid_response_artifact,
        )
        raise SemanticProfileInvalidOutput(
            f"SP02 response failed validation during {stage}"
        ) from exc
    usage_with_finish = {
        **usage,
        "finish_reason": finish_reason,
        "http_status": http_status,
    }
    checkpoint_store.save(call_key, parsed.model_dump(mode="json"), usage_with_finish)
    checkpoint_store.finish_attempt(
        attempt_path,
        status="completed_validated",
        raw_schema_conformance=True,
        provider_observation=provider_observation,
    )
    return result_from(parsed, usage_with_finish, submitted=True, elapsed_ms=elapsed_ms)


__all__ = [
    "SP02_EXECUTION_CONTRACT",
    "SemanticProfileContextBudgetExceeded",
    "SemanticProfileExecutionCancelled",
    "SemanticProfileExecutionError",
    "SemanticProfileInvalidOutput",
    "SemanticProfileTaskObservation",
    "SemanticProfileTaskResult",
    "SemanticProfileTaskSpec",
    "build_task_request",
    "execute_semantic_profile_task",
    "response_model_for_task_input",
    "validate_semantic_profile_response",
]

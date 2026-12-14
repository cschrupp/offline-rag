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
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from offline_rag.chunking.tokenize import TokenCounter
from offline_rag.generation.protocol import Generator, GeneratorRequest
from offline_rag.ingestion.semantic_enrichment import (
    SemanticEnrichmentCallBudgetExceeded,
    _count_messages,
    _count_response_schema,
    _EnrichmentCheckpointStore,
)
from offline_rag.ingestion.semantic_profile_tasks import (
    validate_task_context_references,
)

SP02_EXECUTION_CONTRACT = "semantic-profile-shared-task-execution-v1"
SP02_TASK_CACHE_CONTRACT = "semantic-profile-task-cache-key-v1"
_SAFE_PROVIDER_LABEL = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")


class SemanticProfileExecutionError(RuntimeError):
    """One SP02 task could not produce a validated, source-bound response."""


class SemanticProfileExecutionCancelled(SemanticProfileExecutionError):
    """Cancellation was observed before a new provider submission."""


class SemanticProfileContextBudgetExceeded(SemanticProfileExecutionError):
    """The fully framed task request exceeds its declared context budget."""


class SemanticProfileInvalidOutput(SemanticProfileExecutionError):
    """The response failed structured-output or task-binding validation."""


@dataclass(frozen=True)
class SemanticProfileTaskSpec:
    """One exact task request and the host-owned references it may use."""

    task_id: str
    stage: str
    request: GeneratorRequest
    response_model: type[BaseModel]
    allowed_context_ids: frozenset[str]
    allowed_candidate_ids: frozenset[str] | None = None
    input_model: BaseModel | None = None
    additional_validator: Callable[[BaseModel], None] | None = None
    additional_validation_contract: str | None = None
    execution_identity: Mapping[str, str] | None = None


@dataclass(frozen=True)
class SemanticProfileTaskObservation:
    """Private, content-free account of one cached or submitted task."""

    task_id: str
    stage: str
    call_key: str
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

    response: BaseModel
    observation: SemanticProfileTaskObservation


def _canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _schema_identity(request: GeneratorRequest) -> tuple[str, dict[str, Any]]:
    response_format = request.response_format
    if (
        not isinstance(response_format, dict)
        or response_format.get("type") != "json_schema"
    ):
        raise ValueError("SP02 tasks require a JSON-schema response contract")
    schema_binding = response_format.get("json_schema")
    if not isinstance(schema_binding, dict):
        raise TypeError("SP02 JSON-schema binding is malformed")
    name = schema_binding.get("name")
    schema = schema_binding.get("schema")
    if not isinstance(name, str) or not name or not isinstance(schema, dict):
        raise ValueError("SP02 JSON-schema name and object schema are required")
    return name, schema


def _request_input_tokens(
    request: GeneratorRequest,
    *,
    token_counter: TokenCounter,
    schema_name: str,
    schema: dict[str, Any],
) -> int:
    messages = tuple(
        {"role": message.role, "content": message.content}
        for message in request.messages
    )
    return _count_messages(messages, token_counter) + _count_response_schema(
        schema_name, schema, token_counter
    )


def _validation_failure_codes(exc: ValidationError) -> list[dict[str, str]]:
    """Retain locations and error classes without copying source values."""
    failures: list[dict[str, str]] = []
    for error in exc.errors(include_url=False):
        location = ".".join(str(part) for part in error.get("loc", ()))
        failures.append(
            {
                "location": location[:240],
                "type": str(error.get("type", "validation_error"))[:120],
            }
        )
    return failures


def _response_usage(response: Any) -> dict[str, Any]:
    usage = response.usage if isinstance(response.usage, dict) else {}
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


def _call_key(
    spec: SemanticProfileTaskSpec,
    *,
    schema_name: str,
    schema: dict[str, Any],
    input_tokens: int,
    effective_context_tokens: int,
    safety_margin_tokens: int,
    tokenizer_identity: str,
    allowed_context_ids: frozenset[str],
    allowed_candidate_ids: frozenset[str] | None,
    input_payload: dict[str, Any] | None,
    validation_model_identity: str,
    additional_validation_contract: str | None,
) -> str:
    identity = {
        "contract": SP02_TASK_CACHE_CONTRACT,
        "task_id": spec.task_id,
        "stage": spec.stage,
        "model": spec.request.model,
        "temperature": spec.request.temperature,
        "max_output_tokens": spec.request.max_output_tokens,
        "messages": [
            {"role": item.role, "content": item.content}
            for item in spec.request.messages
        ],
        "schema_name": schema_name,
        "schema": schema,
        "execution_identity": dict(spec.execution_identity or {}),
        "input_tokens": input_tokens,
        "effective_context_tokens": effective_context_tokens,
        "safety_margin_tokens": safety_margin_tokens,
        "tokenizer_identity": tokenizer_identity,
        "allowed_context_ids": sorted(allowed_context_ids),
        "allowed_candidate_ids": (
            sorted(allowed_candidate_ids) if allowed_candidate_ids is not None else None
        ),
        "input_payload": input_payload,
        "validation_model_identity": validation_model_identity,
        "additional_validation_contract": additional_validation_contract,
    }
    return hashlib.sha256(_canonical_bytes(identity)).hexdigest()


def execute_semantic_profile_task(
    spec: SemanticProfileTaskSpec,
    *,
    generator: Generator,
    checkpoint_store: _EnrichmentCheckpointStore,
    token_counter: TokenCounter,
    tokenizer_identity: str,
    effective_context_tokens: int,
    safety_margin_tokens: int,
    maximum_provider_calls: int,
    cancelled: Callable[[], bool] | None = None,
) -> SemanticProfileTaskResult:
    """Run or resume one source-bound task under shared token and call budgets.

    Provider requests remain synchronous because the canonical Generator
    protocol is synchronous. Cancellation is checked before submission; a
    provider call already in progress is allowed to finish and its validated
    response is checkpointed for safe resumption.
    """
    if not spec.task_id or not spec.stage:
        raise ValueError("SP02 task identity and stage are required")
    if not tokenizer_identity:
        raise ValueError("SP02 tokenizer identity is required")
    if (
        spec.additional_validator is not None
        and not spec.additional_validation_contract
    ):
        raise ValueError(
            "SP02 additional validators require a versioned validation identity"
        )
    if not spec.execution_identity or any(
        not isinstance(key, str) or not key or not isinstance(value, str) or not value
        for key, value in spec.execution_identity.items()
    ):
        raise ValueError("SP02 task requires a complete execution identity")
    if effective_context_tokens <= 0 or safety_margin_tokens < 0:
        raise ValueError("SP02 context limits are invalid")
    if maximum_provider_calls < 0:
        raise ValueError("SP02 provider-call ceiling cannot be negative")
    schema_name, schema = _schema_identity(spec.request)
    input_payload = (
        spec.input_model.model_dump(mode="json")
        if spec.input_model is not None
        else None
    )
    if spec.input_model is not None:
        validate_task_context_references(
            spec.input_model,
            allowed_context_ids=set(spec.allowed_context_ids),
            allowed_candidate_ids=(
                set(spec.allowed_candidate_ids)
                if spec.allowed_candidate_ids is not None
                else None
            ),
        )
    validation_model_identity = (
        f"{spec.response_model.__module__}.{spec.response_model.__qualname__}:"
        f"{hashlib.sha256(_canonical_bytes(spec.response_model.model_json_schema())).hexdigest()}"
    )
    input_tokens = _request_input_tokens(
        spec.request,
        token_counter=token_counter,
        schema_name=schema_name,
        schema=schema,
    )
    reserved = input_tokens + spec.request.max_output_tokens + safety_margin_tokens
    if reserved > effective_context_tokens:
        raise SemanticProfileContextBudgetExceeded(
            "SP02 task exceeds its framed model-context budget"
        )
    call_key = _call_key(
        spec,
        schema_name=schema_name,
        schema=schema,
        input_tokens=input_tokens,
        effective_context_tokens=effective_context_tokens,
        safety_margin_tokens=safety_margin_tokens,
        tokenizer_identity=tokenizer_identity,
        allowed_context_ids=spec.allowed_context_ids,
        allowed_candidate_ids=spec.allowed_candidate_ids,
        input_payload=input_payload,
        validation_model_identity=validation_model_identity,
        additional_validation_contract=spec.additional_validation_contract,
    )

    def validate_payload(payload: dict[str, Any]) -> BaseModel:
        try:
            parsed = spec.response_model.model_validate(payload)
        except ValidationError as exc:
            raise SemanticProfileInvalidOutput(
                "cached SP02 response no longer satisfies its response contract"
            ) from exc
        validate_task_context_references(
            parsed,
            allowed_context_ids=set(spec.allowed_context_ids),
            allowed_candidate_ids=(
                set(spec.allowed_candidate_ids)
                if spec.allowed_candidate_ids is not None
                else None
            ),
        )
        if spec.additional_validator is not None:
            spec.additional_validator(parsed)
        return parsed

    cached = checkpoint_store.load(call_key)
    if cached is not None:
        payload, usage = cached
        parsed = validate_payload(payload)
        observation = SemanticProfileTaskObservation(
            task_id=spec.task_id,
            stage=spec.stage,
            call_key=call_key,
            cache_hit=True,
            submitted=False,
            status="validated_cache_reuse",
            input_tokens=input_tokens,
            output_reservation_tokens=spec.request.max_output_tokens,
            output_tokens=_count_or_none(usage, "completion_tokens", "output_tokens"),
            elapsed_ms=0,
            http_status=(
                usage.get("http_status")
                if isinstance(usage.get("http_status"), int)
                else None
            ),
            finish_reason=_safe_provider_label(usage.get("finish_reason")),
            usage=usage,
        )
        return SemanticProfileTaskResult(parsed, observation)

    if cancelled is not None and cancelled():
        raise SemanticProfileExecutionCancelled(
            "SP02 execution cancelled before provider submission"
        )
    try:
        attempt_path = checkpoint_store.start_attempt(
            call_key=call_key,
            stage=f"sp02.{spec.stage}",
            attempt_number=1,
            maximum_attempts=maximum_provider_calls,
            section_index=None,
            output_reservation_tokens=spec.request.max_output_tokens,
            additional_context_margin_tokens=safety_margin_tokens,
            request_configuration_id=SP02_EXECUTION_CONTRACT,
            generation_contracts={
                "execution_contract": SP02_EXECUTION_CONTRACT,
                "tokenizer_identity": tokenizer_identity,
                "response_schema_name": schema_name,
                "response_schema_sha256": hashlib.sha256(
                    _canonical_bytes(schema)
                ).hexdigest(),
                "request_sha256": hashlib.sha256(
                    _canonical_bytes(
                        [
                            {"role": item.role, "content": item.content}
                            for item in spec.request.messages
                        ]
                    )
                ).hexdigest(),
                "execution_identity_sha256": hashlib.sha256(
                    _canonical_bytes(dict(spec.execution_identity or {}))
                ).hexdigest(),
            },
            normalization_policy=None,
            record_job_state=False,
        )
    except SemanticEnrichmentCallBudgetExceeded as exc:
        raise SemanticProfileExecutionError(
            "SP02 shared provider-call budget is exhausted"
        ) from exc

    started = time.perf_counter()
    try:
        generated = generator.generate(spec.request)
    except Exception as exc:
        elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
        checkpoint_store.finish_attempt(
            attempt_path,
            status="provider_error",
            provider_error={"class": type(exc).__name__[:80]},
            provider_observation={
                "elapsed_ms": elapsed_ms,
                "input_tokens": input_tokens,
                "output_reservation_tokens": spec.request.max_output_tokens,
                "http_status": _http_status(exc),
            },
        )
        observation = SemanticProfileTaskObservation(
            task_id=spec.task_id,
            stage=spec.stage,
            call_key=call_key,
            cache_hit=False,
            submitted=True,
            status="provider_error",
            input_tokens=input_tokens,
            output_reservation_tokens=spec.request.max_output_tokens,
            output_tokens=None,
            elapsed_ms=elapsed_ms,
            http_status=_http_status(exc),
            finish_reason=None,
            usage={},
        )
        raise SemanticProfileExecutionError(
            f"SP02 provider failed during {spec.stage}"
        ) from exc

    elapsed_ms = max(0, int((time.perf_counter() - started) * 1000))
    usage = _response_usage(generated)
    http_status = _http_status(generated)
    finish_reason = _safe_provider_label(generated.finish_reason)
    provider_observation = {
        "elapsed_ms": elapsed_ms,
        "input_tokens": input_tokens,
        "output_reservation_tokens": spec.request.max_output_tokens,
        "output_tokens": _count_or_none(usage, "completion_tokens", "output_tokens"),
        "http_status": http_status,
        "finish_reason": finish_reason,
        "usage": usage,
    }
    if generated.finish_reason in {"length", "max_tokens", "max_output_tokens"}:
        checkpoint_store.finish_attempt(
            attempt_path,
            status="incomplete_output",
            provider_error={"class": "OutputLimitFinishReason"},
            provider_observation=provider_observation,
        )
        raise SemanticProfileInvalidOutput(
            "SP02 provider response ended at its output limit"
        )
    try:
        decoded = json.loads(generated.content)
        if not isinstance(decoded, dict):
            raise TypeError("structured response root must be an object")
        parsed = validate_payload(decoded)
    except (json.JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
        failures = (
            _validation_failure_codes(exc)
            if isinstance(exc, ValidationError)
            else [{"location": "$", "type": type(exc).__name__[:120]}]
        )
        checkpoint_store.finish_attempt(
            attempt_path,
            status="invalid_output",
            failure_codes=failures,
            raw_schema_conformance=False,
            provider_observation=provider_observation,
        )
        raise SemanticProfileInvalidOutput(
            f"SP02 response failed validation during {spec.stage}"
        ) from exc
    except Exception as exc:
        failures = [{"location": "$", "type": type(exc).__name__[:120]}]
        checkpoint_store.finish_attempt(
            attempt_path,
            status="invalid_output",
            failure_codes=failures,
            raw_schema_conformance=False,
            provider_observation=provider_observation,
        )
        raise SemanticProfileInvalidOutput(
            f"SP02 response binding failed during {spec.stage}"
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
    observation = SemanticProfileTaskObservation(
        task_id=spec.task_id,
        stage=spec.stage,
        call_key=call_key,
        cache_hit=False,
        submitted=True,
        status="completed_validated",
        input_tokens=input_tokens,
        output_reservation_tokens=spec.request.max_output_tokens,
        output_tokens=_count_or_none(usage, "completion_tokens", "output_tokens"),
        elapsed_ms=elapsed_ms,
        http_status=http_status,
        finish_reason=finish_reason,
        usage=usage,
    )
    return SemanticProfileTaskResult(parsed, observation)


__all__ = [
    "SP02_EXECUTION_CONTRACT",
    "SemanticProfileContextBudgetExceeded",
    "SemanticProfileExecutionCancelled",
    "SemanticProfileExecutionError",
    "SemanticProfileInvalidOutput",
    "SemanticProfileTaskObservation",
    "SemanticProfileTaskResult",
    "SemanticProfileTaskSpec",
    "execute_semantic_profile_task",
]

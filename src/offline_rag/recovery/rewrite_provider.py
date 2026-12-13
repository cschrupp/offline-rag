"""OpenAI-compatible recovery rewriter provider (independent of generation)."""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
from pydantic import ValidationError

from offline_rag.config.models import AppSettings
from offline_rag.core.ids import DIRECT_OUTPUT_V1
from offline_rag.core.network_policy import destination_satisfies_policy_no_dns
from offline_rag.generation.openai_compatible import (
    endpoint_authorized,
    normalize_endpoint,
)
from offline_rag.recovery.catalog_token_counting import (
    CATALOG_RESPONSE_FORMAT,
    Qwen4ChatTokenCounter,
    create_catalog_token_counter,
    measure_catalog_prompt,
    resolve_catalog_tokenizer_artifacts_path,
    structured_output_overhead_tokens,
)
from offline_rag.recovery.rewrite_contracts import (
    RECOVERY_REWRITE_OUTPUT_V1,
    RECOVERY_REWRITE_PROMPT_V1,
    RECOVERY_REWRITER_ADAPTER_V1,
    RecoveryRewriteError,
    RecoveryRewriteInputV1,
    RecoveryRewriteOutputV1,
    RecoveryRewriteProvenanceV1,
)
from offline_rag.recovery.rewrite_prompt import (
    build_catalog_conditional_recovery_rewrite_messages,
    build_conditional_recovery_rewrite_messages,
    build_recovery_rewrite_messages,
)
from offline_rag.recovery.rewrite_provenance import (
    build_conditional_recovery_rewrite_attempt_provenance,
    build_recovery_rewrite_attempt_provenance,
)


def effective_catalog_input_budget(settings: AppSettings) -> int:
    """Return input room after output reservation and model-context margin."""
    rewriter = settings.retrieval_recovery.rewriter
    try:
        counter = create_catalog_token_counter(
            encoding=rewriter.catalog_tokenizer_encoding,
            artifacts_path=resolve_catalog_tokenizer_artifacts_path(
                encoding=rewriter.catalog_tokenizer_encoding,
                shared_artifacts_path=settings.paths.tokenizer_artifacts,
                catalog_artifacts_path=rewriter.catalog_tokenizer_artifacts_path,
            ),
        )
        structured_overhead = structured_output_overhead_tokens(counter)
    except Exception as exc:
        raise RecoveryRewriteError(
            "catalog-aware rewrite tokenizer is unavailable",
            failure_reason="catalog_tokenizer_unavailable",
        ) from exc
    available = (
        rewriter.catalog_model_context_tokens
        - rewriter.max_output_tokens
        - rewriter.catalog_context_safety_margin_tokens
        - structured_overhead
    )
    if not isinstance(counter, Qwen4ChatTokenCounter):
        available -= 2 * rewriter.catalog_message_overhead_tokens
    if rewriter.catalog_input_token_budget is not None:
        available = min(available, rewriter.catalog_input_token_budget)
    if available <= 0:
        raise RecoveryRewriteError(
            "catalog-aware rewrite has no available input context",
            failure_reason="prompt_budget_exceeded",
        )
    return available


def _auth_headers(api_key: str | None) -> dict[str, str]:
    if not api_key:
        return {}
    return {"Authorization": f"Bearer {api_key}"}


def parse_recovery_rewrite_output(raw: str) -> RecoveryRewriteOutputV1:
    """Strict JSON parse of recovery-rewrite-output-v1. No repair."""
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RecoveryRewriteError(
            "recovery rewriter returned malformed JSON",
            failure_reason="malformed_output",
        ) from exc
    if not isinstance(payload, dict):
        raise RecoveryRewriteError(
            "recovery rewriter output must be a JSON object",
            failure_reason="malformed_output",
        )
    try:
        return RecoveryRewriteOutputV1.model_validate(payload)
    except ValidationError as exc:
        raise RecoveryRewriteError(
            f"recovery rewriter output failed contract validation: {exc}",
            failure_reason="malformed_output",
        ) from exc


def _extract_message_content(payload: dict[str, Any]) -> str:
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices:
        raise RecoveryRewriteError(
            "recovery rewriter response missing choices",
            failure_reason="provider_error",
        )
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    if not isinstance(message, dict):
        raise RecoveryRewriteError(
            "recovery rewriter response missing message",
            failure_reason="provider_error",
        )
    content = message.get("content")
    if not isinstance(content, str):
        raise RecoveryRewriteError(
            "recovery rewriter response content must be a string",
            failure_reason="provider_error",
        )
    return content


def _with_provenance(
    exc: RecoveryRewriteError,
    provenance: RecoveryRewriteProvenanceV1,
) -> RecoveryRewriteError:
    if exc.provenance is not None:
        return exc
    return RecoveryRewriteError(
        str(exc),
        failure_reason=exc.failure_reason,
        provenance=provenance,
        provider_http_status=exc.provider_http_status,
        provider_error_type=exc.provider_error_type,
        provider_error_code=exc.provider_error_code,
        provider_finish_reason=exc.provider_finish_reason,
        provider_prompt_tokens=exc.provider_prompt_tokens,
        provider_completion_tokens=exc.provider_completion_tokens,
        provider_total_tokens=exc.provider_total_tokens,
        catalog_provenance=exc.catalog_provenance,
    )


def _safe_provider_identity(value: Any) -> str | None:
    """Retain only short provider error identifiers, never message text."""
    if not isinstance(value, str):
        return None
    normalized = value.strip()
    if not normalized or len(normalized) > 80:
        return None
    if not re.fullmatch(r"[A-Za-z0-9_.:-]+", normalized):
        return None
    return normalized


def _usage_count(usage: Any, key: str) -> int | None:
    value = usage.get(key) if isinstance(usage, dict) else None
    return value if type(value) is int and value >= 0 else None


class OpenAICompatibleRecoveryRewriter:
    """Independently configured OpenAI-compatible recovery rewriter."""

    contract = RECOVERY_REWRITER_ADAPTER_V1

    def __init__(
        self,
        settings: AppSettings,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self.settings = settings
        rewriter = settings.retrieval_recovery.rewriter
        if rewriter.provider != "openai_compatible":
            raise RecoveryRewriteError(
                f"unsupported recovery rewriter provider: {rewriter.provider}",
                failure_reason="provider_error",
            )
        if rewriter.adapter_contract != RECOVERY_REWRITER_ADAPTER_V1:
            raise RecoveryRewriteError(
                f"unsupported recovery rewriter adapter_contract: "
                f"{rewriter.adapter_contract}",
                failure_reason="provider_error",
            )
        if rewriter.prompt_contract != RECOVERY_REWRITE_PROMPT_V1:
            raise RecoveryRewriteError(
                f"unsupported recovery rewriter prompt_contract: "
                f"{rewriter.prompt_contract}",
                failure_reason="provider_error",
            )
        if rewriter.output_contract != RECOVERY_REWRITE_OUTPUT_V1:
            raise RecoveryRewriteError(
                f"unsupported recovery rewriter output_contract: "
                f"{rewriter.output_contract}",
                failure_reason="provider_error",
            )
        self._owned_client = client is None
        timeout = float(rewriter.timeout_seconds)
        headers = _auth_headers(rewriter.api_key)
        self._client = client or httpx.Client(timeout=timeout, headers=headers)
        self.rewrite_calls = 0
        self.last_catalog_provenance: dict[str, Any] = {}
        self.last_provider_metadata: dict[str, Any] = {}

    def close(self) -> None:
        if self._owned_client:
            self._client.close()

    @property
    def base_url(self) -> str:
        return normalize_endpoint(self.settings.retrieval_recovery.rewriter.base_url)

    def _assert_authorized(self) -> None:
        rewriter = self.settings.retrieval_recovery.rewriter
        # Dual gate: network_policy AND approved_endpoints (allowlist cannot
        # override the network boundary).
        policy_failure = destination_satisfies_policy_no_dns(
            rewriter.base_url, network_policy=rewriter.network_policy
        )
        if policy_failure is not None:
            raise RecoveryRewriteError(
                f"configured recovery rewriter endpoint rejected by "
                f"network_policy={rewriter.network_policy}",
                failure_reason="authorization_error",
            )
        if not endpoint_authorized(
            rewriter.base_url, list(rewriter.approved_endpoints)
        ):
            raise RecoveryRewriteError(
                "configured recovery rewriter endpoint is not approved",
                failure_reason="authorization_error",
            )
        if rewriter.model not in rewriter.approved_models:
            raise RecoveryRewriteError(
                "configured recovery rewriter model is not approved",
                failure_reason="authorization_error",
            )

    def rewrite(
        self, rewrite_input: RecoveryRewriteInputV1
    ) -> tuple[RecoveryRewriteOutputV1, RecoveryRewriteProvenanceV1]:
        return self._rewrite(build_recovery_rewrite_messages(rewrite_input))

    def rewrite_bound_query(
        self,
        question: str,
        remaining_seconds: float,
        *,
        attempt_id: str | None = None,
        catalog_metadata: str | None = None,
        catalog_id: str | None = None,
        snapshot_id: str | None = None,
        catalog_document_count: int | None = None,
        catalog_input_tokens: int | None = None,
        catalog_prompt_sha256: str | None = None,
        catalog_tokenizer_identity: str | None = None,
        catalog_packing_time_ms: int | None = None,
        catalog_included_metadata_by_source_field: list[dict[str, Any]] | None = None,
        catalog_omitted_metadata_by_source_field: list[dict[str, Any]] | None = None,
        catalog_source_profiles: list[dict[str, Any]] | None = None,
    ) -> str:
        """Produce one retrieval query, optionally grounded in scoped catalog metadata."""
        rewriter_settings = self.settings.retrieval_recovery.rewriter
        catalog_provenance: dict[str, Any] = {}
        if rewriter_settings.catalog_aware_query_rewrite:
            if not all((catalog_metadata, catalog_id, snapshot_id)):
                raise RecoveryRewriteError(
                    "catalog-aware rewriting requires bound source metadata",
                    failure_reason="catalog_metadata_unavailable",
                )
            messages = build_catalog_conditional_recovery_rewrite_messages(
                question, catalog_metadata or ""
            )
            counter = create_catalog_token_counter(
                encoding=rewriter_settings.catalog_tokenizer_encoding,
                artifacts_path=resolve_catalog_tokenizer_artifacts_path(
                    encoding=rewriter_settings.catalog_tokenizer_encoding,
                    shared_artifacts_path=self.settings.paths.tokenizer_artifacts,
                    catalog_artifacts_path=(
                        rewriter_settings.catalog_tokenizer_artifacts_path
                    ),
                ),
            )
            try:
                measurement = measure_catalog_prompt(
                    counter,
                    messages,
                    response_format=CATALOG_RESPONSE_FORMAT,
                    message_overhead_tokens=(
                        0
                        if isinstance(counter, Qwen4ChatTokenCounter)
                        else rewriter_settings.catalog_message_overhead_tokens
                    ),
                )
            except Exception as exc:
                raise RecoveryRewriteError(
                    "catalog-aware rewrite tokenizer is unavailable",
                    failure_reason="catalog_tokenizer_unavailable",
                ) from exc
            input_tokens = measurement.input_tokens
            input_budget = effective_catalog_input_budget(self.settings)
            if input_tokens > input_budget:
                raise RecoveryRewriteError(
                    "catalog-aware rewrite exceeds the model-context input budget",
                    failure_reason="prompt_budget_exceeded",
                )
            if (
                catalog_input_tokens is not None
                and catalog_input_tokens != input_tokens
            ):
                raise RecoveryRewriteError(
                    "catalog prompt token count changed after packing",
                    failure_reason="configuration_error",
                )
            if (
                catalog_prompt_sha256 is not None
                and catalog_prompt_sha256 != measurement.prompt_sha256
            ):
                raise RecoveryRewriteError(
                    "catalog prompt identity changed after packing",
                    failure_reason="configuration_error",
                )
            if (
                catalog_tokenizer_identity is not None
                and catalog_tokenizer_identity != measurement.tokenizer_identity
            ):
                raise RecoveryRewriteError(
                    "catalog tokenizer identity changed after packing",
                    failure_reason="configuration_error",
                )
            catalog_provenance = {
                "catalog_id": catalog_id,
                "snapshot_id": snapshot_id,
                "catalog_document_count": catalog_document_count,
                "catalog_input_tokens": input_tokens,
                "catalog_prompt_sha256": measurement.prompt_sha256,
                "catalog_tokenizer_identity": measurement.tokenizer_identity,
                "catalog_structured_output_tokens": measurement.structured_output_tokens,
                "catalog_input_budget_tokens": input_budget,
                "catalog_model_context_tokens": rewriter_settings.catalog_model_context_tokens,
                "catalog_output_reservation_tokens": rewriter_settings.max_output_tokens,
                "catalog_safety_margin_tokens": rewriter_settings.catalog_context_safety_margin_tokens,
                "catalog_reserved_context_tokens": (
                    input_tokens
                    + measurement.structured_output_tokens
                    + rewriter_settings.max_output_tokens
                    + rewriter_settings.catalog_context_safety_margin_tokens
                ),
                "catalog_tokenizer_encoding": rewriter_settings.catalog_tokenizer_encoding,
                "catalog_packing_time_ms": catalog_packing_time_ms,
                "catalog_included_metadata_by_source_field": (
                    catalog_included_metadata_by_source_field or []
                ),
                "catalog_omitted_metadata_by_source_field": (
                    catalog_omitted_metadata_by_source_field or []
                ),
                "catalog_source_profiles": catalog_source_profiles or [],
            }
        else:
            if catalog_metadata is not None:
                raise RecoveryRewriteError(
                    "catalog metadata supplied to a non-catalog rewrite contract",
                    failure_reason="configuration_error",
                )
            messages = build_conditional_recovery_rewrite_messages(question)
        try:
            output, _ = self._rewrite(
                messages,
                remaining_seconds=remaining_seconds,
                attempt_id=attempt_id,
                provenance=build_conditional_recovery_rewrite_attempt_provenance(
                    self.settings
                ),
            )
        except RecoveryRewriteError as exc:
            if catalog_provenance:
                catalog_provenance.update(self.last_provider_metadata)
                self.last_catalog_provenance = catalog_provenance
                exc.catalog_provenance = dict(catalog_provenance)
            raise
        if catalog_provenance:
            catalog_provenance.update(self.last_provider_metadata)
        self.last_catalog_provenance = catalog_provenance
        return output.rewritten_query

    def _rewrite(
        self,
        messages: list[dict[str, str]],
        *,
        remaining_seconds: float | None = None,
        attempt_id: str | None = None,
        provenance: RecoveryRewriteProvenanceV1 | None = None,
    ) -> tuple[RecoveryRewriteOutputV1, RecoveryRewriteProvenanceV1]:
        attempt = provenance or build_recovery_rewrite_attempt_provenance(
            self.settings, rewrite_call_count=1
        )
        self.last_provider_metadata = {}
        request_started = time.perf_counter()
        try:
            self._assert_authorized()
            self.rewrite_calls += 1
            rewriter = self.settings.retrieval_recovery.rewriter
            body: dict[str, Any] = {
                "model": rewriter.model,
                "temperature": float(rewriter.temperature),
                "max_tokens": int(rewriter.max_output_tokens),
                "messages": messages,
                "response_format": {"type": "json_object"},
                "chat_template_kwargs": {"enable_thinking": False},
            }
            _ = DIRECT_OUTPUT_V1
            url = f"{self.base_url}/chat/completions"
            headers = _auth_headers(rewriter.api_key)
            if isinstance(attempt_id, str) and re.fullmatch(
                r"rra_[a-f0-9]{32}", attempt_id
            ):
                headers["X-Seneca-Request-ID"] = attempt_id
            try:
                response = self._client.post(
                    url,
                    json=body,
                    headers=headers,
                    **(
                        {
                            "timeout": min(
                                float(rewriter.timeout_seconds), remaining_seconds
                            )
                        }
                        if remaining_seconds is not None
                        else {}
                    ),
                )
            except httpx.TimeoutException as exc:
                raise RecoveryRewriteError(
                    "recovery rewriter timed out",
                    failure_reason="timeout",
                    provenance=attempt,
                ) from exc
            except httpx.HTTPError as exc:
                raise RecoveryRewriteError(
                    f"recovery rewriter transport error: {exc}",
                    failure_reason="transport_error",
                    provenance=attempt,
                ) from exc
            if response.status_code >= 400:
                provider_error_type = None
                provider_error_code = None
                try:
                    error_payload = response.json()
                    error_details = (
                        error_payload.get("error")
                        if isinstance(error_payload, dict)
                        else None
                    )
                    if isinstance(error_details, dict):
                        provider_error_type = _safe_provider_identity(
                            error_details.get("type")
                        )
                        provider_error_code = _safe_provider_identity(
                            error_details.get("code")
                        )
                except json.JSONDecodeError, ValueError:
                    pass
                self.last_provider_metadata = {
                    "rewrite_provider_http_status": response.status_code,
                    "rewrite_provider_error_type": provider_error_type,
                    "rewrite_provider_error_code": provider_error_code,
                    "rewrite_provider_latency_ms": int(
                        (time.perf_counter() - request_started) * 1000
                    ),
                }
                raise RecoveryRewriteError(
                    f"recovery rewriter provider error: HTTP {response.status_code}",
                    failure_reason="provider_error",
                    provenance=attempt,
                    provider_http_status=response.status_code,
                    provider_error_type=provider_error_type,
                    provider_error_code=provider_error_code,
                )
            try:
                payload = response.json()
            except json.JSONDecodeError as exc:
                raise RecoveryRewriteError(
                    "recovery rewriter returned non-JSON HTTP body",
                    failure_reason="provider_error",
                    provenance=attempt,
                ) from exc
            if not isinstance(payload, dict):
                raise RecoveryRewriteError(
                    "recovery rewriter HTTP JSON must be an object",
                    failure_reason="provider_error",
                    provenance=attempt,
                )
            choices = payload.get("choices")
            choice = choices[0] if isinstance(choices, list) and choices else None
            usage = payload.get("usage")
            self.last_provider_metadata = {
                "rewrite_provider_http_status": response.status_code,
                "rewrite_provider_finish_reason": (
                    _safe_provider_identity(choice.get("finish_reason"))
                    if isinstance(choice, dict)
                    else None
                ),
                "rewrite_provider_prompt_tokens": _usage_count(usage, "prompt_tokens"),
                "rewrite_provider_completion_tokens": _usage_count(
                    usage, "completion_tokens"
                ),
                "rewrite_provider_total_tokens": _usage_count(usage, "total_tokens"),
                "rewrite_provider_latency_ms": int(
                    (time.perf_counter() - request_started) * 1000
                ),
            }
            if (
                self.last_provider_metadata["rewrite_provider_finish_reason"]
                == "length"
            ):
                raise RecoveryRewriteError(
                    "recovery rewriter output was truncated",
                    failure_reason="incomplete_output",
                    provenance=attempt,
                    provider_http_status=response.status_code,
                    provider_finish_reason="length",
                    provider_prompt_tokens=self.last_provider_metadata[
                        "rewrite_provider_prompt_tokens"
                    ],
                    provider_completion_tokens=self.last_provider_metadata[
                        "rewrite_provider_completion_tokens"
                    ],
                    provider_total_tokens=self.last_provider_metadata[
                        "rewrite_provider_total_tokens"
                    ],
                )
            raw = _extract_message_content(payload)
            parsed = parse_recovery_rewrite_output(raw)
        except RecoveryRewriteError as exc:
            if not self.last_provider_metadata:
                self.last_provider_metadata = {
                    "rewrite_provider_latency_ms": int(
                        (time.perf_counter() - request_started) * 1000
                    )
                }
            for attribute, metadata_key in (
                ("provider_http_status", "rewrite_provider_http_status"),
                ("provider_error_type", "rewrite_provider_error_type"),
                ("provider_error_code", "rewrite_provider_error_code"),
                ("provider_finish_reason", "rewrite_provider_finish_reason"),
                ("provider_prompt_tokens", "rewrite_provider_prompt_tokens"),
                ("provider_completion_tokens", "rewrite_provider_completion_tokens"),
                ("provider_total_tokens", "rewrite_provider_total_tokens"),
            ):
                if getattr(exc, attribute) is None:
                    setattr(
                        exc, attribute, self.last_provider_metadata.get(metadata_key)
                    )
            raise _with_provenance(exc, attempt) from exc

        success = attempt.model_copy(update={"rewritten_query": parsed.rewritten_query})
        return parsed, success

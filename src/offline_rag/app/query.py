"""Product grounded query use case (15E / D06–D08 / D21)."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from offline_rag.app.corpus import validate_product_corpus_name
from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.operations import OperationHandle
from offline_rag.app.query_binding import (
    SnapshotQueryBinding,
    build_snapshot_query_binding,
)
from offline_rag.app.query_failure import (
    StageBreadcrumb,
    classify_grounded_query_failure,
    log_grounded_query_failure,
    log_trace_persistence_failure,
)
from offline_rag.app.query_runtime import SnapshotQueryRuntimeHandle
from offline_rag.app.runtime import ApplicationRuntime
from offline_rag.app.snapshot import PRODUCT_MODE_GROUNDED_V1, CorpusReadSnapshot
from offline_rag.app.traces import (
    ProductQueryTrace,
    ProductTraceDiagnosticSummary,
    ProductTraceExecutionSummary,
    ProductTraceIdentitySummary,
    ProductTraceInternalFailure,
    ProductTraceRequestSummary,
    ProductTraceSourceScope,
    ProductTraceStore,
    allocate_trace_id,
)
from offline_rag.app.workspace.models import (
    SourceVersionRecord,
    WorkspaceRecord,
    WorkspaceRevision,
    WorkspaceStatus,
)
from offline_rag.app.workspace.semantic_catalog import (
    build_scoped_rewrite_catalog_metadata,
)
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.generation.config_hash import build_product_v2_generation_config_hash
from offline_rag.generation.excerpts import build_citation_excerpt
from offline_rag.generation.orchestrate import GroundedAnswerError
from offline_rag.generation.projection_v2 import (
    assign_public_citation_refs,
    project_plain_answer,
)
from offline_rag.recovery.rewrite_provider import effective_catalog_input_budget

MAX_QUESTION_CHARS = 8000

ProductSuccessStatus = Literal["answered", "insufficient_evidence", "model_abstain"]

_CITATION_PUBLIC_FIELDS = (
    "evidence_unit_id",
    "document_id",
    "source_chunk_id",
    "kind",
    "section_path",
    "page_start",
    "page_end",
    "line_start",
    "line_end",
    "clipped",
)


@dataclass(frozen=True, slots=True)
class ProductQueryResponse:
    corpus: str
    snapshot_id: str
    product_mode_id: str
    trace_id: str
    status: ProductSuccessStatus
    answer: str | None
    citations: list[dict[str, Any]]
    answer_blocks: list[dict[str, Any]]
    abstention_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "corpus": self.corpus,
            "snapshot_id": self.snapshot_id,
            "product_mode_id": self.product_mode_id,
            "trace_id": self.trace_id,
            "status": self.status,
            "answer": self.answer,
            "citations": self.citations,
            "answer_blocks": self.answer_blocks,
            "abstention_reason": self.abstention_reason,
        }


@dataclass(frozen=True, slots=True)
class BoundSnapshotQueryOutcome:
    """Result of executing a query against one already-resolved snapshot."""

    snapshot: CorpusReadSnapshot
    binding: SnapshotQueryBinding
    trace_id: str
    status: ProductSuccessStatus
    answer: str | None
    citations: list[dict[str, Any]]
    answer_blocks: list[dict[str, Any]]
    abstention_reason: str | None
    recovery_diagnostics: dict[str, Any] | None = None
    conditional_recovery: dict[str, Any] | None = None
    transient_generation_recovered: bool = False
    evidence_unit_texts: dict[str, str] | None = None
    retrieved_leads: list[dict[str, Any]] | None = None


@dataclass(frozen=True, slots=True)
class WorkspaceQueryResponse:
    """Workspace-scoped projection of a grounded answer (S16-D08)."""

    workspace_id: str
    workspace_revision: WorkspaceRevision
    snapshot_id: str
    product_mode_id: str
    trace_id: str
    status: ProductSuccessStatus
    answer: str | None
    citations: list[dict[str, Any]]
    answer_blocks: list[dict[str, Any]]
    abstention_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "workspace_revision": self.workspace_revision,
            "snapshot_id": self.snapshot_id,
            "product_mode_id": self.product_mode_id,
            "trace_id": self.trace_id,
            "status": self.status,
            "answer": self.answer,
            "citations": self.citations,
            "answer_blocks": self.answer_blocks,
            "abstention_reason": self.abstention_reason,
        }


def normalize_product_question(question: str) -> str:
    """Trim outer whitespace only; enforce non-empty and max length."""
    if not isinstance(question, str):
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="question_invalid"),
        )
    trimmed = question.strip()
    if not trimmed:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="question_empty"),
        )
    if len(trimmed) > MAX_QUESTION_CHARS:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="question_too_long"),
        )
    return trimmed


def _question_sha256(question: str) -> str:
    return hashlib.sha256(question.encode("utf-8")).hexdigest()


def _latency_int(diagnostics: dict[str, Any] | None, key: str) -> int | None:
    if not diagnostics:
        return None
    latency = diagnostics.get("latency_ms")
    if not isinstance(latency, dict):
        return None
    value = latency.get(key)
    if value is None:
        return None
    try:
        return int(value)
    except TypeError, ValueError:
        return None


def _validate_result_binding(
    result: GroundedAnswerResult,
    *,
    binding: SnapshotQueryBinding,
) -> None:
    if result.dense_index_id not in (None, binding.dense_index_id):
        raise AppError(ErrorCode.CITATION_INVALID)
    if result.lexical_index_id not in (None, binding.lexical_index_id):
        raise AppError(ErrorCode.CITATION_INVALID)
    if result.context_config_hash not in (None, binding.context_config_hash):
        raise AppError(ErrorCode.CITATION_INVALID)


def _project_v2_citations(
    result: GroundedAnswerResult,
    *,
    snapshot: CorpusReadSnapshot,
    binding: SnapshotQueryBinding,
    document_ids: frozenset[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Project answer_blocks + citations with citation_ref / excerpt (A2-D14/D15)."""
    _validate_result_binding(result, binding=binding)
    inventory = {entry.document_id for entry in snapshot.corpus_manifest.documents}
    if not result.answer_blocks:
        raise AppError(ErrorCode.INTERNAL_ERROR)
    public_blocks, ordered_ids = assign_public_citation_refs(list(result.answer_blocks))
    by_id = {c.evidence_unit_id: c for c in result.citations}
    projected: list[dict[str, Any]] = []
    for index, evidence_id in enumerate(ordered_ids, start=1):
        citation = by_id.get(evidence_id)
        if citation is None:
            raise AppError(ErrorCode.CITATION_INVALID)
        if citation.document_id not in inventory:
            raise AppError(ErrorCode.CITATION_INVALID)
        if document_ids is not None and citation.document_id not in document_ids:
            raise AppError(ErrorCode.CITATION_INVALID)
        # Excerpt from ResolvedCitation cannot carry unit text; use diagnostics
        # metadata if present, else empty. Prefer unit text from result metadata.
        excerpt = ""
        excerpt_clipped = False
        unit_text = None
        units_meta = (result.metadata or {}).get("evidence_unit_texts")
        if isinstance(units_meta, dict):
            unit_text = units_meta.get(evidence_id)
        if isinstance(unit_text, str):
            excerpt, excerpt_clipped = build_citation_excerpt(unit_text)
        row = {field: getattr(citation, field) for field in _CITATION_PUBLIC_FIELDS}
        row["citation_ref"] = f"c{index}"
        row["excerpt"] = excerpt
        row["excerpt_clipped"] = excerpt_clipped
        projected.append(row)
    return [b.as_dict() for b in public_blocks], projected


def _map_generation_failure(result: GroundedAnswerResult) -> AppError:
    if result.status == "citation_invalid":
        return AppError(ErrorCode.CITATION_INVALID)
    reason = result.generation_failure_reason or ""
    diagnostics = result.diagnostics if isinstance(result.diagnostics, dict) else {}
    trace_diagnostics = diagnostics.get("trace_diagnostics")
    provider_status = (
        trace_diagnostics.get("provider_http_status")
        if isinstance(trace_diagnostics, dict)
        else None
    )
    if reason == "timeout":
        return AppError(ErrorCode.GENERATION_TIMEOUT)
    if reason in {"transport_error", "unavailable"}:
        return AppError(
            ErrorCode.GENERATION_UNAVAILABLE,
            retryable_override=provider_status not in {401, 403},
        )
    if reason in {"response_parse_error", "output_schema_invalid"}:
        return AppError(ErrorCode.RESPONSE_PARSE_ERROR)
    retryable = provider_status in {408, 429} or (
        type(provider_status) is int and provider_status >= 500
    )
    return AppError(ErrorCode.GENERATION_FAILED, retryable_override=retryable)


def _project_success(
    result: GroundedAnswerResult,
    *,
    snapshot: CorpusReadSnapshot,
    binding: SnapshotQueryBinding,
    document_ids: frozenset[str] | None = None,
) -> tuple[
    ProductSuccessStatus,
    str | None,
    list[dict[str, Any]],
    list[dict[str, Any]],
    str | None,
]:
    if result.status == "answered":
        # D21 / B2: answered requires validated citations and claim blocks.
        if not result.citations:
            raise AppError(ErrorCode.CITATION_INVALID)
        if not result.answer_blocks:
            raise AppError(ErrorCode.INTERNAL_ERROR)
        answer = project_plain_answer(list(result.answer_blocks))
        if not answer.strip():
            raise AppError(ErrorCode.INTERNAL_ERROR)
        answer_blocks, citations = _project_v2_citations(
            result,
            snapshot=snapshot,
            binding=binding,
            document_ids=document_ids,
        )
        if not citations:
            raise AppError(ErrorCode.CITATION_INVALID)
        return "answered", answer, citations, answer_blocks, None

    if result.status == "insufficient_evidence":
        reason = result.product_abstention_reason
        if result.abstention_reason == "model_abstain":
            if reason not in {
                "insufficient_support",
                "conflicting_evidence",
                "model_declined",
            }:
                reason = "model_declined"
            return "model_abstain", None, [], [], reason
        if result.abstention_reason == "empty_context":
            if reason not in {"no_evidence", "insufficient_support"}:
                reason = "no_evidence"
            return "insufficient_evidence", None, [], [], reason
        raise AppError(ErrorCode.INTERNAL_ERROR)

    if result.status in {"generation_failed", "citation_invalid"}:
        raise _map_generation_failure(result)

    raise AppError(ErrorCode.INTERNAL_ERROR)


def _execute_snapshot_query(
    handle: SnapshotQueryRuntimeHandle,
    *,
    retrieval_question: str,
    answer_intent: str,
    control: OperationHandle | None = None,
    provider_correlation_id: str | None = None,
    document_ids: frozenset[str] | None = None,
    semantic_catalog_provider: Callable[[], dict[str, Any]] | None = None,
) -> GroundedAnswerResult:
    """Execute grounded query against an already-bound snapshot runtime."""
    checkpoint = None if control is None else control.checkpoint
    return handle.answer(
        retrieval_question=retrieval_question,
        answer_intent=answer_intent,
        checkpoint=checkpoint,
        remaining_seconds=(None if control is None else control.remaining_seconds),
        provider_invocation_started=(
            None if control is None else control.mark_provider_invocation_started
        ),
        provider_correlation_id=provider_correlation_id,
        document_ids=document_ids,
        semantic_catalog_provider=semantic_catalog_provider,
    )


def _recovery_diagnostics(result: GroundedAnswerResult) -> dict[str, Any]:
    """Expose only observed retrieval and generation facts needed for recovery."""
    details: dict[str, int | bool] = {"generator_invoked": result.generator_invoked}
    diagnostics = result.diagnostics
    count = (
        diagnostics.get("evidence_unit_count")
        if isinstance(diagnostics, dict)
        else None
    )
    if type(count) is int and count >= 0:
        details["evidence_unit_count"] = count
    conditional = (
        diagnostics.get("retrieval_recovery") if isinstance(diagnostics, dict) else None
    )
    if isinstance(conditional, dict):
        details["conditional_recovery"] = conditional
    return details


def _execution_summary(
    result: GroundedAnswerResult | None,
    *,
    provider_invocation_count: int = 0,
    provider_correlation_id: str | None = None,
) -> ProductTraceExecutionSummary:
    if result is None:
        return ProductTraceExecutionSummary(
            generator_invoked=provider_invocation_count > 0,
            attempt_count=provider_invocation_count,
            provider_correlation_id=provider_correlation_id,
        )
    citations = list(result.citations)
    diagnostics = result.diagnostics if isinstance(result.diagnostics, dict) else {}
    return ProductTraceExecutionSummary(
        citation_evidence_unit_ids=[c.evidence_unit_id for c in citations],
        citation_document_ids=[c.document_id for c in citations],
        citation_chunk_ids=[c.source_chunk_id for c in citations],
        citation_count=len(citations),
        context_latency_ms=_latency_int(diagnostics, "context"),
        generation_latency_ms=_latency_int(diagnostics, "generation"),
        total_latency_ms=_latency_int(diagnostics, "total"),
        generator_invoked=(
            bool(result.generator_invoked) or provider_invocation_count > 0
        ),
        attempt_count=max(int(result.attempt_count), provider_invocation_count),
        provider_correlation_id=provider_correlation_id,
    )


def _internal_trace_diagnostics(
    result: GroundedAnswerResult | None,
    *,
    recovery_diagnostics: dict[str, Any] | None = None,
) -> ProductTraceDiagnosticSummary | None:
    raw: dict[str, Any] = {}
    if result is not None and isinstance(result.diagnostics, dict):
        trace_raw = result.diagnostics.get("trace_diagnostics")
        if isinstance(trace_raw, dict):
            raw.update(trace_raw)
    if recovery_diagnostics is not None:
        raw.setdefault("phase", "grounded_generation")
        raw["conditional_recovery"] = recovery_diagnostics
    if not raw:
        return None
    allowed = set(ProductTraceDiagnosticSummary.model_fields)
    payload = {key: value for key, value in raw.items() if key in allowed}
    try:
        return ProductTraceDiagnosticSummary.model_validate(payload)
    except TypeError, ValueError:
        # Diagnostic projection must never change a query's scientific outcome.
        return None


def _identity_summary(
    binding: SnapshotQueryBinding, *, generation_config_hash: str
) -> ProductTraceIdentitySummary:
    return ProductTraceIdentitySummary(
        corpus_id=binding.corpus_id,
        chunk_set_id=binding.chunk_set_id,
        dense_index_id=binding.dense_index_id,
        lexical_index_id=binding.lexical_index_id,
        fusion_config_hash=binding.fusion_config_hash,
        reranker_config_hash=binding.reranker_config_hash,
        context_config_hash=binding.context_config_hash,
        generation_config_hash=generation_config_hash,
    )


def _commit_terminal_trace(
    store: ProductTraceStore,
    record: ProductQueryTrace,
    *,
    stage_breadcrumb: StageBreadcrumb,
) -> None:
    """Persist terminal trace. Failure → internal_error without dangling trace_id."""
    try:
        store.commit(record)
    except AppError as exc:
        log_trace_persistence_failure(
            trace_id=record.trace_id,
            exc=exc,
            stage_breadcrumb=stage_breadcrumb,
        )
        raise AppError(ErrorCode.INTERNAL_ERROR) from exc
    except Exception as exc:
        log_trace_persistence_failure(
            trace_id=record.trace_id,
            exc=exc,
            stage_breadcrumb=stage_breadcrumb,
        )
        raise AppError(ErrorCode.INTERNAL_ERROR) from exc


def run_bound_snapshot_query(
    runtime: ApplicationRuntime,
    *,
    snapshot: CorpusReadSnapshot,
    question: str | None = None,
    retrieval_question: str | None = None,
    answer_intent: str | None = None,
    control: OperationHandle | None = None,
    document_ids: frozenset[str] | None = None,
    source_scope: ProductTraceSourceScope | None = None,
    claim_terminal: bool = False,
) -> BoundSnapshotQueryOutcome:
    """Execute the canonical grounded query against an already-resolved snapshot.

    This is the single execution path for every product read surface. The caller
    owns snapshot *resolution*, which is what distinguishes the product path
    (``current.json``) from the workspace path (``workspace.current_snapshot_id``);
    execution, tracing, and citation validation must not differ between them.

    Dual-question (A2-D05a): ``retrieval_question`` drives retrieval/assembly;
    ``answer_intent`` drives generation. When only ``question`` is supplied
    (``/query``), all three are equal.
    """
    if retrieval_question is not None or answer_intent is not None:
        retrieval = normalize_product_question(
            retrieval_question if retrieval_question is not None else (question or "")
        )
        intent = normalize_product_question(
            answer_intent if answer_intent is not None else (question or "")
        )
    else:
        if question is None:
            raise AppError(
                ErrorCode.REQUEST_INVALID,
                details=SafeErrorDetails(reason="question_invalid"),
            )
        retrieval = normalize_product_question(question)
        intent = retrieval
    binding = build_snapshot_query_binding(runtime.settings, snapshot)
    if binding.product_mode_id != PRODUCT_MODE_GROUNDED_V1:
        raise AppError(
            ErrorCode.SNAPSHOT_UNAVAILABLE,
            details=SafeErrorDetails(reason="unsupported_product_mode"),
        )

    if control is not None:
        control.checkpoint("pre_bind")
    handle = runtime.query_runtimes.acquire(binding)
    try:
        if control is not None:
            control.checkpoint("pre_trace")
        # Execution begins — allocate durable trace identity (D11).
        trace_id = allocate_trace_id()
        if control is not None:
            control.bind_provider_correlation(trace_id)
        store = ProductTraceStore(runtime.settings)
        created_at = datetime.now(tz=UTC)
        gencfg = build_product_v2_generation_config_hash(runtime.settings)
        # Query-trace scientific request hash is the retrieval question.
        request_summary = ProductTraceRequestSummary(
            question_sha256=_question_sha256(retrieval),
            question_char_count=len(retrieval),
            source_scope=source_scope,
        )
        identity = _identity_summary(binding, generation_config_hash=gencfg)

        result: GroundedAnswerResult | None = None
        mapped_error: AppError | None = None
        caught_fault: BaseException | None = None
        recovery_diagnostics: dict[str, Any] | None = None
        stage_breadcrumb: StageBreadcrumb = "execution"
        semantic_catalog_provider = None
        if source_scope is not None and document_ids:

            def provide_semantic_catalog() -> dict[str, Any]:
                if frozenset(source_scope.document_ids) != document_ids:
                    raise ValueError("semantic catalog source scope changed")
                catalog_result = build_scoped_rewrite_catalog_metadata(
                    runtime.settings,
                    workspace_id=source_scope.workspace_id,
                    corpus_name=snapshot.corpus_name,
                    snapshot_id=snapshot.snapshot_id,
                    document_ids=document_ids,
                    question=retrieval,
                    token_budget=effective_catalog_input_budget(runtime.settings),
                )
                return {
                    "catalog_metadata": catalog_result.metadata_json,
                    "catalog_id": catalog_result.catalog_id,
                    "snapshot_id": snapshot.snapshot_id,
                    "catalog_document_count": catalog_result.source_count,
                    "catalog_metadata_candidate_count": catalog_result.metadata_candidate_count,
                    "catalog_metadata_included_count": catalog_result.metadata_included_count,
                    "catalog_metadata_omitted_count": catalog_result.metadata_omitted_count,
                    "catalog_input_tokens": catalog_result.input_tokens,
                    "catalog_prompt_sha256": catalog_result.prompt_sha256,
                    "catalog_tokenizer_identity": catalog_result.tokenizer_identity,
                    "catalog_structured_output_tokens": catalog_result.structured_output_tokens,
                    "catalog_packing_time_ms": catalog_result.packing_time_ms,
                    "catalog_included_metadata_by_source_field": (
                        catalog_result.included_by_source_field or []
                    ),
                    "catalog_omitted_metadata_by_source_field": (
                        catalog_result.omitted_by_source_field or []
                    ),
                    "catalog_source_profiles": catalog_result.source_profiles or [],
                    "catalog_safety_margin_tokens": runtime.settings.retrieval_recovery.rewriter.catalog_context_safety_margin_tokens,
                    "catalog_reserved_context_tokens": (
                        catalog_result.input_tokens
                        + catalog_result.structured_output_tokens
                        + runtime.settings.retrieval_recovery.rewriter.max_output_tokens
                        + runtime.settings.retrieval_recovery.rewriter.catalog_context_safety_margin_tokens
                    ),
                    "catalog_input_budget_tokens": effective_catalog_input_budget(
                        runtime.settings
                    ),
                    "catalog_model_context_tokens": runtime.settings.retrieval_recovery.rewriter.catalog_model_context_tokens,
                    "catalog_output_reservation_tokens": runtime.settings.retrieval_recovery.rewriter.max_output_tokens,
                    "catalog_tokenizer_encoding": runtime.settings.retrieval_recovery.rewriter.catalog_tokenizer_encoding,
                }

            semantic_catalog_provider = provide_semantic_catalog
        try:
            if control is not None:
                control.checkpoint("pre_execute")
            result = _execute_snapshot_query(
                handle,
                retrieval_question=retrieval,
                answer_intent=intent,
                control=control,
                provider_correlation_id=trace_id,
                document_ids=document_ids,
                semantic_catalog_provider=semantic_catalog_provider,
            )
            if control is not None:
                control.checkpoint("post_execute")
            stage_breadcrumb = "projection"
            if control is not None:
                control.checkpoint("pre_project")
            status, answer, citations, answer_blocks, abstention_reason = (
                _project_success(
                    result,
                    snapshot=snapshot,
                    binding=binding,
                    document_ids=document_ids,
                )
            )
            if claim_terminal and control is not None:
                runtime.operations.claim_query_terminal(control)
        except AppError as exc:
            caught_fault = exc
            raw_recovery = getattr(exc, "recovery_trace", None)
            if isinstance(raw_recovery, dict):
                recovery_diagnostics = raw_recovery
            mapped_error = exc
            status = None
            answer = None
            citations = []
            answer_blocks = []
            abstention_reason = None
        except GroundedAnswerError as exc:
            caught_fault = exc
            if isinstance(exc.recovery_trace, dict):
                recovery_diagnostics = exc.recovery_trace
            mapped_error = AppError(
                ErrorCode.INTERNAL_ERROR,
                details=SafeErrorDetails(reason="orchestration_fault"),
            )
            mapped_error.__cause__ = exc
            status = None
            answer = None
            citations = []
            answer_blocks = []
            abstention_reason = None
        except Exception as exc:  # noqa: BLE001 - map unexpected defects to D08
            caught_fault = exc
            mapped_error = AppError(ErrorCode.INTERNAL_ERROR)
            mapped_error.__cause__ = exc
            status = None
            answer = None
            citations = []
            answer_blocks = []
            abstention_reason = None

        if mapped_error is not None:
            internal_failure: ProductTraceInternalFailure | None = None
            if (
                mapped_error.code == ErrorCode.INTERNAL_ERROR
                and caught_fault is not None
            ):
                internal_failure = classify_grounded_query_failure(
                    caught_fault,
                    stage_breadcrumb=stage_breadcrumb,
                )
                log_grounded_query_failure(
                    trace_id=trace_id,
                    classification=internal_failure,
                    exc=caught_fault,
                )
            record = ProductQueryTrace(
                trace_id=trace_id,
                created_at=created_at,
                corpus=binding.corpus_name,
                snapshot_id=binding.snapshot_id,
                product_mode_id=binding.product_mode_id,
                request=request_summary,
                identity=identity,
                status=None,
                error_code=str(mapped_error.code),
                execution=_execution_summary(
                    result,
                    provider_invocation_count=(
                        0 if control is None else control.provider_invocation_count
                    ),
                    provider_correlation_id=trace_id,
                ),
                internal_failure=internal_failure,
                internal_diagnostics=_internal_trace_diagnostics(
                    result, recovery_diagnostics=recovery_diagnostics
                ),
            )
            _commit_terminal_trace(store, record, stage_breadcrumb=stage_breadcrumb)
            raise AppError(
                mapped_error.code,
                message=mapped_error.message,
                trace_id=trace_id,
                retryable_override=mapped_error.retryable,
            ) from mapped_error

        assert status is not None
        record = ProductQueryTrace(
            trace_id=trace_id,
            created_at=created_at,
            corpus=binding.corpus_name,
            snapshot_id=binding.snapshot_id,
            product_mode_id=binding.product_mode_id,
            request=request_summary,
            identity=identity,
            status=status,
            error_code=None,
            execution=_execution_summary(
                result,
                provider_invocation_count=(
                    0 if control is None else control.provider_invocation_count
                ),
                provider_correlation_id=trace_id,
            ),
            internal_failure=None,
            internal_diagnostics=_internal_trace_diagnostics(result),
        )
        _commit_terminal_trace(store, record, stage_breadcrumb=stage_breadcrumb)
        return BoundSnapshotQueryOutcome(
            snapshot=snapshot,
            binding=binding,
            trace_id=trace_id,
            status=status,
            answer=answer,
            citations=citations,
            answer_blocks=answer_blocks,
            abstention_reason=abstention_reason,
            recovery_diagnostics=(
                _recovery_diagnostics(result)
                if result is not None and status != "answered"
                else None
            ),
            conditional_recovery=(
                result.diagnostics.get("retrieval_recovery")
                if result is not None
                and isinstance(result.diagnostics, dict)
                and isinstance(result.diagnostics.get("retrieval_recovery"), dict)
                else None
            ),
            transient_generation_recovered=bool(
                result is not None
                and isinstance(result.diagnostics, dict)
                and isinstance(result.diagnostics.get("trace_diagnostics"), dict)
                and result.diagnostics["trace_diagnostics"].get(
                    "recovered_after_local_runner_reset"
                )
            ),
            evidence_unit_texts=(
                {
                    key: value
                    for key, value in result.metadata.get(
                        "evidence_unit_texts", {}
                    ).items()
                    if isinstance(key, str) and isinstance(value, str)
                }
                if result is not None
                and isinstance(result.metadata.get("evidence_unit_texts"), dict)
                else None
            ),
            retrieved_leads=(
                [
                    lead
                    for lead in result.metadata.get("retrieved_evidence_leads", [])
                    if isinstance(lead, dict)
                ]
                if result is not None
                and result.status == "insufficient_evidence"
                and result.product_abstention_reason
                in {"insufficient_support", "conflicting_evidence", "model_declined"}
                and isinstance(result.metadata, dict)
                and isinstance(result.metadata.get("retrieved_evidence_leads"), list)
                else None
            ),
        )
    finally:
        runtime.query_runtimes.release(handle)


def run_product_query(
    runtime: ApplicationRuntime,
    *,
    corpus: str,
    question: str,
    control: OperationHandle | None = None,
) -> ProductQueryResponse:
    """Canonical app-layer product query (snapshot-bound, traced).

    Resolves the corpus current publication, then delegates to the shared bound
    execution path.
    """
    runtime.require_ready()
    if control is not None:
        control.checkpoint("pre_validate")
    name = validate_product_corpus_name(corpus)
    normalized = normalize_product_question(question)

    # Pre-execution: resolve snapshot + bind/validate cached query runtime.
    # No trace yet — backing failures are snapshot_unavailable (D08/D11).
    if control is not None:
        control.checkpoint("pre_resolve")
    snapshot = runtime.publication.resolve(name)
    outcome = run_bound_snapshot_query(
        runtime, snapshot=snapshot, question=normalized, control=control
    )
    return ProductQueryResponse(
        corpus=outcome.binding.corpus_name,
        snapshot_id=outcome.binding.snapshot_id,
        product_mode_id=outcome.binding.product_mode_id,
        trace_id=outcome.trace_id,
        status=outcome.status,
        answer=outcome.answer,
        citations=outcome.citations,
        answer_blocks=outcome.answer_blocks,
        abstention_reason=outcome.abstention_reason,
    )


def _active_source_index(
    record: WorkspaceRecord,
    *,
    selected_source_ids: frozenset[str] | None = None,
) -> dict[str, list[SourceVersionRecord]]:
    index: dict[str, list[SourceVersionRecord]] = {}
    for source in record.sources:
        if not source.active or source.document_id is None:
            continue
        if (
            selected_source_ids is not None
            and source.source_id not in selected_source_ids
        ):
            continue
        index.setdefault(source.document_id, []).append(source)
    return index


def _enrich_workspace_citations(
    citations: list[dict[str, Any]],
    *,
    record: WorkspaceRecord,
    require_mapping: bool,
    selected_source_ids: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Attach workspace source identity to snapshot-level citations.

    Citations are scientific (``document_id``); the UI needs the logical source
    the user actually uploaded. Mapping must be unambiguous: if an answered
    citation cannot be attributed to exactly one active source, the workspace
    view of that answer would be wrong, so fail closed rather than emit a
    citation the user cannot trace back (S16-D12).
    """
    index = _active_source_index(record, selected_source_ids=selected_source_ids)
    enriched: list[dict[str, Any]] = []
    for citation in citations:
        row = dict(citation)
        matches = index.get(str(citation.get("document_id")), [])
        if len(matches) == 1:
            source = matches[0]
            row["source_id"] = source.source_id
            row["source_version"] = source.version
            row["source_display_name"] = source.display_name
        elif require_mapping:
            raise AppError(
                ErrorCode.CITATION_INVALID,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id,
                    reason="citation_source_unmappable"
                    if not matches
                    else "citation_source_ambiguous",
                ),
            )
        else:
            row["source_id"] = None
            row["source_version"] = None
            row["source_display_name"] = None
        enriched.append(row)
    return enriched


def _resolve_workspace_source_scope(
    record: WorkspaceRecord,
    *,
    source_ids: list[str] | None,
) -> tuple[ProductTraceSourceScope, frozenset[str], frozenset[str]]:
    """Resolve logical source_ids to document scope for a bound workspace record."""
    active_by_id = {
        source.source_id: source
        for source in record.sources
        if source.active and source.document_id
    }
    if source_ids is not None and len(source_ids) == 0:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(
                workspace_id=record.workspace_id, reason="empty_source_scope"
            ),
        )
    if source_ids is None:
        selected = list(active_by_id.values())
        mode: Literal["all_active", "selected"] = "all_active"
    else:
        if len(source_ids) != len(set(source_ids)):
            raise AppError(
                ErrorCode.REQUEST_INVALID,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id, reason="duplicate_source_ids"
                ),
            )
        selected = []
        for source_id in source_ids:
            source = active_by_id.get(source_id)
            if source is None:
                raise AppError(
                    ErrorCode.SOURCE_UNKNOWN,
                    details=SafeErrorDetails(
                        workspace_id=record.workspace_id, source_id=source_id
                    ),
                )
            selected.append(source)
        mode = "selected"

    logical_ids = sorted({source.source_id for source in selected})
    document_ids = sorted(
        {str(source.document_id) for source in selected if source.document_id}
    )
    scope = ProductTraceSourceScope(
        workspace_id=record.workspace_id,
        workspace_revision=int(record.revision),
        mode=mode,
        source_ids=logical_ids,
        document_ids=document_ids,
    )
    return scope, frozenset(logical_ids), frozenset(document_ids)


def run_workspace_query(
    runtime: ApplicationRuntime,
    *,
    workspace_id: str,
    question: str,
    source_ids: list[str] | None = None,
    control: OperationHandle | None = None,
) -> WorkspaceQueryResponse:
    """Workspace-scoped grounded query bound to the workspace's own snapshot.

    The workspace record — not ``current.json`` — is the authority for which
    snapshot a workspace reads. Re-resolving the corpus current publication here
    would let an unrelated concurrent publication (or a retired-then-republished
    corpus) silently answer from a snapshot this workspace never claimed.

    EMPTY fails closed and never falls back to the previously current snapshot
    (S16-D08 / S16-D13).
    """
    runtime.require_ready()
    if control is not None:
        control.checkpoint("pre_validate")
    store = WorkspaceStore(runtime.settings)
    record = store.get(workspace_id)
    if (
        record.status is not WorkspaceStatus.ACTIVE
        or record.current_snapshot_id is None
    ):
        raise AppError(
            ErrorCode.WORKSPACE_NOT_READY,
            details=SafeErrorDetails(
                workspace_id=workspace_id,
                reason="workspace_empty"
                if record.status is WorkspaceStatus.EMPTY
                else "workspace_no_current_publication",
            ),
        )
    normalized = normalize_product_question(question)

    bound_revision = record.revision
    bound_snapshot_id = record.current_snapshot_id
    source_scope, selected_logical, document_scope = _resolve_workspace_source_scope(
        record, source_ids=source_ids
    )
    if control is not None:
        control.checkpoint("pre_resolve")
    snapshot = runtime.publication.resolve_snapshot(
        record.backing_corpus_name, bound_snapshot_id
    )

    # Torn read: a mutation committed between reading the record and binding its
    # snapshot. The binding is no longer the workspace's current state, so refuse
    # rather than answer from a revision the client cannot name.
    recheck = store.get(workspace_id)
    if (
        recheck.revision != bound_revision
        or recheck.current_snapshot_id != bound_snapshot_id
    ):
        raise AppError(
            ErrorCode.WORKSPACE_CONFLICT,
            details=SafeErrorDetails(
                workspace_id=workspace_id, reason="workspace_revision_changed"
            ),
        )

    outcome = run_bound_snapshot_query(
        runtime,
        snapshot=snapshot,
        question=normalized,
        control=control,
        document_ids=document_scope,
        source_scope=source_scope,
    )
    citations = _enrich_workspace_citations(
        outcome.citations,
        record=record,
        require_mapping=outcome.status == "answered",
        selected_source_ids=selected_logical,
    )
    return WorkspaceQueryResponse(
        workspace_id=workspace_id,
        workspace_revision=bound_revision,
        snapshot_id=outcome.binding.snapshot_id,
        product_mode_id=outcome.binding.product_mode_id,
        trace_id=outcome.trace_id,
        status=outcome.status,
        answer=outcome.answer,
        citations=citations,
        answer_blocks=outcome.answer_blocks,
        abstention_reason=outcome.abstention_reason,
    )


def get_product_trace(runtime: ApplicationRuntime, trace_id: str) -> dict[str, Any]:
    """Cheap durable trace read — unknown/expired/malformed → trace_unknown."""
    runtime.require_ready()
    store = ProductTraceStore(runtime.settings)
    record = store.get(trace_id)
    if record is None:
        raise AppError(ErrorCode.TRACE_UNKNOWN)
    return store.public_projection(record)

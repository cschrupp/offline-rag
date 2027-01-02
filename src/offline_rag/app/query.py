"""Product grounded query use case (15E / D06–D08 / D21)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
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
    ProductTraceCandidateScore,
    ProductTraceDiagnosticSummary,
    ProductTraceEffectiveRetrievalConfiguration,
    ProductTraceEvidenceObservation,
    ProductTraceExecutionSummary,
    ProductTraceIdentitySummary,
    ProductTraceInternalFailure,
    ProductTraceObservedCandidate,
    ProductTraceRequestSummary,
    ProductTraceRetrievalAttempt,
    ProductTraceSourceScope,
    ProductTraceStore,
    ProductTraceTerminologyNomination,
    ProductTraceWorkspaceSource,
    allocate_trace_id,
)
from offline_rag.app.workspace.inspection_companion import InspectionCompanionStore
from offline_rag.app.workspace.models import (
    SourceVersionRecord,
    WorkspaceRecord,
    WorkspaceRevision,
    WorkspaceStatus,
)
from offline_rag.app.workspace.source_inspection import load_source_inspection
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.chunking.persistence import load_chunk_set_manifest
from offline_rag.core.ids import canonical_config_hash
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.generation.attempt_observation import GenerationAttemptEventV1
from offline_rag.generation.config_hash import build_product_v2_generation_config_hash
from offline_rag.generation.excerpts import build_citation_excerpt
from offline_rag.generation.orchestrate import GroundedAnswerError
from offline_rag.generation.projection_v2 import (
    assign_public_citation_refs,
    project_plain_answer,
)
from offline_rag.hybrid.complementary import COMPLEMENTARY_EVIDENCE_CONTRACT
from offline_rag.hybrid.terminology import (
    TERMINOLOGY_RECORD_SCAN_LIMIT,
    TerminologyAcquisitionError,
    TerminologyEvidenceRecord,
    records_from_native_projection,
)
from offline_rag.rerank.retrieve import RetrievalLimits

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


@dataclass(frozen=True, slots=True)
class _WorkspaceSourceInventory:
    """Source metadata captured from one admitted workspace snapshot."""

    sources: tuple[ProductTraceWorkspaceSource, ...]
    omitted: int
    indexed_parent_chunk_count: int | None
    indexed_child_chunk_count: int | None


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
    extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
    attempt_observer: Any | None = None,
    preferred_document_ids: frozenset[str] = frozenset(),
) -> GroundedAnswerResult:
    """Execute grounded query against an already-bound snapshot runtime."""
    checkpoint = None if control is None else control.checkpoint
    return handle.answer(
        retrieval_question=retrieval_question,
        answer_intent=answer_intent,
        checkpoint=checkpoint,
        remaining_seconds=(None if control is None else control.remaining_seconds),
        provider_submission_started=(
            None if control is None else control.mark_provider_invocation_started
        ),
        provider_correlation_id=provider_correlation_id,
        document_ids=document_ids,
        extra_terminology_records=extra_terminology_records,
        attempt_observer=attempt_observer,
        **(
            {"preferred_document_ids": preferred_document_ids}
            if preferred_document_ids
            else {}
        ),
    )


def _observed_candidate(
    candidate: Any,
    *,
    rank: int | None = None,
    score: float | None = None,
    dense_rank: int | None = None,
    dense_score: float | None = None,
    lexical_rank: int | None = None,
    lexical_score: float | None = None,
    selection_reason: str | None = None,
) -> ProductTraceObservedCandidate:
    """Copy only stable identities, ranking facts, and citation locators."""
    return ProductTraceObservedCandidate(
        chunk_id=candidate.chunk_id,
        document_id=candidate.document_id,
        rank=int(rank if rank is not None else candidate.rank),
        score=float(score if score is not None else candidate.score),
        parent_chunk_id=candidate.parent_chunk_id,
        section_path=list(candidate.section_path),
        page_start=candidate.page_start,
        page_end=candidate.page_end,
        dense_rank=dense_rank,
        dense_score=dense_score,
        lexical_rank=lexical_rank,
        lexical_score=lexical_score,
        selection_reason=selection_reason,
    )


def _generation_attempt_observation(
    event: GenerationAttemptEventV1,
) -> ProductTraceRetrievalAttempt:
    """Build a bounded, content-free observation from canonical execution."""
    dense = list(event.dense_candidates)
    lexical = list(event.lexical_candidates)
    fused = list(event.fused_candidates)
    input_candidates = list(event.input_candidates)
    truncated = any(
        len(items) > 256 for items in (dense, lexical, fused, input_candidates)
    )
    context = event.context
    context_metadata = context.metadata if context is not None else {}
    selection_reasons = context_metadata.get("candidate_selection_reasons", {})
    if not isinstance(selection_reasons, dict):
        selection_reasons = {}
    raw_scores = (
        (context.metadata or {}).get("all_reranked_candidate_scores", [])
        if context is not None
        else []
    )
    reranked: list[ProductTraceCandidateScore] = []
    if isinstance(raw_scores, list):
        for item in raw_scores[:256]:
            if not isinstance(item, dict):
                continue
            try:
                reranked.append(ProductTraceCandidateScore.model_validate(item))
            except TypeError, ValueError:
                truncated = True
        truncated = truncated or len(raw_scores) > 256

    evidence: list[ProductTraceEvidenceObservation] = []
    if context is not None:
        units = list(context.evidence_units)
        truncated = truncated or len(units) > 64
        for unit in units[:64]:
            evidence.append(
                ProductTraceEvidenceObservation(
                    evidence_unit_id=unit.evidence_unit_id,
                    source_chunk_id=unit.source_chunk_id,
                    document_id=unit.document_id,
                    kind=unit.kind,
                    section_path=list(unit.section_path),
                    page_start=unit.page_start,
                    page_end=unit.page_end,
                    clipped=unit.clipped,
                    token_count=unit.token_count,
                )
            )

    def observed_candidates_from_metadata(
        key: str, maximum: int
    ) -> list[ProductTraceObservedCandidate]:
        raw = context_metadata.get(key, [])
        if not isinstance(raw, list):
            return []
        observations: list[ProductTraceObservedCandidate] = []
        for item in raw[:maximum]:
            if not isinstance(item, dict):
                continue
            try:
                observations.append(ProductTraceObservedCandidate.model_validate(item))
            except TypeError, ValueError:
                continue
        return observations

    stage_latency_ms: dict[str, int] = {}
    raw_latency = context_metadata.get("latency_ms", {})
    if isinstance(raw_latency, dict):
        for key, value in raw_latency.items():
            if isinstance(key, str) and type(value) is int and value >= 0:
                stage_latency_ms[key] = value
            elif key == "hybrid_rerank_breakdown" and isinstance(value, dict):
                for subkey, subvalue in value.items():
                    if (
                        isinstance(subkey, str)
                        and type(subvalue) is int
                        and subvalue >= 0
                    ):
                        stage_latency_ms[subkey] = subvalue

    raw_terminology = context_metadata.get("terminology_evidence", {})
    raw_terminology_nominations = (
        raw_terminology.get("nominations", [])
        if isinstance(raw_terminology, dict)
        else []
    )
    terminology_nominations: list[ProductTraceTerminologyNomination] = []
    if isinstance(raw_terminology_nominations, list):
        for item in raw_terminology_nominations[:30]:
            if not isinstance(item, dict):
                continue
            try:
                terminology_nominations.append(
                    ProductTraceTerminologyNomination.model_validate(item)
                )
            except TypeError, ValueError:
                truncated = True
        truncated = truncated or len(raw_terminology_nominations) > 30

    observed_reranker_input = [
        _observed_candidate(
            candidate,
            score=candidate.fusion.rrf_score,
            dense_rank=candidate.fusion.dense_rank,
            dense_score=candidate.fusion.dense_score,
            lexical_rank=candidate.fusion.lexical_rank,
            lexical_score=candidate.fusion.lexical_score,
            selection_reason=selection_reasons.get(candidate.chunk_id),
        )
        for candidate in input_candidates[:256]
    ]

    return ProductTraceRetrievalAttempt(
        attempt_id=event.attempt_id,
        role=event.role,
        retrieval_question_sha256=_question_sha256(event.retrieval_query),
        dense_candidates=[_observed_candidate(candidate) for candidate in dense[:256]],
        lexical_candidates=[
            _observed_candidate(candidate) for candidate in lexical[:256]
        ],
        fused_candidates=[
            _observed_candidate(
                candidate,
                score=candidate.fusion.rrf_score,
                dense_rank=candidate.fusion.dense_rank,
                dense_score=candidate.fusion.dense_score,
                lexical_rank=candidate.fusion.lexical_rank,
                lexical_score=candidate.fusion.lexical_score,
            )
            for candidate in fused[:256]
        ],
        reranker_input=observed_reranker_input,
        original_retained_candidates=(
            [
                candidate
                for candidate in observed_reranker_input
                if candidate.selection_reason == "original_retained"
            ]
            if event.role == "recovery"
            else []
        ),
        nominated_candidates=observed_candidates_from_metadata(
            "nominated_candidates", 6
        ),
        displaced_candidates=observed_candidates_from_metadata(
            "displaced_candidates", 30
        ),
        reranked_candidates=reranked,
        reranker_survivors=(
            [
                str(chunk_id)
                for chunk_id in context_metadata.get(
                    "reranked_candidate_chunk_ids", []
                )[:30]
            ]
            if isinstance(context_metadata.get("reranked_candidate_chunk_ids"), list)
            else []
        ),
        contextual_metadata_token_counts=(
            {
                str(chunk_id): int(count)
                for chunk_id, count in list(
                    context_metadata.get("contextual_metadata_token_counts", {}).items()
                )[:30]
                if type(count) is int and 0 <= count <= 128
            }
            if isinstance(
                context_metadata.get("contextual_metadata_token_counts"), dict
            )
            else {}
        ),
        effective_fusion_config_hash=(
            None if context is None else context.fusion_config_hash
        ),
        effective_reranker_config_hash=(
            None if context is None else context.reranker_config_hash
        ),
        complementary_evidence=context_metadata.get("complementary_evidence"),
        terminology_nominations=terminology_nominations,
        assembled_evidence=evidence,
        context_latency_ms=event.context_latency_ms,
        rewrite_latency_ms=event.rewrite_latency_ms,
        generation_latency_ms=event.generation_latency_ms,
        generation_status=None if event.result is None else event.result.status,
        abstention_reason=(
            None
            if event.result is None
            else event.result.product_abstention_reason
            or event.result.abstention_reason
        ),
        failure_stage=event.failure_stage,
        failure_class=event.failure_class,
        observation_truncated=truncated,
        stage_latency_ms=stage_latency_ms,
    )


def _effective_retrieval_configuration(
    settings: Any,
) -> ProductTraceEffectiveRetrievalConfiguration:
    """Capture the current effective limits, rather than UI defaults."""
    recovery = settings.retrieval_recovery
    quality = settings.retrieval_quality
    limits = RetrievalLimits.resolve(settings)
    dense_depth, lexical_depth = limits.dense, limits.lexical
    input_contract = (
        "contextualized-pair-v1"
        if quality.contextual_reranking_enabled
        else settings.reranker.input_construction
    )
    complementary_policy = (
        COMPLEMENTARY_EVIDENCE_CONTRACT
        if quality.complementary_evidence_enabled
        else None
    )
    treatment_identity = canonical_config_hash(
        {
            "dense_query_strategy": settings.dense.query_text.strategy,
            "dense_query_contract": settings.dense.query_text.contract_version,
            "dense_model": settings.dense.model,
            "dense_depth": dense_depth,
            "lexical_depth": lexical_depth,
            "candidate_nomination_enabled": quality.candidate_nomination_enabled,
            "nomination_policy_id": (
                "section-nomination-24-plus-6-v1"
                if quality.candidate_nomination_enabled
                else None
            ),
            "contextual_reranking_enabled": quality.contextual_reranking_enabled,
            "contextual_metadata_max_tokens": (
                quality.contextual_metadata_max_tokens
                if quality.contextual_reranking_enabled
                else 0
            ),
            "contextual_input_contract": input_contract,
            **(
                {"complementary_policy_id": complementary_policy}
                if complementary_policy
                else {}
            ),
        }
    ).removeprefix("cfg_")
    return ProductTraceEffectiveRetrievalConfiguration(
        dense_query_strategy=settings.dense.query_text.strategy,
        dense_query_contract=settings.dense.query_text.contract_version,
        dense_model=settings.dense.model,
        dense_depth=dense_depth,
        lexical_depth=lexical_depth,
        fusion_method=settings.fusion.method,
        fusion_contract=settings.fusion.contract_version,
        rrf_k=int(settings.fusion.rrf_k),
        fused_candidate_limit=limits.fused,
        reranker_model=settings.reranker.model.model_id,
        reranker_revision=settings.reranker.model.revision,
        reranker_input_contract=input_contract,
        reranker_input_limit=limits.reranker_input,
        reranker_output_limit=int(settings.context.anchor_k),
        reranker_sequence_limit=int(settings.reranker.max_length),
        context_anchor_limit=int(settings.context.anchor_k),
        context_token_limit=int(settings.context.max_context_tokens),
        recovery_enabled=bool(recovery.enabled),
        recovery_strategy=(
            recovery.experimental_strategy if recovery.enabled else None
        ),
        candidate_nomination_enabled=bool(quality.candidate_nomination_enabled),
        candidate_depth=quality.candidate_depth,
        nomination_policy_id=(
            "section-nomination-24-plus-6-v1"
            if quality.candidate_nomination_enabled
            else None
        ),
        contextual_reranking_enabled=bool(quality.contextual_reranking_enabled),
        contextual_metadata_max_tokens=(
            int(quality.contextual_metadata_max_tokens)
            if quality.contextual_reranking_enabled
            else 0
        ),
        contextual_input_contract=input_contract,
        complementary_policy_id=complementary_policy,
        treatment_config_sha256=treatment_identity,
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
    retrieval_attempts: list[ProductTraceRetrievalAttempt] | None = None,
    effective_retrieval_configuration: (
        ProductTraceEffectiveRetrievalConfiguration | None
    ) = None,
    workspace_sources: list[ProductTraceWorkspaceSource] | None = None,
    workspace_sources_omitted: int = 0,
    indexed_parent_chunk_count: int | None = None,
    indexed_child_chunk_count: int | None = None,
) -> ProductTraceDiagnosticSummary | None:
    raw: dict[str, Any] = {}
    if result is not None and isinstance(result.diagnostics, dict):
        trace_raw = result.diagnostics.get("trace_diagnostics")
        if isinstance(trace_raw, dict):
            raw.update(trace_raw)
    if recovery_diagnostics is not None:
        raw.setdefault("phase", "grounded_generation")
        raw["conditional_recovery"] = recovery_diagnostics
    if retrieval_attempts is not None:
        raw.setdefault("phase", "grounded_generation")
        raw["retrieval_attempts"] = retrieval_attempts
        raw["effective_retrieval_configuration"] = effective_retrieval_configuration
        raw["workspace_sources"] = workspace_sources or []
        raw["workspace_sources_omitted"] = workspace_sources_omitted
        raw["indexed_parent_chunk_count"] = indexed_parent_chunk_count
        raw["indexed_child_chunk_count"] = indexed_child_chunk_count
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
    workspace_sources: list[ProductTraceWorkspaceSource] | None = None,
    workspace_sources_omitted: int = 0,
    extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
    indexed_parent_chunk_count: int | None = None,
    indexed_child_chunk_count: int | None = None,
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
    if runtime.settings.retrieval_quality.terminology_evidence_enabled:
        handle = runtime.query_runtimes.acquire(
            binding,
            checkpoint=None if control is None else control.checkpoint,
        )
    else:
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
        observed_attempts: list[ProductTraceRetrievalAttempt] = []
        retrieval_configuration = (
            _effective_retrieval_configuration(handle.settings)
            if source_scope is not None
            else None
        )

        def observe_retrieval_attempt(event: GenerationAttemptEventV1) -> None:
            if source_scope is None or len(observed_attempts) >= 2:
                return
            try:
                observed_attempts.append(_generation_attempt_observation(event))
            except AttributeError, TypeError, ValueError:
                # This observation is optional and must not change query outcome.
                return

        result: GroundedAnswerResult | None = None
        mapped_error: AppError | None = None
        caught_fault: BaseException | None = None
        recovery_diagnostics: dict[str, Any] | None = None
        stage_breadcrumb: StageBreadcrumb = "execution"
        try:
            if control is not None:
                control.checkpoint("pre_execute")
            execute_kwargs: dict[str, Any] = {
                "retrieval_question": retrieval,
                "answer_intent": intent,
                "control": control,
                "provider_correlation_id": trace_id,
                "document_ids": document_ids,
                "attempt_observer": (
                    observe_retrieval_attempt if source_scope is not None else None
                ),
            }
            if runtime.settings.retrieval_quality.terminology_evidence_enabled:
                execute_kwargs["extra_terminology_records"] = extra_terminology_records
            if source_scope is not None and source_scope.preferred_document_ids:
                execute_kwargs["preferred_document_ids"] = frozenset(
                    source_scope.preferred_document_ids
                )
            result = _execute_snapshot_query(handle, **execute_kwargs)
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
                    result,
                    recovery_diagnostics=recovery_diagnostics,
                    retrieval_attempts=(
                        observed_attempts if source_scope is not None else None
                    ),
                    effective_retrieval_configuration=retrieval_configuration,
                    workspace_sources=workspace_sources,
                    workspace_sources_omitted=workspace_sources_omitted,
                    indexed_parent_chunk_count=indexed_parent_chunk_count,
                    indexed_child_chunk_count=indexed_child_chunk_count,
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
            internal_diagnostics=_internal_trace_diagnostics(
                result,
                retrieval_attempts=(
                    observed_attempts if source_scope is not None else None
                ),
                effective_retrieval_configuration=retrieval_configuration,
                workspace_sources=workspace_sources,
                workspace_sources_omitted=workspace_sources_omitted,
                indexed_parent_chunk_count=indexed_parent_chunk_count,
                indexed_child_chunk_count=indexed_child_chunk_count,
            ),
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


def _apply_workspace_source_preferences(
    record: WorkspaceRecord,
    scope: ProductTraceSourceScope,
    *,
    enabled: bool,
    question: str,
    explicit: list[str] | None,
    published_names: dict[str, str] | None = None,
) -> None:
    allowed = set(scope.document_ids)
    if explicit is not None and not set(explicit) <= allowed:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="preferred_document_outside_source_scope"),
        )
    if not enabled:
        return
    if explicit is not None:
        scope.preferred_document_ids = sorted(set(explicit))
        scope.source_preference_origin = "explicit"
        scope.source_preference_status = "resolved" if explicit else "cleared"
        return

    # Detect ambiguity against the whole authenticated inventory, even if a
    # document was filtered out of the current retrieval scope.
    names: dict[str, set[str]] = {}
    for source in record.sources:
        if not source.active or not source.document_id:
            continue
        filename = (published_names or {}).get(source.document_id, source.display_name)
        for name in (
            filename,
            Path(filename).stem,
            source.display_name,
            Path(source.display_name).stem,
            source.document_id,
        ):
            key = " ".join(name.casefold().split())
            if key:
                names.setdefault(key, set()).add(source.document_id)
    normalized = " ".join(question.casefold().split())
    matches: list[tuple[int, int, set[str]]] = []
    for name, ids in names.items():
        for match in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", normalized):
            matches.append((match.start(), match.end(), ids))
    comparison = re.match(r"^(?:compare|contrast)\b", normalized) is not None
    instruction = re.search(
        r"\b(?:using|according to|based on|without|excluding)\b", normalized
    )
    if not matches:
        if comparison or instruction:
            scope.source_preference_origin = "text"
            scope.source_preference_status = "unresolved"
        else:
            scope.source_preference_status = "neutral"
        return

    scope.source_preference_origin = "text"
    scope.source_preference_status = "unresolved"
    if re.search(
        r"\b(?:without|exclude|excluding|except|avoid|not|no|ignore)\b", normalized
    ):
        scope.source_preference_status = "excluded"
        return

    preferred: set[str] = set()
    spans: list[tuple[int, int]] = []
    for start, end, ids in sorted(matches, key=lambda match: (match[0], -match[1])):
        if spans and start < spans[-1][1]:
            if end > spans[-1][1]:
                scope.source_preference_status = "ambiguous"
                return
            continue
        if len(ids) != 1:
            scope.source_preference_status = "ambiguous"
            return
        if not ids <= allowed:
            return
        preferred.update(ids)
        spans.append((start, end))

    # Recognize only simple positive clauses. Replace matched names with a
    # marker so conjunctions inside a verified title are left intact.
    if "@" in normalized:
        return
    shape = normalized
    for start, end in reversed(spans):
        shape = shape[:start] + "@" + shape[end:]
    if re.search(
        r"\b(?:another|unidentified|unnamed|unspecified)\s+(?:source|manual|document|textbook)\b",
        shape,
    ):
        return
    source_list = r"@(?:(?:\s+(?:and|with|versus|vs\.?)\s+|,\s*(?:and\s+)?)@)*"
    qualifier = r"(?:\s+(?:about|on|for|regarding|in|over)\s+[^@]+)?"
    if comparison:
        recognized = len(spans) >= 2 and re.fullmatch(
            r"(?:compare|contrast)\s+" + source_list + qualifier + r"[?.]?", shape
        )
    else:
        named_subject = re.fullmatch(
            r"(?:what|how|why)\s+(?:does|do|did)\s+@\s+[^@]+", shape
        )
        using_sources = re.fullmatch(
            r"[^@]*\b(?:using|according to|based on)\s+"
            + source_list
            + qualifier
            + r"[?.]?",
            shape,
        )
        recognized = named_subject or using_sources
    if recognized:
        scope.preferred_document_ids = sorted(preferred)
        scope.source_preference_status = "resolved"


def _capture_workspace_source_inventory(
    runtime: ApplicationRuntime,
    *,
    record: WorkspaceRecord,
    snapshot: CorpusReadSnapshot,
    selected_logical: frozenset[str],
) -> _WorkspaceSourceInventory:
    """Capture source identities and index counts from the admitted binding.

    The workspace record is supplied by the caller rather than reloaded here.
    Conversation turns can therefore retain the source metadata that was
    admitted with their historical revision even if the workspace changes
    before diagnostics are read.
    """
    active_sources = [source for source in record.sources if source.active]
    active_sources.sort(
        key=lambda source: (source.source_id not in selected_logical, source.source_id)
    )
    source_observations = [
        ProductTraceWorkspaceSource(
            source_id=source.source_id,
            source_version=source.version,
            document_id=source.document_id,
            display_name=source.display_name,
            selected_for_query=source.source_id in selected_logical,
        )
        for source in active_sources[:128]
    ]

    chunk_manifest = None
    try:
        candidate_manifest = load_chunk_set_manifest(
            runtime.settings.paths.chunk_manifests
            / Path(snapshot.identity.chunk_manifest).name
        )
        if candidate_manifest.chunk_set_id == snapshot.identity.chunk_set_id:
            chunk_manifest = candidate_manifest
    except OSError, ValueError:
        # Counts are optional diagnostics. Snapshot resolution remains the
        # authoritative readiness check and query execution continues normally.
        pass

    document_chunk_counts = (
        {}
        if chunk_manifest is None
        else {
            entry.document_id: (entry.parent_count, entry.child_count)
            for entry in chunk_manifest.documents
        }
    )
    source_observations = [
        source.model_copy(
            update={
                "parent_chunk_count": document_chunk_counts.get(
                    source.document_id, (None, None)
                )[0],
                "child_chunk_count": document_chunk_counts.get(
                    source.document_id, (None, None)
                )[1],
            }
        )
        for source in source_observations
    ]
    return _WorkspaceSourceInventory(
        sources=tuple(source_observations),
        omitted=max(0, len(active_sources) - 128),
        indexed_parent_chunk_count=(
            None if chunk_manifest is None else chunk_manifest.total_parent_count
        ),
        indexed_child_chunk_count=(
            None if chunk_manifest is None else chunk_manifest.total_child_count
        ),
    )


def run_workspace_query(
    runtime: ApplicationRuntime,
    *,
    workspace_id: str,
    question: str,
    source_ids: list[str] | None = None,
    preferred_document_ids: list[str] | None = None,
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
    _apply_workspace_source_preferences(
        record,
        source_scope,
        enabled=runtime.settings.retrieval_quality.source_prioritization_enabled,
        question=normalized,
        explicit=preferred_document_ids,
        published_names={
            entry.document_id: entry.source_name
            for entry in snapshot.corpus_manifest.documents
        }
        if runtime.settings.retrieval_quality.source_prioritization_enabled
        else None,
    )
    source_inventory = _capture_workspace_source_inventory(
        runtime,
        record=record,
        snapshot=snapshot,
        selected_logical=selected_logical,
    )
    native_terminology_capacity = TERMINOLOGY_RECORD_SCAN_LIMIT
    if runtime.settings.retrieval_quality.terminology_evidence_enabled:
        binding = build_snapshot_query_binding(runtime.settings, snapshot)
        query_runtime = runtime.query_runtimes.acquire(
            binding,
            checkpoint=None if control is None else control.checkpoint,
        )
        try:
            native_terminology_capacity = (
                TERMINOLOGY_RECORD_SCAN_LIMIT - query_runtime.terminology_record_count
            )
        finally:
            runtime.query_runtimes.release(query_runtime)
    extra_terminology_records = _workspace_native_terminology_records(
        runtime,
        record=record,
        document_ids=document_scope,
        control=control,
        native_record_capacity=native_terminology_capacity,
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
        workspace_sources=list(source_inventory.sources),
        workspace_sources_omitted=source_inventory.omitted,
        extra_terminology_records=extra_terminology_records,
        indexed_parent_chunk_count=source_inventory.indexed_parent_chunk_count,
        indexed_child_chunk_count=source_inventory.indexed_child_chunk_count,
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


def _workspace_native_terminology_records(
    runtime: ApplicationRuntime,
    *,
    record: WorkspaceRecord,
    document_ids: frozenset[str],
    control: OperationHandle | None,
    native_record_capacity: int = TERMINOLOGY_RECORD_SCAN_LIMIT,
) -> tuple[TerminologyEvidenceRecord, ...]:
    """Load only verified, selected native dictionary rows for terminology search."""
    if (
        native_record_capacity < 0
        or native_record_capacity > TERMINOLOGY_RECORD_SCAN_LIMIT
    ):
        raise ValueError("native terminology record capacity is invalid")
    if (
        not runtime.settings.retrieval_quality.terminology_evidence_enabled
        or record.inspection_companion_id is None
        or record.current_snapshot_id is None
        or not document_ids
    ):
        return ()
    if control is not None:
        control.checkpoint("pre_terminology_companion")
    try:
        companion, _digest = InspectionCompanionStore(runtime.settings).load(
            record.inspection_companion_id,
            expected_workspace_id=record.workspace_id,
            expected_snapshot_id=record.current_snapshot_id,
        )
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise AppError(
            ErrorCode.SNAPSHOT_UNAVAILABLE,
            details=SafeErrorDetails(
                workspace_id=record.workspace_id,
                snapshot_id=record.current_snapshot_id,
                reason="terminology_companion_invalid",
            ),
        ) from exc

    active_sources = {
        source.source_id: source
        for source in record.sources
        if source.active and source.document_id in document_ids
    }
    records: list[TerminologyEvidenceRecord] = []
    for companion_source in companion.sources:
        if companion_source.source.document_id not in document_ids:
            continue
        source = active_sources.get(companion_source.workspace_source_id)
        if source is None or source.document_id is None:
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id,
                    snapshot_id=record.current_snapshot_id,
                    reason="terminology_source_binding_unavailable",
                ),
            )
        if (
            source.version != companion_source.source_version
            or source.document_id != companion_source.source.document_id
            or source.content_hash != companion_source.source.source_sha256
            or not companion_source.native_structure_sidecar_id
            or not companion_source.native_structure_sidecar_sha256
        ):
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id,
                    snapshot_id=record.current_snapshot_id,
                    reason="terminology_source_binding_mismatch",
                ),
            )
        if control is not None:
            control.checkpoint("pre_terminology_source_inspection")
        try:
            inspection = load_source_inspection(
                runtime.settings,
                publication=runtime.publication,
                workspace_id=record.workspace_id,
                source_id=source.source_id,
                expected_snapshot_id=record.current_snapshot_id,
            )
        except (AppError, OSError, ValueError, TypeError, RuntimeError) as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id,
                    snapshot_id=record.current_snapshot_id,
                    source_id=source.source_id,
                    reason="terminology_source_inspection_invalid",
                ),
            ) from exc
        projection = inspection.terminology
        binding = projection.source_binding
        if (
            projection.native_structure_status != "available"
            or binding.workspace_id != record.workspace_id
            or binding.snapshot_id != record.current_snapshot_id
            or binding.source_id != source.source_id
            or binding.source_version != source.version
            or binding.source.document_id != source.document_id
            or binding.source.source_sha256 != source.content_hash
            or binding.source.parsed_artifact_id
            != companion_source.source.parsed_artifact_id
            or binding.source.parsed_sha256 != companion_source.source.parsed_sha256
            or binding.native_structure_sidecar_id
            != companion_source.native_structure_sidecar_id
            or binding.native_structure_sidecar_sha256
            != companion_source.native_structure_sidecar_sha256
        ):
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id,
                    snapshot_id=record.current_snapshot_id,
                    source_id=source.source_id,
                    reason="terminology_source_binding_mismatch",
                ),
            )
        try:
            records.extend(
                records_from_native_projection(
                    projection,
                    source_name=source.display_name,
                    snapshot_id=record.current_snapshot_id,
                    max_records=native_record_capacity - len(records),
                )
            )
        except TerminologyAcquisitionError:
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=record.workspace_id,
                    snapshot_id=record.current_snapshot_id,
                    source_id=source.source_id,
                    reason="terminology_projection_invalid",
                ),
            )
    return tuple(records)


def get_product_trace(runtime: ApplicationRuntime, trace_id: str) -> dict[str, Any]:
    """Cheap durable trace read — unknown/expired/malformed → trace_unknown."""
    runtime.require_ready()
    store = ProductTraceStore(runtime.settings)
    record = store.get(trace_id)
    if record is None:
        raise AppError(ErrorCode.TRACE_UNKNOWN)
    return store.public_projection(record)

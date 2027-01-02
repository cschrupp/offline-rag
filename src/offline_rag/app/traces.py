"""Durable product query trace store (15E / D11)."""

from __future__ import annotations

import math
import re
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from offline_rag.app.errors import AppError, ErrorCode
from offline_rag.config.models import AppSettings
from offline_rag.ingestion.io import atomic_write_text

TRACE_SCHEMA_VERSION = "offline-rag-product-query-trace-v1"
TRACE_ID_RE = re.compile(r"^trace_[0-9a-f]{32}$")
MAX_RETAINED_TRACES = 1000
MAX_TRACE_AGE = timedelta(days=7)

TerminalStatus = Literal["answered", "insufficient_evidence", "model_abstain"]

ProductTraceFailureStage = Literal[
    "dense_query",
    "hybrid_retrieval",
    "rerank",
    "context_assembly",
    "generation",
    "projection",
    "trace_persistence",
    "unknown",
]

ProductTraceFailureClass = Literal[
    "dense_query_failure",
    "hybrid_retrieval_failure",
    "reranker_failure",
    "context_assembly_failure",
    "generation_failure",
    "projection_failure",
    "trace_persistence_failure",
    "cuda_runtime_failure",
    "unexpected_internal_failure",
]

ProductTraceCudaFailureClass = Literal[
    "out_of_memory",
    "cublas",
    "allocation",
    "execution",
    "unknown_cuda",
]

# Explicit GET /v1/trace/{id} allowlist — never include internal_failure.
_PUBLIC_TRACE_KEYS: tuple[str, ...] = (
    "schema_version",
    "trace_id",
    "created_at",
    "corpus",
    "snapshot_id",
    "product_mode_id",
    "request",
    "identity",
    "status",
    "error_code",
    "execution",
)


def allocate_trace_id() -> str:
    """Opaque execution identity — not a scientific identity."""
    return f"trace_{uuid.uuid4().hex}"


def is_valid_trace_id(trace_id: str) -> bool:
    return bool(TRACE_ID_RE.fullmatch(trace_id))


class ProductTraceRequestSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_sha256: str = Field(min_length=1)
    question_char_count: int = Field(ge=0)
    source_scope: ProductTraceSourceScope | None = None


class ProductTraceSourceScope(BaseModel):
    """Effective workspace source scope for a product query (16D-A)."""

    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(min_length=1)
    workspace_revision: int = Field(ge=0)
    mode: Literal["all_active", "selected"]
    source_ids: list[str] = Field(default_factory=list)
    document_ids: list[str] = Field(default_factory=list)
    preferred_document_ids: list[str] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )

    source_preference_origin: Literal["explicit", "text"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    source_preference_status: (
        Literal["resolved", "ambiguous", "unresolved", "excluded", "neutral", "cleared"]
        | None
    ) = Field(default=None, exclude_if=lambda value: value is None)


class ProductTraceIdentitySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    corpus_id: str
    chunk_set_id: str
    dense_index_id: str
    lexical_index_id: str
    fusion_config_hash: str
    reranker_config_hash: str
    context_config_hash: str
    generation_config_hash: str


class ProductTraceExecutionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    citation_evidence_unit_ids: list[str] = Field(default_factory=list)
    citation_document_ids: list[str] = Field(default_factory=list)
    citation_chunk_ids: list[str] = Field(default_factory=list)
    citation_count: int = Field(ge=0, default=0)
    generator_invoked: bool = False
    attempt_count: int = Field(ge=0, default=0)
    context_latency_ms: int | None = None
    generation_latency_ms: int | None = None
    total_latency_ms: int | None = None
    provider_correlation_id: str | None = Field(
        default=None, pattern=r"^trace_[a-f0-9]{32}$"
    )


class ProductTraceCandidateScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1, max_length=256)
    rank: int = Field(ge=1)
    score: float

    @field_validator("score")
    @classmethod
    def _finite_score(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("candidate score must be finite")
        return value


class ProductTraceObservedCandidate(BaseModel):
    """Content-free candidate identity and stage-specific ranking facts."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(min_length=1, max_length=256)
    document_id: str = Field(min_length=1, max_length=256)
    rank: int = Field(ge=1, le=256)
    score: float
    parent_chunk_id: str | None = Field(default=None, max_length=256)
    section_path: list[str] = Field(default_factory=list, max_length=32)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    dense_rank: int | None = Field(default=None, ge=1, le=256)
    dense_score: float | None = None
    lexical_rank: int | None = Field(default=None, ge=1, le=256)
    lexical_score: float | None = None
    selection_reason: (
        Literal["direct", "section_nomination", "direct_refill", "original_retained"]
        | None
    ) = None

    @field_validator("score", "dense_score", "lexical_score")
    @classmethod
    def _finite_observed_score(cls, value: float | None) -> float | None:
        if value is not None and not math.isfinite(value):
            raise ValueError("observed candidate scores must be finite")
        return value


class ProductTraceEvidenceObservation(BaseModel):
    """Bounded assembly outcome without source passage text."""

    model_config = ConfigDict(extra="forbid")

    evidence_unit_id: str = Field(min_length=1, max_length=256)
    source_chunk_id: str = Field(min_length=1, max_length=256)
    document_id: str = Field(min_length=1, max_length=256)
    kind: Literal["parent", "child"]
    section_path: list[str] = Field(default_factory=list, max_length=32)
    page_start: int | None = Field(default=None, ge=1)
    page_end: int | None = Field(default=None, ge=1)
    clipped: bool = False
    token_count: int = Field(ge=0)


class ProductTraceComplementaryNomination(BaseModel):
    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(max_length=256)
    document_id: str = Field(max_length=256)
    local_rank: int = Field(ge=1, le=30)
    dense_rank: int | None = Field(default=None, ge=1, le=30)
    lexical_rank: int | None = Field(default=None, ge=1, le=30)
    outcome: Literal["direct_overlap", "assembled", "nonfit", "direct_budget_stop"]


class ProductTraceComplementaryEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    policy: Literal["source-local-c3-v1"]
    source_document_ids: list[str] = Field(max_length=30)
    nominations: list[ProductTraceComplementaryNomination] = Field(max_length=30)
    direct_chunk_ids: list[str] = Field(max_length=5)
    direct_tokens: int = Field(ge=0, le=6000)
    total_tokens: int = Field(ge=0, le=6000)
    token_limit: Literal[6000]
    acquisition_ms: int = Field(ge=0)


class ProductTraceAcquisitionLineage(BaseModel):
    """One original channel nomination retained after candidate deduplication."""

    model_config = ConfigDict(extra="forbid")

    channel: Literal["terminology", "c3"]
    original_channel_rank: int = Field(ge=1, le=30)
    channel_position: int = Field(ge=1, le=30)
    record_id: str | None = Field(default=None, max_length=256)
    record_kind: str | None = Field(default=None, max_length=80)
    match_kind: str | None = Field(default=None, max_length=80)
    dense_rank: int | None = Field(default=None, ge=1, le=30)
    lexical_rank: int | None = Field(default=None, ge=1, le=30)


class ProductTraceTerminologyNomination(BaseModel):
    """Bounded terminology nomination and its original acquisition lineages."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str = Field(max_length=256)
    document_id: str = Field(max_length=256)
    rank: int = Field(ge=1, le=30)
    record_id: str | None = Field(default=None, max_length=256)
    record_kind: str | None = Field(default=None, max_length=80)
    match_kind: str | None = Field(default=None, max_length=80)
    channels: list[Literal["terminology", "c3"]] = Field(max_length=2)
    acquisition_lineages: list[ProductTraceAcquisitionLineage] = Field(max_length=2)
    outcome: Literal["direct_overlap", "assembled", "nonfit", "budget_stop"]


class ProductTraceRetrievalAttempt(BaseModel):
    """One initial or recovery retrieval/assembly attempt."""

    model_config = ConfigDict(extra="forbid")

    attempt_id: str = Field(min_length=1, max_length=80)
    role: Literal["initial", "recovery"]
    retrieval_question_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    dense_candidates: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=256
    )
    lexical_candidates: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=256
    )
    fused_candidates: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=256
    )
    reranker_input: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=256
    )
    original_retained_candidates: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=30
    )
    nominated_candidates: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=6
    )
    displaced_candidates: list[ProductTraceObservedCandidate] = Field(
        default_factory=list, max_length=30
    )
    reranked_candidates: list[ProductTraceCandidateScore] = Field(
        default_factory=list, max_length=256
    )
    reranker_survivors: list[str] = Field(default_factory=list, max_length=30)
    contextual_metadata_token_counts: dict[str, int] = Field(default_factory=dict)
    effective_fusion_config_hash: str | None = Field(default=None, max_length=128)
    effective_reranker_config_hash: str | None = Field(default=None, max_length=128)
    complementary_evidence: ProductTraceComplementaryEvidence | None = None
    terminology_nominations: list[ProductTraceTerminologyNomination] = Field(
        default_factory=list, max_length=30
    )
    assembled_evidence: list[ProductTraceEvidenceObservation] = Field(
        default_factory=list, max_length=64
    )
    context_latency_ms: int | None = Field(default=None, ge=0)
    rewrite_latency_ms: int | None = Field(default=None, ge=0)
    generation_latency_ms: int | None = Field(default=None, ge=0)
    generation_status: str | None = Field(default=None, max_length=80)
    abstention_reason: str | None = Field(default=None, max_length=80)
    failure_stage: str | None = Field(default=None, max_length=80)
    failure_class: str | None = Field(default=None, max_length=80)
    observation_truncated: bool = False
    stage_latency_ms: dict[str, int] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_observation_maps(self) -> ProductTraceRetrievalAttempt:
        if len(self.contextual_metadata_token_counts) > 30:
            raise ValueError("contextual metadata observations exceed BGE input limit")
        if any(
            value < 0 or value > 128
            for value in self.contextual_metadata_token_counts.values()
        ):
            raise ValueError("contextual metadata token counts must be in [0, 128]")
        if len(self.stage_latency_ms) > 16 or any(
            not key.replace("_", "").isalnum() or value < 0
            for key, value in self.stage_latency_ms.items()
        ):
            raise ValueError("invalid stage latency observation")
        return self


class ProductTraceEffectiveRetrievalConfiguration(BaseModel):
    """Effective retrieval settings captured for a workspace query."""

    model_config = ConfigDict(extra="forbid")

    dense_query_strategy: str = Field(max_length=80)
    dense_query_contract: str = Field(max_length=128)
    dense_model: str = Field(max_length=256)
    dense_depth: int = Field(ge=1, le=1000)
    lexical_depth: int = Field(ge=1, le=1000)
    fusion_method: str = Field(max_length=80)
    fusion_contract: str = Field(max_length=128)
    rrf_k: int = Field(ge=1)
    fused_candidate_limit: int = Field(ge=1, le=1000)
    reranker_model: str = Field(max_length=256)
    reranker_revision: str = Field(max_length=256)
    reranker_input_contract: str = Field(max_length=128)
    reranker_input_limit: int = Field(ge=1, le=1000)
    reranker_output_limit: int = Field(ge=1, le=1000)
    reranker_sequence_limit: int = Field(ge=1)
    context_anchor_limit: int = Field(ge=1)
    context_token_limit: int = Field(ge=1)
    recovery_enabled: bool
    recovery_strategy: str | None = Field(default=None, max_length=16)
    candidate_nomination_enabled: bool = False
    candidate_depth: int | None = Field(default=None, ge=30, le=256)
    nomination_policy_id: str | None = Field(default=None, max_length=80)
    contextual_reranking_enabled: bool = False
    contextual_metadata_max_tokens: int = Field(default=0, ge=0, le=128)
    contextual_input_contract: str = Field(max_length=128)
    complementary_policy_id: Literal["source-local-c3-v1"] | None = None
    treatment_config_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class ProductTraceWorkspaceSource(BaseModel):
    """Workspace source identity as it existed for the query's revision."""

    model_config = ConfigDict(extra="forbid")

    source_id: str = Field(min_length=1, max_length=256)
    source_version: int = Field(ge=1)
    document_id: str | None = Field(default=None, max_length=256)
    display_name: str = Field(min_length=1, max_length=512)
    selected_for_query: bool
    parent_chunk_count: int | None = Field(default=None, ge=0)
    child_chunk_count: int | None = Field(default=None, ge=0)


class ProductTraceGenerationAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempt: int = Field(ge=1, le=3)
    role: Literal["repair"] | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    outcome: Literal["completed", "provider_error"]
    failure_class: str | None = Field(default=None, max_length=80)
    http_status: int | None = Field(default=None, ge=100, le=599)
    error_type: str | None = Field(default=None, max_length=80)
    error_code: str | None = Field(default=None, max_length=80)
    safe_detail: str | None = Field(default=None, max_length=256)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    finish_reason: str | None = Field(default=None, max_length=80)
    latency_ms: int = Field(ge=0)


class WorkspaceGenerationDiagnostics(BaseModel):
    """Safe generation metadata for workspace diagnostics; no response body."""

    model_config = ConfigDict(extra="forbid")

    provider: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=256)
    output_contract_id: str | None = Field(default=None, max_length=128)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    max_output_tokens: int | None = Field(default=None, ge=0)
    finish_reason: str | None = Field(default=None, max_length=80)
    answer_generation_dispatch_count: int = Field(ge=0)
    rewriter_dispatch_count: int = Field(ge=0)
    total_latency_ms: int | None = Field(default=None, ge=0)


class ProductTraceConditionalRecovery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger: Literal["empty-context-v1", "validated-insufficient-support-v1"]
    strategy: Literal["r1", "r2"]
    rewrite_calls: int = Field(ge=0, le=1)
    rewriter_provider_submission_count: int = Field(default=0, ge=0, le=1)
    rewrite_latency_ms: int | None = Field(default=None, ge=0)
    retrieval_attempts: int = Field(ge=0, le=1)
    additional_generation_submissions: int = Field(ge=0, le=1)
    attempt_id: str | None = Field(default=None, pattern=r"^rra_[a-f0-9]{32}$")
    rewritten_query: str | None = Field(default=None, max_length=512)
    rewritten_query_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    skip_reason: str | None = Field(default=None, max_length=80)
    outcome: str | None = Field(default=None, max_length=80)
    failure_stage: str | None = Field(default=None, max_length=80)
    failure_class: str | None = Field(default=None, max_length=80)
    rewriter_provider: str | None = Field(default=None, max_length=80)
    rewriter_model: str | None = Field(default=None, max_length=256)
    rewriter_config_hash: str | None = Field(default=None, max_length=128)
    provider_http_status: int | None = Field(default=None, ge=100, le=599)
    generation_attempts: list[ProductTraceGenerationAttempt] = Field(
        default_factory=list, max_length=3
    )


class ProductTraceDiagnosticSummary(BaseModel):
    """Bounded local-only diagnostics; excluded from the public trace API."""

    model_config = ConfigDict(extra="forbid")

    phase: Literal["conversation_resolution", "grounded_generation"]
    provider: str | None = Field(default=None, max_length=80)
    model: str | None = Field(default=None, max_length=256)
    reasoning_contract_id: str | None = Field(default=None, max_length=128)
    reasoning_mode: str | None = Field(default=None, max_length=80)
    output_contract_id: str | None = Field(default=None, max_length=128)
    provider_http_status: int | None = Field(default=None, ge=100, le=599)
    provider_failure_class: str | None = Field(default=None, max_length=80)
    provider_error_type: str | None = Field(default=None, max_length=80)
    provider_error_code: str | None = Field(default=None, max_length=80)
    provider_safe_detail: str | None = Field(default=None, max_length=256)
    prompt_message_count: int | None = Field(default=None, ge=0)
    prompt_character_count: int | None = Field(default=None, ge=0)
    max_output_tokens: int | None = Field(default=None, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    total_tokens: int | None = Field(default=None, ge=0)
    finish_reason: str | None = Field(default=None, max_length=80)
    validation_failure_detail: str | None = Field(default=None, max_length=80)
    abstention_reason: str | None = Field(default=None, max_length=80)
    response_canonicalization_applied: bool = False
    response_canonicalization_operation: (
        Literal["insert_null_abstention_reason_for_answered_response_v1"] | None
    ) = None
    evidence_unit_ids: list[str] = Field(default_factory=list, max_length=256)
    evidence_document_ids: list[str] = Field(default_factory=list, max_length=256)
    candidate_chunk_ids: list[str] = Field(default_factory=list, max_length=256)
    reranked_candidate_chunk_ids: list[str] = Field(
        default_factory=list, max_length=256
    )
    reranked_candidate_scores: list[ProductTraceCandidateScore] = Field(
        default_factory=list, max_length=256
    )
    candidate_count: int | None = Field(default=None, ge=0)
    evidence_unit_count: int | None = Field(default=None, ge=0)
    retrieval_attempts: list[ProductTraceRetrievalAttempt] = Field(
        default_factory=list, max_length=2
    )
    effective_retrieval_configuration: (
        ProductTraceEffectiveRetrievalConfiguration | None
    ) = None
    workspace_sources: list[ProductTraceWorkspaceSource] = Field(
        default_factory=list, max_length=128
    )
    workspace_sources_omitted: int = Field(default=0, ge=0)
    indexed_parent_chunk_count: int | None = Field(default=None, ge=0)
    indexed_child_chunk_count: int | None = Field(default=None, ge=0)
    stage_latency_ms: dict[str, int] = Field(default_factory=dict)
    rejected_response_excerpt: str | None = Field(default=None, max_length=2048)
    provider_response_excerpt: str | None = Field(default=None, max_length=2048)
    generation_attempts: list[ProductTraceGenerationAttempt] = Field(
        default_factory=list, max_length=3
    )
    conditional_recovery: ProductTraceConditionalRecovery | None = None
    recovered_after_local_runner_reset: bool = False
    retry_skipped: str | None = Field(default=None, max_length=80)

    @field_validator(
        "stage_latency_ms",
        mode="after",
    )
    @classmethod
    def _validate_stage_latency(cls, value: dict[str, int]) -> dict[str, int]:
        if len(value) > 32:
            raise ValueError("stage_latency_ms exceeds the diagnostic limit")
        if any(not key.replace("_", "").isalnum() for key in value):
            raise ValueError("stage_latency_ms keys must be simple identifiers")
        return value


_EXCEPTION_TYPE_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")


class ProductTraceInternalFailure(BaseModel):
    """Bounded durable classification for grounded-query internal_error.

    Internal-only: omitted from GET /v1/trace/{id} public projection.
    """

    model_config = ConfigDict(extra="forbid")

    stage: ProductTraceFailureStage
    failure_class: ProductTraceFailureClass
    exception_type: str = Field(min_length=1, max_length=128)
    causal_exception_types: list[str] = Field(default_factory=list, max_length=16)
    cuda_related: bool = False
    cuda_failure_class: ProductTraceCudaFailureClass | None = None

    @field_validator("exception_type")
    @classmethod
    def _validate_exception_type(cls, value: str) -> str:
        if not _EXCEPTION_TYPE_NAME_RE.fullmatch(value):
            raise ValueError("invalid exception_type")
        return value

    @field_validator("causal_exception_types")
    @classmethod
    def _validate_causal_exception_types(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        for item in value:
            if not isinstance(item, str) or not _EXCEPTION_TYPE_NAME_RE.fullmatch(item):
                raise ValueError("invalid causal_exception_types entry")
            if item not in cleaned:
                cleaned.append(item)
        return cleaned

    @model_validator(mode="after")
    def _cuda_related_matches_failure_class(self) -> ProductTraceInternalFailure:
        if self.cuda_related:
            if self.cuda_failure_class is None:
                raise ValueError(
                    "cuda_related true requires non-null cuda_failure_class"
                )
        elif self.cuda_failure_class is not None:
            raise ValueError("cuda_related false requires cuda_failure_class is None")
        return self


class WorkspaceQueryDiagnosticsResponse(BaseModel):
    """Explicit workspace-scoped diagnostics projection; excludes raw payloads."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["workspace-query-diagnostics-v1"] = (
        "workspace-query-diagnostics-v1"
    )
    workspace_id: str
    trace_id: str
    workspace_revision: int = Field(ge=0)
    snapshot_id: str
    product_mode_id: str
    created_at: datetime
    query_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    query_char_count: int = Field(ge=0)
    source_scope: ProductTraceSourceScope
    identity: ProductTraceIdentitySummary
    status: TerminalStatus | None = None
    error_code: str | None = Field(default=None, max_length=80)
    failure: ProductTraceInternalFailure | None = None
    diagnostics_available: bool
    missing_reason: (
        Literal["observation_not_retained", "capture_unavailable"] | None
    ) = None
    effective_configuration: ProductTraceEffectiveRetrievalConfiguration | None = None
    sources: list[ProductTraceWorkspaceSource] = Field(
        default_factory=list, max_length=128
    )
    sources_omitted: int = Field(default=0, ge=0)
    indexed_parent_chunk_count: int | None = Field(default=None, ge=0)
    indexed_child_chunk_count: int | None = Field(default=None, ge=0)
    attempts: list[ProductTraceRetrievalAttempt] = Field(
        default_factory=list, max_length=2
    )
    conditional_recovery: ProductTraceConditionalRecovery | None = None
    citation_evidence_unit_ids: list[str] = Field(default_factory=list, max_length=256)
    citation_document_ids: list[str] = Field(default_factory=list, max_length=256)
    citation_chunk_ids: list[str] = Field(default_factory=list, max_length=256)
    citation_count: int = Field(ge=0, default=0)
    generation: WorkspaceGenerationDiagnostics | None = None


class ProductQueryTrace(BaseModel):
    """Durable product-query audit record (D11).

    Public GET projection is an explicit allowlist via
    ``ProductTraceStore.public_projection`` and never includes
    ``internal_failure``.
    """

    model_config = ConfigDict(extra="forbid")

    schema_version: str = TRACE_SCHEMA_VERSION
    trace_id: str
    created_at: datetime
    corpus: str
    snapshot_id: str
    product_mode_id: str
    request: ProductTraceRequestSummary
    identity: ProductTraceIdentitySummary
    status: TerminalStatus | None = None
    error_code: str | None = None
    execution: ProductTraceExecutionSummary = Field(
        default_factory=ProductTraceExecutionSummary
    )
    internal_failure: ProductTraceInternalFailure | None = None
    internal_diagnostics: ProductTraceDiagnosticSummary | None = None

    @field_validator("trace_id")
    @classmethod
    def _validate_trace_id(cls, value: str) -> str:
        if not is_valid_trace_id(value):
            raise ValueError("invalid trace_id")
        return value

    def model_post_init(self, context: Any, /) -> None:
        has_status = self.status is not None
        has_error = self.error_code is not None
        if has_status == has_error:
            raise ValueError("trace must have exactly one of status or error_code")
        # Historical internal_error traces may omit internal_failure (None).
        # When present, the object is only valid on the internal_error path.
        if self.internal_failure is not None:
            if self.status is not None:
                raise ValueError("internal_failure requires status is None")
            if self.error_code != "internal_error":
                raise ValueError(
                    "internal_failure requires error_code == 'internal_error'"
                )


class ProductTraceStore:
    """Process-local durable store under ``settings.paths.traces``."""

    def __init__(self, settings: AppSettings) -> None:
        self._settings = settings
        self._root = settings.paths.traces
        self._lock = threading.Lock()

    def _path(self, trace_id: str) -> Path:
        if not is_valid_trace_id(trace_id):
            raise AppError(ErrorCode.TRACE_UNKNOWN)
        # Filename derives only from validated opaque IDs — no path traversal.
        return self._root / f"{trace_id}.json"

    def commit(self, record: ProductQueryTrace) -> None:
        """Atomically persist a validated trace and enforce retention."""
        validated = ProductQueryTrace.model_validate(record.model_dump(mode="python"))
        path = self._path(validated.trace_id)
        # Omit null internal_failure so successful/historical shapes stay lean.
        exclude: set[str] | None = (
            None if validated.internal_failure is not None else {"internal_failure"}
        )
        with self._lock:
            self._root.mkdir(parents=True, exist_ok=True)
            atomic_write_text(path, validated.model_dump_json(exclude=exclude))
            self._enforce_retention_unlocked()

    def get(self, trace_id: str) -> ProductQueryTrace | None:
        """Return a retained durable trace, or None → trace_unknown."""
        if not is_valid_trace_id(trace_id):
            return None
        path = self._path(trace_id)
        with self._lock:
            if not path.is_file():
                return None
            try:
                record = ProductQueryTrace.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            except OSError, ValueError:
                return None
            if not self._is_retained(record, now=datetime.now(tz=UTC)):
                return None
            return record

    def public_projection(self, record: ProductQueryTrace) -> dict[str, Any]:
        """Explicit allowlisted GET /v1/trace/{id} body (no internal_failure)."""
        dumped = record.model_dump(mode="json")
        return {key: dumped[key] for key in _PUBLIC_TRACE_KEYS}

    def _is_retained(self, record: ProductQueryTrace, *, now: datetime) -> bool:
        created = record.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        return now - created <= MAX_TRACE_AGE

    def _enforce_retention_unlocked(self) -> None:
        now = datetime.now(tz=UTC)
        entries: list[tuple[datetime, Path]] = []
        for path in self._root.glob("trace_*.json"):
            name = path.stem
            if not is_valid_trace_id(name):
                continue
            try:
                record = ProductQueryTrace.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
            except OSError, ValueError:
                path.unlink(missing_ok=True)
                continue
            created = record.created_at
            if created.tzinfo is None:
                created = created.replace(tzinfo=UTC)
            if now - created > MAX_TRACE_AGE:
                path.unlink(missing_ok=True)
                continue
            entries.append((created, path))

        # Newest 1000 by persisted timestamp ordering — not opaque ID lexical order.
        entries.sort(key=lambda item: item[0], reverse=True)
        for _, path in entries[MAX_RETAINED_TRACES:]:
            path.unlink(missing_ok=True)

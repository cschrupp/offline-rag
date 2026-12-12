"""Bounded attempt records for explicitly instrumented recovery experiments.

This module is an opt-in, local evaluation sink. Ordinary conversation traces
do not store its evidence text or answer text.
"""

from __future__ import annotations

import hashlib
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from offline_rag.generation.attempt_observation import GenerationAttemptEventV1
from offline_rag.recovery.catalog_token_counting import (
    CatalogFieldCoverageV1,
    CatalogSourceProfileSummaryV1,
)


class EvaluationSnapshotBindingV1(BaseModel):
    """Immutable workspace and source bindings for one evaluation case."""

    model_config = ConfigDict(extra="forbid")

    workspace_id: str
    workspace_revision: int = Field(ge=1)
    snapshot_id: str
    corpus_id: str
    chunk_set_id: str
    dense_index_id: str
    lexical_index_id: str
    selected_document_ids: list[str] = Field(min_length=1, max_length=500)


class EvaluationEvidenceUnitV1(BaseModel):
    """Exact packed evidence text plus its source and structural identity."""

    model_config = ConfigDict(extra="forbid")

    evidence_unit_id: str
    source_chunk_id: str
    document_id: str
    kind: Literal["parent", "child"]
    text: str = Field(max_length=100_000)
    text_sha256: str
    clipped: bool
    token_count: int = Field(ge=0)
    primary_anchor_chunk_id: str
    contributing_anchor_chunk_ids: list[str] = Field(max_length=100)
    parent_chunk_id: str | None
    section_path: list[str] = Field(max_length=64)
    page_start: int | None
    page_end: int | None
    clip: dict[str, Any] | None


class EvaluationCandidateV1(BaseModel):
    """Candidate identity and scores retained for one retrieval attempt."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    rank: int = Field(ge=1)
    score: float
    document_id: str


class EvaluationInputCandidateV1(BaseModel):
    """One bounded hybrid candidate with its branch and fusion provenance."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    hybrid_rank: int = Field(ge=1)
    fused_score: float
    document_id: str
    dense_rank: int | None = Field(default=None, ge=1)
    dense_score: float | None = None
    lexical_rank: int | None = Field(default=None, ge=1)
    lexical_score: float | None = None


class EvaluationBranchCandidateV1(BaseModel):
    """One candidate's rank and score in a single retrieval branch."""

    model_config = ConfigDict(extra="forbid")

    chunk_id: str
    rank: int = Field(ge=1)
    score: float
    document_id: str


class EvaluationGenerationOutcomeV1(BaseModel):
    """Validated answer/abstention and bounded provider diagnostics."""

    model_config = ConfigDict(extra="forbid")

    status: str
    abstention_reason: str | None
    product_abstention_reason: str | None
    failure_reason: str | None
    answer_text: str | None = Field(default=None, max_length=100_000)
    citation_evidence_unit_ids: list[str]
    citation_source_chunk_ids: list[str]
    generation_config_hash: str
    generator_invoked: bool
    attempt_count: int = Field(ge=0)
    generation_latency_ms: int | None = Field(default=None, ge=0)
    prompt_tokens: int | None = Field(default=None, ge=0)
    completion_tokens: int | None = Field(default=None, ge=0)
    finish_reason: str | None = Field(default=None, max_length=128)
    provider_failure_class: str | None = Field(default=None, max_length=128)
    provider_http_status: int | None = Field(default=None, ge=100, le=599)
    provider_error_type: str | None = Field(default=None, max_length=128)
    provider_error_code: str | None = Field(default=None, max_length=128)
    stage_timings_ms: dict[str, Any] = Field(default_factory=dict, max_length=16)


class ConditionalRecoveryAttemptObservationV1(BaseModel):
    """One initial or rewritten retrieval/generation attempt, independently keyed."""

    model_config = ConfigDict(extra="forbid")

    attempt_id: str
    role: Literal["initial", "recovery"]
    retrieval_query: str = Field(max_length=4096)
    retrieval_query_sha256: str
    context_config_hash: str | None = None
    fusion_config_hash: str | None = None
    reranker_config_hash: str | None = None
    context_token_count: int | None = Field(default=None, ge=0)
    context_budget_tokens: int | None = Field(default=None, ge=1)
    context_latency_ms: int | None = Field(default=None, ge=0)
    retrieval_stage_timings_ms: dict[str, Any] = Field(
        default_factory=dict, max_length=16
    )
    input_candidate_chunk_ids: list[str] = Field(default_factory=list, max_length=1000)
    input_candidates: list[EvaluationInputCandidateV1] = Field(
        default_factory=list, max_length=1000
    )
    fused_candidates: list[EvaluationInputCandidateV1] = Field(
        default_factory=list, max_length=1000
    )
    dense_candidates: list[EvaluationBranchCandidateV1] = Field(
        default_factory=list, max_length=1000
    )
    lexical_candidates: list[EvaluationBranchCandidateV1] = Field(
        default_factory=list, max_length=1000
    )
    reranked_candidates: list[EvaluationCandidateV1] = Field(
        default_factory=list, max_length=200
    )
    evidence_units: list[EvaluationEvidenceUnitV1] = Field(
        default_factory=list, max_length=32
    )
    assembly_diagnostics: dict[str, Any] = Field(default_factory=dict, max_length=32)
    generation: EvaluationGenerationOutcomeV1 | None = None
    rewrite_latency_ms: int | None = Field(default=None, ge=0)
    rewriter_config_hash: str | None = None
    rewrite_prompt_contract: str | None = None
    rewriter_model: str | None = None
    semantic_catalog_id: str | None = None
    semantic_catalog_snapshot_id: str | None = None
    semantic_catalog_document_count: int | None = Field(default=None, ge=0)
    rewrite_input_tokens: int | None = Field(default=None, ge=0)
    catalog_metadata_candidate_count: int | None = Field(default=None, ge=0)
    catalog_metadata_included_count: int | None = Field(default=None, ge=0)
    catalog_metadata_omitted_count: int | None = Field(default=None, ge=0)
    catalog_input_budget_tokens: int | None = Field(default=None, ge=0)
    catalog_model_context_tokens: int | None = Field(default=None, ge=1)
    catalog_output_reservation_tokens: int | None = Field(default=None, ge=1)
    catalog_tokenizer_encoding: str | None = Field(default=None, max_length=80)
    catalog_tokenizer_identity: str | None = Field(default=None, max_length=80)
    catalog_prompt_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    catalog_structured_output_tokens: int | None = Field(default=None, ge=0)
    catalog_safety_margin_tokens: int | None = Field(default=None, ge=0)
    catalog_reserved_context_tokens: int | None = Field(default=None, ge=0)
    catalog_packing_time_ms: int | None = Field(default=None, ge=0)
    catalog_included_metadata_by_source_field: list[CatalogFieldCoverageV1] = Field(
        default_factory=list, max_length=512
    )
    catalog_omitted_metadata_by_source_field: list[CatalogFieldCoverageV1] = Field(
        default_factory=list, max_length=512
    )
    catalog_source_profiles: list[CatalogSourceProfileSummaryV1] = Field(
        default_factory=list, max_length=64
    )
    rewrite_provider_http_status: int | None = Field(default=None, ge=100, le=599)
    rewrite_provider_error_type: str | None = Field(default=None, max_length=80)
    rewrite_provider_error_code: str | None = Field(default=None, max_length=80)
    rewrite_provider_finish_reason: str | None = Field(default=None, max_length=80)
    rewrite_provider_prompt_tokens: int | None = Field(default=None, ge=0)
    rewrite_provider_completion_tokens: int | None = Field(default=None, ge=0)
    rewrite_provider_total_tokens: int | None = Field(default=None, ge=0)
    rewrite_provider_latency_ms: int | None = Field(default=None, ge=0)
    failure_stage: str | None = None
    failure_class: str | None = None


class ConditionalRecoveryCaseObservationV1(BaseModel):
    """Local evaluation record retaining both attempts independent of UI outcome."""

    model_config = ConfigDict(extra="forbid")

    contract: Literal["conditional-recovery-case-observation-v1"] = (
        "conditional-recovery-case-observation-v1"
    )
    case_id: str
    request_id: str | None = None
    original_question_sha256: str
    bindings: EvaluationSnapshotBindingV1
    attempts: list[ConditionalRecoveryAttemptObservationV1] = Field(
        min_length=1, max_length=2
    )


class ConditionalRecoveryAttemptCollector:
    """Collect only explicitly requested local evaluation attempt observations."""

    def __init__(
        self,
        *,
        case_id: str,
        original_question: str,
        bindings: EvaluationSnapshotBindingV1,
    ) -> None:
        self.case_id = case_id
        self._question_hash = hashlib.sha256(
            original_question.encode("utf-8")
        ).hexdigest()
        self.bindings = bindings
        self.request_id: str | None = None
        self.attempts: dict[str, ConditionalRecoveryAttemptObservationV1] = {}

    def observe(self, event: GenerationAttemptEventV1) -> None:
        """Store one attempt; duplicate IDs or cross-request events fail closed."""
        if event.attempt_id in self.attempts:
            raise ValueError("duplicate conditional recovery attempt identity")
        if self.request_id is None:
            self.request_id = event.request_id
        elif event.request_id != self.request_id:
            raise ValueError("conditional recovery events cross request identities")

        context = event.context
        metadata = {} if context is None else context.metadata
        if context is not None:
            binding_checks = (
                context.dense_index_id == self.bindings.dense_index_id,
                context.lexical_index_id == self.bindings.lexical_index_id,
                metadata.get("corpus_id") == self.bindings.corpus_id,
                metadata.get("chunk_set_id") == self.bindings.chunk_set_id,
            )
            if not all(binding_checks):
                raise ValueError("attempt context differs from frozen case bindings")
            selected = set(self.bindings.selected_document_ids)
            if any(
                unit.document_id not in selected for unit in context.evidence_units
            ) or any(
                candidate.document_id not in selected for candidate in context.anchors
            ):
                raise ValueError("attempt context escaped the frozen source scope")
        selected = set(self.bindings.selected_document_ids)
        if any(
            candidate.document_id not in selected
            for candidate in event.input_candidates
        ) or any(
            candidate.document_id not in selected
            for candidate in (
                *event.dense_candidates,
                *event.lexical_candidates,
                *event.fused_candidates,
            )
        ):
            raise ValueError("retrieval candidate escaped the frozen source scope")
        latency = metadata.get("latency_ms")
        latency = _bounded_latency(latency)
        reranked = (
            []
            if context is None
            else [
                EvaluationCandidateV1(
                    chunk_id=candidate.chunk_id,
                    rank=candidate.rank,
                    score=float(candidate.score),
                    document_id=candidate.document_id,
                )
                for candidate in context.anchors
            ]
        )
        units = (
            []
            if context is None
            else [
                EvaluationEvidenceUnitV1(
                    evidence_unit_id=unit.evidence_unit_id,
                    source_chunk_id=unit.source_chunk_id,
                    document_id=unit.document_id,
                    kind=unit.kind,
                    text=unit.text,
                    text_sha256=hashlib.sha256(unit.text.encode("utf-8")).hexdigest(),
                    clipped=unit.clipped,
                    token_count=unit.token_count,
                    primary_anchor_chunk_id=unit.primary_anchor_chunk_id,
                    contributing_anchor_chunk_ids=list(
                        unit.contributing_anchor_chunk_ids
                    ),
                    parent_chunk_id=unit.parent_chunk_id,
                    section_path=list(unit.section_path),
                    page_start=unit.page_start,
                    page_end=unit.page_end,
                    clip=(
                        None if unit.clip is None else unit.clip.model_dump(mode="json")
                    ),
                )
                for unit in ([] if context is None else context.evidence_units)
            ]
        )
        generation = None
        if event.result is not None:
            trace = event.result.diagnostics.get("trace_diagnostics", {})
            trace = trace if isinstance(trace, dict) else {}
            generation = EvaluationGenerationOutcomeV1(
                status=event.result.status,
                abstention_reason=event.result.abstention_reason,
                product_abstention_reason=event.result.product_abstention_reason,
                failure_reason=event.result.generation_failure_reason,
                answer_text=event.result.answer_text,
                citation_evidence_unit_ids=[
                    citation.evidence_unit_id for citation in event.result.citations
                ],
                citation_source_chunk_ids=[
                    citation.source_chunk_id for citation in event.result.citations
                ],
                generation_config_hash=event.result.generation_config_hash,
                generator_invoked=event.result.generator_invoked,
                attempt_count=event.result.attempt_count,
                generation_latency_ms=event.generation_latency_ms,
                prompt_tokens=trace.get("prompt_tokens"),
                completion_tokens=trace.get("completion_tokens"),
                finish_reason=trace.get("finish_reason"),
                provider_failure_class=trace.get("provider_failure_class"),
                provider_http_status=trace.get("provider_http_status"),
                provider_error_type=trace.get("provider_error_type"),
                provider_error_code=trace.get("provider_error_code"),
                stage_timings_ms=_bounded_latency(trace.get("stage_latency_ms")),
            )

        candidate_ids = [
            candidate.chunk_id for candidate in event.input_candidates
        ] or list(event.input_candidate_chunk_ids)
        if not candidate_ids:
            candidate_ids = metadata.get("input_pool_chunk_ids", [])
            if not isinstance(candidate_ids, list):
                candidate_ids = []
        input_candidates = [
            EvaluationInputCandidateV1(
                chunk_id=candidate.chunk_id,
                hybrid_rank=candidate.rank,
                fused_score=float(candidate.score),
                document_id=candidate.document_id,
                dense_rank=candidate.fusion.dense_rank,
                dense_score=candidate.fusion.dense_score,
                lexical_rank=candidate.fusion.lexical_rank,
                lexical_score=candidate.fusion.lexical_score,
            )
            for candidate in event.input_candidates
        ]
        fused_candidates = [
            EvaluationInputCandidateV1(
                chunk_id=candidate.chunk_id,
                hybrid_rank=candidate.rank,
                fused_score=float(candidate.score),
                document_id=candidate.document_id,
                dense_rank=candidate.fusion.dense_rank,
                dense_score=candidate.fusion.dense_score,
                lexical_rank=candidate.fusion.lexical_rank,
                lexical_score=candidate.fusion.lexical_score,
            )
            for candidate in event.fused_candidates
        ]
        dense_candidates = [
            EvaluationBranchCandidateV1(
                chunk_id=candidate.chunk_id,
                rank=candidate.rank,
                score=float(candidate.score),
                document_id=candidate.document_id,
            )
            for candidate in event.dense_candidates
        ]
        lexical_candidates = [
            EvaluationBranchCandidateV1(
                chunk_id=candidate.chunk_id,
                rank=candidate.rank,
                score=float(candidate.score),
                document_id=candidate.document_id,
            )
            for candidate in event.lexical_candidates
        ]
        self.attempts[event.attempt_id] = ConditionalRecoveryAttemptObservationV1(
            attempt_id=event.attempt_id,
            role=event.role,
            retrieval_query=event.retrieval_query,
            retrieval_query_sha256=hashlib.sha256(
                event.retrieval_query.encode("utf-8")
            ).hexdigest(),
            context_config_hash=(
                None if context is None else context.context_config_hash
            ),
            fusion_config_hash=(
                None if context is None else context.fusion_config_hash
            ),
            reranker_config_hash=(
                None if context is None else context.reranker_config_hash
            ),
            context_token_count=(
                None if context is None else context.context_token_count
            ),
            context_budget_tokens=(
                None if context is None else context.max_context_tokens
            ),
            context_latency_ms=event.context_latency_ms,
            retrieval_stage_timings_ms=latency,
            input_candidate_chunk_ids=list(candidate_ids),
            input_candidates=input_candidates,
            fused_candidates=fused_candidates,
            dense_candidates=dense_candidates,
            lexical_candidates=lexical_candidates,
            reranked_candidates=reranked,
            evidence_units=units,
            assembly_diagnostics=(
                {} if context is None else context.diagnostics.model_dump(mode="json")
            ),
            generation=generation,
            rewrite_latency_ms=event.rewrite_latency_ms,
            rewriter_config_hash=event.rewriter_config_hash,
            rewrite_prompt_contract=event.rewrite_prompt_contract,
            rewriter_model=event.rewriter_model,
            semantic_catalog_id=event.semantic_catalog_id,
            semantic_catalog_snapshot_id=event.semantic_catalog_snapshot_id,
            semantic_catalog_document_count=event.semantic_catalog_document_count,
            rewrite_input_tokens=event.rewrite_input_tokens,
            catalog_metadata_candidate_count=event.catalog_metadata_candidate_count,
            catalog_metadata_included_count=event.catalog_metadata_included_count,
            catalog_metadata_omitted_count=event.catalog_metadata_omitted_count,
            catalog_input_budget_tokens=event.catalog_input_budget_tokens,
            catalog_model_context_tokens=event.catalog_model_context_tokens,
            catalog_output_reservation_tokens=event.catalog_output_reservation_tokens,
            catalog_tokenizer_encoding=event.catalog_tokenizer_encoding,
            catalog_tokenizer_identity=event.catalog_tokenizer_identity,
            catalog_prompt_sha256=event.catalog_prompt_sha256,
            catalog_structured_output_tokens=event.catalog_structured_output_tokens,
            catalog_safety_margin_tokens=event.catalog_safety_margin_tokens,
            catalog_reserved_context_tokens=event.catalog_reserved_context_tokens,
            catalog_packing_time_ms=event.catalog_packing_time_ms,
            catalog_included_metadata_by_source_field=[
                CatalogFieldCoverageV1.model_validate(item)
                for item in event.catalog_included_metadata_by_source_field
            ],
            catalog_omitted_metadata_by_source_field=[
                CatalogFieldCoverageV1.model_validate(item)
                for item in event.catalog_omitted_metadata_by_source_field
            ],
            catalog_source_profiles=[
                CatalogSourceProfileSummaryV1.model_validate(item)
                for item in event.catalog_source_profiles
            ],
            rewrite_provider_http_status=event.rewrite_provider_http_status,
            rewrite_provider_error_type=event.rewrite_provider_error_type,
            rewrite_provider_error_code=event.rewrite_provider_error_code,
            rewrite_provider_finish_reason=event.rewrite_provider_finish_reason,
            rewrite_provider_prompt_tokens=event.rewrite_provider_prompt_tokens,
            rewrite_provider_completion_tokens=event.rewrite_provider_completion_tokens,
            rewrite_provider_total_tokens=event.rewrite_provider_total_tokens,
            rewrite_provider_latency_ms=event.rewrite_provider_latency_ms,
            failure_stage=event.failure_stage,
            failure_class=event.failure_class,
        )

    def seal(self) -> ConditionalRecoveryCaseObservationV1:
        """Return a deterministic, independently identifiable case record."""
        ordered = sorted(
            self.attempts.values(),
            key=lambda item: 0 if item.role == "initial" else 1,
        )
        if not ordered or ordered[0].role != "initial":
            raise ValueError("conditional recovery observation lacks initial attempt")
        if len(ordered) == 2 and ordered[1].role != "recovery":
            raise ValueError("second attempt must be recovery")
        return ConditionalRecoveryCaseObservationV1(
            case_id=self.case_id,
            request_id=self.request_id,
            original_question_sha256=self._question_hash,
            bindings=self.bindings,
            attempts=ordered,
        )


def _bounded_latency(value: Any) -> dict[str, Any]:
    """Retain only bounded numeric stage timing summaries."""
    if not isinstance(value, dict):
        return {}
    result: dict[str, Any] = {}
    for key, item in value.items():
        if not isinstance(key, str) or len(key) > 64:
            continue
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            result[key] = item
        elif isinstance(item, dict) and key == "hybrid_rerank_breakdown":
            result[key] = {
                nested_key: nested_value
                for nested_key, nested_value in item.items()
                if isinstance(nested_key, str)
                and len(nested_key) <= 64
                and isinstance(nested_value, (int, float))
                and not isinstance(nested_value, bool)
            }
    return result

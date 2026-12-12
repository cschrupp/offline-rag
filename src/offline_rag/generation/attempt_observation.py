"""Opt-in execution event for bounded, local scientific evaluation capture."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.domain.indexing import (
    DenseCandidate,
    HybridCandidate,
    HybridRerankContextResult,
    LexicalCandidate,
)


@dataclass(frozen=True)
class GenerationAttemptEventV1:
    """One initial/recovery attempt; emitted only to an explicit local observer."""

    request_id: str | None
    attempt_id: str
    role: Literal["initial", "recovery"]
    retrieval_query: str
    context: HybridRerankContextResult | None
    result: GroundedAnswerResult | None
    input_candidate_chunk_ids: tuple[str, ...]
    input_candidates: tuple[HybridCandidate, ...]
    fused_candidates: tuple[HybridCandidate, ...]
    dense_candidates: tuple[DenseCandidate, ...]
    lexical_candidates: tuple[LexicalCandidate, ...]
    context_latency_ms: int | None
    generation_latency_ms: int | None
    rewrite_latency_ms: int | None = None
    rewriter_config_hash: str | None = None
    rewrite_prompt_contract: str | None = None
    rewriter_model: str | None = None
    semantic_catalog_id: str | None = None
    semantic_catalog_snapshot_id: str | None = None
    semantic_catalog_document_count: int | None = None
    rewrite_input_tokens: int | None = None
    catalog_metadata_candidate_count: int | None = None
    catalog_metadata_included_count: int | None = None
    catalog_metadata_omitted_count: int | None = None
    catalog_input_budget_tokens: int | None = None
    catalog_model_context_tokens: int | None = None
    catalog_output_reservation_tokens: int | None = None
    catalog_tokenizer_encoding: str | None = None
    catalog_tokenizer_identity: str | None = None
    catalog_prompt_sha256: str | None = None
    catalog_structured_output_tokens: int | None = None
    catalog_safety_margin_tokens: int | None = None
    catalog_reserved_context_tokens: int | None = None
    catalog_packing_time_ms: int | None = None
    catalog_included_metadata_by_source_field: tuple[dict[str, object], ...] = ()
    catalog_omitted_metadata_by_source_field: tuple[dict[str, object], ...] = ()
    catalog_source_profiles: tuple[dict[str, object], ...] = ()
    rewrite_provider_http_status: int | None = None
    rewrite_provider_error_type: str | None = None
    rewrite_provider_error_code: str | None = None
    rewrite_provider_finish_reason: str | None = None
    rewrite_provider_prompt_tokens: int | None = None
    rewrite_provider_completion_tokens: int | None = None
    rewrite_provider_total_tokens: int | None = None
    rewrite_provider_latency_ms: int | None = None
    failure_stage: str | None = None
    failure_class: str | None = None

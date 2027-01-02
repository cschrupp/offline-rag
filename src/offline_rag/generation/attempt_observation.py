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
from offline_rag.generation.protocol import GeneratorRequest, GeneratorResponse


class ProviderSubmissionBudgetExceeded(RuntimeError):
    """A bounded evaluation denied a provider invocation before dispatch."""

    def __init__(self, stage: Literal["generation", "rewriter"]) -> None:
        super().__init__(f"provider submission budget exhausted before {stage}")
        self.stage = stage


@dataclass(frozen=True, slots=True)
class GroundedDispatchObservation:
    """Private model-visible data. Wire bytes belong to the HTTP capture boundary."""

    role: Literal["initial", "repair"]
    request: GeneratorRequest
    response: GeneratorResponse | None
    validation_detail: str | None
    canonicalization_operation: str | None
    provider_failure: str | None = None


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
    logical_rewrite_call: bool = False
    rewriter_config_hash: str | None = None
    rewrite_prompt_contract: str | None = None
    rewriter_model: str | None = None
    failure_stage: str | None = None
    failure_class: str | None = None
    grounded_dispatches: tuple[GroundedDispatchObservation, ...] = ()

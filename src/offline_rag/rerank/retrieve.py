"""Hybrid-rerank retrieval: HybridRetriever pool + cross-encoder reranking."""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass
from typing import Any

from offline_rag.config.models import AppSettings
from offline_rag.core.ids import (
    CHUNK_ID_ASC_TIE_BREAK,
    PLAIN_PAIR_INPUT_CONTRACT,
    RAW_LOGIT_SCORE_CONTRACT,
)
from offline_rag.domain.indexing import (
    HybridCandidate,
    HybridRerankCandidate,
    HybridRerankProvenance,
    HybridRerankRetrievalResult,
)
from offline_rag.hybrid.complementary import acquire_complements
from offline_rag.hybrid.retrieve import (
    HybridRetrievalError,
    HybridRetriever,
    RetrievalObservationFn,
)
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.lexical.analyzer import TechnicalLexicalAnalyzer
from offline_rag.observability.logging import log_event
from offline_rag.rerank.config_hash import build_reranker_config_hash
from offline_rag.rerank.cross_encoder import CrossEncoderReranker
from offline_rag.rerank.fake import FakeReranker
from offline_rag.rerank.input_builder import (
    ContextualPairInputBuilder,
    PlainPairInputBuilder,
)
from offline_rag.rerank.protocol import Reranker, RerankerPair
from offline_rag.rerank.status import (
    describe_hybrid_rerank_status,
    hybrid_rerank_status_for_corpus,
)
from offline_rag.retrieval.checkpoints import checkpoint as diagnostic_checkpoint
from offline_rag.retrieval.computations import current_retrieval_computations
from offline_rag.retrieval.scope import assert_document_scope


class HybridRerankRetrievalError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class RetrievalLimits:
    """Candidate limits shared by execution and diagnostics."""

    dense: int
    lexical: int
    fused: int
    reranker_input: int

    @classmethod
    def resolve(cls, settings: AppSettings) -> RetrievalLimits:
        input_k = int(settings.reranker.input_k)
        depth = settings.retrieval_quality.candidate_depth
        if depth is None:
            return cls(
                int(settings.fusion.dense_top_k),
                int(settings.fusion.lexical_top_k),
                input_k,
                input_k,
            )
        return cls(int(depth), int(depth), max(input_k, int(depth)), input_k)


@dataclass(frozen=True, slots=True)
class _CandidatePoolSelection:
    candidates: tuple[HybridCandidate, ...]
    nominated: tuple[HybridCandidate, ...]
    displaced: tuple[HybridCandidate, ...]
    reasons: dict[str, str]


def _candidate_pool_selection(
    *,
    query: str,
    candidates: tuple[HybridCandidate, ...],
    limit: int,
    nomination_enabled: bool,
    source_name_by_document_id: Mapping[str, str] | None,
    rrf_k: int,
) -> _CandidatePoolSelection:
    """Choose a bounded direct-plus-section pool without target-specific rules."""
    direct = candidates[:limit]
    if not nomination_enabled:
        return _CandidatePoolSelection(
            candidates=tuple(direct),
            nominated=(),
            displaced=(),
            reasons={candidate.chunk_id: "direct" for candidate in direct},
        )

    if source_name_by_document_id is None:
        raise HybridRerankRetrievalError(
            "candidate nomination requires snapshot-bound source names"
        )

    protected = direct[: min(24, limit)]
    protected_ids = {candidate.chunk_id for candidate in protected}
    protected_parents = {
        candidate.parent_chunk_id
        for candidate in protected
        if candidate.parent_chunk_id
    }
    analyzer = TechnicalLexicalAnalyzer()
    query_terms = set(analyzer.analyze_query_terms(query))
    sections: dict[tuple[str, tuple[str, ...]], list[HybridCandidate]] = {}
    for candidate in candidates:
        section = tuple(part.strip() for part in candidate.section_path if part.strip())
        section_key = (candidate.document_id, section)
        sections.setdefault(section_key, []).append(candidate)

    def group_order(
        item: tuple[tuple[str, tuple[str, ...]], list[HybridCandidate]],
    ) -> tuple[float, float, int, tuple[str, tuple[str, ...]]]:
        section_key, members = item
        dense_ranks = [
            member.fusion.dense_rank
            for member in members
            if member.fusion.dense_rank is not None
        ]
        lexical_ranks = [
            member.fusion.lexical_rank
            for member in members
            if member.fusion.lexical_rank is not None
        ]
        branch_score = sum(
            1.0 / (rrf_k + rank)
            for rank in (
                min(dense_ranks, default=10_000),
                min(lexical_ranks, default=10_000),
            )
            if rank < 10_000
        )
        title = source_name_by_document_id.get(section_key[0], "")
        heading_text = " ".join(section_key[1])
        heading_terms = set(analyzer.analyze(f"{title} {heading_text}"))
        overlap = len(query_terms & heading_terms)
        best_rank = min(member.rank for member in members)
        return (-branch_score, -float(overlap), best_rank, section_key)

    nominated: list[HybridCandidate] = []
    nominated_ids: set[str] = set()
    nominated_parents = set(protected_parents)
    nominated_document_counts: dict[str, int] = {}
    nomination_limit = min(6, max(0, limit - len(protected)))
    for section_key, members in sorted(sections.items(), key=group_order):
        document_id, _section = section_key
        if nominated_document_counts.get(document_id, 0) >= 2:
            continue
        eligible = sorted(
            (candidate for candidate in members if candidate.rank > limit),
            key=lambda candidate: (
                -candidate.fusion.rrf_score,
                candidate.rank,
                candidate.chunk_id,
            ),
        )
        for candidate in eligible:
            parent_id = candidate.parent_chunk_id or candidate.chunk_id
            if (
                candidate.chunk_id in protected_ids
                or candidate.chunk_id in nominated_ids
                or parent_id in nominated_parents
            ):
                continue
            nominated.append(candidate)
            nominated_ids.add(candidate.chunk_id)
            nominated_parents.add(parent_id)
            nominated_document_counts[document_id] = (
                nominated_document_counts.get(document_id, 0) + 1
            )
            if (
                nominated_document_counts[document_id] >= 2
                or len(nominated) >= nomination_limit
            ):
                break
        if len(nominated) >= nomination_limit:
            break

    selected = list(protected) + nominated
    reasons = {candidate.chunk_id: "direct" for candidate in protected}
    reasons.update({candidate.chunk_id: "section_nomination" for candidate in nominated})
    for candidate in direct[len(protected) :]:
        if len(selected) >= limit:
            break
        if candidate.chunk_id not in reasons:
            selected.append(candidate)
            reasons[candidate.chunk_id] = "direct_refill"

    selected_ids = {candidate.chunk_id for candidate in selected}
    displaced = tuple(
        candidate for candidate in direct if candidate.chunk_id not in selected_ids
    )
    return _CandidatePoolSelection(
        candidates=tuple(selected[:limit]),
        nominated=tuple(nominated),
        displaced=displaced,
        reasons=reasons,
    )


def _process_peak_rss_bytes() -> int | None:
    """Return the process lifetime RSS high-water mark on supported hosts."""
    try:
        import resource
    except ImportError:
        return None

    try:
        max_rss = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except (OSError, ValueError):
        return None

    if sys.platform.startswith("linux"):
        return max_rss * 1024
    if sys.platform == "darwin":
        return max_rss
    return None


def merge_recovery_pools(
    original: tuple[HybridCandidate, ...],
    rewritten: list[HybridCandidate],
    limit: int,
) -> list[HybridCandidate]:
    """Alternate ranks from both pools, reserving odd slots for the original."""
    merged: dict[str, HybridCandidate] = {}
    for index in range(max(len(original), len(rewritten))):
        for pool in (original, rewritten):
            if index >= len(pool):
                continue
            candidate = pool[index]
            merged.setdefault(candidate.chunk_id, candidate)
            if len(merged) == limit:
                return list(merged.values())
    return list(merged.values())


def _sort_scored(
    candidates: list[HybridCandidate],
    scores: list[float],
) -> list[tuple[HybridCandidate, float]]:
    if len(candidates) != len(scores):
        raise HybridRerankRetrievalError(
            f"score association mismatch: {len(scores)} scores for {len(candidates)} candidates"
        )
    paired = list(zip(candidates, scores, strict=True))
    # raw logit DESC, chunk_id ASC
    paired.sort(key=lambda item: (-item[1], item[0].chunk_id))
    return paired


class HybridRerankRetriever:
    """Compose HybridRetriever + Reranker with plain-pair-v1 and raw-logit-v1."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        hybrid: HybridRetriever | None = None,
        reranker: Reranker | None = None,
        input_builder: PlainPairInputBuilder | None = None,
    ) -> None:
        self.settings = settings
        self._hybrid = hybrid or HybridRetriever(settings)
        self._owned_hybrid = hybrid is None
        self._input_builder = input_builder or PlainPairInputBuilder()
        self._reranker = reranker if reranker is not None else self._make_reranker()

    def _make_reranker(self) -> Reranker:
        implementation = self.settings.reranker.implementation
        if implementation == "fake":
            return FakeReranker()
        if implementation == "sentence_transformers":
            return CrossEncoderReranker.from_settings(self.settings)
        raise HybridRerankRetrievalError(
            f"unsupported reranker implementation: {implementation}"
        )

    def close(self) -> None:
        if self._owned_hybrid:
            self._hybrid.close()

    def _require_ready(self, corpus_name: str) -> None:
        status = hybrid_rerank_status_for_corpus(self.settings, corpus_name)
        if status == "READY":
            return
        details = describe_hybrid_rerank_status(self.settings, corpus_name)
        raise HybridRerankRetrievalError(
            "Hybrid-rerank retrieval unavailable.\n"
            f"Hybrid status:            {details['hybrid_status']}\n"
            f"Reranker artifacts:       {details['reranker_artifacts']}\n"
            f"Hybrid-rerank status:     {details['status']}\n"
            f"Reranker enabled:         {details['reranker_enabled']}\n"
            f"Reranker implementation:  {details['reranker_implementation']}\n"
            "Ensure hybrid indexes are CURRENT and the reranker is provisioned:\n"
            f"  offline-rag index --corpus {corpus_name}\n"
            f"  offline-rag index lexical --corpus {corpus_name}\n"
            "  offline-rag provision reranker"
        )

    def _score_pairs(self, pairs: list[RerankerPair], rrk_hash: str):
        score_with_observations = getattr(
            self._reranker, "score_pairs_with_context_observations", None
        )

        def score():
            if callable(score_with_observations):
                return score_with_observations(pairs)
            values = self._reranker.score_pairs(pairs)
            return values, [0] * len(values)

        computations = current_retrieval_computations()
        if computations is None:
            return score()
        else:
            profile_fn = getattr(self._reranker, "computation_profile", None)
            return computations.compute(
                "reranker_scores",
                self._reranker,
                inputs={
                    "inputs": [asdict(pair) for pair in pairs],
                    "configuration": rrk_hash,
                },
                profile=profile_fn() if callable(profile_fn) else None,
                work=score,
            )

    def score_retained(
        self, *, query: str, candidates: tuple[HybridCandidate, ...], limit: int
    ) -> list[tuple[HybridCandidate, float]]:
        """Rank a verified pool without reacquiring candidates."""
        pairs = [
            RerankerPair(
                chunk_id=child.chunk_id, query_text=query, passage_text=child.text
            )
            for child in candidates
        ]
        scores, _ = self._score_pairs(pairs, build_reranker_config_hash(self.settings))
        return _sort_scored(list(candidates), scores)[:limit]

    def retrieve(
        self,
        *,
        query: str,
        corpus_name: str = "default",
        top_k: int | None = None,
        check_ready: bool = True,
        dense_index_id: str | None = None,
        dense_collection_name: str | None = None,
        lexical_index_id: str | None = None,
        chunk_set_id: str | None = None,
        corpus_id: str | None = None,
        document_ids: frozenset[str] | None = None,
        search_query: str | None = None,
        source_name_by_document_id: Mapping[str, str] | None = None,
        original_pool: tuple[HybridCandidate, ...] = (),
        capture_pool: Callable[[tuple[HybridCandidate, ...]], None] | None = None,
        capture_retrieval: RetrievalObservationFn | None = None,
        checkpoint: Callable[[str], None] | None = None,
        capture_complements: Callable[
            [tuple[HybridCandidate, ...], list[str], int], None
        ]
        | None = None,
    ) -> HybridRerankRetrievalResult:
        if not query or not query.strip():
            raise HybridRerankRetrievalError("query must be non-empty")
        name = validate_corpus_name(corpus_name)
        rrk = self.settings.reranker
        if not rrk.enabled:
            raise HybridRerankRetrievalError("reranker is disabled")
        if rrk.input_construction != PLAIN_PAIR_INPUT_CONTRACT:
            raise HybridRerankRetrievalError(
                f"unsupported input_construction: {rrk.input_construction}"
            )
        if rrk.score_transform != RAW_LOGIT_SCORE_CONTRACT:
            raise HybridRerankRetrievalError(
                f"unsupported score_transform: {rrk.score_transform}"
            )
        if rrk.tie_break != CHUNK_ID_ASC_TIE_BREAK:
            raise HybridRerankRetrievalError(f"unsupported tie_break: {rrk.tie_break}")

        limits = RetrievalLimits.resolve(self.settings)
        input_k = limits.reranker_input
        final_k = int(top_k if top_k is not None else rrk.output_k)
        if final_k < 1:
            raise HybridRerankRetrievalError("top_k must be >= 1")
        if final_k > 1000:
            raise HybridRerankRetrievalError("top_k exceeds safety limit (1000)")
        if final_k > input_k:
            raise HybridRerankRetrievalError(
                f"top_k ({final_k}) cannot exceed reranker.input_k ({input_k})"
            )

        if check_ready:
            self._require_ready(name)
        quality = self.settings.retrieval_quality
        if quality.candidate_nomination_enabled and input_k != 30:
            raise HybridRerankRetrievalError(
                "section-nomination-24-plus-6-v1 requires reranker.input_k=30"
            )
        dense_depth, lexical_depth = limits.dense, limits.lexical
        retrieval_output_k = limits.fused

        contextual = bool(quality.contextual_reranking_enabled)
        if contextual:
            if source_name_by_document_id is None:
                raise HybridRerankRetrievalError(
                    "contextual reranking requires snapshot-bound source names"
                )
            input_builder = ContextualPairInputBuilder(
                source_name_by_document_id=source_name_by_document_id,
                metadata_token_limit=int(quality.contextual_metadata_max_tokens),
            )
        else:
            input_builder = self._input_builder
        input_contract = getattr(input_builder, "contract", rrk.input_construction)
        rrk_hash = build_reranker_config_hash(
            self.settings,
            input_construction=input_contract,
            contextual_metadata_max_tokens=(
                int(quality.contextual_metadata_max_tokens) if contextual else None
            ),
        )

        wall_t0 = time.perf_counter()
        if checkpoint is not None:
            checkpoint("before_hybrid_retrieval")
        t_hybrid = time.perf_counter()
        hybrid_kwargs = {
            "query": (search_query if search_query is not None else query).strip(),
            "corpus_name": name,
            "top_k": retrieval_output_k,
            "dense_index_id": dense_index_id,
            "dense_collection_name": dense_collection_name,
            "lexical_index_id": lexical_index_id,
            "chunk_set_id": chunk_set_id,
            "corpus_id": corpus_id,
            "document_ids": document_ids,
            "dense_top_k": dense_depth,
            "lexical_top_k": lexical_depth,
            "nomination_contract": (
                "section-nomination-24-plus-6-v1"
                if quality.candidate_nomination_enabled
                else None
            ),
        }
        if capture_complements is not None:
            if document_ids is None or not all(
                (
                    dense_index_id,
                    dense_collection_name,
                    lexical_index_id,
                    chunk_set_id,
                    corpus_id,
                )
            ):
                raise HybridRerankRetrievalError(
                    "complementary evidence requires snapshot and source binding"
                )
            hybrid_kwargs["request_query_vectors"] = {}
        if capture_retrieval is not None:
            hybrid_kwargs["capture_retrieval"] = capture_retrieval
        try:
            hybrid_result = self._hybrid.retrieve(**hybrid_kwargs)
        except HybridRetrievalError as exc:
            raise HybridRerankRetrievalError(str(exc)) from exc
        hybrid_s = time.perf_counter() - t_hybrid
        hybrid_ms = int(hybrid_s * 1000)

        if checkpoint is not None:
            checkpoint("after_hybrid_retrieval")
        if capture_complements is not None:
            acquisition_started = time.perf_counter()
            try:
                nominees, sources = acquire_complements(
                    self._hybrid, hybrid_result, hybrid_kwargs, checkpoint
                )
            except HybridRetrievalError as exc:
                raise HybridRerankRetrievalError(str(exc)) from exc
            capture_complements(
                nominees,
                sources,
                int((time.perf_counter() - acquisition_started) * 1000),
            )
        selected = _candidate_pool_selection(
            query=(search_query if search_query is not None else query).strip(),
            candidates=tuple(hybrid_result.candidates),
            limit=input_k,
            nomination_enabled=bool(quality.candidate_nomination_enabled),
            source_name_by_document_id=source_name_by_document_id,
            rrf_k=int(self.settings.fusion.rrf_k),
        )
        pool = list(selected.candidates)
        assert_document_scope(
            original_pool,
            document_ids,
            error_cls=HybridRerankRetrievalError,
            stage="recovery-original-pool",
        )
        if original_pool:
            pool = merge_recovery_pools(original_pool, pool, input_k)
        assert_document_scope(
            pool,
            document_ids,
            error_cls=HybridRerankRetrievalError,
            stage="hybrid-rerank-input",
        )
        selection_reasons = dict(selected.reasons)
        if original_pool:
            original_ids = {candidate.chunk_id for candidate in original_pool}
            for candidate in pool:
                if candidate.chunk_id in original_ids:
                    selection_reasons[candidate.chunk_id] = "original_retained"
        if capture_pool is not None:
            capture_pool(tuple(pool))
        pool_ids = [candidate.chunk_id for candidate in pool]
        hybrid_breakdown = hybrid_result.metadata.get("latency_ms")
        if not isinstance(hybrid_breakdown, dict):
            hybrid_breakdown = {}
        hybrid_breakdown_s = hybrid_result.metadata.get("latency_seconds")
        if not isinstance(hybrid_breakdown_s, dict):
            hybrid_breakdown_s = {}

        if not pool:
            total_s = time.perf_counter() - wall_t0
            total_ms = int(total_s * 1000)
            metadata: dict[str, Any] = {
                "corpus_id": hybrid_result.metadata.get("corpus_id"),
                "chunk_set_id": hybrid_result.metadata.get("chunk_set_id"),
                "input_k": input_k,
                "input_pool_size": 0,
                "input_pool_chunk_ids": [],
                "output_k": final_k,
                "dense_depth": dense_depth,
                "lexical_depth": lexical_depth,
                "candidate_depth": quality.candidate_depth,
                "nomination_enabled": bool(quality.candidate_nomination_enabled),
                "nominated_candidates": [],
                "displaced_candidates": [
                    {
                        "chunk_id": candidate.chunk_id,
                        "document_id": candidate.document_id,
                        "rank": candidate.rank,
                        "score": float(candidate.fusion.rrf_score),
                    }
                    for candidate in selected.displaced
                ],
                "candidate_selection_reasons": {},
                "contextual_metadata_token_counts": {},
                "contextual_input_contract": input_contract,
                "all_reranked_candidate_scores": [],
                "latency_ms": {
                    "hybrid": hybrid_ms,
                    "pair_build": 0,
                    "rerank_infer": 0,
                    "sort": 0,
                    "total": total_ms,
                    "hybrid_breakdown": hybrid_breakdown,
                },
                "latency_seconds": {
                    "hybrid": hybrid_s,
                    "pair_build": 0.0,
                    "rerank_infer": 0.0,
                    "sort": 0.0,
                    "rerank": 0.0,
                    "total": total_s,
                    "hybrid_breakdown": hybrid_breakdown_s,
                },
            }
            if isinstance(self._reranker, CrossEncoderReranker):
                peak_rss_bytes = _process_peak_rss_bytes()
                execution = {
                    "batching_strategy": self._reranker.batching_strategy,
                    "configured_batching_strategy": (
                        self._reranker.configured_batching_strategy
                    ),
                    "device": self._reranker.device,
                    "input_candidate_count": 0,
                    "output_candidate_count": 0,
                    "process_peak_rss_bytes": peak_rss_bytes,
                    "rss_scope": "process_lifetime_high_water",
                    "scorer_invoked": False,
                }
                metadata["reranker_execution"] = execution
                log_event(
                    logger,
                    logging.INFO,
                    "Cross-encoder retrieval completed without candidates",
                    event="reranker_completed",
                    metrics={
                        **execution,
                        "retrieval_latency_ms": total_ms,
                        "scorer_latency_ms": 0,
                        "candidate_count": 0,
                        "returned_candidate_count": 0,
                    },
                )
            return HybridRerankRetrievalResult(
                query=query.strip(),
                method="hybrid-rerank",
                top_k=final_k,
                candidates=[],
                dense_index_id=hybrid_result.dense_index_id,
                lexical_index_id=hybrid_result.lexical_index_id,
                fusion_config_hash=hybrid_result.fusion_config_hash,
                reranker_config_hash=rrk_hash,
                metadata=metadata,
            )

        t_pairs = time.perf_counter()
        try:
            pairs = input_builder.build(query=query, candidates=pool)
        except Exception as exc:
            raise HybridRerankRetrievalError(
                f"pair construction failed: {exc}"
            ) from exc
        pair_build_s = time.perf_counter() - t_pairs
        pair_build_ms = int(pair_build_s * 1000)

        diagnostic_checkpoint("before_model_scoring")
        t_infer = time.perf_counter()
        try:
            scores, contextual_token_counts = self._score_pairs(pairs, rrk_hash)
        except Exception as exc:
            scorer_ms = int((time.perf_counter() - t_infer) * 1000)
            if isinstance(self._reranker, CrossEncoderReranker):
                log_event(
                    logger,
                    logging.ERROR,
                    "Cross-encoder reranking failed",
                    event="reranker_failed",
                    error_type=type(exc).__name__,
                    metrics={
                        "batching_strategy": self._reranker.batching_strategy,
                        "configured_batching_strategy": (
                            self._reranker.configured_batching_strategy
                        ),
                        "device": self._reranker.device,
                        "candidate_count": len(pool),
                        "scorer_latency_ms": scorer_ms,
                        "retrieval_elapsed_ms": int(
                            (time.perf_counter() - wall_t0) * 1000
                        ),
                        "process_peak_rss_bytes": _process_peak_rss_bytes(),
                        "rss_scope": "process_lifetime_high_water",
                    },
                )
            raise HybridRerankRetrievalError(f"reranker scoring failed: {exc}") from exc
        rerank_infer_s = time.perf_counter() - t_infer
        rerank_infer_ms = int(rerank_infer_s * 1000)

        # Locked semantic envelope: finalized reranker input → final candidate list.
        t_rerank_envelope = t_infer
        t_sort = time.perf_counter()
        if checkpoint is not None:
            checkpoint("after_reranking")
        diagnostic_checkpoint("after_model_scoring")
        ordered = _sort_scored(pool, scores)
        truncated = ordered[:final_k]
        all_reranked_scores = [
            {
                "chunk_id": candidate.chunk_id,
                "rank": rank,
                "score": float(score),
            }
            for rank, (candidate, score) in enumerate(ordered, start=1)
        ]
        if len(contextual_token_counts) != len(pool):
            raise HybridRerankRetrievalError(
                "context token observation count does not match reranker input"
            )
        contextual_tokens_by_chunk_id = {
            candidate.chunk_id: int(contextual_token_counts[index])
            for index, candidate in enumerate(pool)
        }
        candidates: list[HybridRerankCandidate] = []
        for rank, (source, score) in enumerate(truncated, start=1):
            candidates.append(
                HybridRerankCandidate(
                    rank=rank,
                    score=float(score),
                    chunk_id=source.chunk_id,
                    document_id=source.document_id,
                    parent_chunk_id=source.parent_chunk_id,
                    previous_chunk_id=source.previous_chunk_id,
                    next_chunk_id=source.next_chunk_id,
                    text=source.text,
                    section_path=list(source.section_path),
                    page_start=source.page_start,
                    page_end=source.page_end,
                    line_start=source.line_start,
                    line_end=source.line_end,
                    token_count=source.token_count,
                    chunk_artifact_id=source.chunk_artifact_id,
                    hybrid_rerank=HybridRerankProvenance(
                        reranker_score=float(score),
                        hybrid_rank=source.rank,
                        rrf_score=float(source.fusion.rrf_score),
                        dense_rank=source.fusion.dense_rank,
                        dense_score=source.fusion.dense_score,
                        lexical_rank=source.fusion.lexical_rank,
                        lexical_score=source.fusion.lexical_score,
                    ),
                )
            )
        assert_document_scope(
            candidates,
            document_ids,
            error_cls=HybridRerankRetrievalError,
            stage="hybrid-rerank",
        )
        sort_s = time.perf_counter() - t_sort
        sort_ms = int(sort_s * 1000)
        # Stop only once the final HybridRerankCandidate list is available.
        rerank_semantic_s = time.perf_counter() - t_rerank_envelope
        total_s = time.perf_counter() - wall_t0
        total_ms = int(total_s * 1000)

        metadata: dict[str, Any] = {
            "corpus_id": hybrid_result.metadata.get("corpus_id"),
            "chunk_set_id": hybrid_result.metadata.get("chunk_set_id"),
            "input_k": input_k,
            "input_pool_size": len(pool),
            "input_pool_chunk_ids": pool_ids,
            "output_k": final_k,
            "dense_depth": dense_depth,
            "lexical_depth": lexical_depth,
            "candidate_depth": quality.candidate_depth,
            "nomination_enabled": bool(quality.candidate_nomination_enabled),
            "nominated_candidates": [
                {
                    "chunk_id": candidate.chunk_id,
                    "document_id": candidate.document_id,
                    "rank": candidate.rank,
                    "score": float(candidate.fusion.rrf_score),
                }
                for candidate in selected.nominated
            ],
            "displaced_candidates": [
                {
                    "chunk_id": candidate.chunk_id,
                    "document_id": candidate.document_id,
                    "rank": candidate.rank,
                    "score": float(candidate.fusion.rrf_score),
                }
                for candidate in selected.displaced
            ],
            "candidate_selection_reasons": selection_reasons,
            "contextual_metadata_token_counts": contextual_tokens_by_chunk_id,
            "contextual_input_contract": input_contract,
            "all_reranked_candidate_scores": all_reranked_scores,
            "latency_ms": {
                "hybrid": hybrid_ms,
                "pair_build": pair_build_ms,
                "rerank_infer": rerank_infer_ms,
                "sort": sort_ms,
                "total": total_ms,
                "hybrid_breakdown": hybrid_breakdown,
            },
            "latency_seconds": {
                "hybrid": hybrid_s,
                "pair_build": pair_build_s,
                "rerank_infer": rerank_infer_s,
                "sort": sort_s,
                "rerank": rerank_semantic_s,
                "total": total_s,
                "hybrid_breakdown": hybrid_breakdown_s,
            },
        }
        if isinstance(self._reranker, CrossEncoderReranker):
            peak_rss_bytes = _process_peak_rss_bytes()
            metadata["reranker_execution"] = {
                "batching_strategy": self._reranker.batching_strategy,
                "configured_batching_strategy": (
                    self._reranker.configured_batching_strategy
                ),
                "device": self._reranker.device,
                "input_candidate_count": len(pool),
                "output_candidate_count": len(candidates),
                "process_peak_rss_bytes": peak_rss_bytes,
                "rss_scope": "process_lifetime_high_water",
            }
            log_event(
                logger,
                logging.INFO,
                "Cross-encoder reranking completed",
                event="reranker_completed",
                metrics={
                    "batching_strategy": self._reranker.batching_strategy,
                    "configured_batching_strategy": (
                        self._reranker.configured_batching_strategy
                    ),
                    "device": self._reranker.device,
                    "retrieval_latency_ms": total_ms,
                    "scorer_latency_ms": rerank_infer_ms,
                    "candidate_count": len(pool),
                    "returned_candidate_count": len(candidates),
                    "process_peak_rss_bytes": peak_rss_bytes,
                    "rss_scope": "process_lifetime_high_water",
                },
            )
        return HybridRerankRetrievalResult(
            query=query.strip(),
            method="hybrid-rerank",
            top_k=final_k,
            candidates=candidates,
            dense_index_id=hybrid_result.dense_index_id,
            lexical_index_id=hybrid_result.lexical_index_id,
            fusion_config_hash=hybrid_result.fusion_config_hash,
            reranker_config_hash=rrk_hash,
            metadata=metadata,
        )

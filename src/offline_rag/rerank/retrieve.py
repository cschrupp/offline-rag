"""Hybrid-rerank retrieval: HybridRetriever pool + cross-encoder reranking."""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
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
from offline_rag.hybrid.retrieve import (
    HybridRetrievalError,
    HybridRetriever,
    RetrievalObservationFn,
)
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.observability.logging import log_event
from offline_rag.rerank.config_hash import build_reranker_config_hash
from offline_rag.rerank.cross_encoder import CrossEncoderReranker
from offline_rag.rerank.fake import FakeReranker
from offline_rag.rerank.input_builder import PlainPairInputBuilder
from offline_rag.rerank.protocol import Reranker
from offline_rag.rerank.status import (
    describe_hybrid_rerank_status,
    hybrid_rerank_status_for_corpus,
)
from offline_rag.retrieval.scope import assert_document_scope


class HybridRerankRetrievalError(RuntimeError):
    pass


logger = logging.getLogger(__name__)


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
        original_pool: tuple[HybridCandidate, ...] = (),
        capture_pool: Callable[[tuple[HybridCandidate, ...]], None] | None = None,
        capture_retrieval: RetrievalObservationFn | None = None,
        checkpoint: Callable[[str], None] | None = None,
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

        input_k = int(rrk.input_k)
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
        rrk_hash = build_reranker_config_hash(self.settings)

        wall_t0 = time.perf_counter()
        if checkpoint is not None:
            checkpoint("before_hybrid_retrieval")
        t_hybrid = time.perf_counter()
        hybrid_kwargs = {
            "query": (search_query if search_query is not None else query).strip(),
            "corpus_name": name,
            "top_k": input_k,
            "dense_index_id": dense_index_id,
            "dense_collection_name": dense_collection_name,
            "lexical_index_id": lexical_index_id,
            "chunk_set_id": chunk_set_id,
            "corpus_id": corpus_id,
            "document_ids": document_ids,
        }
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
        pool = list(hybrid_result.candidates)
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
            pairs = self._input_builder.build(query=query, candidates=pool)
        except Exception as exc:
            raise HybridRerankRetrievalError(
                f"pair construction failed: {exc}"
            ) from exc
        pair_build_s = time.perf_counter() - t_pairs
        pair_build_ms = int(pair_build_s * 1000)

        t_infer = time.perf_counter()
        try:
            scores = self._reranker.score_pairs(pairs)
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
        ordered = _sort_scored(pool, scores)
        truncated = ordered[:final_k]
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

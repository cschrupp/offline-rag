"""HybridRerankContextAssembler — public Slice 7 orchestrator."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from typing import Any

from offline_rag.chunking.pipeline import make_token_counter
from offline_rag.chunking.tokenize import TokenCounter
from offline_rag.config.models import AppSettings
from offline_rag.context.config_hash import (
    build_context_config_hash,
    build_context_semantic_payload,
)
from offline_rag.context.expand import ContextExpander
from offline_rag.context.render import render_plain_evidence
from offline_rag.context.status import (
    context_status_for_corpus,
    describe_context_status,
)
from offline_rag.context.store import (
    ChunkStructureStore,
    load_structure_store_for_corpus,
)
from offline_rag.domain.indexing import (
    HybridCandidate,
    HybridRerankContextResult,
    HybridRerankRetrievalResult,
)
from offline_rag.hybrid.complementary import COMPLEMENTARY_EVIDENCE_CONTRACT
from offline_rag.hybrid.retrieve import RetrievalObservationFn
from offline_rag.hybrid.terminology import (
    TERMINOLOGY_ACQUISITION_CONTRACT,
    TerminologyAcquisitionIndex,
    TerminologyEvidenceRecord,
    TerminologyLookupResult,
    interleave_complementary_candidates,
)
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.rerank.retrieve import (
    HybridRerankRetrievalError,
    HybridRerankRetriever,
)
from offline_rag.retrieval.checkpoints import checkpoint as diagnostic_checkpoint


class HybridRerankContextError(RuntimeError):
    pass


class ContextExpansionFailed(HybridRerankContextError):
    """Expansion failed after a completed and independently usable ranking."""

    def __init__(self, ranking: HybridRerankRetrievalResult, ranking_ms: int) -> None:
        super().__init__("context expansion failed")
        self.ranking = ranking
        self.ranking_ms = ranking_ms


class HybridRerankContextAssembler:
    """Wire HybridRerankRetriever + ContextExpander into hybrid-rerank-context."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        retriever: HybridRerankRetriever | None = None,
        store: ChunkStructureStore | None = None,
        token_counter: TokenCounter | None = None,
        terminology_index: TerminologyAcquisitionIndex | None = None,
    ) -> None:
        self.settings = settings
        self._retriever = retriever or HybridRerankRetriever(settings)
        self._owned_retriever = retriever is None
        self._store = store
        self._token_counter = token_counter
        self._terminology_index = terminology_index

    def close(self) -> None:
        if self._owned_retriever:
            self._retriever.close()

    @property
    def terminology_record_count(self) -> int:
        """Return the number of snapshot-bound base terminology records."""
        if self._terminology_index is None:
            return 0
        return len(self._terminology_index.records)

    def _require_ready(self, corpus_name: str) -> None:
        status = context_status_for_corpus(self.settings, corpus_name)
        if status == "READY":
            return
        details = describe_context_status(self.settings, corpus_name)
        reasons = details.get("reasons") or []
        reason_text = "; ".join(str(item) for item in reasons) if reasons else "unknown"
        raise HybridRerankContextError(
            "Context assembly unavailable.\n"
            f"Context status:       {details.get('status')}\n"
            f"Hybrid-rerank status: {details.get('hybrid_rerank_status')}\n"
            f"Context enabled:      {details.get('context_enabled')}\n"
            f"Reasons:              {reason_text}"
        )

    def _counter(self) -> TokenCounter:
        if self._token_counter is not None:
            return self._token_counter
        return make_token_counter(self.settings)

    def _structure(self, corpus_name: str) -> ChunkStructureStore:
        if self._store is not None:
            return self._store
        return load_structure_store_for_corpus(self.settings, corpus_name)

    def assemble(
        self,
        *,
        query: str,
        corpus_name: str = "default",
        check_ready: bool = True,
        dense_index_id: str | None = None,
        dense_collection_name: str | None = None,
        lexical_index_id: str | None = None,
        chunk_set_id: str | None = None,
        corpus_id: str | None = None,
        snapshot_id: str | None = None,
        document_ids: frozenset[str] | None = None,
        source_name_by_document_id: Mapping[str, str] | None = None,
        extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
        preferred_document_ids: frozenset[str] = frozenset(),
        search_query: str | None = None,
        original_pool: tuple[HybridCandidate, ...] = (),
        capture_pool: Callable[[tuple[HybridCandidate, ...]], None] | None = None,
        capture_retrieval: RetrievalObservationFn | None = None,
        checkpoint: Callable[[str], None] | None = None,
    ) -> HybridRerankContextResult:
        if not query or not query.strip():
            raise HybridRerankContextError("query must be non-empty")
        name = validate_corpus_name(corpus_name)
        if check_ready:
            self._require_ready(name)

        ctx = self.settings.context
        if not ctx.enabled:
            raise HybridRerankContextError("context.enabled is false")

        c3_enabled = self.settings.retrieval_quality.complementary_evidence_enabled
        terminology_enabled = (
            self.settings.retrieval_quality.terminology_evidence_enabled
        )
        if (c3_enabled or terminology_enabled) and ctx.strategy != "child-only":
            raise HybridRerankContextError(
                "complementary evidence requires child-only context"
            )

        complements: tuple[HybridCandidate, ...] = ()
        local_sources: list[str] = []
        acquisition_ms = 0
        term_result: TerminologyLookupResult | None = None

        def capture_complements(
            candidates: tuple[HybridCandidate, ...], sources: list[str], elapsed_ms: int
        ) -> None:
            nonlocal complements, local_sources, acquisition_ms
            complements, local_sources, acquisition_ms = candidates, sources, elapsed_ms

        counter = self._counter()
        total_t0 = time.perf_counter()

        hybrid_t0 = time.perf_counter()
        try:
            upstream = self._retriever.retrieve(
                query=query,
                corpus_name=name,
                top_k=int(ctx.anchor_k),
                check_ready=check_ready,
                dense_index_id=dense_index_id,
                dense_collection_name=dense_collection_name,
                lexical_index_id=lexical_index_id,
                chunk_set_id=chunk_set_id,
                corpus_id=corpus_id,
                document_ids=document_ids,
                source_name_by_document_id=source_name_by_document_id,
                **({"capture_complements": capture_complements} if c3_enabled else {}),
                **(
                    {
                        "search_query": search_query,
                        "original_pool": original_pool,
                        "capture_pool": capture_pool,
                        **(
                            {"capture_retrieval": capture_retrieval}
                            if capture_retrieval is not None
                            else {}
                        ),
                        "checkpoint": checkpoint,
                    }
                    if (
                        search_query is not None
                        or capture_pool is not None
                        or capture_retrieval is not None
                        or checkpoint is not None
                    )
                    else {}
                ),
            )
        except HybridRerankRetrievalError as exc:
            raise HybridRerankContextError(str(exc)) from exc
        hybrid_ms = int((time.perf_counter() - hybrid_t0) * 1000)

        diagnostic_checkpoint("before_assembly")
        expand_t0 = time.perf_counter()
        store = self._structure(name)
        expander = ContextExpander(store=store, counter=counter, context=ctx)
        # Context-expansion boundary: preserve context_assembly stage for raw
        # expander faults while keeping the original exception as cause.
        if (c3_enabled or terminology_enabled) and checkpoint is not None:
            checkpoint("before_complementary_context_expansion")
        try:
            if c3_enabled or terminology_enabled:
                if store.chunk_set_id != chunk_set_id or store.corpus_id != corpus_id:
                    raise HybridRerankContextError(
                        "complementary context store binding mismatch"
                    )
                term_candidates: tuple[HybridCandidate, ...] = ()
                if terminology_enabled:
                    if self._terminology_index is None:
                        raise HybridRerankContextError(
                            "terminology index is unavailable for the bound snapshot"
                        )
                    if (
                        self._terminology_index.corpus_id != corpus_id
                        or self._terminology_index.chunk_set_id != chunk_set_id
                        or self._terminology_index.snapshot_id != snapshot_id
                    ):
                        raise HybridRerankContextError(
                            "terminology index binding mismatch"
                        )
                    term_result = self._terminology_index.lookup(
                        query,
                        document_ids=(
                            document_ids
                            if document_ids is not None
                            else frozenset(
                                child.document_id for child in store.children.values()
                            )
                        ),
                        extra_records=extra_terminology_records,
                        checkpoint=checkpoint,
                    )
                    term_candidates = term_result.candidates
                for candidate in complements:
                    child = store.get_child(candidate.chunk_id)
                    if (
                        child.document_id != candidate.document_id
                        or child.parent_chunk_id != candidate.parent_chunk_id
                        or child.text != candidate.text
                        or child.section_path != candidate.section_path
                    ):
                        raise HybridRerankContextError(
                            "source-local candidate disagrees with bound child"
                        )
                if c3_enabled and terminology_enabled:
                    selected_complements = interleave_complementary_candidates(
                        direct=tuple(upstream.candidates),
                        terminology=term_candidates,
                        c3=tuple(complements),
                        preferred_document_ids=(
                            preferred_document_ids
                            if self.settings.retrieval_quality.source_prioritization_enabled
                            else frozenset()
                        ),
                    )
                elif terminology_enabled:
                    selected_complements = term_candidates
                else:
                    selected_complements = tuple(complements)
                for candidate in selected_complements:
                    child = store.get_child(candidate.chunk_id)
                    if (
                        child.document_id != candidate.document_id
                        or child.parent_chunk_id != candidate.parent_chunk_id
                        or child.text != candidate.text
                        or child.section_path != candidate.section_path
                    ):
                        raise HybridRerankContextError(
                            "complementary candidate disagrees with bound child"
                        )
                expanded = expander.expand(
                    list(upstream.candidates),
                    complements=list(selected_complements),
                )
            else:
                expanded = expander.expand(list(upstream.candidates))
        except HybridRerankContextError:
            raise
        except Exception as exc:
            raise ContextExpansionFailed(upstream, hybrid_ms) from exc
        if checkpoint is not None:
            checkpoint("after_context_expansion")
        diagnostic_checkpoint("after_assembly")
        if document_ids is not None:
            for unit in expanded.evidence_units:
                if str(unit.document_id) not in document_ids:
                    raise HybridRerankContextError(
                        "scoped context evidence escaped allowed document set"
                    )
        expand_ms = int((time.perf_counter() - expand_t0) * 1000)
        total_ms = int((time.perf_counter() - total_t0) * 1000)

        semantics = build_context_semantic_payload(self.settings, token_counter=counter)
        cfg_hash = build_context_config_hash(self.settings, token_counter=counter)
        diagnostics = expanded.diagnostics
        if diagnostics is None:
            raise HybridRerankContextError("expander returned no diagnostics")

        upstream_latency = {}
        if isinstance(upstream.metadata, dict):
            raw = upstream.metadata.get("latency_ms")
            if isinstance(raw, dict):
                upstream_latency = dict(raw)

        latency_ms: dict[str, Any] = {
            "hybrid_rerank": hybrid_ms,
            "context_expand": expand_ms,
            "total": total_ms,
            "hybrid_rerank_breakdown": upstream_latency,
        }

        metadata: dict[str, Any] = {
            "corpus_id": upstream.metadata.get("corpus_id")
            if upstream.metadata
            else None,
            "chunk_set_id": upstream.metadata.get("chunk_set_id")
            if upstream.metadata
            else store.chunk_set_id,
            "latency_ms": latency_ms,
            "input_k": upstream.metadata.get("input_k") if upstream.metadata else None,
            "input_pool_size": upstream.metadata.get("input_pool_size")
            if upstream.metadata
            else None,
            "input_pool_chunk_ids": upstream.metadata.get("input_pool_chunk_ids")
            if upstream.metadata
            else None,
            "reranked_candidate_chunk_ids": [
                candidate.chunk_id for candidate in upstream.candidates
            ],
            "reranked_candidate_scores": [
                {
                    "chunk_id": candidate.chunk_id,
                    "rank": candidate.rank,
                    "score": float(candidate.score),
                }
                for candidate in upstream.candidates
            ],
            "all_reranked_candidate_scores": upstream.metadata.get(
                "all_reranked_candidate_scores", []
            ),
            "candidate_depth": upstream.metadata.get("candidate_depth"),
            "dense_depth": upstream.metadata.get("dense_depth"),
            "lexical_depth": upstream.metadata.get("lexical_depth"),
            "nomination_enabled": upstream.metadata.get("nomination_enabled", False),
            "nominated_candidates": upstream.metadata.get("nominated_candidates", []),
            "displaced_candidates": upstream.metadata.get("displaced_candidates", []),
            "candidate_selection_reasons": upstream.metadata.get(
                "candidate_selection_reasons", {}
            ),
            "contextual_metadata_token_counts": upstream.metadata.get(
                "contextual_metadata_token_counts", {}
            ),
            "contextual_input_contract": upstream.metadata.get(
                "contextual_input_contract"
            ),
        }

        if c3_enabled:
            direct_ids = {candidate.chunk_id for candidate in upstream.candidates}
            direct_units = [
                unit
                for unit in expanded.evidence_units
                if unit.source_chunk_id in direct_ids
            ]
            emitted = {unit.source_chunk_id for unit in expanded.evidence_units}
            nonfits = set(expanded.excluded_complement_ids)
            nominations = []
            for candidate in complements:
                chunk_id = candidate.chunk_id
                if chunk_id in direct_ids:
                    outcome = "direct_overlap"
                elif chunk_id in emitted:
                    outcome = "assembled"
                elif chunk_id in nonfits:
                    outcome = "nonfit"
                else:
                    outcome = "direct_budget_stop"
                nominations.append(
                    {
                        "chunk_id": chunk_id,
                        "document_id": candidate.document_id,
                        "local_rank": candidate.rank,
                        "dense_rank": candidate.fusion.dense_rank,
                        "lexical_rank": candidate.fusion.lexical_rank,
                        "outcome": outcome,
                    }
                )
            metadata["complementary_evidence"] = {
                "policy": COMPLEMENTARY_EVIDENCE_CONTRACT,
                "source_document_ids": local_sources,
                "nominations": nominations,
                "direct_chunk_ids": [unit.source_chunk_id for unit in direct_units],
                "direct_tokens": counter.count(render_plain_evidence(direct_units))
                if direct_units
                else 0,
                "total_tokens": expanded.context_token_count,
                "token_limit": ctx.max_context_tokens,
                "acquisition_ms": acquisition_ms,
            }

        if terminology_enabled:
            selected = selected_complements if c3_enabled or terminology_enabled else ()
            direct_ids = {candidate.chunk_id for candidate in upstream.candidates}
            emitted = {unit.source_chunk_id for unit in expanded.evidence_units}
            nonfits = set(expanded.excluded_complement_ids)
            term_nominations = [
                {
                    "chunk_id": candidate.chunk_id,
                    "document_id": candidate.document_id,
                    "rank": candidate.rank,
                    "record_id": candidate.metadata.get("terminology_record_id"),
                    "record_kind": candidate.metadata.get("terminology_record_kind"),
                    "match_kind": candidate.metadata.get("terminology_match_kind"),
                    "channels": candidate.metadata.get(
                        "acquisition_channels", ["terminology"]
                    ),
                    "acquisition_lineages": candidate.metadata.get(
                        "acquisition_lineages",
                        [
                            {
                                "channel": "terminology",
                                "original_channel_rank": candidate.rank,
                                "channel_position": candidate.rank,
                                "record_id": candidate.metadata.get(
                                    "terminology_record_id"
                                ),
                                "record_kind": candidate.metadata.get(
                                    "terminology_record_kind"
                                ),
                                "match_kind": candidate.metadata.get(
                                    "terminology_match_kind"
                                ),
                            }
                        ],
                    ),
                    "outcome": (
                        "direct_overlap"
                        if candidate.chunk_id in direct_ids
                        else (
                            "assembled"
                            if candidate.chunk_id in emitted
                            else (
                                "nonfit"
                                if candidate.chunk_id in nonfits
                                else "budget_stop"
                            )
                        )
                    ),
                }
                for candidate in selected
                if "terminology"
                in candidate.metadata.get("acquisition_channels", ["terminology"])
            ]
            metadata["terminology_evidence"] = {
                "policy": TERMINOLOGY_ACQUISITION_CONTRACT,
                "ranking_contract": (
                    None if term_result is None else term_result.contract_id
                ),
                "source_scan_blocks": (
                    0 if term_result is None else term_result.scanned_block_count
                ),
                "eligible_documents": (
                    0 if term_result is None else term_result.eligible_document_count
                ),
                "records_scanned": (
                    0 if term_result is None else term_result.record_count
                ),
                "records_matched": (
                    0 if term_result is None else term_result.matched_record_count
                ),
                "orthographic_matches": (
                    0 if term_result is None else term_result.orthographic_match_count
                ),
                "mapped_children": (
                    0 if term_result is None else term_result.mapped_child_count
                ),
                "lookup_latency_ms": 0
                if term_result is None
                else term_result.elapsed_ms,
                "nominations": term_nominations,
                "context_tokens": expanded.context_token_count,
                "context_token_limit": int(ctx.max_context_tokens),
            }

        if execution := upstream.metadata.get("reranker_execution"):
            metadata["reranker_execution"] = execution

        return HybridRerankContextResult(
            query=query,
            method="hybrid-rerank-context",
            evidence_units=expanded.evidence_units,
            assembled_text=expanded.assembled_text,
            context_token_count=expanded.context_token_count,
            max_context_tokens=int(ctx.max_context_tokens),
            context_config_hash=cfg_hash,
            effective_context_semantics=semantics,
            anchors=list(upstream.candidates),
            dense_index_id=upstream.dense_index_id,
            lexical_index_id=upstream.lexical_index_id,
            fusion_config_hash=upstream.fusion_config_hash,
            reranker_config_hash=upstream.reranker_config_hash,
            diagnostics=diagnostics,
            metadata=metadata,
        )

"""Corpus/snapshot-scoped product query runtime cache (15E / D02)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.query_binding import SnapshotQueryBinding
from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import HybridRerankContextAssembler
from offline_rag.context.store import (
    ChunkStructureStore,
    ContextStructureError,
    load_structure_store_for_chunk_manifest,
)
from offline_rag.dense.retrieve import DenseRetriever
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.domain.indexing import HybridRerankContextResult
from offline_rag.generation.orchestrate import GroundedAnswerOrchestrator
from offline_rag.hybrid.retrieve import HybridRetriever
from offline_rag.lexical.retrieve import LexicalRetriever
from offline_rag.query_planning.contracts import QueryPlanV1
from offline_rag.rerank.retrieve import HybridRerankRetriever

ResourcesProvider = Callable[[], Any]
CheckpointFn = Callable[[str], None]
RemainingSecondsFn = Callable[[], float]


def _sha256(value: str) -> str:
    import hashlib

    return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass
class _SnapshotQueryRuntimeEntry:
    """Owned corpus-scoped wiring for one published snapshot identity."""

    binding: SnapshotQueryBinding
    store: ChunkStructureStore
    dense: DenseRetriever
    lexical: LexicalRetriever
    hybrid: HybridRetriever
    rerank: HybridRerankRetriever
    assembler: HybridRerankContextAssembler
    orchestrator: GroundedAnswerOrchestrator
    ref_count: int = 0
    closed: bool = False

    @property
    def key(self) -> tuple[str, str]:
        return (self.binding.corpus_name, self.binding.snapshot_id)

    def answer(
        self,
        question: str | None = None,
        *,
        retrieval_question: str | None = None,
        answer_intent: str | None = None,
        checkpoint: CheckpointFn | None = None,
        remaining_seconds: RemainingSecondsFn | None = None,
        document_ids: frozenset[str] | None = None,
        query_plan: QueryPlanV1 | None = None,
        allow_transient_generation_retry: bool = True,
    ) -> GroundedAnswerResult:
        if self.closed:
            raise AppError(ErrorCode.RUNTIME_NOT_READY)
        binding = self.binding
        # Dual-question path (A2-D05a): retrieval_question drives assembly;
        # answer_intent drives generation. Single question keeps legacy /query.
        retrieval = (
            retrieval_question if retrieval_question is not None else question
        ) or ""
        intent = (answer_intent if answer_intent is not None else question) or ""
        context_override = None
        required_information: list[tuple[str, str]] = []
        if query_plan is not None:
            context_override = self.assemble_planned_context(
                query_plan=query_plan,
                original_question=intent,
                document_ids=document_ids,
                checkpoint=checkpoint,
            )
            required_information = [
                (item.requirement_id, item.requirement)
                for item in query_plan.requirements
            ]
        query_kwargs: dict[str, Any] = {
            "retrieval_question": retrieval,
            "answer_intent": intent,
            "corpus_name": binding.corpus_name,
            "check_ready": False,
            "allow_recovery": False,
            "source_name_by_document_id": binding.source_name_by_document_id(),
            "dense_index_id": binding.dense_index_id,
            "dense_collection_name": binding.dense_collection_name,
            "lexical_index_id": binding.lexical_index_id,
            "chunk_set_id": binding.chunk_set_id,
            "corpus_id": binding.corpus_id,
            "document_ids": document_ids,
            "checkpoint": checkpoint,
            "remaining_seconds": remaining_seconds,
            "product_v2": True,
        }
        if context_override is not None:
            query_kwargs["context_override"] = context_override
        if required_information:
            query_kwargs["required_information"] = required_information
        if not allow_transient_generation_retry:
            query_kwargs["allow_transient_generation_retry"] = False
        return self.orchestrator.run_grounded_query_core(
            **query_kwargs,
        )

    def assemble_planned_context(
        self,
        *,
        query_plan: QueryPlanV1,
        original_question: str,
        document_ids: frozenset[str] | None,
        checkpoint: CheckpointFn | None = None,
    ) -> HybridRerankContextResult:
        """Retrieve each requirement independently, then allocate anchors once."""
        binding = self.binding
        reranked_by_requirement = {}
        requirement_trace = []
        retrieve_started = time.perf_counter()
        for requirement in query_plan.requirements:
            if checkpoint is not None:
                checkpoint(f"before_planned_retrieval_{requirement.requirement_id}")
            result = self.rerank.retrieve(
                query=requirement.retrieval_query,
                corpus_name=binding.corpus_name,
                # Reuse the already configured reranker input depth. Returning
                # its complete ranking lets the allocator move past an
                # oversized candidate without increasing the scored pool.
                top_k=int(self.assembler.settings.reranker.input_k),
                check_ready=False,
                dense_index_id=binding.dense_index_id,
                dense_collection_name=binding.dense_collection_name,
                lexical_index_id=binding.lexical_index_id,
                chunk_set_id=binding.chunk_set_id,
                corpus_id=binding.corpus_id,
                document_ids=document_ids,
            )
            if checkpoint is not None:
                checkpoint(f"after_planned_retrieval_{requirement.requirement_id}")
            reranked_by_requirement[requirement.requirement_id] = list(
                result.candidates
            )
            input_candidate_ids = (result.metadata or {}).get(
                "input_pool_chunk_ids", []
            )
            if not isinstance(input_candidate_ids, list):
                input_candidate_ids = []
            requirement_trace.append(
                {
                    "requirement_id": requirement.requirement_id,
                    "question_span_sha256": _sha256(requirement.question_span),
                    "requirement_sha256": _sha256(requirement.requirement),
                    "retrieval_query_sha256": _sha256(requirement.retrieval_query),
                    "input_candidate_chunk_ids": [
                        item for item in input_candidate_ids if isinstance(item, str)
                    ],
                    "ranked_candidates": [
                        {
                            "chunk_id": candidate.chunk_id,
                            "rank": candidate.rank,
                            "score": float(candidate.score),
                        }
                        for candidate in result.candidates
                    ],
                }
            )
        retrieval_ms = int((time.perf_counter() - retrieve_started) * 1000)

        if checkpoint is not None:
            checkpoint("before_planned_allocation")
        allocation_started = time.perf_counter()
        allocation = self.assembler.expand_requirements(
            query_plan=query_plan,
            ranked_by_requirement=reranked_by_requirement,
            corpus_name=binding.corpus_name,
        )
        allocation_ms = int((time.perf_counter() - allocation_started) * 1000)
        if checkpoint is not None:
            checkpoint("after_planned_allocation")
        if document_ids is not None and any(
            unit.document_id not in document_ids
            for unit in allocation.expanded.evidence_units
        ):
            raise ValueError("planned evidence escaped the bound document scope")

        selected = list(allocation.selected_anchors)
        all_candidates = [
            item
            for requirement in requirement_trace
            for item in requirement["ranked_candidates"]
        ]
        all_input_candidate_ids = [
            chunk_id
            for requirement in requirement_trace
            for chunk_id in requirement["input_candidate_chunk_ids"]
        ]
        context_hash, semantics = (
            self.assembler.requirement_preserving_context_identity()
        )
        plan_trace = {
            "contract_id": query_plan.contract_id,
            "assembly_contract_id": semantics["assembly_contract_id"],
            "base_context_config_hash": semantics["base_context_config_hash"],
            "context_config_hash": context_hash,
            "original_question_sha256": query_plan.original_question_sha256,
            "requirements": requirement_trace,
            "anchor_requirement_ids": allocation.anchor_requirement_ids,
            "evidence_requirement_ids": allocation.evidence_requirement_ids,
            "unrepresented_requirement_ids": list(
                allocation.unrepresented_requirement_ids
            ),
            "selected_anchor_chunk_ids": [item.chunk_id for item in selected],
            "allocated_anchors": [
                {
                    "chunk_id": item.chunk_id,
                    "allocation_order": order,
                    "requirement_ranks": allocation.anchor_requirement_ranks[
                        item.chunk_id
                    ],
                }
                for order, item in enumerate(selected, start=1)
            ],
        }
        metadata = {
            "corpus_id": binding.corpus_id,
            "chunk_set_id": binding.chunk_set_id,
            "input_k": self.assembler.settings.reranker.input_k,
            "input_pool_size": len(all_input_candidate_ids),
            "input_pool_chunk_ids": all_input_candidate_ids[:256],
            "reranked_candidate_chunk_ids": [
                item["chunk_id"] for item in all_candidates
            ][:256],
            "reranked_candidate_scores": [
                {
                    "chunk_id": item["chunk_id"],
                    "rank": item["rank"],
                    "score": item["score"],
                }
                for requirement in requirement_trace
                for item in requirement["ranked_candidates"]
            ][:256],
            "latency_ms": {
                "planned_retrieval": retrieval_ms,
                "planned_allocation": allocation_ms,
                "total": retrieval_ms + allocation_ms,
            },
            "query_plan_trace": plan_trace,
            "requirement_count": len(query_plan.requirements),
            "ranked_candidate_count": len(all_candidates),
        }
        return HybridRerankContextResult(
            query=original_question,
            evidence_units=allocation.expanded.evidence_units,
            assembled_text=allocation.expanded.assembled_text,
            context_token_count=allocation.expanded.context_token_count,
            max_context_tokens=int(self.assembler.settings.context.max_context_tokens),
            context_config_hash=context_hash,
            effective_context_semantics=semantics,
            anchors=selected,
            dense_index_id=binding.dense_index_id,
            lexical_index_id=binding.lexical_index_id,
            fusion_config_hash=binding.fusion_config_hash,
            reranker_config_hash=binding.reranker_config_hash,
            diagnostics=allocation.expanded.diagnostics,
            metadata=metadata,
        )

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        # Close corpus-scoped handles only. Process embedder/reranker/generator/qdrant
        # are injected and must not be closed here.
        close_orch = getattr(self.orchestrator, "close", None)
        if callable(close_orch):
            close_orch()
        self.lexical.close()
        self.dense.close()


@dataclass(frozen=True, slots=True)
class SnapshotQueryRuntimeHandle:
    """Borrow of a cached snapshot query runtime (refcounted)."""

    _entry: _SnapshotQueryRuntimeEntry

    @property
    def binding(self) -> SnapshotQueryBinding:
        return self._entry.binding

    @property
    def key(self) -> tuple[str, str]:
        return self._entry.key

    @property
    def lexical(self) -> LexicalRetriever:
        return self._entry.lexical

    @property
    def orchestrator(self) -> GroundedAnswerOrchestrator:
        return self._entry.orchestrator

    def answer(
        self,
        question: str | None = None,
        *,
        retrieval_question: str | None = None,
        answer_intent: str | None = None,
        checkpoint: CheckpointFn | None = None,
        remaining_seconds: RemainingSecondsFn | None = None,
        document_ids: frozenset[str] | None = None,
        query_plan: QueryPlanV1 | None = None,
        allow_transient_generation_retry: bool = True,
    ) -> GroundedAnswerResult:
        answer_kwargs: dict[str, Any] = {
            "retrieval_question": retrieval_question,
            "answer_intent": answer_intent,
            "checkpoint": checkpoint,
            "remaining_seconds": remaining_seconds,
            "document_ids": document_ids,
        }
        if query_plan is not None:
            answer_kwargs["query_plan"] = query_plan
        if not allow_transient_generation_retry:
            answer_kwargs["allow_transient_generation_retry"] = False
        return self._entry.answer(question, **answer_kwargs)


@dataclass
class QueryRuntimeCache:
    """App-owned cache keyed by immutable (corpus_name, snapshot_id)."""

    settings: AppSettings
    resources_provider: ResourcesProvider
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False)
    _entries: dict[tuple[str, str], _SnapshotQueryRuntimeEntry] = field(
        default_factory=dict, init=False
    )
    _current_snapshot_by_corpus: dict[str, str] = field(
        default_factory=dict, init=False
    )
    _closed: bool = field(default=False, init=False)
    build_counts: dict[tuple[str, str], int] = field(default_factory=dict, init=False)

    def acquire(self, binding: SnapshotQueryBinding) -> SnapshotQueryRuntimeHandle:
        """Return cached wiring for the snapshot, building once if needed.

        Structure-store / immutable backing validation occurs here and maps to
        ``snapshot_unavailable`` before product execution begins.
        """
        key = (binding.corpus_name, binding.snapshot_id)
        with self._lock:
            if self._closed:
                raise AppError(ErrorCode.RUNTIME_NOT_READY)
            entry = self._entries.get(key)
            if entry is None or entry.closed:
                entry = self._build_entry(binding)
                self._entries[key] = entry
                self.build_counts[key] = self.build_counts.get(key, 0) + 1
            # Latest acquired snapshot for the corpus is the invalidation frontier.
            self._current_snapshot_by_corpus[binding.corpus_name] = binding.snapshot_id
            entry.ref_count += 1
            self._prune_idle_superseded(binding.corpus_name)
            return SnapshotQueryRuntimeHandle(entry)

    def release(self, handle: SnapshotQueryRuntimeHandle) -> None:
        with self._lock:
            entry = handle._entry
            if entry.ref_count > 0:
                entry.ref_count -= 1
            self._prune_idle_superseded(entry.binding.corpus_name)

    def close(self) -> None:
        """Shutdown: close every cached corpus-scoped runtime."""
        with self._lock:
            self._closed = True
            for entry in list(self._entries.values()):
                entry.close()
            self._entries.clear()
            self._current_snapshot_by_corpus.clear()

    def _prune_idle_superseded(self, corpus_name: str) -> None:
        """Close unreferenced same-corpus entries that are not the latest acquire."""
        current_sid = self._current_snapshot_by_corpus.get(corpus_name)
        stale_keys = [
            key
            for key, entry in self._entries.items()
            if key[0] == corpus_name
            and entry.ref_count == 0
            and (current_sid is None or key[1] != current_sid)
        ]
        for key in stale_keys:
            entry = self._entries.pop(key, None)
            if entry is not None:
                entry.close()

    def _build_entry(self, binding: SnapshotQueryBinding) -> _SnapshotQueryRuntimeEntry:
        resources = self.resources_provider()
        if resources is None:
            raise AppError(ErrorCode.RUNTIME_NOT_READY)

        try:
            store = load_structure_store_for_chunk_manifest(
                self.settings, binding.chunk_manifest_name
            )
        except ContextStructureError as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    corpus=binding.corpus_name,
                    snapshot_id=binding.snapshot_id,
                    reason="chunk_structure_unavailable",
                ),
            ) from exc
        except (OSError, ValueError, ValidationError) as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    corpus=binding.corpus_name,
                    snapshot_id=binding.snapshot_id,
                    reason="chunk_structure_unreadable",
                ),
            ) from exc

        dense = DenseRetriever(
            self.settings,
            embedder=resources.embedder,
            backend=resources.qdrant,
        )
        lexical = LexicalRetriever(self.settings)
        hybrid = HybridRetriever(self.settings, dense=dense, lexical=lexical)
        rerank = HybridRerankRetriever(
            self.settings,
            hybrid=hybrid,
            reranker=resources.reranker,
        )
        assembler = HybridRerankContextAssembler(
            self.settings,
            retriever=rerank,
            store=store,
        )
        orchestrator = GroundedAnswerOrchestrator(
            self.settings,
            context_assembler=assembler,
            generator=resources.generator_client,
        )
        return _SnapshotQueryRuntimeEntry(
            binding=binding,
            store=store,
            dense=dense,
            lexical=lexical,
            hybrid=hybrid,
            rerank=rerank,
            assembler=assembler,
            orchestrator=orchestrator,
        )

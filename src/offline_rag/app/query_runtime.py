"""Corpus/snapshot-scoped product query runtime cache (15E / D02)."""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import InitVar, dataclass, field
from typing import Any

from pydantic import ValidationError

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.query_binding import SnapshotQueryBinding
from offline_rag.app.retrieval_engine import RetrievalEngine
from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import (
    HybridRerankContextAssembler,
    HybridRerankContextError,
)
from offline_rag.context.store import (
    ContextStructureError,
    load_structure_store_for_chunk_manifest,
)
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.domain.indexing import HybridRerankContextResult
from offline_rag.generation.attempt_observation import GenerationAttemptEventV1
from offline_rag.generation.orchestrate import GroundedAnswerOrchestrator
from offline_rag.generation.protocol import Generator
from offline_rag.hybrid.retrieve import RetrievalObservationFn
from offline_rag.hybrid.terminology import (
    TerminologyAcquisitionError,
    TerminologyAcquisitionIndex,
    TerminologyEvidenceRecord,
)
from offline_rag.retrieval.computations import RetrievalComputations

ResourcesProvider = Callable[[], Any]
CheckpointFn = Callable[[str], None]
RemainingSecondsFn = Callable[[], float]


def _resource_identity(resources: Any) -> tuple[int, ...]:
    return tuple(
        id(getattr(resources, name))
        for name in ("embedder", "reranker", "generator_client", "qdrant")
    )


@dataclass
class _SnapshotQueryRuntimeEntry:
    """Owned corpus-scoped wiring for one published snapshot identity."""

    binding: SnapshotQueryBinding
    engine: RetrievalEngine
    generator: InitVar[Generator | None]
    resource_ids: tuple[int, ...]
    orchestrator: GroundedAnswerOrchestrator = field(init=False)
    ref_count: int = 0
    closed: bool = False

    def __post_init__(self, generator: Generator | None) -> None:
        self.orchestrator = GroundedAnswerOrchestrator(
            self.assembler.settings,
            context_assembler=self.assembler,
            retrieve_context=self.retrieve,
            generator=generator,
        )

    @property
    def assembler(self) -> HybridRerankContextAssembler:
        return self.engine.assembler

    @property
    def key(self) -> tuple[str, str]:
        return (self.binding.corpus_name, self.binding.snapshot_id)

    def retrieve(self, *, query: str, **options: Any) -> HybridRerankContextResult:
        """Execute against the admitted binding, including for recovery attempts."""
        if self.closed:
            raise AppError(ErrorCode.RUNTIME_NOT_READY)
        binding = self.binding
        source_names = binding.source_name_by_document_id()
        document_ids = options.get("document_ids")
        if document_ids is not None:
            document_ids = frozenset(document_ids)
            if not document_ids or not document_ids <= source_names.keys():
                raise HybridRerankContextError(
                    "retrieval scope is outside the snapshot"
                )
        identity = {
            "corpus_name": binding.corpus_name,
            "dense_index_id": binding.dense_index_id,
            "dense_collection_name": binding.dense_collection_name,
            "lexical_index_id": binding.lexical_index_id,
            "chunk_set_id": binding.chunk_set_id,
            "corpus_id": binding.corpus_id,
            "snapshot_id": binding.snapshot_id,
        }
        for key, expected in identity.items():
            if key in options and options[key] != expected:
                raise HybridRerankContextError(
                    "retrieval binding differs from snapshot"
                )
        options.update(identity)
        options.update(
            check_ready=False,
            document_ids=document_ids,
            source_name_by_document_id=source_names,
        )
        checkpoint = options.get("checkpoint")
        if checkpoint is not None:
            checkpoint("before_snapshot_retrieval")
        result = self.engine.execute("hybrid-rerank-context", query=query, **options)
        if checkpoint is not None:
            checkpoint("after_snapshot_retrieval")
        return result

    def answer(
        self,
        question: str | None = None,
        *,
        retrieval_question: str | None = None,
        answer_intent: str | None = None,
        checkpoint: CheckpointFn | None = None,
        remaining_seconds: RemainingSecondsFn | None = None,
        provider_submission_started: Callable[[], None] | None = None,
        recovery_provider_submission_started: Callable[[], None] | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: Callable[[GenerationAttemptEventV1], None] | None = None,
        document_ids: frozenset[str] | None = None,
        preferred_document_ids: frozenset[str] = frozenset(),
        extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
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
        if (
            self.assembler.settings.retrieval_quality.complementary_evidence_enabled
            and document_ids is None
        ):
            document_ids = frozenset(binding.source_name_by_document_id())
        execution = {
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
            "snapshot_id": binding.snapshot_id,
            "document_ids": document_ids,
            "extra_terminology_records": extra_terminology_records,
            "checkpoint": checkpoint,
            "remaining_seconds": remaining_seconds,
            "provider_submission_started": provider_submission_started,
            "recovery_provider_submission_started": (
                recovery_provider_submission_started
            ),
            "provider_correlation_id": provider_correlation_id,
            "product_v2": True,
        }
        if preferred_document_ids:
            execution["preferred_document_ids"] = preferred_document_ids
        if attempt_observer is not None:
            execution["attempt_observer"] = attempt_observer
        return self.orchestrator.run_grounded_query_core(
            **execution,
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
        self.engine.close()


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
    def settings(self) -> AppSettings:
        return self._entry.assembler.settings.model_copy(deep=True)

    @property
    def terminology_record_count(self) -> int:
        """Return the snapshot runtime's indexed terminology record count."""
        return self._entry.assembler.terminology_record_count

    def retrieve(
        self,
        query: str,
        *,
        document_ids: frozenset[str],
        checkpoint: CheckpointFn | None = None,
        observe_candidates: RetrievalObservationFn | None = None,
        computations: RetrievalComputations | None = None,
    ) -> HybridRerankContextResult:
        """Execute retrieval and assembly without generation or publication."""
        if not document_ids:
            raise HybridRerankContextError("retrieval scope must be nonempty")

        return self._entry.retrieve(
            query=query,
            document_ids=document_ids,
            checkpoint=checkpoint,
            observe_candidates=observe_candidates,
            computations=computations,
        )

    def answer(
        self,
        question: str | None = None,
        *,
        retrieval_question: str | None = None,
        answer_intent: str | None = None,
        checkpoint: CheckpointFn | None = None,
        remaining_seconds: RemainingSecondsFn | None = None,
        provider_submission_started: Callable[[], None] | None = None,
        recovery_provider_submission_started: Callable[[], None] | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: Callable[[GenerationAttemptEventV1], None] | None = None,
        document_ids: frozenset[str] | None = None,
        preferred_document_ids: frozenset[str] = frozenset(),
        extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
    ) -> GroundedAnswerResult:
        execution = {
            "retrieval_question": retrieval_question,
            "answer_intent": answer_intent,
            "checkpoint": checkpoint,
            "remaining_seconds": remaining_seconds,
            "provider_submission_started": provider_submission_started,
            "recovery_provider_submission_started": (
                recovery_provider_submission_started
            ),
            "provider_correlation_id": provider_correlation_id,
            "document_ids": document_ids,
            "extra_terminology_records": extra_terminology_records,
        }
        if preferred_document_ids:
            execution["preferred_document_ids"] = preferred_document_ids
        if attempt_observer is not None:
            execution["attempt_observer"] = attempt_observer
        return self._entry.answer(question, **execution)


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

    def acquire(
        self,
        binding: SnapshotQueryBinding,
        *,
        checkpoint: CheckpointFn | None = None,
    ) -> SnapshotQueryRuntimeHandle:
        """Return cached wiring for the snapshot, building once if needed.

        Structure-store / immutable backing validation occurs here and maps to
        ``snapshot_unavailable`` before product execution begins.
        """
        key = (binding.corpus_name, binding.snapshot_id)
        if checkpoint is not None:
            checkpoint("before_snapshot_runtime_acquire")
        with self._lock:
            if self._closed:
                raise AppError(ErrorCode.RUNTIME_NOT_READY)
            entry = self._entries.get(key)
            if entry is not None and not entry.closed:
                if entry.binding != binding:
                    raise AppError(
                        ErrorCode.SNAPSHOT_UNAVAILABLE,
                        details=SafeErrorDetails(
                            reason="cached_snapshot_binding_mismatch"
                        ),
                    )
                resources = self.resources_provider()
                if (
                    resources is None
                    or _resource_identity(resources) != entry.resource_ids
                    or entry.engine.settings != self.settings
                ):
                    raise AppError(
                        ErrorCode.RUNTIME_NOT_READY,
                        details=SafeErrorDetails(
                            reason="cached_retrieval_configuration_mismatch"
                        ),
                    )
            if entry is None or entry.closed:
                entry = self._build_entry(binding, checkpoint=checkpoint)
                self._entries[key] = entry
                self.build_counts[key] = self.build_counts.get(key, 0) + 1
            # Latest acquired snapshot for the corpus is the invalidation frontier.
            self._current_snapshot_by_corpus[binding.corpus_name] = binding.snapshot_id
            entry.ref_count += 1
            self._prune_idle_superseded(binding.corpus_name)
            handle = SnapshotQueryRuntimeHandle(entry)
        if checkpoint is not None:
            try:
                checkpoint("after_snapshot_runtime_acquire")
            except Exception:
                self.release(handle)
                raise
        return handle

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

    def _build_entry(
        self,
        binding: SnapshotQueryBinding,
        *,
        checkpoint: CheckpointFn | None = None,
    ) -> _SnapshotQueryRuntimeEntry:
        settings = self.settings.model_copy(deep=True)
        resources = self.resources_provider()
        if resources is None:
            raise AppError(ErrorCode.RUNTIME_NOT_READY)

        actual_query_contract = getattr(resources.embedder, "query_text_contract", None)
        if (
            actual_query_contract is not None
            and actual_query_contract != settings.dense.query_text.contract_version
        ):
            raise AppError(
                ErrorCode.RUNTIME_NOT_READY,
                details=SafeErrorDetails(reason="dense_query_contract_mismatch"),
            )

        try:
            store = load_structure_store_for_chunk_manifest(
                settings, binding.chunk_manifest_name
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

        terminology_index = None
        try:
            if settings.retrieval_quality.terminology_evidence_enabled:
                terminology_index = TerminologyAcquisitionIndex.from_snapshot(
                    settings,
                    snapshot_id=binding.snapshot_id,
                    corpus_id=binding.corpus_id,
                    chunk_set_id=binding.chunk_set_id,
                    corpus_manifest=binding.corpus_manifest,
                    store=store,
                    checkpoint=checkpoint,
                )
        except (TerminologyAcquisitionError, OSError, ValueError) as exc:
            raise AppError(
                ErrorCode.SNAPSHOT_UNAVAILABLE,
                details=SafeErrorDetails(
                    corpus=binding.corpus_name,
                    snapshot_id=binding.snapshot_id,
                    reason="terminology_index_unavailable",
                ),
            ) from exc
        engine = RetrievalEngine(
            settings,
            embedder=resources.embedder,
            qdrant=resources.qdrant,
            reranker=resources.reranker,
            store=store,
            terminology=terminology_index,
        )
        return _SnapshotQueryRuntimeEntry(
            binding=binding,
            engine=engine,
            generator=resources.generator_client,
            resource_ids=_resource_identity(resources),
        )

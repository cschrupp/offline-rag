"""Shared retrieval stages and admission for published and diagnostic callers."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, Literal

from offline_rag.app.errors import AppError
from offline_rag.app.publication import ProductPublicationRegistry
from offline_rag.chunking.persistence import chunk_state_path, load_chunk_state
from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import HybridRerankContextAssembler
from offline_rag.context.store import (
    ChunkStructureStore,
    ContextStructureError,
    load_structure_store_for_chunk_manifest,
    load_verified_structure_manifests,
)
from offline_rag.core.ids import dense_collection_name, dense_index_id, lexical_index_id
from offline_rag.dense.config_hash import (
    build_embedding_config_hash,
    build_index_config_hash,
)
from offline_rag.dense.persistence import (
    index_state_path,
    load_index_manifest,
    load_index_state,
)
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.dense.resolver import ChunkResolutionError, PinnedChildResolver
from offline_rag.dense.retrieve import DenseRetriever
from offline_rag.hybrid.retrieve import HybridRetriever, RetrievalObservationFn
from offline_rag.hybrid.terminology import TerminologyAcquisitionIndex
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.ingestion.persistence import corpus_state_path, load_corpus_state
from offline_rag.lexical.config_hash import build_lexical_config_hash
from offline_rag.lexical.persistence import (
    lexical_index_state_path,
    load_lexical_index_manifest,
    load_lexical_index_state,
)
from offline_rag.lexical.retrieve import LexicalRetriever
from offline_rag.rerank.retrieve import HybridRerankRetriever
from offline_rag.retrieval.computations import (
    RetrievalComputations,
    use_retrieval_computations,
)

RetrievalMode = Literal[
    "dense", "lexical", "hybrid", "hybrid-rerank", "hybrid-rerank-context"
]


class RetrievalAdmissionError(RuntimeError):
    """The requested diagnostic inputs cannot be pinned safely."""


class RetrievalEngine:
    """Own the shared stage graph, instantiating only the stages actually needed."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        embedder=None,
        qdrant=None,
        reranker=None,
        store: ChunkStructureStore | None = None,
        terminology: TerminologyAcquisitionIndex | None = None,
        child_resolver: PinnedChildResolver | None = None,
    ) -> None:
        self.settings = settings.model_copy(deep=True)
        self._embedder = embedder
        self._qdrant = qdrant
        self._scorer = reranker
        self._store = store
        self._terminology = terminology
        self._child_resolver = child_resolver
        self._closed = False

    @cached_property
    def dense(self) -> DenseRetriever:
        options = (
            {"child_resolver": self._child_resolver} if self._child_resolver else {}
        )
        return DenseRetriever(
            self.settings, embedder=self._embedder, backend=self._qdrant, **options
        )

    @cached_property
    def lexical(self) -> LexicalRetriever:
        return LexicalRetriever(self.settings, child_resolver=self._child_resolver)

    @cached_property
    def _hybrid(self) -> HybridRetriever:
        return HybridRetriever(self.settings, dense=self.dense, lexical=self.lexical)

    @cached_property
    def _rerank(self) -> HybridRerankRetriever:
        return HybridRerankRetriever(
            self.settings, hybrid=self._hybrid, reranker=self._scorer
        )

    @cached_property
    def assembler(self) -> HybridRerankContextAssembler:
        return HybridRerankContextAssembler(
            self.settings,
            retriever=self._rerank,
            store=self._store,
            terminology_index=self._terminology,
        )

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for name in ("dense", "lexical"):
            stage = self.__dict__.get(name)
            if stage is not None:
                stage.close()

    def execute(
        self,
        mode: RetrievalMode,
        *,
        query: str,
        observe_candidates: RetrievalObservationFn | None = None,
        computations: RetrievalComputations | None = None,
        **options: Any,
    ):
        """Dispatch a bound operation to the shared stages."""
        if self._closed:
            raise RetrievalAdmissionError("retrieval session is closed")
        if observe_candidates is not None:
            if mode in {"dense", "lexical"} or "capture_retrieval" in options:
                raise RetrievalAdmissionError(
                    "candidate observer requires a hybrid operation"
                )

            def observe(dense, lexical, fused) -> None:
                observe_candidates(
                    tuple(item.model_copy(deep=True) for item in dense),
                    tuple(item.model_copy(deep=True) for item in lexical),
                    tuple(item.model_copy(deep=True) for item in fused),
                )

            options["capture_retrieval"] = observe
        if computations is not None:
            computations.record(
                "retrieval_configuration",
                inputs={"query": query, "search_query": options.get("search_query")},
                profile={
                    "mode": mode,
                    "artifacts": {
                        name: options[name]
                        for name in (
                            "corpus_id",
                            "snapshot_id",
                            "chunk_set_id",
                            "index_id",
                            "dense_index_id",
                            "dense_collection_name",
                            "lexical_index_id",
                        )
                        if name in options
                    },
                    "document_scope": (
                        sorted(options["document_ids"])
                        if options.get("document_ids") is not None
                        else None
                    ),
                    "settings": self.settings.model_dump(
                        mode="json",
                        include={
                            "dense",
                            "lexical",
                            "fusion",
                            "reranker",
                            "context",
                            "retrieval_quality",
                        },
                    ),
                    "tokenizer": self.settings.chunking.tokenizer.model_dump(
                        mode="json"
                    ),
                },
            )
        with use_retrieval_computations(computations):
            if mode == "hybrid-rerank-context":
                result = self.assembler.assemble(query=query, **options)
                if computations is not None:
                    computations.record(
                        "context_assembly",
                        inputs=result.model_dump(mode="json"),
                        profile=result.effective_context_semantics,
                    )
                return result
            if mode == "hybrid-rerank":
                return self._rerank.retrieve(query=query, **options)
            if mode == "hybrid":
                return self._hybrid.retrieve(query=query, **options)
            if mode == "dense":
                return self.dense.retrieve(query=query, **options)
            if mode == "lexical":
                return self.lexical.retrieve(query=query, **options)
            raise RetrievalAdmissionError("unsupported retrieval mode")


@dataclass(frozen=True)
class DiagnosticBinding:
    corpus_name: str
    corpus_id: str
    chunk_set_id: str
    chunk_manifest_name: str
    sources: tuple[tuple[str, str], ...]
    dense_id: str | None
    collection: str | None
    lexical_id: str | None


def _pin_artifacts(
    settings: AppSettings,
    corpus_name: str,
    mode: RetrievalMode,
    registry: ProductPublicationRegistry,
) -> tuple[DiagnosticBinding, PinnedChildResolver]:
    name = validate_corpus_name(corpus_name)
    root = settings.paths.corpora
    corpus = load_corpus_state(corpus_state_path(root, name))
    chunk = load_chunk_state(chunk_state_path(root, name))
    manifest_name = Path(chunk.current_chunk_manifest).name
    manifest, sources = load_verified_structure_manifests(settings, manifest_name)
    identity = (manifest.corpus_id, manifest.chunk_set_id)
    if (
        corpus.corpus_name != name
        or chunk.corpus_name != name
        or identity != (corpus.current_corpus_id, chunk.current_chunk_set_id)
        or chunk.source_corpus_id != manifest.corpus_id
        or chunk.chunk_config_hash != manifest.chunk_config_hash
    ):
        raise RetrievalAdmissionError("current corpus and chunk pointers disagree")

    dense_id = collection = lexical_id = None
    if mode != "lexical":
        state = load_index_state(index_state_path(root, name))
        index_hash = build_index_config_hash(settings)
        index = load_index_manifest(
            settings.paths.index_manifests / Path(state.current_index_manifest).name
        )
        if (
            state.corpus_name != name
            or (state.source_corpus_id, state.source_chunk_set_id) != identity
            or (index.corpus_id, index.chunk_set_id) != identity
            or index.index_id != state.current_index_id
            or index.index_config_hash != state.index_config_hash
            or index.index_config_hash != index_hash
            or index.embedding_config_hash != build_embedding_config_hash(settings)
            or index.index_id
            != dense_index_id(
                manifest.chunk_set_id,
                index_hash,
                index_contract_version=index.index_contract_version,
            )
            or index.collection_name != dense_collection_name(index.index_id)
        ):
            raise RetrievalAdmissionError(
                "dense index is stale or its binding is invalid"
            )
        registry.verify_dense_backing(index)
        dense_id, collection = index.index_id, index.collection_name

    if mode != "dense":
        state = load_lexical_index_state(lexical_index_state_path(root, name))
        lexical_hash = build_lexical_config_hash(settings)
        index = load_lexical_index_manifest(
            settings.paths.lexical_index_manifests
            / Path(state.current_lexical_index_manifest).name
        )
        if (
            state.corpus_name != name
            or (state.source_corpus_id, state.source_chunk_set_id) != identity
            or (index.corpus_id, index.chunk_set_id) != identity
            or index.lexical_index_id != state.current_lexical_index_id
            or index.lexical_config_hash != state.lexical_config_hash
            or index.lexical_config_hash != lexical_hash
            or index.lexical_index_id
            != lexical_index_id(
                manifest.chunk_set_id,
                lexical_hash,
                backend_contract=index.backend_contract,
            )
        ):
            raise RetrievalAdmissionError(
                "lexical index is stale or its binding is invalid"
            )
        registry.verify_lexical_backing(index)
        lexical_id = index.lexical_index_id

    binding = DiagnosticBinding(
        name,
        *identity,
        manifest_name,
        tuple((entry.document_id, entry.source_name) for entry in sources.documents),
        dense_id,
        collection,
        lexical_id,
    )
    return binding, PinnedChildResolver.from_manifest(settings.paths.chunks, manifest)


@dataclass(frozen=True)
class DiagnosticRetrieval:
    """An admitted partial artifact operation. It has no answer entry point."""

    _engine: RetrievalEngine
    mode: RetrievalMode
    binding: DiagnosticBinding

    def retrieve(
        self,
        *,
        query: str,
        corpus_name: str | None = None,
        top_k: int | None = None,
        document_ids: frozenset[str] | None = None,
        checkpoint: Callable[[str], None] | None = None,
        observe_candidates: RetrievalObservationFn | None = None,
        computations: RetrievalComputations | None = None,
    ):
        binding = self.binding
        if corpus_name is not None and corpus_name != binding.corpus_name:
            raise RetrievalAdmissionError(
                "query corpus differs from diagnostic binding"
            )
        names = dict(binding.sources)
        scope = frozenset(names) if document_ids is None else frozenset(document_ids)
        if not scope or not scope <= names.keys():
            raise RetrievalAdmissionError("query scope differs from diagnostic binding")
        options: dict[str, Any] = {
            "corpus_name": binding.corpus_name,
            "chunk_set_id": binding.chunk_set_id,
            "document_ids": scope,
        }
        if self.mode == "dense":
            options.update(
                index_id=binding.dense_id, collection_name=binding.collection
            )
        elif self.mode == "lexical":
            options["index_id"] = binding.lexical_id
        else:
            options.update(
                dense_index_id=binding.dense_id,
                dense_collection_name=binding.collection,
                lexical_index_id=binding.lexical_id,
                corpus_id=binding.corpus_id,
            )
            if self.mode != "hybrid":
                options.update(
                    check_ready=False,
                    source_name_by_document_id=names,
                    checkpoint=checkpoint,
                )
        if self.mode == "hybrid-rerank-context":
            if top_k is not None:
                raise RetrievalAdmissionError(
                    "context depth is set by context.anchor_k"
                )
        elif top_k is not None:
            options["top_k"] = top_k
        if checkpoint is not None:
            checkpoint("before_diagnostic_retrieval")
        result = self._engine.execute(
            self.mode,
            query=query,
            observe_candidates=observe_candidates,
            computations=computations,
            **options,
        )
        if checkpoint is not None:
            checkpoint("after_diagnostic_retrieval")
        return result

    def assemble(self, *, query: str, corpus_name: str):
        """Context evaluator adapter for the admitted context mode."""
        if self.mode != "hybrid-rerank-context":
            raise RetrievalAdmissionError("diagnostic mode does not assemble context")
        return self.retrieve(query=query, corpus_name=corpus_name)


@contextmanager
def open_diagnostic_retrieval(
    settings: AppSettings,
    corpus_name: str,
    mode: RetrievalMode,
    *,
    qdrant: QdrantLocalBackend | None = None,
    embedder=None,
) -> Iterator[DiagnosticRetrieval]:
    """Resolve current selectors once. Never publish or mutate artifact identities."""
    if mode not in {
        "dense",
        "lexical",
        "hybrid",
        "hybrid-rerank",
        "hybrid-rerank-context",
    }:
        raise RetrievalAdmissionError("unsupported retrieval mode")
    settings = settings.model_copy(deep=True)
    actual_contract = getattr(embedder, "query_text_contract", None)
    if (
        actual_contract is not None
        and actual_contract != settings.dense.query_text.contract_version
    ):
        raise RetrievalAdmissionError(
            "embedder differs from the selected query contract"
        )
    quality = settings.retrieval_quality
    if mode == "hybrid-rerank-context" and (
        quality.complementary_evidence_enabled or quality.terminology_evidence_enabled
    ):
        raise RetrievalAdmissionError(
            "context acquisition strategies require a published snapshot"
        )

    owned_qdrant = qdrant is None
    engine = None
    try:
        try:
            if mode != "lexical" and qdrant is None:
                if not settings.paths.qdrant_storage.is_dir():
                    raise RetrievalAdmissionError("dense backing directory is missing")
                qdrant = QdrantLocalBackend(settings.paths.qdrant_storage)
            registry = ProductPublicationRegistry(settings, qdrant=qdrant)
            binding, resolver = _pin_artifacts(settings, corpus_name, mode, registry)
            store = (
                load_structure_store_for_chunk_manifest(
                    settings, binding.chunk_manifest_name
                )
                if mode == "hybrid-rerank-context"
                else None
            )
        except (
            AppError,
            ChunkResolutionError,
            ContextStructureError,
            OSError,
            ValueError,
        ) as exc:
            raise RetrievalAdmissionError(
                f"diagnostic prerequisites unavailable: {exc}"
            ) from exc
        engine = RetrievalEngine(
            settings,
            qdrant=qdrant,
            embedder=embedder,
            store=store,
            child_resolver=resolver,
        )
        yield DiagnosticRetrieval(engine, mode, binding)
    finally:
        if engine is not None:
            engine.close()
        if owned_qdrant and qdrant is not None:
            qdrant.close()

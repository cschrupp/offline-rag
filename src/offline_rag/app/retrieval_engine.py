"""Shared retrieval stages and admission for published and diagnostic callers."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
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
from offline_rag.core.ids import (
    canonical_config_hash,
    dense_collection_name,
    dense_index_id,
    lexical_index_id,
)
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
from offline_rag.dense.retrieve import (
    BACKEND_ORDER_TIE_POLICY,
    CHUNK_ID_TIE_POLICY,
    DenseRetriever,
    DenseTiePolicy,
)
from offline_rag.domain.indexing import (
    DenseCandidate,
    HybridCandidate,
    LexicalCandidate,
)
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
from offline_rag.retrieval.checkpoints import checkpoint as stage_checkpoint
from offline_rag.retrieval.checkpoints import retrieval_checkpoints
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
        dense_tie_policy: DenseTiePolicy = CHUNK_ID_TIE_POLICY,
    ) -> None:
        self._settings = settings.model_copy(deep=True)
        self._embedder = embedder
        self._qdrant = qdrant
        self._scorer = reranker
        self._store = store
        self._terminology = terminology
        self._child_resolver = child_resolver
        self._dense_tie_policy = dense_tie_policy
        self._closed = False

    @property
    def settings(self) -> AppSettings:
        """Expose a copy of the configuration admitted for this engine."""
        return self._settings.model_copy(deep=True)

    @cached_property
    def dense(self) -> DenseRetriever:
        options = (
            {"child_resolver": self._child_resolver} if self._child_resolver else {}
        )
        if self._dense_tie_policy != CHUNK_ID_TIE_POLICY:
            options["tie_policy"] = self._dense_tie_policy
        return DenseRetriever(
            self._settings, embedder=self._embedder, backend=self._qdrant, **options
        )

    @cached_property
    def lexical(self) -> LexicalRetriever:
        return LexicalRetriever(
            self._settings,
            child_resolver=self._child_resolver,
            allow_legacy_posting=self._dense_tie_policy == BACKEND_ORDER_TIE_POLICY,
        )

    @cached_property
    def _hybrid(self) -> HybridRetriever:
        return HybridRetriever(self._settings, dense=self.dense, lexical=self.lexical)

    @cached_property
    def _rerank(self) -> HybridRerankRetriever:
        return HybridRerankRetriever(
            self._settings, hybrid=self._hybrid, reranker=self._scorer
        )

    @cached_property
    def assembler(self) -> HybridRerankContextAssembler:
        return HybridRerankContextAssembler(
            self._settings,
            retriever=self._rerank,
            store=self._store,
            terminology_index=self._terminology,
        )

    def require_open(self) -> None:
        if self._closed:
            raise RetrievalAdmissionError("retrieval session is closed")

    def _fuse_admitted(
        self,
        dense: tuple[DenseCandidate, ...],
        lexical: tuple[LexicalCandidate, ...],
        *,
        limit: int,
    ) -> list[HybridCandidate]:
        self.require_open()
        if (
            self._settings.fusion.method != "rrf"
            or self._settings.fusion.contract_version != "rrf-v1"
        ):
            raise RetrievalAdmissionError("unsupported retained fusion contract")
        return self._hybrid.fuse_branches(dense, lexical, limit=limit)

    def _score_admitted(
        self, *, query: str, candidates: tuple[HybridCandidate, ...], limit: int
    ):
        self.require_open()
        if not self._settings.reranker.enabled:
            raise RetrievalAdmissionError("reranker is disabled")
        return self._rerank.score_retained(
            query=query, candidates=candidates, limit=limit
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
        self.require_open()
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
                    "dense_tie_policy": self._dense_tie_policy,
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
                    "settings": self._settings.model_dump(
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
                    "tokenizer": self._settings.chunking.tokenizer.model_dump(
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


@dataclass(frozen=True)
class ImmutableArtifactSelection:
    corpus_id: str
    chunk_set_id: str
    dense_id: str | None = None
    lexical_id: str | None = None


def _artifact_filename(value: str) -> str:
    if (
        not value
        or not value.isascii()
        or not all(character.isalnum() or character in "_-" for character in value)
    ):
        raise RetrievalAdmissionError("invalid immutable artifact identity")
    return f"{value}.json"


def _pin_artifacts(
    settings: AppSettings,
    corpus_name: str,
    mode: RetrievalMode,
    registry: ProductPublicationRegistry,
    selection: ImmutableArtifactSelection | None,
) -> tuple[DiagnosticBinding, PinnedChildResolver]:
    name = validate_corpus_name(corpus_name)
    root = settings.paths.corpora
    needs_dense = mode != "lexical"
    needs_lexical = mode != "dense"
    index_hash = build_index_config_hash(settings) if needs_dense else None
    lexical_hash = build_lexical_config_hash(settings) if needs_lexical else None
    if selection is None:
        corpus = load_corpus_state(corpus_state_path(root, name))
        chunk = load_chunk_state(chunk_state_path(root, name))
        if (
            corpus.corpus_name != name
            or chunk.corpus_name != name
            or chunk.source_corpus_id != corpus.current_corpus_id
            or Path(chunk.current_chunk_manifest).name
            != _artifact_filename(chunk.current_chunk_set_id)
        ):
            raise RetrievalAdmissionError("current corpus and chunk pointers disagree")
        identity = (corpus.current_corpus_id, chunk.current_chunk_set_id)
        dense_id = lexical_id = None
        if needs_dense:
            state = load_index_state(index_state_path(root, name))
            if (
                state.corpus_name != name
                or (state.source_corpus_id, state.source_chunk_set_id) != identity
                or state.index_config_hash != index_hash
                or Path(state.current_index_manifest).name
                != _artifact_filename(state.current_index_id)
            ):
                raise RetrievalAdmissionError("current dense selector is stale")
            dense_id = state.current_index_id
        if needs_lexical:
            state = load_lexical_index_state(lexical_index_state_path(root, name))
            if (
                state.corpus_name != name
                or (state.source_corpus_id, state.source_chunk_set_id) != identity
                or state.lexical_config_hash != lexical_hash
                or Path(state.current_lexical_index_manifest).name
                != _artifact_filename(state.current_lexical_index_id)
            ):
                raise RetrievalAdmissionError("current lexical selector is stale")
            lexical_id = state.current_lexical_index_id
        selection = ImmutableArtifactSelection(*identity, dense_id, lexical_id)
    stage_checkpoint("before_diagnostic_manifests")
    manifest_name = _artifact_filename(selection.chunk_set_id)
    manifest, sources = load_verified_structure_manifests(settings, manifest_name)
    identity = (manifest.corpus_id, manifest.chunk_set_id)
    if identity != (selection.corpus_id, selection.chunk_set_id):
        raise RetrievalAdmissionError("selected corpus and chunk manifests disagree")
    if needs_dense != (selection.dense_id is not None) or needs_lexical != (
        selection.lexical_id is not None
    ):
        raise RetrievalAdmissionError("selected indexes differ from the requested mode")

    dense_id = collection = lexical_id = None
    if selection.dense_id is not None:
        index = load_index_manifest(
            settings.paths.index_manifests / _artifact_filename(selection.dense_id)
        )
        if (
            (index.corpus_id, index.chunk_set_id) != identity
            or index.index_id != selection.dense_id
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
        stage_checkpoint("before_dense_backing_validation")
        registry.verify_dense_backing(index)
        stage_checkpoint("after_dense_backing_validation")
        dense_id, collection = index.index_id, index.collection_name

    if selection.lexical_id is not None:
        index = load_lexical_index_manifest(
            settings.paths.lexical_index_manifests
            / _artifact_filename(selection.lexical_id)
        )
        if (
            (index.corpus_id, index.chunk_set_id) != identity
            or index.lexical_index_id != selection.lexical_id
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
        stage_checkpoint("before_lexical_backing_validation")
        registry.verify_lexical_backing(index)
        stage_checkpoint("after_lexical_backing_validation")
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


@dataclass(frozen=True, slots=True)
class CandidateReceipt:
    """Immutable ordered bytes issued by one admitted diagnostic operation."""

    stage: Literal["dense", "lexical", "hybrid"]
    query: str
    identity: str
    _encoded: tuple[bytes, ...]

    def candidates(
        self,
    ) -> tuple[DenseCandidate | LexicalCandidate | HybridCandidate, ...]:
        model = {
            "dense": DenseCandidate,
            "lexical": LexicalCandidate,
            "hybrid": HybridCandidate,
        }[self.stage]
        return tuple(model.model_validate_json(item) for item in self._encoded)


@dataclass(frozen=True)
class DiagnosticRetrieval:
    """An admitted partial artifact operation. It has no answer entry point."""

    _engine: RetrievalEngine
    mode: RetrievalMode
    binding: DiagnosticBinding
    _issued: dict[str, CandidateReceipt] = field(
        default_factory=dict, init=False, repr=False
    )

    @property
    def settings(self) -> AppSettings:
        return self._engine.settings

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
        _allow_empty_terms: bool = False,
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
        # The historical full-corpus branch contract used unfiltered backend
        # queries. The pinned child resolver and result checks still enforce scope.
        backend_scope = (
            None
            if document_ids is None
            and self._engine._dense_tie_policy == BACKEND_ORDER_TIE_POLICY
            and self.mode in ("dense", "lexical")
            else scope
        )
        options: dict[str, Any] = {
            "corpus_name": binding.corpus_name,
            "chunk_set_id": binding.chunk_set_id,
            "document_ids": backend_scope,
        }
        if self.mode == "dense":
            options.update(
                index_id=binding.dense_id, collection_name=binding.collection
            )
        elif self.mode == "lexical":
            options["index_id"] = binding.lexical_id
            if _allow_empty_terms:
                options["allow_empty_terms"] = True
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
        with retrieval_checkpoints(checkpoint):
            result = self._engine.execute(
                self.mode,
                query=query,
                observe_candidates=observe_candidates,
                computations=computations,
                **options,
            )
        if self.mode in ("dense", "lexical") and any(
            candidate.document_id not in scope for candidate in result.candidates
        ):
            raise RetrievalAdmissionError("branch result exceeds admitted source scope")
        if checkpoint is not None:
            checkpoint("after_diagnostic_retrieval")
        return result

    def _issue(self, stage, query, candidates, depth) -> CandidateReceipt:
        scope = dict(self.binding.sources)
        ids = set()
        if len(candidates) > depth:
            raise RetrievalAdmissionError("candidate result exceeds admitted depth")
        for rank, child in enumerate(candidates, 1):
            if (
                child.rank != rank
                or child.chunk_id in ids
                or child.document_id not in scope
            ):
                raise RetrievalAdmissionError(
                    "candidate result violates admitted ordering or scope"
                )
            ids.add(child.chunk_id)
        encoded = tuple(child.model_dump_json().encode() for child in candidates)
        identity = canonical_config_hash(
            {
                "contract": "retained-retrieval-population-v1",
                "binding": asdict(self.binding),
                "stage": stage,
                "query": query,
                "depth": depth,
                "dense_tie_policy": self._engine._dense_tie_policy,
                "inputs": [item.decode() for item in encoded],
                "parents": (
                    [self._issued[key].identity for key in ("dense", "lexical")]
                    if stage == "hybrid"
                    else []
                ),
                "dense_encoding": self.settings.dense.query_text.contract_version,
                "fusion": self.settings.fusion.model_dump(mode="json")
                if stage == "hybrid"
                else None,
            }
        )
        receipt = CandidateReceipt(stage, query, identity, encoded)
        self._issued[stage] = receipt
        return receipt

    def retain_branch(
        self,
        stage: Literal["dense", "lexical"],
        *,
        query: str,
        depth: int,
        checkpoint: Callable[[str], None] | None = None,
    ) -> CandidateReceipt:
        """Acquire a canonical branch for the current retained-pool operation."""
        if self.mode != "hybrid-rerank" or stage not in ("dense", "lexical"):
            raise RetrievalAdmissionError(
                "retained branches require an admitted reranking operation"
            )
        if self._issued and (
            stage in self._issued
            or any(receipt.query != query for receipt in self._issued.values())
        ):
            self._issued.clear()
        result = replace(self, mode=stage).retrieve(
            query=query,
            top_k=depth,
            checkpoint=checkpoint,
            _allow_empty_terms=(stage == "lexical"),
        )
        expected_index = (
            self.binding.dense_id if stage == "dense" else self.binding.lexical_id
        )
        if (
            result.index_id != expected_index
            or result.query != query.strip()
            or result.metadata.get("chunk_set_id") != self.binding.chunk_set_id
        ):
            raise RetrievalAdmissionError(
                "branch result differs from admitted artifacts"
            )
        return self._issue(stage, query, result.candidates, depth)

    def _accept(self, stage: str, receipt: CandidateReceipt):
        self._engine.require_open()
        if self._issued.get(stage) is not receipt:
            raise RetrievalAdmissionError(
                "candidate receipt is foreign, stale or incompatible"
            )
        return receipt.candidates()

    def fuse_retained(
        self,
        dense: CandidateReceipt,
        lexical: CandidateReceipt,
        *,
        depth: int,
        checkpoint: Callable[[str], None] | None = None,
    ) -> CandidateReceipt:
        if self.mode != "hybrid-rerank" or not 1 <= depth <= 1000:
            raise RetrievalAdmissionError("invalid retained fusion operation")
        if dense.query != lexical.query:
            raise RetrievalAdmissionError("retained branches concern different queries")
        dense_children = self._accept("dense", dense)
        lexical_children = self._accept("lexical", lexical)
        if checkpoint is not None:
            checkpoint("before_retained_fusion")
        fused = self._engine._fuse_admitted(
            dense_children, lexical_children, limit=depth
        )
        if checkpoint is not None:
            checkpoint("after_retained_fusion")
        return self._issue("hybrid", dense.query, fused, depth)

    def rerank_retained(
        self,
        fused: CandidateReceipt,
        *,
        depth: int,
        checkpoint: Callable[[str], None] | None = None,
    ) -> list[tuple[HybridCandidate, float]]:
        candidates = self._accept("hybrid", fused)
        config = self._engine.settings.reranker
        if not 1 <= depth <= config.input_k or len(candidates) > config.input_k:
            raise RetrievalAdmissionError(
                "retained pool exceeds the admitted scoring limit"
            )
        if checkpoint is not None:
            checkpoint("before_retained_reranking")
        scores = self._engine._score_admitted(
            query=fused.query, candidates=candidates, limit=depth
        )
        if checkpoint is not None:
            checkpoint("after_retained_reranking")
        return scores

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
    reranker=None,
    selection: ImmutableArtifactSelection | None = None,
    dense_tie_policy: DenseTiePolicy = CHUNK_ID_TIE_POLICY,
    admission_checkpoint: Callable[[str], None] | None = None,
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
    if embedder is not None and mode != "lexical":
        expected = settings.indexing.embedding
        for attribute, expected_value in (
            ("model_id", expected.model_id),
            ("model_revision", expected.revision),
            ("dimension", expected.dimension),
            ("normalize", expected.normalize),
        ):
            if getattr(embedder, attribute, expected_value) != expected_value:
                raise RetrievalAdmissionError(
                    "embedder differs from the selected index representation"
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
        with retrieval_checkpoints(admission_checkpoint):
            stage_checkpoint("before_diagnostic_admission")
            try:
                if mode != "lexical" and qdrant is None:
                    if not settings.paths.qdrant_storage.is_dir():
                        raise RetrievalAdmissionError(
                            "dense backing directory is missing"
                        )
                    qdrant = QdrantLocalBackend(settings.paths.qdrant_storage)
                registry = ProductPublicationRegistry(settings, qdrant=qdrant)
                binding, resolver = _pin_artifacts(
                    settings, corpus_name, mode, registry, selection
                )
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
            stage_checkpoint("after_diagnostic_admission")
        engine = RetrievalEngine(
            settings,
            qdrant=qdrant,
            embedder=embedder,
            store=store,
            child_resolver=resolver,
            reranker=reranker,
            dense_tie_policy=dense_tie_policy,
        )
        yield DiagnosticRetrieval(engine, mode, binding)
    finally:
        if engine is not None:
            engine.close()
        if owned_qdrant and qdrant is not None:
            qdrant.close()

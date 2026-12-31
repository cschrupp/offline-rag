"""Dense retrieval service over the active Slice 3 index."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Literal

from offline_rag.chunking.persistence import chunk_state_path, load_chunk_state
from offline_rag.config.models import AppSettings
from offline_rag.core.ids import canonical_config_hash, dense_point_uuid
from offline_rag.dense.backend import DenseIndexBackend, DenseSearchHit
from offline_rag.dense.config_hash import (
    build_dense_retrieval_config_hash,
    build_embedding_config_hash,
    build_index_config_hash,
)
from offline_rag.dense.embedder import Embedder, make_embedder
from offline_rag.dense.persistence import (
    index_state_path,
    load_index_manifest,
    load_index_state,
)
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.dense.resolver import (
    ChunkResolutionError,
    PinnedChildResolver,
    resolve_child_chunk,
)
from offline_rag.dense.status import indexing_status_for_corpus
from offline_rag.domain.indexing import DenseCandidate, DenseRetrievalResult
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.ingestion.persistence import corpus_state_path, load_corpus_state
from offline_rag.retrieval.checkpoints import checkpoint
from offline_rag.retrieval.computations import current_retrieval_computations
from offline_rag.retrieval.scope import assert_document_scope

CHUNK_ID_TIE_POLICY = "score-desc-chunk-id-v1"
BACKEND_ORDER_TIE_POLICY = "backend-order-v1"
DenseTiePolicy = Literal["score-desc-chunk-id-v1", "backend-order-v1"]


class DenseRetrievalError(RuntimeError):
    def __init__(self, message: str, *, stage: str | None = None) -> None:
        super().__init__(message)
        self.stage = stage


class DenseRetriever:
    """Project-owned dense-only retrieval over an active current index."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        embedder: Embedder | None = None,
        backend: DenseIndexBackend | None = None,
        child_resolver: PinnedChildResolver | None = None,
        tie_policy: DenseTiePolicy = CHUNK_ID_TIE_POLICY,
    ) -> None:
        self.settings = settings
        if tie_policy not in (CHUNK_ID_TIE_POLICY, BACKEND_ORDER_TIE_POLICY):
            raise DenseRetrievalError("unsupported dense ordering policy")
        self._tie_policy = tie_policy
        self._resolve_child = child_resolver or resolve_child_chunk
        self._embedder = embedder
        self._owned_embedder = embedder is None
        self._backend = backend
        self._owned_backend = backend is None

    def close(self) -> None:
        if self._owned_embedder and self._embedder is not None:
            close = getattr(self._embedder, "close", None)
            if callable(close):
                close()
            self._embedder = None
        if self._owned_backend and self._backend is not None:
            close = getattr(self._backend, "close", None)
            if callable(close):
                close()
            self._backend = None

    def _require_current(self, corpus_name: str) -> tuple[str, str, str]:
        status = indexing_status_for_corpus(self.settings, corpus_name)
        if status == "CORPUS_NOT_INITIALIZED":
            raise DenseRetrievalError(
                f"corpus '{corpus_name}' is not initialized; run offline-rag ingest first"
            )
        if status == "CHUNKS_STALE":
            raise DenseRetrievalError(
                "Dense index cannot be searched: chunking is stale.\n"
                f"Run:\noffline-rag chunk --corpus {corpus_name}"
            )
        if status == "NOT_INDEXED":
            raise DenseRetrievalError(
                "Dense index is not initialized.\n"
                f"Run:\noffline-rag index --corpus {corpus_name}"
            )
        if status in {"INDEX_STALE", "INDEX_CONFIG_STALE"}:
            index_state = load_index_state(
                index_state_path(self.settings.paths.corpora, corpus_name)
            )
            chunk_state = load_chunk_state(
                chunk_state_path(self.settings.paths.corpora, corpus_name)
            )
            raise DenseRetrievalError(
                "Dense index is stale.\n"
                f"Active chunk set:  {chunk_state.current_chunk_set_id}\n"
                f"Indexed chunk set: {index_state.source_chunk_set_id}\n"
                f"Status: {status}\n"
                f"Run:\noffline-rag index --corpus {corpus_name}"
            )
        if status != "CURRENT":
            raise DenseRetrievalError(
                f"Dense index is not searchable (status={status})"
            )

        index_state = load_index_state(
            index_state_path(self.settings.paths.corpora, corpus_name)
        )
        manifest = load_index_manifest(
            self.settings.paths.index_manifests
            / Path(index_state.current_index_manifest).name
        )
        return (
            index_state.current_index_id,
            manifest.collection_name,
            index_state.source_chunk_set_id,
        )

    def retrieve(
        self,
        *,
        query: str,
        corpus_name: str = "default",
        top_k: int | None = None,
        index_id: str | None = None,
        collection_name: str | None = None,
        chunk_set_id: str | None = None,
        document_ids: frozenset[str] | None = None,
        request_query_vectors: dict[str, list[float]] | None = None,
    ) -> DenseRetrievalResult:
        if not query or not query.strip():
            raise DenseRetrievalError("query must be non-empty")
        name = validate_corpus_name(corpus_name)
        k = int(top_k if top_k is not None else self.settings.dense.top_k)
        if k < 1:
            raise DenseRetrievalError("top_k must be >= 1")
        if k > 1000:
            raise DenseRetrievalError("top_k exceeds safety limit (1000)")

        if (
            index_id is not None
            and collection_name is not None
            and chunk_set_id is not None
        ):
            resolved_index_id = index_id
            resolved_collection_name = collection_name
            resolved_chunk_set_id = chunk_set_id
        elif index_id is None and collection_name is None and chunk_set_id is None:
            corpus_path = corpus_state_path(self.settings.paths.corpora, name)
            if not corpus_path.exists():
                raise DenseRetrievalError(f"corpus '{name}' is not initialized")
            load_corpus_state(corpus_path)
            resolved_index_id, resolved_collection_name, resolved_chunk_set_id = (
                self._require_current(name)
            )
        else:
            raise DenseRetrievalError(
                "index_id, collection_name, and chunk_set_id must all be provided "
                "together or all omitted"
            )

        if self._backend is None:
            try:
                self._backend = QdrantLocalBackend(self.settings.paths.qdrant_storage)
            except Exception as exc:
                raise DenseRetrievalError(
                    "dense storage could not be opened", stage="vector_search"
                ) from exc

        # Live dense execution boundary: preserve DenseRetrievalError stage for
        # raw embedder/backend faults while keeping original exception as cause.
        embed_started = time.perf_counter()
        checkpoint("before_query_embedding")
        stage = "query_embedding"
        try:
            effective_query = query.strip()
            if (
                request_query_vectors is not None
                and effective_query in request_query_vectors
            ):
                query_vector = request_query_vectors[effective_query]
            else:
                if self._embedder is None:
                    stage = "embedding_runtime_initialization"
                    self._embedder = make_embedder(self.settings)
                    stage = "query_embedding"
                embedder = self._embedder
                computations = current_retrieval_computations()
                describe_query = getattr(embedder, "describe_query_computation", None)
                if computations is None:
                    query_vector = embedder.embed_query(effective_query)
                else:
                    inputs, profile = (
                        describe_query(effective_query)
                        if callable(describe_query)
                        else (None, None)
                    )
                    query_vector = computations.compute(
                        "query_embedding",
                        embedder,
                        inputs=inputs,
                        profile=profile,
                        work=lambda: embedder.embed_query(effective_query),
                    )
                if request_query_vectors is not None:
                    request_query_vectors[effective_query] = query_vector
            embed_ms = int((time.perf_counter() - embed_started) * 1000)
        except DenseRetrievalError:
            raise
        except Exception as exc:
            raise DenseRetrievalError(
                "dense query execution failed", stage=stage
            ) from exc
        checkpoint("after_query_embedding")
        checkpoint("before_vector_search")
        try:
            search_started = time.perf_counter()
            hits = self._backend.search(
                resolved_collection_name,
                query_vector=query_vector,
                top_k=k,
                document_ids=document_ids,
            )
            search_ms = int((time.perf_counter() - search_started) * 1000)
        except DenseRetrievalError:
            raise
        except Exception as exc:
            raise DenseRetrievalError(
                "dense query execution failed", stage="vector_search"
            ) from exc
        checkpoint("after_vector_search")
        if self._tie_policy == CHUNK_ID_TIE_POLICY:
            hits = sorted(
                hits,
                key=lambda hit: (-hit.score, str(hit.payload.get("chunk_id") or "")),
            )
        candidates = []
        for rank, hit in enumerate(hits, start=1):
            checkpoint("before_dense_candidate")
            try:
                candidates.append(self._hit_to_candidate(hit, rank=rank))
            except DenseRetrievalError as exc:
                raise DenseRetrievalError(str(exc), stage="candidate_identity") from exc
        assert_document_scope(
            candidates,
            document_ids,
            error_cls=DenseRetrievalError,
            stage="dense",
        )
        retrieval_hash = build_dense_retrieval_config_hash(self.settings)
        if self._tie_policy != CHUNK_ID_TIE_POLICY:
            retrieval_hash = canonical_config_hash(
                {
                    "dense_retrieval_configuration": retrieval_hash,
                    "tie_policy": self._tie_policy,
                }
            )
        return DenseRetrievalResult(
            query=query.strip(),
            index_id=resolved_index_id,
            top_k=k,
            candidates=candidates,
            metadata={
                "chunk_set_id": resolved_chunk_set_id,
                "collection_name": resolved_collection_name,
                "embedding_config_hash": build_embedding_config_hash(self.settings),
                "index_config_hash": build_index_config_hash(self.settings),
                "dense_tie_policy": self._tie_policy,
                "query_text_strategy": self.settings.dense.query_text.strategy,
                "query_text_contract": self.settings.dense.query_text.contract_version,
                "dense_retrieval_config_hash": retrieval_hash,
                "latency_ms": {
                    "query_embedding": embed_ms,
                    "vector_search": search_ms,
                    "total": embed_ms + search_ms,
                },
            },
        )

    def _hit_to_candidate(self, hit: DenseSearchHit, *, rank: int) -> DenseCandidate:
        payload = hit.payload
        chunk_id = str(payload.get("chunk_id") or "")
        chunk_artifact_id = str(payload.get("chunk_artifact_id") or "")
        if not chunk_id or not chunk_artifact_id:
            raise DenseRetrievalError("search hit missing chunk identity payload")
        try:
            chunk = self._resolve_child(
                self.settings.paths.chunks,
                chunk_artifact_id=chunk_artifact_id,
                chunk_id=chunk_id,
            )
        except ChunkResolutionError as exc:
            raise DenseRetrievalError(str(exc)) from exc
        expected_point = dense_point_uuid(chunk_id)
        if hit.point_id != expected_point:
            raise DenseRetrievalError(
                f"point ID mismatch for {chunk_id}: {hit.point_id} != {expected_point}"
            )
        return DenseCandidate(
            rank=rank,
            score=float(hit.score),
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            parent_chunk_id=chunk.parent_chunk_id,
            previous_chunk_id=chunk.previous_chunk_id,
            next_chunk_id=chunk.next_chunk_id,
            text=chunk.text,
            section_path=list(chunk.section_path),
            page_start=chunk.page_start,
            page_end=chunk.page_end,
            line_start=chunk.line_start,
            line_end=chunk.line_end,
            token_count=chunk.token_count,
            point_id=hit.point_id,
            embedding_id=str(payload.get("embedding_id") or "") or None,
            chunk_artifact_id=chunk_artifact_id,
        )

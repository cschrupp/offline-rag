"""Historical six-arm retrieval for candidate-pooling-v1."""

from __future__ import annotations

from contextlib import ExitStack
from typing import TYPE_CHECKING, Protocol

from offline_rag.config.models import AppSettings
from offline_rag.dense.embedder import EmbedderError
from offline_rag.dense.embedding_runtime import QualifiedEmbeddingRuntimeError
from offline_rag.dense.failure import CudaMemoryExhaustedError
from offline_rag.dense.onnx_embedder import OnnxEmbedderError
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.dense.retrieve import BACKEND_ORDER_TIE_POLICY, DenseRetrievalError
from offline_rag.gold_authoring.contracts import (
    POOLING_DEPTHS,
    RETRIEVER_DENSE_ARM_H_V1,
    RETRIEVER_DENSE_MODEL_QUERY_PROMPT_V1,
    RETRIEVER_DENSE_PLAIN_V1,
    RETRIEVER_HYBRID_RERANK_V1,
    RETRIEVER_HYBRID_RRF_V1,
    RETRIEVER_LEXICAL_PLAIN_V1,
)
from offline_rag.gold_authoring.pool_contract import (
    settings_arm_h,
    settings_query_prompt,
)
from offline_rag.gold_authoring.pool_preflight import ResolvedPoolingArtifacts
from offline_rag.gold_authoring.pooling_models import (
    PoolExceptionCategory,
    PoolFailureReason,
    PoolFailureStage,
    RetrievalHit,
)
from offline_rag.rerank.protocol import Reranker

if TYPE_CHECKING:
    from offline_rag.app.retrieval_engine import DiagnosticRetrieval


class ArmExecutionError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        reason: PoolFailureReason,
        retriever: str | None = None,
        stage: PoolFailureStage = PoolFailureStage.RETRIEVER_EXECUTION,
        exception_category: PoolExceptionCategory | None = None,
    ) -> None:
        super().__init__(message)
        self.reason = reason
        self.retriever = retriever
        self.stage = stage
        self.exception_category = exception_category


def _safe_exception_category(exc: BaseException) -> PoolExceptionCategory:
    """Map internal errors to bounded diagnostic categories, never raw text."""
    pending = [exc]
    seen: set[int] = set()
    while pending:
        current = pending.pop()
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, CudaMemoryExhaustedError):
            return PoolExceptionCategory.CUDA_MEMORY_EXHAUSTED
        if isinstance(
            current,
            (EmbedderError, OnnxEmbedderError, QualifiedEmbeddingRuntimeError),
        ):
            return PoolExceptionCategory.EMBEDDING_ERROR
        if isinstance(current, FileNotFoundError):
            return PoolExceptionCategory.ARTIFACT_MISSING
        if isinstance(current, (ValueError, TypeError)):
            return PoolExceptionCategory.INVALID_INPUT
        if isinstance(current, OSError):
            return PoolExceptionCategory.STORAGE_ERROR
        if current.__cause__ is not None:
            pending.append(current.__cause__)
        if current.__context__ is not None:
            pending.append(current.__context__)
    return PoolExceptionCategory.UNEXPECTED_ERROR


class PoolArmExecutor(Protocol):
    def execute_all(
        self,
        *,
        query: str,
        artifacts: ResolvedPoolingArtifacts,
    ) -> dict[str, list[RetrievalHit]]:
        """Return hits keyed by retriever id (1-based ranks)."""


class CanonicalPoolArmExecutor:
    """Run the frozen six-arm policy using the canonical retrieval stages."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        reranker: Reranker | None = None,
        qdrant: QdrantLocalBackend | None = None,
    ) -> None:
        self._settings = settings.model_copy(deep=True)
        self._reranker = reranker
        self._qdrant = qdrant
        self._owns_qdrant = qdrant is None
        self._bindings: tuple[str, ...] | None = None
        self._sessions: dict[str, DiagnosticRetrieval] = {}
        self._admitted = ExitStack()

    def close(self) -> None:
        self._admitted.close()
        self._sessions.clear()
        self._bindings = None
        if self._owns_qdrant and self._qdrant is not None:
            self._qdrant.close()
            self._qdrant = None

    def execute_all(
        self,
        *,
        query: str,
        artifacts: ResolvedPoolingArtifacts,
    ) -> dict[str, list[RetrievalHit]]:
        from offline_rag.app.retrieval_engine import (
            ImmutableArtifactSelection,
            RetrievalAdmissionError,
            open_diagnostic_retrieval,
        )

        depths = POOLING_DEPTHS
        settings = self._settings
        if self._qdrant is None:
            try:
                self._qdrant = QdrantLocalBackend(settings.paths.qdrant_storage)
            except Exception as exc:
                raise ArmExecutionError(
                    "dense vector storage could not be opened",
                    reason=PoolFailureReason.DENSE_BASELINE_FAILED,
                    retriever=RETRIEVER_DENSE_PLAIN_V1,
                    stage=PoolFailureStage.VECTOR_SEARCH,
                    exception_category=_safe_exception_category(exc),
                ) from exc

        bindings = (
            artifacts.corpus_name,
            artifacts.corpus_id,
            artifacts.chunk_set_id,
            artifacts.dense_baseline_index_id,
            artifacts.dense_arm_h_index_id,
            artifacts.lexical_index_id,
        )
        if self._bindings != bindings:
            self._admitted.close()
            self._sessions.clear()
            self._bindings = bindings

        def selection(dense_id, lexical_id=None):
            return ImmutableArtifactSelection(
                artifacts.corpus_id, artifacts.chunk_set_id, dense_id, lexical_id
            )

        def admit(arm, config, mode, selected):
            if arm not in self._sessions:
                self._sessions[arm] = self._admitted.enter_context(
                    open_diagnostic_retrieval(
                        config,
                        artifacts.corpus_name,
                        mode,
                        qdrant=self._qdrant,
                        reranker=self._reranker,
                        selection=selected,
                        dense_tie_policy=BACKEND_ORDER_TIE_POLICY,
                    )
                )
            return self._sessions[arm]

        results: dict[str, list[RetrievalHit]] = {}

        def record(arm, ranked):
            results[arm] = [
                RetrievalHit(
                    retriever=arm, chunk_id=candidate.chunk_id, rank=rank, score=score
                )
                for rank, (candidate, score) in enumerate(ranked, 1)
            ]

        def record_candidates(arm, candidates):
            record(
                arm, ((candidate, float(candidate.score)) for candidate in candidates)
            )

        def execute(arm, reason, stage, work):
            try:
                return work()
            except Exception as exc:
                category = _safe_exception_category(exc)
                if isinstance(exc, DenseRetrievalError) and exc.stage is not None:
                    stage = PoolFailureStage(exc.stage)
                    if stage == PoolFailureStage.CANDIDATE_IDENTITY:
                        reason = PoolFailureReason.CANDIDATE_IDENTITY_INVALID
                        category = PoolExceptionCategory.INVALID_CANDIDATE
                elif isinstance(exc, RetrievalAdmissionError):
                    stage = PoolFailureStage.INDEX_PREFLIGHT
                raise ArmExecutionError(
                    "candidate pooling arm failed",
                    reason=reason,
                    retriever=arm,
                    stage=stage,
                    exception_category=category,
                ) from exc

        pooled_settings = settings.model_copy(deep=True)
        pooled_settings.reranker.input_k = depths[RETRIEVER_HYBRID_RRF_V1]
        pooled_settings.reranker.output_k = depths[RETRIEVER_HYBRID_RERANK_V1]

        baseline = execute(
            RETRIEVER_DENSE_PLAIN_V1,
            PoolFailureReason.DENSE_BASELINE_FAILED,
            PoolFailureStage.INDEX_PREFLIGHT,
            lambda: admit(
                RETRIEVER_DENSE_PLAIN_V1,
                pooled_settings,
                "hybrid-rerank",
                selection(
                    artifacts.dense_baseline_index_id, artifacts.lexical_index_id
                ),
            ),
        )
        lexical = execute(
            RETRIEVER_LEXICAL_PLAIN_V1,
            PoolFailureReason.LEXICAL_RETRIEVAL_FAILED,
            PoolFailureStage.RETRIEVER_EXECUTION,
            lambda: baseline.retain_branch(
                "lexical",
                query=query,
                depth=depths[RETRIEVER_LEXICAL_PLAIN_V1],
            ),
        )
        record_candidates(RETRIEVER_LEXICAL_PLAIN_V1, lexical.candidates())
        dense = execute(
            RETRIEVER_DENSE_PLAIN_V1,
            PoolFailureReason.DENSE_BASELINE_FAILED,
            PoolFailureStage.RETRIEVER_EXECUTION,
            lambda: baseline.retain_branch(
                "dense",
                query=query,
                depth=depths[RETRIEVER_DENSE_PLAIN_V1],
            ),
        )
        record_candidates(RETRIEVER_DENSE_PLAIN_V1, dense.candidates())

        def dense_arm(arm, config, index_id, depth):
            operation = admit(arm, config, "dense", selection(index_id))
            return operation.retrieve(query=query, top_k=depth).candidates

        for arm, configure, index_id, reason in (
            (
                RETRIEVER_DENSE_MODEL_QUERY_PROMPT_V1,
                settings_query_prompt,
                artifacts.dense_baseline_index_id,
                PoolFailureReason.DENSE_QUERY_PROMPT_FAILED,
            ),
            (
                RETRIEVER_DENSE_ARM_H_V1,
                settings_arm_h,
                artifacts.dense_arm_h_index_id,
                PoolFailureReason.DENSE_ARM_H_FAILED,
            ),
        ):
            hits = execute(
                arm,
                reason,
                PoolFailureStage.RETRIEVER_EXECUTION,
                lambda arm=arm, configure=configure, index_id=index_id: dense_arm(
                    arm, configure(settings), index_id, depths[arm]
                ),
            )
            record_candidates(arm, hits)
        fused = execute(
            RETRIEVER_HYBRID_RRF_V1,
            PoolFailureReason.HYBRID_RRF_FAILED,
            PoolFailureStage.HYBRID_FUSION,
            lambda: baseline.fuse_retained(
                dense, lexical, depth=depths[RETRIEVER_HYBRID_RRF_V1]
            ),
        )
        record_candidates(RETRIEVER_HYBRID_RRF_V1, fused.candidates())
        scores = execute(
            RETRIEVER_HYBRID_RERANK_V1,
            PoolFailureReason.HYBRID_RERANK_FAILED,
            PoolFailureStage.RERANK,
            lambda: baseline.rerank_retained(
                fused, depth=depths[RETRIEVER_HYBRID_RERANK_V1]
            ),
        )
        record(RETRIEVER_HYBRID_RERANK_V1, scores)
        return results

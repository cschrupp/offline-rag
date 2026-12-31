"""Synthetic immutable Gold arms and retained-stage qualification."""

from dataclasses import replace

import pytest
from tests.unit.app.test_retrieval_engine_diagnostics import _fixture

from offline_rag.app.retrieval_engine import (
    ImmutableArtifactSelection,
    RetrievalAdmissionError,
    open_diagnostic_retrieval,
)
from offline_rag.chunking.persistence import chunk_state_path, load_chunk_state
from offline_rag.dense.backend import DenseSearchHit
from offline_rag.dense.embedder import FakeEmbedder
from offline_rag.dense.pipeline import run_indexing
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.dense.retrieve import BACKEND_ORDER_TIE_POLICY
from offline_rag.gold_authoring.contracts import (
    RETRIEVER_DENSE_ARM_H_V1,
    RETRIEVER_DENSE_MODEL_QUERY_PROMPT_V1,
    RETRIEVER_DENSE_PLAIN_V1,
    RETRIEVER_HYBRID_RERANK_V1,
    RETRIEVER_HYBRID_RRF_V1,
    RETRIEVER_LEXICAL_PLAIN_V1,
)
from offline_rag.gold_authoring.pool_arms import (
    ArmExecutionError,
    CanonicalPoolArmExecutor,
)
from offline_rag.gold_authoring.pool_contract import settings_arm_h
from offline_rag.gold_authoring.pool_preflight import (
    preflight_pooling_artifacts_for_ids,
)
from offline_rag.gold_authoring.pooling_models import (
    PoolExceptionCategory,
    PoolFailureStage,
)
from offline_rag.lexical.pipeline import run_lexical_indexing
from offline_rag.rerank.fake import FakeReranker


def synthetic_artifacts(tmp_path):
    settings = _fixture(tmp_path)
    settings.reranker.implementation = "fake"
    for config in (settings, settings_arm_h(settings)):
        assert (
            run_indexing(
                settings=config, corpus_name="eng", embedder=FakeEmbedder()
            ).status.value
            == "success"
        )
    assert (
        run_lexical_indexing(settings=settings, corpus_name="eng").status.value
        == "success"
    )
    chunk = load_chunk_state(chunk_state_path(settings.paths.corpora, "eng"))
    artifacts = preflight_pooling_artifacts_for_ids(
        settings,
        corpus_name="eng",
        corpus_id=chunk.source_corpus_id,
        chunk_set_id=chunk.current_chunk_set_id,
    )
    assert artifacts.dense_baseline_index_id != artifacts.dense_arm_h_index_id
    return settings, artifacts


class TiedBackend(QdrantLocalBackend):
    def __init__(self, path):
        super().__init__(path)
        self.searches = []

    def search(self, collection_name, *, query_vector, top_k, document_ids=None):
        self.searches.append((collection_name, top_k))
        hits = super().search(
            collection_name,
            query_vector=query_vector,
            top_k=top_k,
            document_ids=document_ids,
        )
        return [
            DenseSearchHit(hit.point_id, 0.5, hit.payload)
            for hit in sorted(
                hits, key=lambda hit: hit.payload["chunk_id"], reverse=True
            )
        ]


class RecordingScorer(FakeReranker):
    def score_pairs(self, pairs):
        self.pairs = tuple(pairs)
        return super().score_pairs(pairs)


def test_gold_arms_route_through_pinned_stages(tmp_path, monkeypatch):
    settings, arts = synthetic_artifacts(tmp_path)
    seen = []

    def test_embedder(config):
        seen.append(config.dense.query_text.contract_version)
        return FakeEmbedder()

    monkeypatch.setattr("offline_rag.dense.retrieve.make_embedder", test_embedder)
    backend = TiedBackend(settings.paths.qdrant_storage)
    scorer = RecordingScorer()
    executor = CanonicalPoolArmExecutor(settings, qdrant=backend, reranker=scorer)
    try:
        result = executor.execute_all(query="Beta pressure", artifacts=arts)
        assert [depth for _, depth in backend.searches] == [50, 50, 50]
        assert backend.searches[0][0] == backend.searches[1][0]
        assert backend.searches[0][0] != backend.searches[2][0]
        assert seen == [
            "raw-query-v1",
            "model-query-prompt-v1",
            "model-query-prompt-v1",
        ]
        dense = [hit.chunk_id for hit in result[RETRIEVER_DENSE_PLAIN_V1]]
        assert len(dense) == 2 and dense == sorted(dense, reverse=True)
        assert [
            hit.chunk_id for hit in result[RETRIEVER_DENSE_MODEL_QUERY_PROMPT_V1]
        ] == dense
        assert [hit.chunk_id for hit in result[RETRIEVER_DENSE_ARM_H_V1]] == dense
        assert len(result[RETRIEVER_LEXICAL_PLAIN_V1]) == 1
        fused = result[RETRIEVER_HYBRID_RRF_V1]
        assert [pair.chunk_id for pair in scorer.pairs] == [
            hit.chunk_id for hit in fused
        ]
        assert all(pair.query_text == "Beta pressure" for pair in scorer.pairs)
        expected = sorted(
            zip(
                (pair.chunk_id for pair in scorer.pairs),
                FakeReranker().score_pairs(scorer.pairs),
                strict=True,
            ),
            key=lambda pair: (-pair[1], pair[0]),
        )
        assert [
            (hit.chunk_id, hit.score) for hit in result[RETRIEVER_HYBRID_RERANK_V1]
        ] == expected
        with open_diagnostic_retrieval(
            settings,
            "eng",
            "dense",
            qdrant=backend,
            selection=ImmutableArtifactSelection(
                arts.corpus_id, arts.chunk_set_id, arts.dense_baseline_index_id
            ),
        ) as default_order:
            assert [
                hit.chunk_id
                for hit in default_order.retrieve(query="Beta pressure").candidates
            ] == sorted(dense)
    finally:
        executor.close()
        backend.close()


def test_retained_receipts_reject_foreign_forged_and_stale_inputs(tmp_path):
    settings, arts = synthetic_artifacts(tmp_path)
    select = ImmutableArtifactSelection(
        arts.corpus_id,
        arts.chunk_set_id,
        arts.dense_baseline_index_id,
        arts.lexical_index_id,
    )
    backend = TiedBackend(settings.paths.qdrant_storage)
    try:
        with open_diagnostic_retrieval(
            settings,
            "eng",
            "hybrid-rerank",
            qdrant=backend,
            selection=select,
            dense_tie_policy=BACKEND_ORDER_TIE_POLICY,
        ) as operation:
            lexical = operation.retain_branch("lexical", query="pressure", depth=50)
            dense = operation.retain_branch("dense", query="pressure", depth=50)
            with pytest.raises(RetrievalAdmissionError, match="foreign"):
                operation.fuse_retained(replace(dense), lexical, depth=50)
            pool = operation.fuse_retained(dense, lexical, depth=50)
            with pytest.raises(RetrievalAdmissionError, match="incompatible"):
                operation.rerank_retained(dense, depth=20)
            assert operation.rerank_retained(pool, depth=20)
            assert len(backend.searches) == 1
            operation.retain_branch("lexical", query="another question", depth=50)
            with pytest.raises(RetrievalAdmissionError, match="stale"):
                operation.rerank_retained(pool, depth=20)
        with pytest.raises(RetrievalAdmissionError, match="closed"):
            operation.rerank_retained(pool, depth=20)
    finally:
        backend.close()


def test_diagnostic_checkpoint_propagates_while_hybrid_is_running(tmp_path):
    settings, arts = synthetic_artifacts(tmp_path)
    select = ImmutableArtifactSelection(
        arts.corpus_id,
        arts.chunk_set_id,
        arts.dense_baseline_index_id,
        arts.lexical_index_id,
    )
    marker = TimeoutError("synthetic deadline")
    seen = []

    def stop(stage):
        seen.append(stage)
        if stage == "before_lexical_search":
            raise marker

    with (
        open_diagnostic_retrieval(
            settings, "eng", "hybrid", selection=select
        ) as operation,
        pytest.raises(TimeoutError) as captured,
    ):
        operation.retrieve(query="pressure", checkpoint=stop)
    assert captured.value is marker
    assert "after_vector_search" in seen
    assert "before_hybrid_fusion" not in seen


def test_pool_dense_initialization_error_keeps_legacy_category(tmp_path, monkeypatch):
    settings, arts = synthetic_artifacts(tmp_path)

    def fail(_config):
        raise OSError("synthetic initialization failure")

    monkeypatch.setattr("offline_rag.dense.retrieve.make_embedder", fail)
    executor = CanonicalPoolArmExecutor(settings)
    try:
        with pytest.raises(ArmExecutionError) as captured:
            executor.execute_all(query="pressure", artifacts=arts)
        error = captured.value
        assert error.retriever == RETRIEVER_DENSE_PLAIN_V1
        assert error.stage == PoolFailureStage.EMBEDDING_RUNTIME_INITIALIZATION
        assert error.exception_category == PoolExceptionCategory.STORAGE_ERROR
    finally:
        executor.close()


def test_admitted_settings_are_defensive_copies(tmp_path):
    settings, arts = synthetic_artifacts(tmp_path)
    selection = ImmutableArtifactSelection(
        arts.corpus_id, arts.chunk_set_id, arts.dense_baseline_index_id
    )
    with open_diagnostic_retrieval(
        settings, "eng", "dense", selection=selection
    ) as operation:
        initial = operation.retrieve(query="pressure", top_k=1)
        view = operation.settings
        settings.dense.query_text = settings_arm_h(settings).dense.query_text
        view.indexing.embedding.dimension = 1
        assert operation.settings.indexing.embedding.dimension == 8
        assert operation.settings.dense.query_text.contract_version == "raw-query-v1"
        assert (
            operation.retrieve(query="pressure", top_k=1).candidates
            == initial.candidates
        )

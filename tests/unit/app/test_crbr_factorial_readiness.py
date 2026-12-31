"""Exercise all strategy cells on a synthetic bound corpus with deterministic adapters."""

from types import SimpleNamespace

from tests.unit.app.test_slice16d_b3_conversation import (
    _conversation_client,
    _seed_workspace,
)

from offline_rag.app.query_binding import build_snapshot_query_binding
from offline_rag.app.query_runtime import QueryRuntimeCache
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.dense.embedder import FakeEmbedder
from offline_rag.evaluation.crbr_factorial import factorial_settings
from offline_rag.retrieval.computations import RetrievalComputations


class _FakePromptEmbedder(FakeEmbedder):
    """Fixture for the registered-prompt alternative, with an explicit witness."""

    def __init__(self):
        super().__init__(dimension=8)
        self.query_text_contract = "model-query-prompt-v1"

    def describe_query_computation(self, text):
        return {
            "model_input": "Find relevant evidence: " + text,
            "encoding": self.query_text_contract,
        }, {
            "adapter": "fake-prompt-fixture-v1",
            "dimension": self.dimension,
            "device": "test",
            "normalize": self.normalize,
        }

    def embed_query(self, text):
        return super().embed_query("Find relevant evidence: " + text)


def test_all_factorial_cells_share_the_snapshot_runtime(tmp_path):
    with _conversation_client(tmp_path) as (client, runtime, captures, generator):
        runtime.settings.context = runtime.settings.context.model_copy(
            update={"strategy": "child-only", "anchor_k": 5, "max_context_tokens": 6000}
        )
        workspace, _, _, _ = _seed_workspace(
            client, key="canonical-factorial", alpha_text="NPHI is neutron porosity."
        )
        record = WorkspaceStore(runtime.settings).get(workspace)
        snapshot = runtime.publication.resolve_snapshot(
            record.backing_corpus_name, record.current_snapshot_id
        )
        binding = build_snapshot_query_binding(runtime.settings, snapshot)
        raw = runtime.resources.embedder
        prompted = _FakePromptEmbedder()
        scope = frozenset(binding.source_name_by_document_id())
        observed = []
        computations = RetrievalComputations(max_entries=64, observe=observed.append)
        baseline_generator_count = len(captures["generator_requests"])
        cells = {}
        embedding_ids = {}
        for q, t, settings in factorial_settings(runtime.settings):
            embedder = raw if settings.dense.query_text.strategy == "raw" else prompted
            resources = SimpleNamespace(
                embedder=embedder,
                qdrant=runtime.resources.qdrant,
                reranker=runtime.resources.reranker,
                generator_client=generator,
            )
            cache = QueryRuntimeCache(settings, lambda resources=resources: resources)
            handle = cache.acquire(binding)
            start = len(observed)
            try:
                outcome = handle.retrieve(
                    "What does NPHI measure?",
                    document_ids=scope,
                    computations=computations,
                )
            finally:
                cache.release(handle)
                cache.close()
            assert outcome.evidence_units
            assert outcome.context_token_count <= 6000
            assert all(unit.document_id in scope for unit in outcome.evidence_units)
            assert ("complementary_evidence" in outcome.metadata) == (t in {"T1", "T3"})
            assert ("terminology_evidence" in outcome.metadata) == (t in {"T2", "T3"})
            embedding = next(
                item for item in observed[start:] if item.stage == "query_embedding"
            )
            embedding_ids[q] = embedding.identity
            cells[q, t] = outcome
        assert len(cells) == 16
        assert embedding_ids["Q0"] == embedding_ids["Q2"]
        assert embedding_ids["Q1"] == embedding_ids["Q3"]
        assert embedding_ids["Q0"] != embedding_ids["Q1"]
        assert any(item.reused for item in observed if item.stage == "query_embedding")
        assert any(item.reused for item in observed if item.stage == "reranker_scores")
        assert len(captures["generator_requests"]) == baseline_generator_count


def test_computation_reuse_checks_order_profile_and_adapter():
    observed = []
    run = RetrievalComputations(max_entries=8, observe=observed.append)
    adapter = object()
    calls = []

    def work():
        calls.append(1)
        return [1.0, 2.0]

    for scorer, pairs, profile in [
        (adapter, ["a", "b"], {"device": "cpu"}),
        (adapter, ["a", "b"], {"device": "cpu"}),
        (adapter, ["b", "a"], {"device": "cpu"}),
        (adapter, ["a", "b"], {"device": "cuda"}),
        (object(), ["a", "b"], {"device": "cpu"}),
        (adapter, ["a", "b"], None),
    ]:
        result = run.compute(
            "reranker_scores", scorer, inputs=pairs, profile=profile, work=work
        )
        assert result == [1.0, 2.0]
        result.clear()
    assert len(calls) == 5
    assert [item.reused for item in observed] == [
        False,
        True,
        False,
        False,
        False,
        False,
    ]
    assert observed[-1].identity is None


def test_snapshot_cache_rejects_a_changed_execution_configuration(tmp_path):
    import pytest

    from offline_rag.app.errors import AppError

    with _conversation_client(tmp_path) as (client, runtime, _, _):
        workspace, _, _, _ = _seed_workspace(client, key="canonical-cache-identity")
        record = WorkspaceStore(runtime.settings).get(workspace)
        snapshot = runtime.publication.resolve_snapshot(
            record.backing_corpus_name, record.current_snapshot_id
        )
        binding = build_snapshot_query_binding(runtime.settings, snapshot)
        settings = runtime.settings.model_copy(deep=True)
        cache = QueryRuntimeCache(settings, lambda: runtime.resources)
        handle = cache.acquire(binding)
        try:
            settings.fusion.rrf_k += 1
            with pytest.raises(AppError) as captured:
                cache.acquire(binding)
            assert (
                captured.value.details["reason"]
                == "cached_retrieval_configuration_mismatch"
            )
        finally:
            cache.release(handle)
            cache.close()

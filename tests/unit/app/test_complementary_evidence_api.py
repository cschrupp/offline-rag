from pathlib import Path

import pytest
from pydantic import ValidationError
from tests.unit.app.test_slice16d_b3_conversation import (
    ALPHA_SCOPE_MARKER,
    _conversation_client,
    _seed_workspace,
)

from offline_rag.config.models import AppSettings
from offline_rag.dense.embedder import FakeEmbedder


def test_c3_requires_child_only_and_preserves_default_identity():
    settings = AppSettings()
    assert not settings.retrieval_quality.complementary_evidence_enabled
    assert (
        "complementary_evidence_enabled"
        not in settings.to_canonical_dict()["retrieval_quality"]
    )
    with pytest.raises(ValidationError, match="requires child-only context"):
        AppSettings(retrieval_quality={"complementary_evidence_enabled": True})


@pytest.mark.parametrize("enabled", [False, True])
def test_c3_workspace_routes_share_bound_policy(tmp_path: Path, monkeypatch, enabled):
    with _conversation_client(tmp_path) as (client, runtime, captures, _generator):
        runtime.settings.context = runtime.settings.context.model_copy(
            update={
                "strategy": "child-only",
                "anchor_k": 5,
                "max_context_tokens": 6000,
            }
        )
        runtime.settings.retrieval_quality.complementary_evidence_enabled = enabled
        workspace_id, alpha_id, _beta_id, alpha_doc = _seed_workspace(
            client, key=f"c3-{enabled}"
        )
        queries = []
        original_embed = FakeEmbedder.embed_query

        def record_embed(self, query):
            queries.append(query)
            return original_embed(self, query)

        monkeypatch.setattr(FakeEmbedder, "embed_query", record_embed)
        for route in ["query", "conversation/turn"]:
            dense_before = len(captures["dense_docs"])
            query_before = len(queries)
            generation_before = len(captures["generator_requests"])
            response = client.post(
                f"/v1/workspaces/{workspace_id}/{route}",
                json={
                    "question": f"What mentions {ALPHA_SCOPE_MARKER}?",
                    "source_ids": [alpha_id],
                },
            )
            assert response.status_code == 200, response.text
            result = response.json()
            trace_id = result.get("query_trace_id") or result["trace_id"]
            route_response = client.get(
                f"/v1/workspaces/{workspace_id}/diagnostics/{trace_id}"
            )
            assert route_response.status_code == 200, route_response.text
            attempts = route_response.json()["attempts"]
            assert len(attempts) == 1
            treatment = attempts[0].get("complementary_evidence")
            assert len(queries) - query_before == 1
            assert len(captures["dense_docs"]) - dense_before == (2 if enabled else 1)
            assert all(
                docs == {alpha_doc} for docs in captures["dense_docs"][dense_before:]
            )
            assert len(captures["generator_requests"]) - generation_before == 1
            if enabled:
                assert treatment["source_document_ids"] == [alpha_doc]
                assert treatment["nominations"]
                assert all(
                    row["outcome"] == "direct_overlap"
                    for row in treatment["nominations"]
                )
                assert treatment["direct_tokens"] == treatment["total_tokens"]
                assert (
                    treatment["direct_chunk_ids"] == attempts[0]["reranker_survivors"]
                )
            else:
                assert treatment is None


@pytest.mark.parametrize("fault", ["source_scope", "snapshot", "deadline"])
def test_c3_rejects_invalid_local_execution_before_generation(
    tmp_path, monkeypatch, fault
):
    from offline_rag.app.errors import AppError, ErrorCode
    from offline_rag.app.operations import OperationHandle
    from offline_rag.hybrid.retrieve import HybridRetriever

    with _conversation_client(tmp_path) as (client, runtime, captures, _generator):
        runtime.settings.context = runtime.settings.context.model_copy(
            update={"strategy": "child-only", "anchor_k": 5, "max_context_tokens": 6000}
        )
        runtime.settings.retrieval_quality.complementary_evidence_enabled = True
        workspace_id, alpha_id, _beta_id, _alpha_doc = _seed_workspace(
            client, key=f"c3-fault-{fault}"
        )
        original_retrieve = HybridRetriever.retrieve
        original_checkpoint = OperationHandle.checkpoint

        def retrieve(self, **kwargs):
            result = original_retrieve(self, **kwargs)
            if "capture_retrieval" not in kwargs:
                if fault == "source_scope":
                    result.candidates[0].document_id = "out_of_scope"
                elif fault == "snapshot":
                    result.metadata["chunk_set_id"] = "foreign_chunk_set"
            return result

        def check(self, where=""):
            if fault == "deadline" and where == "before_source_local_retrieval":
                raise AppError(ErrorCode.REQUEST_TIMEOUT)
            return original_checkpoint(self, where)

        monkeypatch.setattr(HybridRetriever, "retrieve", retrieve)
        monkeypatch.setattr(OperationHandle, "checkpoint", check)
        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": f"What mentions {ALPHA_SCOPE_MARKER}?",
                "source_ids": [alpha_id],
            },
        )
        assert response.status_code >= 400, response.text
        if fault == "deadline":
            assert "request_timeout" in response.text
        assert not captures["generator_requests"]


def test_c3_corpus_query_honors_deadline_without_retrieval_observer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from offline_rag.app.operations import OperationHandle
    from offline_rag.app.workspace.models import backing_corpus_name_for

    with _conversation_client(tmp_path) as (client, runtime, captures, _generator):
        runtime.settings.context = runtime.settings.context.model_copy(
            update={"strategy": "child-only", "anchor_k": 5, "max_context_tokens": 6000}
        )
        runtime.settings.retrieval_quality.complementary_evidence_enabled = True
        workspace_id, *_ = _seed_workspace(client, key="c3-corpus-deadline")
        original_checkpoint = OperationHandle.checkpoint

        def expire_before_local_search(self: OperationHandle, where: str = "") -> None:
            if where == "before_source_local_retrieval":
                self.deadline_mono = 0.0
            original_checkpoint(self, where)

        monkeypatch.setattr(OperationHandle, "checkpoint", expire_before_local_search)
        response = client.post(
            "/v1/query",
            json={
                "corpus": backing_corpus_name_for(workspace_id),
                "question": f"What mentions {ALPHA_SCOPE_MARKER}?",
            },
        )

        assert response.json().get("error", {}).get("code") == "request_timeout", (
            response.text
        )
        assert len(captures["dense_docs"]) == 1
        assert not captures["generator_requests"]

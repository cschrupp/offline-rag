from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from tests.unit.app.test_slice16d_b3_conversation import (
    ALPHA_SCOPE_MARKER,
    _conversation_client,
    _seed_workspace,
)

from offline_rag.app.errors import AppError, ErrorCode
from offline_rag.app.query import _workspace_native_terminology_records
from offline_rag.app.query_binding import build_snapshot_query_binding
from offline_rag.app.workspace.inspection_companion import InspectionCompanionStore
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.config.models import AppSettings
from offline_rag.dense.embedder import FakeEmbedder
from offline_rag.hybrid.terminology import TerminologyEvidenceRecord


def test_c3_requires_child_only_and_preserves_default_identity():
    settings = AppSettings()
    assert not settings.retrieval_quality.complementary_evidence_enabled
    assert (
        "complementary_evidence_enabled"
        not in settings.to_canonical_dict()["retrieval_quality"]
    )
    with pytest.raises(ValidationError, match="requires child-only context"):
        AppSettings(retrieval_quality={"complementary_evidence_enabled": True})


def test_terminology_requires_bounded_child_only_context_and_is_disabled_by_default():
    settings = AppSettings()
    assert not settings.retrieval_quality.terminology_evidence_enabled
    assert (
        "terminology_evidence_enabled"
        not in settings.to_canonical_dict()["retrieval_quality"]
    )
    with pytest.raises(
        ValidationError, match="terminology evidence requires child-only context"
    ):
        AppSettings(retrieval_quality={"terminology_evidence_enabled": True})


def test_terminology_uses_snapshot_bound_canonical_assembly_without_generation(
    tmp_path: Path,
):
    with _conversation_client(tmp_path) as (client, runtime, captures, _generator):
        runtime.settings.context = runtime.settings.context.model_copy(
            update={
                "strategy": "child-only",
                "anchor_k": 5,
                "max_context_tokens": 6000,
            }
        )
        runtime.settings.retrieval_quality.terminology_evidence_enabled = True
        workspace_id, alpha_id, _beta_id, alpha_doc = _seed_workspace(
            client,
            key="terminology-canonical-assembly",
            alpha_text="NPHI is neutron porosity.",
        )
        generation_count_before = len(captures["generator_requests"])
        record = WorkspaceStore(runtime.settings).get(workspace_id)
        snapshot = runtime.publication.resolve_snapshot(
            record.backing_corpus_name, record.current_snapshot_id
        )
        binding = build_snapshot_query_binding(runtime.settings, snapshot)
        handle = runtime.query_runtimes.acquire(binding)
        try:
            assert handle.terminology_record_count >= 1
            result = handle.retrieve(
                "What does NPHI mean?",
                document_ids=frozenset({alpha_doc}),
            )
        finally:
            runtime.query_runtimes.release(handle)

        assert result.metadata["terminology_evidence"]["policy"] == (
            "terminology-complement-interleave-v1"
        )
        assert result.metadata["terminology_evidence"]["nominations"]
        assert all(unit.document_id == alpha_doc for unit in result.evidence_units)
        assert len(captures["generator_requests"]) == generation_count_before
        assert (
            runtime.settings.retrieval_quality.complementary_evidence_enabled is False
        )
        assert alpha_id


def test_workspace_native_terminology_uses_only_verified_selected_sources(
    tmp_path: Path, monkeypatch
):
    with _conversation_client(tmp_path) as (_client, runtime, _captures, _generator):
        runtime.settings.retrieval_quality.terminology_evidence_enabled = True
        source = SimpleNamespace(
            source_id="source_alpha",
            version=3,
            document_id="doc_alpha",
            content_hash="a" * 64,
            active=True,
            display_name="Alpha manual.pdf",
        )
        stale_source = SimpleNamespace(
            source_id="source_stale",
            version=2,
            document_id="doc_alpha",
            content_hash="a" * 64,
            active=True,
            display_name="Alpha manual.pdf",
        )
        companion_source = SimpleNamespace(
            workspace_source_id="source_alpha",
            source_version=3,
            source=SimpleNamespace(
                document_id="doc_alpha",
                source_sha256="a" * 64,
                parsed_artifact_id="parsed_alpha",
                parsed_sha256="b" * 64,
            ),
            native_structure_sidecar_id="docstruct_" + "b" * 64,
            native_structure_sidecar_sha256="c" * 64,
        )
        unselected_companion_source = SimpleNamespace(
            **{
                **companion_source.__dict__,
                "workspace_source_id": "source_beta",
                "source": SimpleNamespace(
                    document_id="doc_beta",
                    source_sha256="d" * 64,
                    parsed_artifact_id="parsed_beta",
                    parsed_sha256="e" * 64,
                ),
            }
        )
        companion = SimpleNamespace(
            sources=[companion_source, unselected_companion_source]
        )
        monkeypatch.setattr(
            InspectionCompanionStore,
            "load",
            lambda *_args, **_kwargs: (companion, "e" * 64),
        )
        inspected_sources = []
        requested_capacities = []

        def record_projected_capacity(*_args, **kwargs):
            requested_capacities.append(kwargs["max_records"])
            return (expected_record,)

        def load_inspection(_settings, *, source_id, **_kwargs):
            inspected_sources.append(source_id)
            return SimpleNamespace(
                terminology=SimpleNamespace(
                    native_structure_status="available",
                    source_binding=SimpleNamespace(
                        workspace_id="workspace_alpha",
                        snapshot_id="snap_alpha",
                        source_id=source_id,
                        source_version=3,
                        source=SimpleNamespace(
                            document_id="doc_alpha",
                            source_sha256="a" * 64,
                            parsed_artifact_id="parsed_alpha",
                            parsed_sha256="b" * 64,
                        ),
                        native_structure_sidecar_id="docstruct_" + "b" * 64,
                        native_structure_sidecar_sha256="c" * 64,
                    ),
                )
            )

        expected_record = TerminologyEvidenceRecord(
            record_id="record_alpha",
            document_id="doc_alpha",
            source_name="Alpha manual.pdf",
            source_content_hash="a" * 64,
            parsed_artifact_id="parsed_alpha",
            source_block_id="block_alpha",
            page_number=4,
            section_path=("Curves",),
            observed_identifier="NPHI",
            search_values=("NPHI", "neutron porosity"),
            record_kind="native_dictionary_candidate",
            support_state="parser_observed_candidate",
            snapshot_id="snap_alpha",
            native_structure_sidecar_id="docstruct_" + "b" * 64,
            native_structure_sidecar_sha256="c" * 64,
            workspace_source_id="source_alpha",
            source_version=3,
        )
        monkeypatch.setattr(
            "offline_rag.app.query.load_source_inspection", load_inspection
        )
        monkeypatch.setattr(
            "offline_rag.app.query.records_from_native_projection",
            record_projected_capacity,
        )
        workspace_record = SimpleNamespace(
            workspace_id="workspace_alpha",
            current_snapshot_id="snap_alpha",
            inspection_companion_id="inspcomp_" + "f" * 64,
            sources=[source, stale_source],
        )

        result = _workspace_native_terminology_records(
            runtime,
            record=workspace_record,
            document_ids=frozenset({"doc_alpha"}),
            control=None,
            native_record_capacity=7,
        )

        assert result == (expected_record,)
        assert requested_capacities == [7]
        assert inspected_sources == ["source_alpha"]

        companion_source.source_version = 4
        inspected_sources.clear()
        with pytest.raises(AppError) as exc_info:
            _workspace_native_terminology_records(
                runtime,
                record=workspace_record,
                document_ids=frozenset({"doc_alpha"}),
                control=None,
                native_record_capacity=7,
            )
        assert exc_info.value.code == ErrorCode.SNAPSHOT_UNAVAILABLE
        assert inspected_sources == []


def test_workspace_native_capacity_subtracts_snapshot_bound_records(
    tmp_path: Path, monkeypatch
):
    from offline_rag.app.query import run_workspace_query
    from offline_rag.hybrid.terminology import TERMINOLOGY_RECORD_SCAN_LIMIT

    with _conversation_client(tmp_path) as (client, runtime, _captures, _generator):
        runtime.settings.context = runtime.settings.context.model_copy(
            update={"strategy": "child-only", "anchor_k": 5}
        )
        runtime.settings.retrieval_quality.terminology_evidence_enabled = True
        workspace_id, alpha_id, _beta_id, _alpha_doc = _seed_workspace(
            client,
            key="terminology-combined-workspace-capacity",
            alpha_text="NPHI is neutron porosity.",
        )
        workspace_record = WorkspaceStore(runtime.settings).get(workspace_id)
        snapshot = runtime.publication.resolve_snapshot(
            workspace_record.backing_corpus_name,
            workspace_record.current_snapshot_id,
        )
        binding = build_snapshot_query_binding(runtime.settings, snapshot)
        handle = runtime.query_runtimes.acquire(binding)
        try:
            base_record_count = handle.terminology_record_count
        finally:
            runtime.query_runtimes.release(handle)
        assert base_record_count > 0

        capacities = []

        def capture_capacity(*_args, **kwargs):
            capacities.append(kwargs["native_record_capacity"])
            return ()

        monkeypatch.setattr(
            "offline_rag.app.query._workspace_native_terminology_records",
            capture_capacity,
        )

        result = run_workspace_query(
            runtime,
            workspace_id=workspace_id,
            question="What does NPHI mean?",
            source_ids=[alpha_id],
        )

        assert result.status in {"answered", "insufficient_evidence", "model_abstain"}
        assert capacities == [TERMINOLOGY_RECORD_SCAN_LIMIT - base_record_count]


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


def test_snapshot_retrieval_observer_scope_and_checkpoint(tmp_path: Path):
    from offline_rag.context.assemble import HybridRerankContextError

    with _conversation_client(tmp_path) as (client, runtime, captures, _generator):
        workspace_id, _, _, alpha_doc = _seed_workspace(
            client, key="retrieval-observer"
        )
        record = WorkspaceStore(runtime.settings).get(workspace_id)
        snapshot = runtime.publication.resolve_snapshot(
            record.backing_corpus_name, record.current_snapshot_id
        )
        binding = build_snapshot_query_binding(runtime.settings, snapshot)
        handle = runtime.query_runtimes.acquire(binding)
        scope = frozenset({alpha_doc})
        question = "What does the selected source say?"
        branches = []
        stages = []

        def observe(dense, lexical, fused):
            branches.append((dense, lexical, fused))
            for candidate in fused:
                candidate.text = "changed in observer"

        def cancel(stage):
            if stage == "before_hybrid_retrieval":
                raise InterruptedError("requested cancellation")

        generation_count = len(captures["generator_requests"])
        try:
            before = handle.retrieve(question, document_ids=scope)
            original_anchors = handle.settings.context.anchor_k
            changed = handle.settings
            changed.context.anchor_k = original_anchors + 1
            assert handle.settings.context.anchor_k == original_anchors
            observed = handle.retrieve(
                question,
                document_ids=scope,
                checkpoint=stages.append,
                observe_candidates=observe,
            )
            assert observed.evidence_units == before.evidence_units
            assert observed.assembled_text == before.assembled_text
            assert branches and branches[0][2]
            assert "before_hybrid_retrieval" in stages
            assert stages[-1] == "after_snapshot_retrieval"
            with pytest.raises(HybridRerankContextError, match="outside the snapshot"):
                handle.retrieve(question, document_ids=frozenset({"foreign"}))
            with pytest.raises(InterruptedError, match="requested cancellation"):
                handle.retrieve(question, document_ids=scope, checkpoint=cancel)
            assert len(captures["generator_requests"]) == generation_count
        finally:
            runtime.query_runtimes.release(handle)

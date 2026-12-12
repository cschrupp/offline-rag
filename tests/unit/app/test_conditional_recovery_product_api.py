"""Product-path qualification for conditional retrieval recovery."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from tests.unit.app.test_slice16d_b3_conversation import (
    _conversation_client,
    _seed_workspace,
)

from offline_rag.app.conversation.traces import ConversationTraceStore
from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.operations import OperationHandle
from offline_rag.app.traces import ProductTraceStore
from offline_rag.app.workspace.memory import WorkspaceMemory
from offline_rag.app.workspace.semantic_catalog import CatalogMetadataBuildResult
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.generation.openai_compatible import OpenAICompatibleGeneratorError
from offline_rag.recovery.rewrite_contracts import RecoveryRewriteError


class _QualifiedRewriteStub:
    def __init__(self, *, query: str = "retrieval terminology expansion") -> None:
        self.query = query
        self.calls: list[tuple[str, float, dict[str, Any]]] = []
        self.closed = False

    def rewrite_bound_query(
        self,
        question: str,
        remaining_seconds: float,
        *,
        attempt_id: str,
        **catalog_arguments,
    ) -> str:
        self.calls.append((question, remaining_seconds, catalog_arguments))
        return self.query

    def close(self) -> None:
        self.closed = True


def _enable_experimental_recovery(runtime, strategy: str) -> None:
    runtime.settings.retrieval_recovery.enabled = True
    runtime.settings.retrieval_recovery.experimental_strategy = strategy


def _answer_response(prompt: str, *, abstain: bool) -> str:
    handles = list(dict.fromkeys(re.findall(r"\[EVIDENCE (E[1-9][0-9]*)\]", prompt)))
    if abstain:
        return json.dumps(
            {
                "abstain": True,
                "blocks": [],
                "abstention_reason": "insufficient_support",
            }
        )
    if not handles:
        return json.dumps(
            {
                "abstain": True,
                "blocks": [],
                "abstention_reason": "insufficient_support",
            }
        )
    return json.dumps(
        {
            "abstain": False,
            "blocks": [
                {
                    "text": "The selected source supports the recovered answer.",
                    "evidence_handles": [handles[0]],
                }
            ],
            "abstention_reason": None,
        }
    )


@pytest.mark.parametrize("strategy", ["r1", "r2"])
def test_conversation_api_recovers_once_on_pinned_selected_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, strategy: str
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, captures, generator):
        _enable_experimental_recovery(runtime, strategy)
        workspace_id, alpha_id, _beta_id, alpha_document = _seed_workspace(
            client, key=f"conditional-{strategy}"
        )
        workspace_store = WorkspaceStore(runtime.settings)
        admitted_workspace = workspace_store.get(workspace_id)
        admitted_snapshot_id = admitted_workspace.current_snapshot_id
        assert admitted_snapshot_id is not None
        rewrite = _QualifiedRewriteStub()
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewrite,
        )
        generation_calls = 0

        def respond(request):
            nonlocal generation_calls
            captures["generator_requests"].append(request)
            text = "\n".join(message.content for message in request.messages)
            if "conversation-context resolver" in text:
                return json.dumps({"retrieval_question": "", "context_used": False})
            generation_calls += 1
            if generation_calls == 1:
                # Simulate a concurrent workspace publication after the
                # admitted request has captured its immutable snapshot.
                workspace_store.save(
                    admitted_workspace.model_copy(
                        update={
                            "revision": admitted_workspace.revision + 1,
                            "current_snapshot_id": "snap_concurrent_publication",
                        }
                    )
                )
            return _answer_response(text, abstain=generation_calls == 1)

        generator._response_fn = respond  # type: ignore[attr-defined]
        generator.generate_with_timeout = (  # type: ignore[attr-defined]
            lambda request, *, timeout_seconds: generator.generate(request)
        )
        assembler_calls: list[dict[str, Any]] = []
        original_assemble = runtime.query_runtimes._build_entry

        def observe_assembler(binding):
            entry = original_assemble(binding)
            original = entry.assembler.assemble

            def assemble(**kwargs):
                assembler_calls.append(dict(kwargs))
                return original(**kwargs)

            entry.assembler.assemble = assemble
            return entry

        monkeypatch.setattr(runtime.query_runtimes, "_build_entry", observe_assembler)
        captures["generator_requests"].clear()
        capture_calls: list[str] = []
        original_capture = WorkspaceMemory.capture

        def capture(memory, **kwargs):
            capture_calls.append(str(kwargs.get("event_id")))
            return original_capture(memory, **kwargs)

        monkeypatch.setattr(WorkspaceMemory, "capture", capture)

        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say about this topic?",
                "source_ids": [alpha_id],
            },
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "answered"
        assert body["snapshot_id"] == admitted_snapshot_id
        assert (
            workspace_store.get(workspace_id).current_snapshot_id
            == "snap_concurrent_publication"
        )
        assert body["conditional_recovery"]["trigger"] == (
            "validated-insufficient-support-v1"
        )
        assert body["conditional_recovery"]["retrieval_attempts"] == 1
        assert body["conditional_recovery"]["additional_generation_submissions"] == 1
        assert "one additional search" in body["recovery_notice"]
        assert generation_calls == 2
        assert len(rewrite.calls) == 1
        assert rewrite.calls[0][0] == body["question"]
        assert rewrite.closed
        assert len(assembler_calls) == 2
        assert all(
            call["document_ids"] == frozenset({alpha_document})
            for call in assembler_calls
        )
        for key in (
            "dense_index_id",
            "dense_collection_name",
            "lexical_index_id",
            "chunk_set_id",
            "corpus_id",
        ):
            assert assembler_calls[0][key] == assembler_calls[1][key]
        assert assembler_calls[1]["search_query"] == rewrite.query
        assert assembler_calls[1]["query"] == body["question"]
        if strategy == "r1":
            assert assembler_calls[1]["original_pool"] == ()
        else:
            assert assembler_calls[1]["original_pool"]

        assert len(capture_calls) == 1
        assert capture_calls[0] == body["conversation_trace_id"]
        query_records = list(runtime.settings.paths.traces.glob("trace_*.json"))
        conversation_records = list(
            (runtime.settings.paths.traces / "conversation").glob("trace_*.json")
        )
        assert len(query_records) == 1
        assert len(conversation_records) == 1
        query_trace = ProductTraceStore(runtime.settings).get(body["query_trace_id"])
        conversation_trace = ConversationTraceStore(runtime.settings).get(
            body["conversation_trace_id"]
        )
        assert query_trace is not None and query_trace.status == "answered"
        assert query_trace.execution.generator_invoked is True
        assert query_trace.execution.attempt_count == 2
        assert query_trace.execution.provider_correlation_id == query_trace.trace_id
        assert (
            conversation_trace is not None and conversation_trace.status == "answered"
        )
        assert conversation_trace.query_trace_id == body["query_trace_id"]


@pytest.mark.parametrize("outcome", ["success", "failure", "skip", "cancel"])
def test_catalog_aware_recovery_durably_records_metadata_for_all_outcomes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, _captures, generator):
        _enable_experimental_recovery(runtime, "r1")
        runtime.settings.retrieval_recovery.rewriter.catalog_aware_query_rewrite = True
        workspace_id, alpha_id, _beta_id, _alpha_document = _seed_workspace(
            client, key=f"catalog-recovery-{outcome}"
        )
        catalog_result = CatalogMetadataBuildResult(
            metadata_json='{"sources":[{"source":1,"metadata":[]}]}',
            catalog_id="semcat_" + "a" * 64,
            source_count=1,
            metadata_candidate_count=3,
            metadata_included_count=2,
            metadata_omitted_count=1,
            input_tokens=141,
            prompt_sha256="c" * 64,
            tokenizer_identity="qwen4-official-tokenizer-v1",
            structured_output_tokens=6,
            packing_time_ms=27,
            included_by_source_field=[
                {
                    "source_index": 1,
                    "source_name": "source.pdf",
                    "field": "sections",
                    "count": 2,
                }
            ],
            omitted_by_source_field=[
                {
                    "source_index": 1,
                    "source_name": "source.pdf",
                    "field": "acronyms",
                    "count": 1,
                }
            ],
            source_profiles=[
                {
                    "source_index": 1,
                    "source_name": "source.pdf",
                    "profile_status": "partial",
                }
            ],
        )
        monkeypatch.setattr(
            "offline_rag.app.query.build_scoped_rewrite_catalog_metadata",
            lambda *args, **kwargs: catalog_result,
        )
        rewrite_query = (
            "What does the selected source say about this topic?"
            if outcome == "skip"
            else "retrieval terminology expansion"
        )
        rewrite = _QualifiedRewriteStub(query=rewrite_query)
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewrite,
        )
        generation_calls = 0

        def respond(request):
            nonlocal generation_calls
            text = "\n".join(message.content for message in request.messages)
            if "conversation-context resolver" in text:
                return json.dumps({"retrieval_question": "", "context_used": False})
            generation_calls += 1
            if generation_calls == 1:
                return _answer_response(text, abstain=True)
            return _answer_response(text, abstain=False)

        generator._response_fn = respond  # type: ignore[attr-defined]
        generator.generate_with_timeout = (  # type: ignore[attr-defined]
            lambda request, *, timeout_seconds: generator.generate(request)
        )

        if outcome == "failure":

            class _FailingRewrite:
                def rewrite_bound_query(self, *args, **kwargs):
                    raise RecoveryRewriteError(
                        "controlled provider failure",
                        failure_reason="provider_error",
                        provider_http_status=503,
                        provider_error_type="upstream_error",
                        provider_error_code="schema_rejected",
                        provider_finish_reason="length",
                        provider_prompt_tokens=141,
                        provider_completion_tokens=256,
                        provider_total_tokens=397,
                        catalog_provenance={
                            "catalog_prompt_sha256": "c" * 64,
                            "catalog_tokenizer_identity": "qwen4-official-tokenizer-v1",
                            "catalog_structured_output_tokens": 6,
                            "catalog_packing_time_ms": 27,
                            "catalog_included_metadata_by_source_field": [
                                {
                                    "source_index": 1,
                                    "source_name": "source.pdf",
                                    "field": "sections",
                                    "count": 2,
                                }
                            ],
                            "catalog_omitted_metadata_by_source_field": [
                                {
                                    "source_index": 1,
                                    "source_name": "source.pdf",
                                    "field": "acronyms",
                                    "count": 1,
                                }
                            ],
                            "catalog_source_profiles": [
                                {
                                    "source_index": 1,
                                    "source_name": "source.pdf",
                                    "profile_status": "partial",
                                }
                            ],
                            "rewrite_provider_http_status": 503,
                            "rewrite_provider_error_type": "upstream_error",
                            "rewrite_provider_error_code": "schema_rejected",
                            "rewrite_provider_finish_reason": "length",
                            "rewrite_provider_prompt_tokens": 141,
                            "rewrite_provider_completion_tokens": 256,
                            "rewrite_provider_total_tokens": 397,
                            "rewrite_provider_latency_ms": 801,
                        },
                    )

                def close(self):
                    return None

            monkeypatch.setattr(
                "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
                lambda _settings: _FailingRewrite(),
            )
        elif outcome == "cancel":
            original_checkpoint = OperationHandle.checkpoint

            def cancel_after_rewrite(operation, where=None):
                if where == "after_recovery_rewrite":
                    raise AppError(
                        ErrorCode.REQUEST_TIMEOUT,
                        details=SafeErrorDetails(reason="query_deadline_exceeded"),
                    )
                return original_checkpoint(operation, where)

            monkeypatch.setattr(OperationHandle, "checkpoint", cancel_after_rewrite)

        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say about this topic?",
                "source_ids": [alpha_id],
            },
        )
        if outcome == "failure":
            assert response.status_code == 500, response.text
            trace_id = response.json()["trace_id"]
        elif outcome == "cancel":
            assert response.status_code == 504, response.text
            trace_id = response.json()["trace_id"]
        else:
            assert response.status_code == 200, response.text
            trace_id = response.json()["query_trace_id"]

        trace = ProductTraceStore(runtime.settings).get(trace_id)
        assert trace is not None and trace.internal_diagnostics is not None
        recovery = trace.internal_diagnostics.conditional_recovery
        assert recovery is not None
        assert recovery.semantic_catalog_id == catalog_result.catalog_id
        assert recovery.semantic_catalog_snapshot_id == trace.snapshot_id
        assert recovery.semantic_catalog_document_count == 1
        assert recovery.catalog_metadata_candidate_count == 3
        assert recovery.catalog_metadata_included_count == 2
        assert recovery.catalog_metadata_omitted_count == 1
        assert recovery.catalog_input_tokens == 141
        assert recovery.catalog_input_budget_tokens is not None
        assert recovery.catalog_model_context_tokens == 8192
        assert (
            recovery.catalog_output_reservation_tokens
            == runtime.settings.retrieval_recovery.rewriter.max_output_tokens
        )
        assert recovery.catalog_tokenizer_encoding == "cl100k_base"
        assert recovery.catalog_prompt_sha256 == "c" * 64
        assert recovery.catalog_tokenizer_identity == "qwen4-official-tokenizer-v1"
        assert recovery.catalog_structured_output_tokens == 6
        assert recovery.catalog_packing_time_ms == 27
        assert recovery.catalog_included_metadata_by_source_field[0].field == "sections"
        assert recovery.catalog_omitted_metadata_by_source_field[0].field == "acronyms"
        assert recovery.catalog_source_profiles[0].profile_status == "partial"
        serialized_trace = trace.model_dump_json()
        assert "metadata_json" not in serialized_trace
        assert "NMR (nuclear magnetic resonance)" not in serialized_trace
        if outcome == "success":
            assert trace.status == "answered"
            assert recovery.outcome == "recovered_answer"
        elif outcome == "failure":
            assert recovery.failure_class == "provider_error"
            assert recovery.provider_http_status == 503
            assert recovery.rewrite_provider_error_type == "upstream_error"
            assert recovery.rewrite_provider_error_code == "schema_rejected"
            assert recovery.rewrite_provider_finish_reason == "length"
            assert recovery.rewrite_provider_prompt_tokens == 141
            assert recovery.rewrite_provider_completion_tokens == 256
            assert recovery.rewrite_provider_total_tokens == 397
            assert recovery.rewrite_provider_latency_ms == 801
        elif outcome == "skip":
            assert recovery.skip_reason == "invalid_or_unchanged_rewrite"
        else:
            assert recovery.failure_stage == "after_rewrite"


def test_failed_recovery_preserves_one_terminal_error_trace_and_no_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, _captures, generator):
        _enable_experimental_recovery(runtime, "r1")
        workspace_id, alpha_id, _beta_id, _alpha_document = _seed_workspace(
            client, key="conditional-provider-failure"
        )
        rewrite = _QualifiedRewriteStub()
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewrite,
        )
        generation_calls = 0

        def respond(request):
            nonlocal generation_calls
            text = "\n".join(message.content for message in request.messages)
            if "conversation-context resolver" in text:
                return json.dumps({"retrieval_question": "", "context_used": False})
            generation_calls += 1
            if generation_calls == 1:
                return _answer_response(text, abstain=True)
            raise OpenAICompatibleGeneratorError(
                "controlled provider failure", failure_reason="transport_error"
            )

        generator._response_fn = respond  # type: ignore[attr-defined]
        generator.generate_with_timeout = (  # type: ignore[attr-defined]
            lambda request, *, timeout_seconds: generator.generate(request)
        )
        capture_calls: list[str] = []
        monkeypatch.setattr(
            WorkspaceMemory,
            "capture",
            lambda _self, **kwargs: capture_calls.append(str(kwargs.get("event_id"))),
        )
        before_queries = set(runtime.settings.paths.traces.glob("trace_*.json"))
        before_conversations = set(
            (runtime.settings.paths.traces / "conversation").glob("trace_*.json")
        )

        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say?",
                "source_ids": [alpha_id],
            },
        )

        assert response.status_code == 502
        trace_id = response.json()["trace_id"]
        assert trace_id
        assert generation_calls == 2
        assert capture_calls == []
        new_queries = (
            set(runtime.settings.paths.traces.glob("trace_*.json")) - before_queries
        )
        new_conversations = (
            set((runtime.settings.paths.traces / "conversation").glob("trace_*.json"))
            - before_conversations
        )
        assert len(new_queries) == len(new_conversations) == 1
        trace = ProductTraceStore(runtime.settings).get(trace_id)
        assert trace is not None
        assert trace.internal_diagnostics is not None
        recovery = trace.internal_diagnostics.conditional_recovery
        assert recovery is not None
        assert recovery.retrieval_attempts == 1
        assert recovery.additional_generation_submissions == 1
        assert recovery.rewrite_latency_ms is not None
        assert recovery.rewrite_latency_ms >= 0
        assert recovery.failure_stage == "generation"
        assert recovery.attempt_id is not None
        assert recovery.failure_class == "transport_error"
        assert len(recovery.generation_attempts) == 1
        assert recovery.generation_attempts[0].outcome == "provider_error"
        assert recovery.generation_attempts[0].failure_class == "transport_error"


@pytest.mark.parametrize(
    ("checkpoint_name", "provider_calls_before_stop"),
    [
        ("before_recovery_rewrite", 1),
        ("after_recovery_rewrite", 1),
        ("before_hybrid_retrieval", 1),
        ("after_hybrid_retrieval", 1),
        ("after_reranking", 1),
        ("after_context_expansion", 1),
        ("before_deadline_bound_generation", 1),
        ("after_generation", 2),
    ],
)
def test_recovery_deadline_stops_at_stage_boundary_with_one_terminal_trace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    checkpoint_name: str,
    provider_calls_before_stop: int,
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, _captures, generator):
        _enable_experimental_recovery(runtime, "r1")
        workspace_id, alpha_id, _beta_id, _alpha_document = _seed_workspace(
            client, key=f"conditional-deadline-{checkpoint_name}"
        )
        rewrite = _QualifiedRewriteStub()
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewrite,
        )
        generation_calls = 0

        def respond(request):
            nonlocal generation_calls
            text = "\n".join(message.content for message in request.messages)
            if "conversation-context resolver" in text:
                return json.dumps({"retrieval_question": "", "context_used": False})
            generation_calls += 1
            return _answer_response(text, abstain=True)

        generator._response_fn = respond  # type: ignore[attr-defined]
        generator.generate_with_timeout = (  # type: ignore[attr-defined]
            lambda request, *, timeout_seconds: generator.generate(request)
        )
        original_checkpoint = OperationHandle.checkpoint
        observed_target = False

        def stop_at_checkpoint(operation, where: str | None = None):
            nonlocal observed_target
            if (
                where == checkpoint_name
                and operation.provider_invocation_count == provider_calls_before_stop
            ):
                observed_target = True
                raise AppError(
                    ErrorCode.REQUEST_TIMEOUT,
                    details=SafeErrorDetails(
                        reason="query_deadline_exceeded", stage=checkpoint_name
                    ),
                )
            return original_checkpoint(operation, where)

        monkeypatch.setattr(OperationHandle, "checkpoint", stop_at_checkpoint)
        capture_calls: list[str] = []
        monkeypatch.setattr(
            WorkspaceMemory,
            "capture",
            lambda _self, **kwargs: capture_calls.append(str(kwargs.get("event_id"))),
        )
        before_queries = set(runtime.settings.paths.traces.glob("trace_*.json"))
        before_conversations = set(
            (runtime.settings.paths.traces / "conversation").glob("trace_*.json")
        )

        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say?",
                "source_ids": [alpha_id],
            },
        )

        assert response.status_code == 504, response.text
        assert observed_target
        assert len(rewrite.calls) == (
            0 if checkpoint_name == "before_recovery_rewrite" else 1
        )
        assert generation_calls == provider_calls_before_stop
        assert capture_calls == []
        new_queries = (
            set(runtime.settings.paths.traces.glob("trace_*.json")) - before_queries
        )
        new_conversations = (
            set((runtime.settings.paths.traces / "conversation").glob("trace_*.json"))
            - before_conversations
        )
        assert len(new_queries) == len(new_conversations) == 1
        trace_id = response.json()["trace_id"]
        trace = ProductTraceStore(runtime.settings).get(trace_id)
        assert trace is not None
        assert trace.execution.generator_invoked is True
        assert trace.execution.attempt_count == provider_calls_before_stop
        assert trace.execution.provider_correlation_id == trace_id
        recovery = trace.internal_diagnostics.conditional_recovery
        assert recovery is not None
        assert recovery.attempt_id is not None


def test_empty_context_and_insufficient_support_share_one_recovery_slot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, _captures, generator):
        _enable_experimental_recovery(runtime, "r1")
        workspace_id, alpha_id, _beta_id, _alpha_document = _seed_workspace(
            client, key="conditional-shared-slot"
        )
        rewrite = _QualifiedRewriteStub()
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewrite,
        )
        generation_calls = 0

        def respond(request):
            nonlocal generation_calls
            text = "\n".join(message.content for message in request.messages)
            if "conversation-context resolver" in text:
                return json.dumps({"retrieval_question": "", "context_used": False})
            generation_calls += 1
            # The recovery generation itself abstains. It must not get a second
            # rewrite/retrieval opportunity from the original empty context.
            return _answer_response(text, abstain=True)

        generator._response_fn = respond  # type: ignore[attr-defined]
        generator.generate_with_timeout = (  # type: ignore[attr-defined]
            lambda request, *, timeout_seconds: generator.generate(request)
        )
        assembler_calls = 0
        original_build = runtime.query_runtimes._build_entry

        def make_empty_first_context(binding):
            nonlocal assembler_calls
            entry = original_build(binding)
            original_assemble = entry.assembler.assemble

            def assemble(**kwargs):
                nonlocal assembler_calls
                assembler_calls += 1
                result = original_assemble(**kwargs)
                if assembler_calls == 1:
                    return result.model_copy(
                        update={
                            "evidence_units": [],
                            "assembled_text": "",
                            "context_token_count": 0,
                        }
                    )
                return result

            entry.assembler.assemble = assemble
            return entry

        monkeypatch.setattr(
            runtime.query_runtimes, "_build_entry", make_empty_first_context
        )
        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say?",
                "source_ids": [alpha_id],
            },
        )

        assert response.status_code == 200, response.text
        body = response.json()
        assert body["status"] == "insufficient_evidence"
        assert body["conditional_recovery"]["trigger"] == "empty-context-v1"
        assert body["conditional_recovery"]["retrieval_attempts"] == 1
        assert body["conditional_recovery"]["additional_generation_submissions"] == 1
        assert (
            body["conditional_recovery"]["outcome"] == "insufficient_support_remained"
        )
        assert assembler_calls == 2
        assert generation_calls == 1
        assert len(rewrite.calls) == 1


def test_post_provider_cancellation_trace_keeps_invocation_and_correlation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, _captures, generator):
        workspace_id, alpha_id, _beta_id, _alpha_document = _seed_workspace(
            client, key="conditional-cancel-after-provider"
        )
        generator.generate_with_timeout = (  # type: ignore[attr-defined]
            lambda request, *, timeout_seconds: generator.generate(request)
        )
        original_checkpoint = OperationHandle.checkpoint

        def cancel_after_provider(operation, where=""):
            if where == "after_generation":
                raise AppError(
                    ErrorCode.REQUEST_TIMEOUT,
                    details=SafeErrorDetails(
                        reason="query_deadline_exceeded", stage=where
                    ),
                )
            return original_checkpoint(operation, where)

        monkeypatch.setattr(OperationHandle, "checkpoint", cancel_after_provider)
        memory_calls: list[str] = []
        monkeypatch.setattr(
            WorkspaceMemory,
            "capture",
            lambda _self, **kwargs: memory_calls.append(str(kwargs.get("event_id"))),
        )
        before = set(runtime.settings.paths.traces.glob("trace_*.json"))
        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say?",
                "source_ids": [alpha_id],
            },
        )
        assert response.status_code == 504
        trace_id = response.json()["trace_id"]
        assert trace_id
        traces = set(runtime.settings.paths.traces.glob("trace_*.json")) - before
        assert len(traces) == 1
        trace = ProductTraceStore(runtime.settings).get(trace_id)
        assert trace is not None
        assert trace.execution.generator_invoked is True
        assert trace.execution.attempt_count == 1
        assert trace.execution.provider_correlation_id == trace_id
        assert memory_calls == []


def test_experimental_strategy_is_inert_when_recovery_is_disabled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _conversation_client(tmp_path) as (client, runtime, _captures, _generator):
        runtime.settings.retrieval_recovery.enabled = False
        runtime.settings.retrieval_recovery.experimental_strategy = "r2"
        workspace_id, alpha_id, _beta_id, _alpha_document = _seed_workspace(
            client, key="conditional-disabled"
        )
        rewrite = _QualifiedRewriteStub()
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewrite,
        )
        response = client.post(
            f"/v1/workspaces/{workspace_id}/conversation/turn",
            json={
                "question": "What does the selected source say?",
                "source_ids": [alpha_id],
            },
        )
        assert response.status_code == 200, response.text
        assert rewrite.calls == []
        assert "conditional_recovery" not in response.json()

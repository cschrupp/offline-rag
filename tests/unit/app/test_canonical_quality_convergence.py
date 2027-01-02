"""Provider-free coverage through the canonical workspace conversation route."""

import hashlib
import json
import re
from dataclasses import replace

import pytest
from tests.unit.app.test_slice16d_b3_conversation import (
    _conversation_client,
    _seed_workspace,
)

from offline_rag.app.operations import CancelReason, OperationHandle
from offline_rag.generation.openai_compatible import OpenAICompatibleGeneratorError
from offline_rag.generation.protocol import (
    GeneratorResponse,
    VerifiedRequestMeasurement,
)


@pytest.mark.parametrize(
    "bits", ["000", "100", "010", "001", "110", "101", "011", "111"]
)
def test_workspace_quality_controls(tmp_path, bits):
    source, synthesis, repair = (bit == "1" for bit in bits)
    with _conversation_client(tmp_path) as (client, runtime, capture, generator):
        # All eight cells compare the same combined acquisition configuration.
        settings = runtime.settings
        settings.context = settings.context.model_copy(
            update={"strategy": "child-only", "anchor_k": 5, "max_context_tokens": 6000}
        )
        settings.reranker = settings.reranker.model_copy(update={"input_k": 30})
        settings.retrieval_quality = settings.retrieval_quality.model_copy(
            update={
                "terminology_evidence_enabled": True,
                "complementary_evidence_enabled": True,
                "source_prioritization_enabled": source,
            }
        )
        settings.generation = settings.generation.model_copy(
            update={
                "technical_synthesis_enabled": synthesis,
                "response_repair_enabled": repair,
            }
        )
        workspace, alpha_id, _, alpha_document = _seed_workspace(
            client, key=f"qc-{bits}"
        )
        requests = []

        def respond(request):
            requests.append(request)
            handle = re.search(r"\[EVIDENCE (E[0-9]+)\]", request.messages[1].content)
            assert handle is not None
            block = {"text": "Synthetic supported answer."}
            if not repair or len(requests) > 1:
                block["evidence_handles"] = [handle[1]]
            return json.dumps(
                {"abstain": False, "blocks": [block], "abstention_reason": None}
            )

        generator._response_fn = respond
        original_generate = generator.generate
        generator.generate = lambda request: replace(
            original_generate(request), finish_reason="stop"
        )
        generator.generate_with_timeout = lambda request, *, timeout_seconds: (
            generator.generate(request)
        )
        generator.measure_request = lambda request: VerifiedRequestMeasurement(
            1500, 8192, "synthetic"
        )
        before = len(capture["assemble_queries"])
        response = client.post(
            f"/v1/workspaces/{workspace}/conversation/turn",
            json={
                "question": "What does the Alpha source describe?",
                "preferred_document_ids": [alpha_document],
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "answered", response.text
        trace = response.json()["query_trace_id"]
        diagnostic = client.get(f"/v1/workspaces/{workspace}/diagnostics/{trace}")
        assert diagnostic.status_code == 200
        scope = diagnostic.json()["source_scope"]
        assert len(scope["document_ids"]) == 2
        if source:
            assert scope["preferred_document_ids"] == [alpha_document]
            assert scope["source_preference_origin"] == "explicit"
            assert scope["source_preference_status"] == "resolved"
        else:
            assert "source_preference_origin" not in scope
        assert len(capture["assemble_queries"]) == before + 1
        assert len(requests) == (2 if repair else 1)
        digest = hashlib.sha256(requests[0].messages[0].content.encode()).hexdigest()
        assert digest == (
            "1c6976b84c1c992afca5b5f9d7eff18d0d7728255f02d3e27b523a61b391e839"
            if synthesis
            else "41f8c00de6214d9e98d72775b803f116871a90f98369cfea0243d3bac2f3c6c8"
        )
        if repair:
            assert requests[0].messages == requests[1].messages[:-1]
            assert requests[0].response_format == requests[1].response_format
            envelope = json.loads(requests[1].messages[-1].content.split("\n", 1)[1])
            assert envelope["deterministic_feedback"]["path"] == ["blocks", 0]
            assert (
                "evidence_handles"
                not in json.loads(envelope["untrusted_rejected_output"])["blocks"][0]
            )

        invalid = client.post(
            f"/v1/workspaces/{workspace}/conversation/turn",
            json={
                "question": "What does the Alpha source describe?",
                "source_ids": [alpha_id],
                "preferred_document_ids": ["doc_out_of_scope"],
            },
        )
        assert invalid.status_code == 422, invalid.text
        assert len(requests) == (2 if repair else 1)


@pytest.mark.parametrize(
    ("scenario", "expected_calls", "success"),
    [
        ("canonicalized", 1, True),
        ("measurement_unavailable", 1, False),
        ("context_overflow", 1, False),
        ("runtime_drift", 1, False),
        ("malformed_json", 1, False),
        ("truncated", 1, False),
        ("fabricated_handle", 2, False),
        ("bad_repair", 2, False),
        ("local_reset_on_repair", 2, False),
        ("cancel_before_repair", 1, False),
        ("cancel_during_repair", 2, False),
        ("deadline_before_repair", 1, False),
    ],
)
def test_repair_negative_paths(
    tmp_path, monkeypatch, scenario, expected_calls, success
):
    checkpoint = OperationHandle.checkpoint
    active_operation = None

    def controlled_checkpoint(operation, stage):
        nonlocal active_operation
        if stage == "before_grounded_response_repair_admission":
            active_operation = operation
        if (
            scenario == "cancel_before_repair"
            and stage == "before_grounded_response_repair_admission"
        ):
            operation.signal_cancel(CancelReason.CLIENT_DISCONNECT)
        if (
            scenario == "cancel_during_repair"
            and stage == "after_grounded_response_repair"
        ):
            operation.signal_cancel(CancelReason.CLIENT_DISCONNECT)
        return checkpoint(operation, stage)

    monkeypatch.setattr(OperationHandle, "checkpoint", controlled_checkpoint)
    with _conversation_client(tmp_path) as (client, runtime, capture, generator):
        runtime.settings.generation.response_repair_enabled = True
        workspace, _, _, _ = _seed_workspace(client, key=f"repair-{scenario}")
        requests = []

        def respond(request, *, timeout_seconds=None):
            requests.append(request)
            original = len(requests) == 1
            if scenario == "local_reset_on_repair" and not original:
                raise OpenAICompatibleGeneratorError(
                    "synthetic transport failure",
                    failure_reason="local_runner_connection_reset",
                )
            if scenario == "malformed_json" or (
                scenario == "bad_repair" and not original
            ):
                body = "{"
            else:
                result = {"abstain": False, "blocks": [{"text": "Supported fact."}]}
                if scenario == "canonicalized":
                    result["blocks"][0]["evidence_handles"] = ["E1"]
                else:
                    result["abstention_reason"] = None
                if scenario == "fabricated_handle" and not original:
                    result["blocks"][0]["evidence_handles"] = ["E999"]
                body = json.dumps(result)
            return GeneratorResponse(
                content=body,
                finish_reason="length" if scenario == "truncated" else "stop",
            )

        generator.generate = respond
        generator.generate_with_timeout = respond

        def measure(request):
            if scenario == "deadline_before_repair" and len(request.messages) > 2:
                assert active_operation is not None
                active_operation.deadline_mono = 0.0
            if scenario == "measurement_unavailable":
                return None
            repair = len(request.messages) > 2
            return VerifiedRequestMeasurement(
                8192 if scenario == "context_overflow" and repair else 1500,
                8192,
                "changed" if scenario == "runtime_drift" and repair else "synthetic",
            )

        generator.measure_request = measure
        before = len(capture["assemble_queries"])
        response = client.post(
            f"/v1/workspaces/{workspace}/conversation/turn",
            json={"question": "What does the Alpha source describe?"},
        )
        assert (response.status_code == 200) == success, response.text
        assert len(requests) == expected_calls
        assert len(capture["assemble_queries"]) == before + 1


def test_source_names_are_resolved_within_unchanged_scope():
    from types import SimpleNamespace

    from offline_rag.app.query import _apply_workspace_source_preferences
    from offline_rag.app.traces import ProductTraceSourceScope

    record = SimpleNamespace(
        sources=[
            SimpleNamespace(
                active=True, document_id="doc_alpha", display_name="Alpha Manual.pdf"
            ),
            SimpleNamespace(
                active=True, document_id="doc_beta", display_name="Beta Manual.pdf"
            ),
            SimpleNamespace(
                active=True, document_id="doc_gamma", display_name="Gamma.pdf"
            ),
        ]
    )
    scope = ProductTraceSourceScope(
        workspace_id="ws_demo",
        workspace_revision=10,
        mode="selected",
        source_ids=["src_alpha", "src_beta"],
        document_ids=["doc_alpha", "doc_beta"],
    )
    _apply_workspace_source_preferences(
        record,
        scope,
        enabled=True,
        question="Compare ALPHA Manual with Beta Manual.pdf.",
        explicit=None,
    )
    assert scope.preferred_document_ids == ["doc_alpha", "doc_beta"]
    assert scope.document_ids == ["doc_alpha", "doc_beta"]
    scope.preferred_document_ids = []
    for question, status in [
        ("Explain without relying on Alpha Manual.", "excluded"),
        ("Compare Alpha Manual with an unidentified manual.", "unresolved"),
        (
            "Compare Alpha Manual with Beta Manual and an unidentified manual.",
            "unresolved",
        ),
        ("Compare Alpha Manual with Gamma.", "unresolved"),
        ("What does compensation mean?", "neutral"),
        ("I saw Alpha Manual yesterday.", "unresolved"),
    ]:
        _apply_workspace_source_preferences(
            record, scope, enabled=True, question=question, explicit=None
        )
        assert scope.preferred_document_ids == []
        assert scope.source_preference_status == status
    _apply_workspace_source_preferences(
        record,
        scope,
        enabled=True,
        question="Explain using Original Alpha.pdf.",
        explicit=None,
        published_names={"doc_alpha": "Original Alpha.pdf"},
    )
    assert scope.preferred_document_ids == ["doc_alpha"]
    assert scope.source_preference_status == "resolved"
    scope.preferred_document_ids = []
    record.sources[2].display_name = "Alpha Manual.pdf"
    _apply_workspace_source_preferences(
        record,
        scope,
        enabled=True,
        question="Explain Alpha Manual.",
        explicit=None,
    )
    assert scope.preferred_document_ids == []
    _apply_workspace_source_preferences(
        record,
        scope,
        enabled=True,
        question="Explain Alphabeta Manual.",
        explicit=None,
    )
    assert scope.preferred_document_ids == []


def test_retrieval_recovery_does_not_replenish_repair(tmp_path, monkeypatch):
    from tests.unit.app.test_conditional_recovery_product_api import (
        _enable_experimental_recovery,
        _QualifiedRewriteStub,
    )

    with _conversation_client(tmp_path) as (client, runtime, capture, generator):
        _enable_experimental_recovery(runtime, "r2")
        runtime.settings.generation.response_repair_enabled = True
        workspace, alpha_id, _, _ = _seed_workspace(client, key="qc-shared-repair")
        rewriter = _QualifiedRewriteStub(query="alpha")
        monkeypatch.setattr(
            "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
            lambda _settings: rewriter,
        )
        requests = []

        def respond(request, *, timeout_seconds=None):
            requests.append(request)
            if len(request.messages) > 2:
                payload = {
                    "abstain": True,
                    "blocks": [],
                    "abstention_reason": "insufficient_support",
                }
            else:
                payload = {
                    "abstain": False,
                    "blocks": [{"text": "Missing handles."}],
                    "abstention_reason": None,
                }
            return GeneratorResponse(content=json.dumps(payload), finish_reason="stop")

        generator.generate = respond
        generator.generate_with_timeout = respond
        generator.measure_request = lambda request: VerifiedRequestMeasurement(
            1500, 8192, "synthetic"
        )
        before = len(capture["assemble_queries"])
        result = client.post(
            f"/v1/workspaces/{workspace}/conversation/turn",
            json={"question": "Describe alpha.", "source_ids": [alpha_id]},
        )
        assert (
            result.status_code != 200
            or result.json()["status"] == "insufficient_evidence"
        )
        assert len(rewriter.calls) == 1
        assert [len(request.messages) for request in requests] == [2, 3, 2]
        assert len(capture["assemble_queries"]) == before + 2


@pytest.mark.parametrize(
    ("scenario", "calls", "answered"),
    [
        ("success", 2, True),
        ("initial_reset", 2, True),
        ("malformed_provider_body", 1, False),
        ("malformed_model_output", 1, False),
        ("invalid_repair", 2, False),
        ("repair_transport_error", 2, False),
        ("cancel_before", 1, False),
        ("cancel_during", 2, False),
        ("deadline", 1, False),
        ("unexpected_provider_exception", 2, False),
    ],
)
def test_workspace_repair_wire_custody(
    tmp_path, monkeypatch, scenario, calls, answered
):
    import httpx

    from offline_rag.generation.openai_compatible import OpenAICompatibleGenerator

    active = None
    original_checkpoint = OperationHandle.checkpoint

    def checkpoint(operation, stage):
        nonlocal active
        if stage == "before_initial_repair_measurement":
            active = operation
        if stage == "before_grounded_response_repair_admission":
            if scenario == "cancel_before":
                operation.signal_cancel(CancelReason.CLIENT_DISCONNECT)
            elif scenario == "deadline":
                operation.deadline_mono = 0
        return original_checkpoint(operation, stage)

    monkeypatch.setattr(OperationHandle, "checkpoint", checkpoint)
    with _conversation_client(tmp_path) as (client, runtime, _, generator):
        workspace, _, _, _ = _seed_workspace(client, key="qc-wire")
        runtime.settings.generation.response_repair_enabled = True
        captures = []
        measured = []

        def provider(request):
            index = len(captures) + 1
            captures.append(
                {
                    "index": index,
                    "correlation_id": request.headers["X-Seneca-Request-ID"],
                    "available_response_bytes": False,
                }
            )
            record = captures[-1]
            (tmp_path / f"wire-{index}-request.json").write_bytes(request.content)
            if index == 2 and scenario == "repair_transport_error":
                record["transport"] = "ReadError"
                raise httpx.ReadError("synthetic incomplete exchange", request=request)
            if index == 2 and scenario == "unexpected_provider_exception":
                record["transport"] = "RuntimeError"
                raise RuntimeError("synthetic provider boundary exception")

            status = 200
            if index == 1 and scenario == "initial_reset":
                status = 500
                raw = b'{"error":"wsarecv: an existing connection was forcibly closed by the remote host"}'
            elif scenario == "malformed_provider_body":
                raw = b"{"
            else:
                content = {
                    "abstain": False,
                    "blocks": [{"text": "A sourced statement."}],
                    "abstention_reason": None,
                }
                if index == 2:
                    content["blocks"][0]["evidence_handles"] = [
                        "E999" if scenario == "invalid_repair" else "E1"
                    ]
                model_text = (
                    "{" if scenario == "malformed_model_output" else json.dumps(content)
                )
                raw = json.dumps(
                    {
                        "choices": [
                            {
                                "message": {"content": model_text},
                                "finish_reason": "stop",
                            }
                        ]
                    }
                ).encode()
            (tmp_path / f"wire-{index}-response.bin").write_bytes(raw)
            record.update(available_response_bytes=True, status=status)
            if index == 2 and scenario == "cancel_during":
                assert active is not None
                active.signal_cancel(CancelReason.CLIENT_DISCONNECT)
            return httpx.Response(status, content=raw, request=request)

        def measure(body):
            measured.append(body)
            return VerifiedRequestMeasurement(1500, 8192, "synthetic-httpx")

        with httpx.Client(transport=httpx.MockTransport(provider)) as http:
            adapter = OpenAICompatibleGenerator(
                runtime.settings, client=http, verified_measurement=measure
            )
            generator.generate = adapter.generate
            generator.generate_with_timeout = adapter.generate_with_timeout
            generator.measure_request = adapter.measure_request

            def submit():
                return client.post(
                    f"/v1/workspaces/{workspace}/conversation/turn",
                    json={"question": "What does Alpha describe?"},
                )

            if scenario == "unexpected_provider_exception":
                try:
                    response = submit()
                except RuntimeError as exc:
                    assert str(exc) == "synthetic provider boundary exception"
                    response = None
            else:
                response = submit()
        (tmp_path / "wire-bindings.json").write_text(
            json.dumps(captures, indent=2) + "\n"
        )
        assert (
            bool(
                response is not None
                and response.status_code == 200
                and response.json()["status"] == "answered"
            )
            == answered
        )
        assert len(captures) == calls
        assert len({r["correlation_id"] for r in captures}) == 1
        for r in captures:
            index = r["index"]
            assert (tmp_path / f"wire-{index}-request.json").is_file()
            assert (tmp_path / f"wire-{index}-response.bin").is_file() == r[
                "available_response_bytes"
            ]
        first = json.loads((tmp_path / "wire-1-request.json").read_bytes())
        assert first == measured[0]
        if scenario == "initial_reset":
            assert (tmp_path / "wire-1-request.json").read_bytes() == (
                tmp_path / "wire-2-request.json"
            ).read_bytes()
        if scenario == "success":
            repair = json.loads((tmp_path / "wire-2-request.json").read_bytes())
            assert repair == measured[1]
            assert repair["messages"][:-1] == first["messages"]
            assert repair["response_format"] == first["response_format"]
            model_text = json.loads((tmp_path / "wire-1-response.bin").read_bytes())[
                "choices"
            ][0]["message"]["content"]
            assert (
                json.loads(repair["messages"][-1]["content"].split("\n", 1)[1])[
                    "untrusted_rejected_output"
                ]
                == model_text
            )

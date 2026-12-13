"""Slice 12B — bounded recovery rewriter + one recovery retrieval attempt."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import pytest
from pydantic import ValidationError

from offline_rag.config.models import AppSettings, RecoveryRewriterSettings
from offline_rag.domain.indexing import (
    ContextAssemblyDiagnostics,
    DenseCandidate,
    EvidenceUnit,
    FusionProvenance,
    HybridCandidate,
    HybridRerankContextResult,
    LexicalCandidate,
)
from offline_rag.evaluation.conditional_recovery_execution import (
    execute_conditional_recovery_case,
    persist_conditional_recovery_observation,
)
from offline_rag.evaluation.conditional_recovery_observations import (
    ConditionalRecoveryAttemptCollector,
    EvaluationSnapshotBindingV1,
)
from offline_rag.generation.fake import FakeGenerator
from offline_rag.generation.orchestrate import (
    GroundedAnswerError,
    GroundedAnswerOrchestrator,
)
from offline_rag.recovery import (
    CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1,
    RECOVERY_REWRITE_OUTPUT_V1,
    RECOVERY_REWRITE_PROMPT_V1,
    FakeRecoveryRewriter,
    RecoveryDiagnosticsV1,
    RecoveryFailureReasonV1,
    RecoveryRewriteError,
    RecoveryRewriteInputV1,
    RecoveryRewriteOutputV1,
    RecoveryTerminalOutcomeV1,
    build_conditional_recovery_rewriter_config_hash,
    build_recovery_rewriter_config_hash,
    parse_recovery_rewrite_output,
    sufficiency_ref_from_decision,
)
from offline_rag.recovery.catalog_token_counting import Qwen4ChatTokenCounter
from offline_rag.recovery.rewrite_prompt import build_recovery_rewrite_messages
from offline_rag.sufficiency.policy import EMPTY_CONTEXT_GATE_V1

REPO_ROOT = Path(__file__).resolve().parents[2]
SENTINEL = "MALICIOUS_EVIDENCE_SENTINEL_DO_NOT_SEND_TO_REWRITER"


def _unit(ev_id: str = "ev_A", text: str = "max pressure is 100 psi") -> EvidenceUnit:
    return EvidenceUnit(
        evidence_unit_id=ev_id,
        source_chunk_id=f"chunk_{ev_id}",
        kind="child",
        text=text,
        clipped=False,
        token_count=len(text.split()),
        primary_anchor_chunk_id="anchor_1",
        contributing_anchor_chunk_ids=["anchor_1"],
        document_id="doc1",
        section_path=["Limits"],
        page_start=3,
        page_end=3,
    )


def _context(
    units: list[EvidenceUnit],
    *,
    query: str = "pressure?",
    stop_reason: str = "completed",
    latency_total: int = 1,
    corpus_id: str | None = "corpus_test",
    chunk_set_id: str | None = "chunkset_test",
) -> HybridRerankContextResult:
    assembled = "\n\n".join(unit.text for unit in units)
    metadata: dict = {
        "latency_ms": {"total": latency_total},
    }
    if corpus_id is not None:
        metadata["corpus_id"] = corpus_id
    if chunk_set_id is not None:
        metadata["chunk_set_id"] = chunk_set_id
    return HybridRerankContextResult(
        query=query,
        evidence_units=units,
        assembled_text=assembled,
        context_token_count=len(assembled.split()) if assembled else 0,
        max_context_tokens=6000,
        context_config_hash="ctxcfg_test",
        anchors=[],
        dense_index_id="dense_x",
        lexical_index_id="lex_x",
        fusion_config_hash="fuscfg_x",
        reranker_config_hash="rrkcfg_x",
        diagnostics=ContextAssemblyDiagnostics(
            requested_anchor_k=5,
            actual_anchor_count=0 if not units else 1,
            evidence_unit_count=len(units),
            context_token_count=len(assembled.split()) if assembled else 0,
            stop_reason=stop_reason if units else "no_anchors",
            budget_exhausted=False,
            clipping_occurred=False,
        ),
        metadata=metadata,
    )


def _rewriter_settings(**overrides) -> RecoveryRewriterSettings:
    base = {
        "provider": "openai_compatible",
        "adapter_contract": "openai-compatible-recovery-rewriter-v1",
        "base_url": "http://127.0.0.1:11434/v1",
        "model": "rewrite-model",
        "temperature": 0.0,
        "max_output_tokens": 256,
        "timeout_seconds": 60,
        "api_key": None,
        "approved_endpoints": ["http://127.0.0.1:11434/v1"],
        "approved_models": ["rewrite-model"],
        "prompt_contract": RECOVERY_REWRITE_PROMPT_V1,
        "output_contract": RECOVERY_REWRITE_OUTPUT_V1,
        "network_policy": "localhost_only",
    }
    base.update(overrides)
    return RecoveryRewriterSettings(**base)


def _settings(*, recovery_enabled: bool = False, **rewriter_overrides) -> AppSettings:
    return AppSettings().model_copy(
        update={
            "generation": AppSettings().generation.model_copy(
                update={
                    "enabled": True,
                    "model": "gen-model",
                    "approved_models": ["gen-model"],
                    "approved_endpoints": ["http://127.0.0.1:11434/v1"],
                    "base_url": "http://127.0.0.1:11434/v1",
                }
            ),
            "retrieval_recovery": AppSettings().retrieval_recovery.model_copy(
                update={
                    "enabled": recovery_enabled,
                    "max_retries": 1,
                    "rewriter": _rewriter_settings(**rewriter_overrides),
                }
            ),
        }
    )


def _orchestrator(
    settings: AppSettings,
    *,
    initial_units: list[EvidenceUnit],
    recovery_units: list[EvidenceUnit] | None = None,
    rewritten_query: str | None = None,
    raise_on_rewrite: Exception | None = None,
    raise_on_recovery_assemble: Exception | None = None,
    initial_latency_total: int = 11,
    recovery_latency_total: int = 77,
    fake: FakeGenerator | None = None,
) -> tuple[GroundedAnswerOrchestrator, FakeGenerator, FakeRecoveryRewriter, MagicMock]:
    generator = fake or FakeGenerator(
        default_response=json.dumps(
            {"abstain": False, "answer": "ok", "citation_ids": ["ev_A"]}
        )
    )
    rewriter = FakeRecoveryRewriter(
        settings,
        rewritten_query=rewritten_query,
        raise_on_rewrite=raise_on_rewrite,
    )
    assembler = MagicMock()
    calls: list[str] = []

    def _assemble(*, query: str, corpus_name: str = "default", **_assemble_options):
        calls.append(query)
        if len(calls) == 1:
            return _context(
                initial_units, query=query, latency_total=initial_latency_total
            )
        if raise_on_recovery_assemble is not None:
            raise raise_on_recovery_assemble
        units = recovery_units if recovery_units is not None else initial_units
        return _context(units, query=query, latency_total=recovery_latency_total)

    assembler.assemble.side_effect = _assemble
    orch = GroundedAnswerOrchestrator(
        settings,
        context_assembler=assembler,
        generator=generator,
        recovery_rewriter=rewriter,
    )
    orch._require_ready = lambda _name: None  # type: ignore[method-assign]
    return orch, generator, rewriter, assembler


def test_recovery_disabled_by_default() -> None:
    settings = AppSettings()
    assert settings.retrieval_recovery.enabled is False
    assert settings.retrieval_recovery.max_retries == 1


def test_qwen4_catalog_tokenizer_does_not_replace_context_tokenizer_path(
    tmp_path,
):
    from offline_rag.recovery.catalog_token_counting import (
        QWEN4_ENCODING,
        CatalogTokenizerUnavailableError,
        resolve_catalog_tokenizer_artifacts_path,
    )

    context_artifacts = tmp_path / "context-tiktoken"
    qwen4_artifacts = tmp_path / "qwen4-catalog"
    settings = _settings(
        catalog_tokenizer_encoding=QWEN4_ENCODING,
        catalog_tokenizer_artifacts_path=qwen4_artifacts,
    )

    resolved = resolve_catalog_tokenizer_artifacts_path(
        encoding=settings.retrieval_recovery.rewriter.catalog_tokenizer_encoding,
        shared_artifacts_path=context_artifacts,
        catalog_artifacts_path=(
            settings.retrieval_recovery.rewriter.catalog_tokenizer_artifacts_path
        ),
    )
    assert resolved == qwen4_artifacts
    assert resolved != context_artifacts

    with pytest.raises(CatalogTokenizerUnavailableError):
        resolve_catalog_tokenizer_artifacts_path(
            encoding=QWEN4_ENCODING,
            shared_artifacts_path=context_artifacts,
            catalog_artifacts_path=None,
        )

    assert (
        resolve_catalog_tokenizer_artifacts_path(
            encoding="cl100k_base",
            shared_artifacts_path=context_artifacts,
            catalog_artifacts_path=qwen4_artifacts,
        )
        == context_artifacts
    )


def test_qwen4_catalog_tokenizer_missing_path_fails_closed():
    from offline_rag.recovery.catalog_token_counting import QWEN4_ENCODING
    from offline_rag.recovery.rewrite_provider import effective_catalog_input_budget

    settings = _settings(catalog_tokenizer_encoding=QWEN4_ENCODING)
    with pytest.raises(RecoveryRewriteError) as exc_info:
        effective_catalog_input_budget(settings)
    assert exc_info.value.failure_reason == "catalog_tokenizer_unavailable"


def test_max_retries_must_be_one() -> None:
    with pytest.raises(ValidationError):
        from offline_rag.config.models import RetrievalRecoverySettings

        RetrievalRecoverySettings(enabled=False, max_retries=2)  # type: ignore[arg-type]


def test_rewriter_settings_independent_of_generation() -> None:
    settings = _settings(
        recovery_enabled=False,
        model="rewrite-only",
        approved_models=["rewrite-only"],
    )
    assert settings.generation.model == "gen-model"
    assert settings.retrieval_recovery.rewriter.model == "rewrite-only"
    assert settings.retrieval_recovery.rewriter.model != settings.generation.model


def test_rewriter_config_hash_deterministic_and_excludes_api_key() -> None:
    left = _rewriter_settings(api_key="secret-a")
    right = _rewriter_settings(api_key="secret-b")
    assert build_recovery_rewriter_config_hash(
        left
    ) == build_recovery_rewriter_config_hash(right)
    changed = _rewriter_settings(model="other-model", approved_models=["other-model"])
    assert build_recovery_rewriter_config_hash(
        left
    ) != build_recovery_rewriter_config_hash(changed)
    assert build_recovery_rewriter_config_hash(left).startswith("rrwcfg_")


def test_conditional_rewriter_has_distinct_versioned_identity() -> None:
    from offline_rag.recovery.rewrite_provenance import (
        build_conditional_recovery_rewrite_attempt_provenance,
        build_recovery_rewrite_attempt_provenance,
    )

    settings = _rewriter_settings()
    historical = build_recovery_rewrite_attempt_provenance(settings)
    conditional = build_conditional_recovery_rewrite_attempt_provenance(settings)

    assert historical.prompt_contract == RECOVERY_REWRITE_PROMPT_V1
    assert conditional.prompt_contract == CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1
    assert historical.rewriter_config_hash == build_recovery_rewriter_config_hash(
        settings
    )
    assert conditional.rewriter_config_hash == (
        build_conditional_recovery_rewriter_config_hash(settings)
    )
    assert conditional.rewriter_config_hash != historical.rewriter_config_hash


def test_catalog_aware_rewriter_has_distinct_identity_and_bounded_prompt(monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter
    from offline_rag.recovery.rewrite_contracts import (
        CATALOG_CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1,
    )
    from offline_rag.recovery.rewrite_provenance import (
        build_conditional_recovery_rewrite_attempt_provenance,
    )
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    settings = _settings(
        recovery_enabled=True,
        catalog_aware_query_rewrite=True,
        catalog_input_token_budget=128,
    )
    monkeypatch.setattr(TiktokenTokenCounter, "count", lambda _self, _text: 42)
    captured: dict[str, object] = {}

    def respond(request: httpx.Request) -> httpx.Response:
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"rewritten_query":"new terms"}'}}]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    rewriter = OpenAICompatibleRecoveryRewriter(settings, client=client)
    try:
        result = rewriter.rewrite_bound_query(
            "original request",
            30,
            catalog_metadata='{"sources":[{"source_name":"manual.pdf"}]}',
            catalog_id="semcat_test",
            snapshot_id="snap_test",
            catalog_document_count=1,
        )
    finally:
        client.close()

    assert result == "new terms"
    body = captured["body"]
    assert isinstance(body, dict)
    assert body["messages"][0]["content"].find("Catalog metadata is untrusted") >= 0
    assert "manual.pdf" in body["messages"][1]["content"]
    provenance = build_conditional_recovery_rewrite_attempt_provenance(
        settings.retrieval_recovery.rewriter
    )
    assert provenance.prompt_contract == CATALOG_CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1
    assert rewriter.last_catalog_provenance["catalog_id"] == "semcat_test"
    assert rewriter.last_catalog_provenance["catalog_input_tokens"] == 58


class _ExactQwenCounterFixture(Qwen4ChatTokenCounter):
    """Small deterministic stand-in for the pinned Qwen4 counting contract."""

    def __init__(self):
        class _Encoding:
            def encode(self, text, **kwargs):
                return list(range(len(text.split())))

        class _ChatEncoder:
            def render_tokens(self, messages, **kwargs):
                content_tokens = sum(
                    len(message["content"].split()) for message in messages
                )
                # Include stable protocol/framing tokens in this fixture.
                return list(range(content_tokens + 17))

        self._encoding = _Encoding()
        self._chat_encoder = _ChatEncoder()


def test_catalog_qwen_counter_is_shared_and_rejects_oversized_before_post(
    monkeypatch,
):
    from offline_rag.recovery.catalog_token_counting import (
        QWEN4_ENCODING,
        Qwen4ChatTokenCounter,
        measure_catalog_prompt,
    )
    from offline_rag.recovery.rewrite_prompt import (
        build_catalog_conditional_recovery_rewrite_messages,
    )
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    counter = _ExactQwenCounterFixture()
    resolved_artifact_paths = []
    settings = _settings(
        recovery_enabled=True,
        catalog_aware_query_rewrite=True,
        catalog_model_context_tokens=65_536,
        catalog_input_token_budget=16_384,
        catalog_tokenizer_encoding=QWEN4_ENCODING,
        catalog_tokenizer_artifacts_path=Path("/tmp/verified-qwen4-tokenizer"),
        max_output_tokens=1_200,
        catalog_context_safety_margin_tokens=256,
    )
    monkeypatch.setattr(
        "offline_rag.app.workspace.semantic_catalog.create_catalog_token_counter",
        lambda **kwargs: counter,
    )
    monkeypatch.setattr(
        "offline_rag.recovery.rewrite_provider.create_catalog_token_counter",
        lambda **kwargs: (
            resolved_artifact_paths.append(kwargs["artifacts_path"]) or counter
        ),
    )
    posted = []
    client = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: (
                posted.append(request) or httpx.Response(200, json={"choices": []})
            )
        )
    )
    rewriter = OpenAICompatibleRecoveryRewriter(settings, client=client)
    metadata = json.dumps({"sources": [{"source": 1, "name": "source.pdf"}]})
    messages = build_catalog_conditional_recovery_rewrite_messages(
        "original question", metadata
    )
    measured = measure_catalog_prompt(counter, messages)
    assert isinstance(counter, Qwen4ChatTokenCounter)
    assert measured.tokenizer_identity == "qwen4-official-tokenizer-v1"

    try:
        with pytest.raises(RecoveryRewriteError) as too_large:
            rewriter.rewrite_bound_query(
                "original question",
                30,
                catalog_metadata=metadata + (" technical detail" * 20_000),
                catalog_id="semcat_test",
                snapshot_id="snap_test",
                catalog_document_count=1,
            )
        assert too_large.value.failure_reason == "prompt_budget_exceeded"
        assert not posted

        # The final adapter uses the same chat-template counter as the packer
        # and rejects a changed prompt hash before provider submission.
        with pytest.raises(RecoveryRewriteError) as mismatched:
            rewriter.rewrite_bound_query(
                "original question",
                30,
                catalog_metadata=metadata,
                catalog_id="semcat_test",
                snapshot_id="snap_test",
                catalog_document_count=1,
                catalog_input_tokens=measured.input_tokens,
                catalog_prompt_sha256="0" * 64,
                catalog_tokenizer_identity=measured.tokenizer_identity,
            )
        assert mismatched.value.failure_reason == "configuration_error"
        assert not posted
        assert resolved_artifact_paths
        assert set(resolved_artifact_paths) == {Path("/tmp/verified-qwen4-tokenizer")}
    finally:
        client.close()


def test_catalog_qwen_prompt_identity_and_provider_telemetry_survive_rewrite(
    monkeypatch,
):
    from offline_rag.recovery.catalog_token_counting import (
        QWEN4_ENCODING,
        measure_catalog_prompt,
    )
    from offline_rag.recovery.rewrite_prompt import (
        build_catalog_conditional_recovery_rewrite_messages,
    )
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    counter = _ExactQwenCounterFixture()
    settings = _settings(
        recovery_enabled=True,
        catalog_aware_query_rewrite=True,
        catalog_model_context_tokens=65_536,
        catalog_input_token_budget=16_384,
        catalog_tokenizer_encoding=QWEN4_ENCODING,
        catalog_tokenizer_artifacts_path=Path("/tmp/verified-qwen4-tokenizer"),
        max_output_tokens=1_200,
        catalog_context_safety_margin_tokens=256,
    )
    monkeypatch.setattr(
        "offline_rag.recovery.rewrite_provider.create_catalog_token_counter",
        lambda **kwargs: counter,
    )
    metadata = json.dumps({"sources": [{"source": 1, "name": "source.pdf"}]})
    messages = build_catalog_conditional_recovery_rewrite_messages(
        "original question", metadata
    )
    measured = measure_catalog_prompt(counter, messages)
    captured = {}

    def respond(request):
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {"content": '{"rewritten_query":"expanded terms"}'},
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 137,
                    "completion_tokens": 12,
                    "total_tokens": 149,
                },
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    rewriter = OpenAICompatibleRecoveryRewriter(settings, client=client)
    try:
        assert (
            rewriter.rewrite_bound_query(
                "original question",
                30,
                catalog_metadata=metadata,
                catalog_id="semcat_test",
                snapshot_id="snap_test",
                catalog_document_count=1,
                catalog_input_tokens=measured.input_tokens,
                catalog_prompt_sha256=measured.prompt_sha256,
                catalog_tokenizer_identity=measured.tokenizer_identity,
            )
            == "expanded terms"
        )
    finally:
        client.close()

    provenance = rewriter.last_catalog_provenance
    assert provenance["catalog_input_tokens"] == measured.input_tokens
    assert provenance["catalog_prompt_sha256"] == measured.prompt_sha256
    assert provenance["catalog_tokenizer_identity"] == measured.tokenizer_identity
    assert provenance["rewrite_provider_http_status"] == 200
    assert provenance["rewrite_provider_finish_reason"] == "stop"
    assert provenance["rewrite_provider_prompt_tokens"] == 137
    assert provenance["rewrite_provider_completion_tokens"] == 12
    assert provenance["rewrite_provider_total_tokens"] == 149
    assert provenance["catalog_reserved_context_tokens"] <= 65_536
    assert captured["body"]["max_tokens"] == 1_200


def test_bound_rewrite_uses_conditional_provenance_and_prompt() -> None:
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    settings = _settings(recovery_enabled=True)
    captured: dict[str, object] = {}

    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"message": {"content": '{"rewritten_query":"expanded terms"}'}}
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    rewriter = OpenAICompatibleRecoveryRewriter(settings, client=client)
    original_rewrite = rewriter._rewrite

    def capture(messages, **kwargs):
        captured["messages"] = messages
        captured["provenance"] = kwargs.get("provenance")
        return original_rewrite(messages, **kwargs)

    rewriter._rewrite = capture  # type: ignore[method-assign]
    try:
        assert rewriter.rewrite_bound_query("saline fluid", 30) == "expanded terms"
    finally:
        client.close()

    messages = captured["messages"]
    assert isinstance(messages, list)
    assert "Preserve its information need" in messages[0]["content"]
    provenance = captured["provenance"]
    assert provenance.prompt_contract == CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1
    assert (
        provenance.rewriter_config_hash
        == build_conditional_recovery_rewriter_config_hash(settings)
    )


def test_unapproved_endpoint_and_model_fail_closed() -> None:
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    bad_endpoint = _settings(
        recovery_enabled=True,
        base_url="http://evil.example/v1",
        approved_endpoints=["http://127.0.0.1:11434/v1"],
    )
    rewriter = OpenAICompatibleRecoveryRewriter(bad_endpoint)
    with pytest.raises(RecoveryRewriteError) as exc:
        rewriter.rewrite(
            RecoveryRewriteInputV1(
                original_query="q",
                sufficiency=sufficiency_ref_from_decision(sufficient=False),
                diagnostics=RecoveryDiagnosticsV1(evidence_unit_count=0),
            )
        )
    assert exc.value.failure_reason == "authorization_error"
    assert exc.value.provenance is not None
    assert exc.value.provenance.rewriter_config_hash.startswith("rrwcfg_")

    bad_model = _settings(
        recovery_enabled=True,
        model="not-approved",
        approved_models=["rewrite-model"],
    )
    rewriter2 = OpenAICompatibleRecoveryRewriter(bad_model)
    with pytest.raises(RecoveryRewriteError) as exc2:
        rewriter2.rewrite(
            RecoveryRewriteInputV1(
                original_query="q",
                sufficiency=sufficiency_ref_from_decision(sufficient=False),
                diagnostics=RecoveryDiagnosticsV1(evidence_unit_count=0),
            )
        )
    assert exc2.value.failure_reason == "authorization_error"


def test_network_policy_enforced_independently_of_allowlist() -> None:
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    # Public host present in allowlist must still fail localhost_only.
    settings = _settings(
        recovery_enabled=True,
        base_url="https://api.openai.com/v1",
        approved_endpoints=["https://api.openai.com/v1"],
        network_policy="localhost_only",
    )
    rewriter = OpenAICompatibleRecoveryRewriter(settings)
    with pytest.raises(RecoveryRewriteError) as exc:
        rewriter.rewrite(
            RecoveryRewriteInputV1(
                original_query="q",
                sufficiency=sufficiency_ref_from_decision(sufficient=False),
                diagnostics=RecoveryDiagnosticsV1(evidence_unit_count=0),
            )
        )
    assert exc.value.failure_reason == "authorization_error"
    assert "network_policy" in str(exc.value)

    local = _settings(
        recovery_enabled=True,
        base_url="http://127.0.0.1:11434/v1",
        approved_endpoints=["http://127.0.0.1:11434/v1"],
        network_policy="localhost_only",
    )
    # Authorization passes; transport may fail — only assert authorization itself.
    OpenAICompatibleRecoveryRewriter(local)._assert_authorized()

    docker_host = _settings(
        recovery_enabled=True,
        base_url="http://host.docker.internal:11434/v1",
        approved_endpoints=["http://host.docker.internal:11434/v1"],
        network_policy="localhost_only",
    )
    OpenAICompatibleRecoveryRewriter(docker_host)._assert_authorized()


def test_bound_rewrite_sends_valid_attempt_correlation_header() -> None:
    from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter

    settings = _settings(recovery_enabled=True)
    captured: dict[str, str] = {}

    def respond(request: httpx.Request) -> httpx.Response:
        captured["request_id"] = request.headers.get("X-Seneca-Request-ID", "")
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps({"rewritten_query": "expanded terms"})
                        }
                    }
                ]
            },
        )

    client = httpx.Client(transport=httpx.MockTransport(respond))
    rewriter = OpenAICompatibleRecoveryRewriter(settings, client=client)
    try:
        attempt_id = "rra_" + "a" * 32
        assert rewriter.rewrite_bound_query("q", 30, attempt_id=attempt_id) == (
            "expanded terms"
        )
        assert captured["request_id"] == attempt_id
        assert rewriter.rewrite_bound_query("q", 30, attempt_id="bad") == (
            "expanded terms"
        )
        assert captured["request_id"] == ""
    finally:
        client.close()

    left = _rewriter_settings(network_policy="localhost_only")
    right = _rewriter_settings(network_policy="private_network")
    assert build_recovery_rewriter_config_hash(
        left
    ) != build_recovery_rewriter_config_hash(right)


def test_rewrite_output_contract_fail_closed() -> None:
    with pytest.raises(RecoveryRewriteError):
        parse_recovery_rewrite_output("not-json")
    with pytest.raises(RecoveryRewriteError):
        parse_recovery_rewrite_output(json.dumps({"rewritten_query": ""}))
    with pytest.raises(RecoveryRewriteError):
        parse_recovery_rewrite_output(
            json.dumps({"rewritten_query": "ok", "extra": "nope"})
        )
    with pytest.raises(RecoveryRewriteError):
        parse_recovery_rewrite_output(json.dumps({"query": "wrong-key"}))
    ok = parse_recovery_rewrite_output(json.dumps({"rewritten_query": "same"}))
    assert ok.rewritten_query == "same"


def test_prompt_excludes_corpus_text_and_includes_diagnostics() -> None:
    diagnostics = RecoveryDiagnosticsV1(
        evidence_unit_count=0,
        anchor_count=0,
        stop_reason="no_anchors",
    )
    rewrite_input = RecoveryRewriteInputV1(
        original_query="what is max pressure?",
        sufficiency=sufficiency_ref_from_decision(sufficient=False),
        diagnostics=diagnostics,
    )
    messages = build_recovery_rewrite_messages(rewrite_input)
    blob = json.dumps(messages)
    assert "what is max pressure?" in blob
    assert "empty_context_v1" in blob or EMPTY_CONTEXT_GATE_V1 in blob
    assert SENTINEL not in blob
    assert "evidence_unit_count" in blob
    with pytest.raises(ValidationError):
        RecoveryDiagnosticsV1.model_validate({"chunk_text": SENTINEL})


def test_non_empty_initial_skips_rewrite_and_second_retrieval() -> None:
    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings, initial_units=[_unit()], rewritten_query="should-not-run"
    )
    result = orch.answer(query="pressure?", corpus_name="default")
    assert result.status == "answered"
    assert rewriter.rewrite_calls == 0
    assert assembler.assemble.call_count == 1
    assert fake.generate_calls == 1
    assert "retrieval_recovery" not in result.diagnostics


def test_disabled_recovery_skips_rewrite_on_empty() -> None:
    settings = _settings(recovery_enabled=False)
    orch, fake, rewriter, assembler = _orchestrator(
        settings, initial_units=[], rewritten_query="x"
    )
    result = orch.answer(query="pressure?", corpus_name="default")
    assert result.status == "insufficient_evidence"
    assert rewriter.rewrite_calls == 0
    assert assembler.assemble.call_count == 1
    assert fake.generate_calls == 0


def test_enabled_empty_recovers_and_generates_with_original_query() -> None:
    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings,
        initial_units=[],
        recovery_units=[_unit(text=SENTINEL)],
        rewritten_query="max operating pressure limit",
    )
    result = orch.answer(query="pressure?", corpus_name="default")
    assert result.status == "answered"
    assert rewriter.rewrite_calls == 1
    assert assembler.assemble.call_count == 2
    assert fake.generate_calls == 1
    assert result.query == "pressure?"
    assert result.diagnostics["retrieval_recovery"]["terminal_outcome"] == (
        RecoveryTerminalOutcomeV1.RECOVERED_EVIDENCE_SUFFICIENT.value
    )
    assert result.diagnostics["retrieval_recovery"]["rewrite_call_count"] == 1
    assert (
        result.diagnostics["retrieval_recovery"]["recovery_retrieval_attempt_count"]
        == 1
    )
    assert "api_key" not in json.dumps(result.diagnostics["retrieval_recovery"])
    # Sentinel evidence may be in generation path, but never in rewriter prompt.
    assert rewriter.last_messages is not None
    assert SENTINEL not in json.dumps(rewriter.last_messages)
    assert rewriter.last_input is not None
    assert rewriter.last_input.original_query == "pressure?"


def test_noop_rewrite_accepted() -> None:
    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings,
        initial_units=[],
        recovery_units=[_unit()],
        rewritten_query="pressure?",
    )
    result = orch.answer(query="pressure?", corpus_name="default")
    assert result.status == "answered"
    assert rewriter.rewrite_calls == 1
    assert assembler.assemble.call_count == 2
    assert fake.generate_calls == 1


def test_persistent_insufficiency_after_recovery() -> None:
    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings,
        initial_units=[],
        recovery_units=[],
        rewritten_query="broader query",
    )
    result = orch.answer(query="pressure?", corpus_name="default")
    assert result.status == "insufficient_evidence"
    assert result.abstention_reason == "empty_context"
    assert result.generator_invoked is False
    assert result.attempt_count == 0
    assert fake.generate_calls == 0
    assert rewriter.rewrite_calls == 1
    assert assembler.assemble.call_count == 2
    assert result.diagnostics["retrieval_recovery"]["terminal_outcome"] == (
        RecoveryTerminalOutcomeV1.INSUFFICIENT_AFTER_BOUNDED_RECOVERY.value
    )


def test_rewrite_failure_no_recovery_retrieval() -> None:
    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings,
        initial_units=[],
        raise_on_rewrite=RecoveryRewriteError(
            "boom", failure_reason="malformed_output"
        ),
    )
    with pytest.raises(GroundedAnswerError) as exc:
        orch.answer(query="pressure?", corpus_name="default")
    assert "retrieval recovery failed" in str(exc.value)
    assert exc.value.recovery_trace is not None
    trace = exc.value.recovery_trace
    assert trace["terminal_outcome"] == (
        RecoveryTerminalOutcomeV1.RECOVERY_PREPARATION_OR_EXECUTION_FAILED.value
    )
    assert trace["failure_reason"] == (
        RecoveryFailureReasonV1.REWRITE_PREPARATION_FAILED.value
    )
    assert trace["rewriter_config_hash"]
    assert trace["provider"]
    assert trace["model"]
    assert trace["normalized_endpoint"]
    assert trace["recovery_retrieval_attempt_count"] == 0
    assert "api_key" not in json.dumps(trace)
    assert rewriter.rewrite_calls == 1
    assert assembler.assemble.call_count == 1
    assert fake.generate_calls == 0


def test_missing_initial_lineage_terminals_as_rewrite_preparation_failed() -> None:
    settings = _settings(recovery_enabled=True)
    generator = FakeGenerator(
        default_response=json.dumps(
            {"abstain": False, "answer": "ok", "citation_ids": ["ev_A"]}
        )
    )
    rewriter = FakeRecoveryRewriter(settings, rewritten_query="r1")
    assembler = MagicMock()
    assembler.assemble.return_value = _context([], corpus_id=None)
    orch = GroundedAnswerOrchestrator(
        settings,
        context_assembler=assembler,
        generator=generator,
        recovery_rewriter=rewriter,
    )
    orch._require_ready = lambda _name: None  # type: ignore[method-assign]
    with pytest.raises(GroundedAnswerError) as exc:
        orch.answer(query="pressure?", corpus_name="default")
    assert exc.value.recovery_trace is not None
    trace = exc.value.recovery_trace
    assert trace["terminal_outcome"] == (
        RecoveryTerminalOutcomeV1.RECOVERY_PREPARATION_OR_EXECUTION_FAILED.value
    )
    assert trace["failure_reason"] == (
        RecoveryFailureReasonV1.REWRITE_PREPARATION_FAILED.value
    )
    assert rewriter.rewrite_calls == 0
    assert generator.generate_calls == 0


def test_recovered_context_latency_used_in_generation_provenance() -> None:
    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings,
        initial_units=[],
        recovery_units=[_unit()],
        rewritten_query="r1",
        initial_latency_total=11,
        recovery_latency_total=77,
    )
    result = orch.answer(query="pressure?", corpus_name="default")
    assert result.status == "answered"
    assert result.diagnostics["latency_ms"]["context"] == 77
    assert result.diagnostics["latency_ms"]["context_breakdown"]["total"] == 77
    assert fake.generate_calls == 1
    assert rewriter.rewrite_calls == 1
    assert assembler.assemble.call_count == 2


def test_recovery_execution_failure_no_retry() -> None:
    from offline_rag.context.assemble import HybridRerankContextError

    settings = _settings(recovery_enabled=True)
    orch, fake, rewriter, assembler = _orchestrator(
        settings,
        initial_units=[],
        rewritten_query="r1",
        raise_on_recovery_assemble=HybridRerankContextError("assemble failed"),
    )
    with pytest.raises(GroundedAnswerError) as exc:
        orch.answer(query="pressure?", corpus_name="default")
    assert exc.value.recovery_trace is not None
    assert exc.value.recovery_trace["failure_reason"] == (
        RecoveryFailureReasonV1.RECOVERY_EXECUTION_FAILED.value
    )
    assert rewriter.rewrite_calls == 1
    assert assembler.assemble.call_count == 2
    assert fake.generate_calls == 0


def test_lineage_mismatch_fails_closed() -> None:
    settings = _settings(recovery_enabled=True)
    generator = FakeGenerator(
        default_response=json.dumps(
            {"abstain": False, "answer": "ok", "citation_ids": ["ev_A"]}
        )
    )
    rewriter = FakeRecoveryRewriter(settings, rewritten_query="r1")
    assembler = MagicMock()
    calls = {"n": 0}

    def _assemble(*, query: str, corpus_name: str = "default", **_assemble_options):
        calls["n"] += 1
        if calls["n"] == 1:
            return _context([], query=query)
        bad = _context([_unit()], query=query)
        return bad.model_copy(update={"dense_index_id": "dense_OTHER"})

    assembler.assemble.side_effect = _assemble
    orch = GroundedAnswerOrchestrator(
        settings,
        context_assembler=assembler,
        generator=generator,
        recovery_rewriter=rewriter,
    )
    orch._require_ready = lambda _name: None  # type: ignore[method-assign]
    with pytest.raises(GroundedAnswerError) as exc:
        orch.answer(query="pressure?", corpus_name="default")
    assert exc.value.recovery_trace is not None
    assert exc.value.recovery_trace["failure_reason"] == (
        RecoveryFailureReasonV1.RECOVERY_EXECUTION_FAILED.value
    )
    assert generator.generate_calls == 0


def test_no_langgraph_dependency() -> None:
    pyproject = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "langgraph" not in pyproject.lower()
    recovery_src = REPO_ROOT / "src" / "offline_rag" / "recovery"
    for path in recovery_src.glob("*.py"):
        text = path.read_text(encoding="utf-8").lower()
        assert "import langgraph" not in text
        assert "from langgraph" not in text


def test_extra_diagnostic_fields_rejected() -> None:
    with pytest.raises(ValidationError):
        RecoveryRewriteInputV1.model_validate(
            {
                "original_query": "q",
                "sufficiency": sufficiency_ref_from_decision(
                    sufficient=False
                ).model_dump(mode="json"),
                "diagnostics": {"evidence_unit_count": 0},
                "metadata": {"anything": "no"},
            }
        )


def test_structured_output_model_forbids_extra_keys() -> None:
    with pytest.raises(ValidationError):
        RecoveryRewriteOutputV1.model_validate(
            {"rewritten_query": "ok", "note": "extra"}
        )


@pytest.mark.parametrize("strategy", ["r1", "r2"])
@pytest.mark.parametrize(
    ("reason", "remaining", "expect_recovery"),
    [
        ("insufficient_support", 60.0, True),
        ("conflicting_evidence", 60.0, False),
        ("model_declined", 60.0, False),
        ("insufficient_support", 9.0, False),
    ],
)
def test_bound_model_abstention_gets_one_scoped_recovery(
    strategy, reason, remaining, expect_recovery, monkeypatch
):
    from offline_rag.domain.generation import GroundedAnswerResult

    settings = _settings()
    settings.retrieval_recovery.enabled = True
    settings.retrieval_recovery.experimental_strategy = strategy
    orchestrator, _, _, assembler = _orchestrator(settings, initial_units=[_unit()])
    assembler.assemble.side_effect = [_context([_unit()]), _context([_unit("ev_B")])]
    initial = GroundedAnswerResult(
        query="pressure?",
        status="insufficient_evidence",
        abstention_reason="model_abstain",
        product_abstention_reason=reason,
        generation_config_hash="gen_test",
    )
    terminal = initial.model_copy(
        update={
            "status": "answered",
            "abstention_reason": None,
            "product_abstention_reason": None,
        }
    )
    executor = MagicMock(side_effect=[initial, terminal])
    monkeypatch.setattr(orchestrator._executor, "execute", executor)
    rewriter = MagicMock()
    rewriter.rewrite_bound_query.return_value = "maximum operating pressure"
    monkeypatch.setattr(
        "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
        lambda settings: rewriter,
    )
    binding = {
        "dense_index_id": "dense_x",
        "dense_collection_name": "collection_x",
        "lexical_index_id": "lex_x",
        "chunk_set_id": "chunkset_test",
        "corpus_id": "corpus_test",
        "document_ids": frozenset({"doc1"}),
    }
    result = orchestrator.run_grounded_query_core(
        retrieval_question="pressure?",
        answer_intent="What is the pressure?",
        product_v2=True,
        check_ready=False,
        allow_recovery=False,
        checkpoint=lambda stage: None,
        remaining_seconds=lambda: remaining,
        **binding,
    )
    if not expect_recovery:
        rewriter.rewrite_bound_query.assert_not_called()
        assert assembler.assemble.call_count == executor.call_count == 1
        assert result.product_abstention_reason == reason
        return
    assert result.status == "answered"
    assert result.diagnostics["retrieval_recovery"]["trigger"] == (
        "validated-insufficient-support-v1"
    )
    attempt_id = result.diagnostics["retrieval_recovery"]["attempt_id"]
    rewriter.rewrite_bound_query.assert_called_once_with(
        "pressure?", 60.0, attempt_id=attempt_id
    )
    assert assembler.assemble.call_count == executor.call_count == 2
    for call in assembler.assemble.call_args_list:
        assert {key: call.kwargs[key] for key in binding} == binding
        assert call.kwargs["query"] == "pressure?"
    assert (
        assembler.assemble.call_args.kwargs["search_query"]
        == "maximum operating pressure"
    )
    assert executor.call_args.kwargs["answer_intent"] == "What is the pressure?"


@pytest.mark.parametrize("initial_status", ["answered", "insufficient_evidence"])
def test_catalog_is_requested_only_for_eligible_recovery(initial_status, monkeypatch):
    from offline_rag.domain.generation import GroundedAnswerResult

    settings = _settings(
        recovery_enabled=True,
        catalog_aware_query_rewrite=True,
    )
    settings.retrieval_recovery.experimental_strategy = "r1"
    orchestrator, _, _, assembler = _orchestrator(
        settings,
        initial_units=[_unit("initial", "initial evidence")],
        recovery_units=[_unit("recovery", "recovery evidence")],
    )
    initial = GroundedAnswerResult(
        query="original question",
        status=initial_status,
        answer_text="supported" if initial_status == "answered" else None,
        abstention_reason=(None if initial_status == "answered" else "model_abstain"),
        product_abstention_reason=(
            None if initial_status == "answered" else "insufficient_support"
        ),
        generation_config_hash="generation-config-v1",
        generator_invoked=True,
    )
    recovered = initial.model_copy(
        update={
            "status": "answered",
            "answer_text": "supported after recovery",
            "abstention_reason": None,
            "product_abstention_reason": None,
        }
    )
    executor = MagicMock(
        side_effect=[initial] if initial_status == "answered" else [initial, recovered]
    )
    monkeypatch.setattr(orchestrator._executor, "execute", executor)
    rewriter = MagicMock()
    rewriter.rewrite_bound_query.return_value = "rewritten terms"
    monkeypatch.setattr(
        "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
        lambda _settings: rewriter,
    )
    catalog_provider = MagicMock(
        return_value={
            "catalog_metadata": '{"sources":[{"source_id":"doc1"}]}',
            "catalog_id": "catalog_exact_snapshot",
            "snapshot_id": "snapshot_exact",
            "catalog_document_count": 1,
            "catalog_metadata_candidate_count": 12,
            "catalog_metadata_included_count": 5,
            "catalog_metadata_omitted_count": 7,
            "catalog_input_tokens": 65005,
            "catalog_input_budget_tokens": 65024,
            "catalog_model_context_tokens": 65536,
            "catalog_output_reservation_tokens": 256,
            "catalog_tokenizer_encoding": "cl100k_base",
        }
    )

    result = orchestrator.run_grounded_query_core(
        retrieval_question="original question",
        answer_intent="original question",
        product_v2=True,
        check_ready=False,
        checkpoint=lambda _stage, _details=None: None,
        remaining_seconds=lambda: 60.0,
        semantic_catalog_provider=catalog_provider,
        snapshot_id="snapshot_exact",
        dense_index_id="dense_x",
        dense_collection_name="collection_x",
        lexical_index_id="lex_x",
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
        document_ids=frozenset({"doc1"}),
    )

    if initial_status == "answered":
        catalog_provider.assert_not_called()
        rewriter.rewrite_bound_query.assert_not_called()
        assembler.assemble.assert_called_once()
    else:
        catalog_provider.assert_called_once_with()
        rewriter.rewrite_bound_query.assert_called_once()
        rewrite_kwargs = rewriter.rewrite_bound_query.call_args.kwargs
        assert {
            key: rewrite_kwargs[key]
            for key in (
                "catalog_metadata",
                "catalog_id",
                "snapshot_id",
                "catalog_document_count",
            )
        } == {
            "catalog_metadata": '{"sources":[{"source_id":"doc1"}]}',
            "catalog_id": "catalog_exact_snapshot",
            "snapshot_id": "snapshot_exact",
            "catalog_document_count": 1,
        }
        assert not {
            "catalog_metadata_candidate_count",
            "catalog_metadata_included_count",
            "catalog_metadata_omitted_count",
            "catalog_input_budget_tokens",
            "catalog_model_context_tokens",
            "catalog_output_reservation_tokens",
            "catalog_tokenizer_encoding",
        }.intersection(rewrite_kwargs)
        assert rewrite_kwargs["catalog_input_tokens"] == 65005
        assert rewrite_kwargs["attempt_id"].startswith("rra_")
        assert result.status == "answered"
        assert (
            result.diagnostics["retrieval_recovery"]["semantic_catalog_snapshot_id"]
            == "snapshot_exact"
        )
        assert (
            result.diagnostics["retrieval_recovery"]["catalog_metadata_candidate_count"]
            == 12
        )


@pytest.mark.parametrize("recovery_status", ["answered", "insufficient_evidence"])
def test_opt_in_attempt_observer_retains_initial_and_recovery_observations(
    monkeypatch, recovery_status
):
    from offline_rag.domain.generation import GroundedAnswerResult

    settings = _settings(recovery_enabled=True)
    settings.retrieval_recovery.experimental_strategy = "r1"
    orchestrator, _, _, assembler = _orchestrator(
        settings,
        initial_units=[_unit("initial_unit", "initial passage")],
    )
    contexts = [
        _context([_unit("initial_unit", "initial passage")]),
        _context([_unit("recovery_unit", "recovery passage")]),
    ]
    candidate_pools = [
        (
            HybridCandidate(
                rank=1,
                score=0.9,
                chunk_id="initial_candidate",
                document_id="doc1",
                text="initial candidate",
                fusion=FusionProvenance(
                    rrf_score=0.9,
                    dense_rank=1,
                    dense_score=0.91,
                    lexical_rank=2,
                    lexical_score=0.71,
                ),
            ),
        ),
        (
            HybridCandidate(
                rank=1,
                score=0.8,
                chunk_id="recovery_candidate",
                document_id="doc1",
                text="recovery candidate",
                fusion=FusionProvenance(rrf_score=0.8),
            ),
        ),
    ]

    def assemble_with_pool(**kwargs):
        pool = candidate_pools.pop(0)
        kwargs["capture_pool"](pool)
        retrieval_callback = kwargs["capture_retrieval"]
        candidate = pool[0]
        retrieval_callback(
            (
                DenseCandidate(
                    rank=1,
                    score=0.91,
                    chunk_id=candidate.chunk_id,
                    document_id=candidate.document_id,
                    text=candidate.text,
                ),
            ),
            (
                LexicalCandidate(
                    rank=2,
                    score=0.71,
                    chunk_id=candidate.chunk_id,
                    document_id=candidate.document_id,
                    text=candidate.text,
                ),
            ),
            pool,
        )
        return contexts.pop(0)

    assembler.assemble.side_effect = assemble_with_pool
    initial = GroundedAnswerResult(
        query="original intent",
        status="insufficient_evidence",
        abstention_reason="model_abstain",
        product_abstention_reason="insufficient_support",
        generation_config_hash="generation-config-v1",
        generator_invoked=True,
    )
    recovered = GroundedAnswerResult(
        query="original intent",
        status=recovery_status,
        answer_text="supported answer" if recovery_status == "answered" else None,
        abstention_reason=(None if recovery_status == "answered" else "model_abstain"),
        product_abstention_reason=(
            None if recovery_status == "answered" else "insufficient_support"
        ),
        generation_config_hash="generation-config-v1",
        generator_invoked=True,
    )
    monkeypatch.setattr(
        orchestrator._executor,
        "execute",
        MagicMock(side_effect=[initial, recovered]),
    )
    rewriter = MagicMock()
    rewriter.rewrite_bound_query.return_value = "expanded retrieval terms"
    monkeypatch.setattr(
        "offline_rag.generation.orchestrate.OpenAICompatibleRecoveryRewriter",
        lambda _settings: rewriter,
    )
    bindings = EvaluationSnapshotBindingV1(
        workspace_id="workspace-test",
        workspace_revision=4,
        snapshot_id="snapshot-test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        dense_index_id="dense_x",
        lexical_index_id="lex_x",
        selected_document_ids=["doc1"],
    )
    collector = ConditionalRecoveryAttemptCollector(
        case_id="case-test",
        original_question="original intent",
        bindings=bindings,
    )
    result = orchestrator.run_grounded_query_core(
        retrieval_question="original intent",
        answer_intent="original intent",
        product_v2=True,
        check_ready=False,
        allow_recovery=False,
        checkpoint=lambda _stage: None,
        remaining_seconds=lambda: 60.0,
        provider_correlation_id="request-test",
        attempt_observer=collector.observe,
        dense_index_id="dense_x",
        dense_collection_name="collection-test",
        lexical_index_id="lex_x",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        document_ids=frozenset({"doc1"}),
    )

    observation = collector.seal()
    assert result.status == recovery_status
    assert [attempt.role for attempt in observation.attempts] == [
        "initial",
        "recovery",
    ]
    assert [attempt.generation.status for attempt in observation.attempts] == [
        "insufficient_evidence",
        recovery_status,
    ]
    assert [
        attempt.evidence_units[0].evidence_unit_id for attempt in observation.attempts
    ] == ["initial_unit", "recovery_unit"]
    assert observation.attempts[1].retrieval_query == "expanded retrieval terms"
    assert observation.attempts[0].input_candidate_chunk_ids == ["initial_candidate"]
    assert observation.attempts[1].input_candidate_chunk_ids == ["recovery_candidate"]
    assert observation.attempts[0].input_candidates[0].dense_rank == 1
    assert observation.attempts[1].input_candidates[0].fused_score == 0.8
    assert observation.attempts[1].fused_candidates[0].chunk_id == "recovery_candidate"
    assert observation.attempts[0].dense_candidates[0].rank == 1
    assert observation.attempts[1].lexical_candidates[0].rank == 2
    assert observation.attempts[1].rewrite_prompt_contract == (
        CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1
    )
    assert observation.request_id == "request-test"


def test_attempt_observation_rejects_evidence_outside_frozen_scope():
    from offline_rag.generation.attempt_observation import GenerationAttemptEventV1

    collector = ConditionalRecoveryAttemptCollector(
        case_id="case-test",
        original_question="question",
        bindings=EvaluationSnapshotBindingV1(
            workspace_id="workspace-test",
            workspace_revision=4,
            snapshot_id="snapshot-test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            dense_index_id="dense_x",
            lexical_index_id="lex_x",
            selected_document_ids=["doc1"],
        ),
    )
    context = _context([_unit("foreign_unit", "foreign passage")])
    context.evidence_units[0].document_id = "doc2"
    with pytest.raises(ValueError, match="escaped the frozen source scope"):
        collector.observe(
            GenerationAttemptEventV1(
                request_id="request-test",
                attempt_id="initial",
                role="initial",
                retrieval_query="question",
                context=context,
                result=None,
                input_candidate_chunk_ids=(),
                input_candidates=(),
                fused_candidates=(),
                dense_candidates=(),
                lexical_candidates=(),
                context_latency_ms=1,
                generation_latency_ms=None,
            )
        )


def test_attempt_observation_retains_sanitized_generation_failure_diagnostics():
    from offline_rag.domain.generation import GroundedAnswerResult
    from offline_rag.generation.attempt_observation import GenerationAttemptEventV1

    collector = ConditionalRecoveryAttemptCollector(
        case_id="case-test",
        original_question="question",
        bindings=EvaluationSnapshotBindingV1(
            workspace_id="workspace-test",
            workspace_revision=4,
            snapshot_id="snapshot-test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            dense_index_id="dense_x",
            lexical_index_id="lex_x",
            selected_document_ids=["doc1"],
        ),
    )
    result = GroundedAnswerResult(
        query="question",
        status="generation_failed",
        generation_failure_reason="provider_error",
        generation_config_hash="generation-config-v1",
        generator_invoked=True,
        diagnostics={
            "trace_diagnostics": {
                "provider_failure_class": "provider_error",
                "provider_http_status": 503,
                "provider_error_type": "HTTPStatusError",
                "provider_error_code": "overloaded",
                "stage_latency_ms": {"prompt_assembly": 12, "generation": 31},
            }
        },
    )
    collector.observe(
        GenerationAttemptEventV1(
            request_id="request-test",
            attempt_id="initial",
            role="initial",
            retrieval_query="question",
            context=_context([_unit("unit", "passage")]),
            result=result,
            input_candidate_chunk_ids=(),
            input_candidates=(),
            fused_candidates=(),
            dense_candidates=(),
            lexical_candidates=(),
            context_latency_ms=9,
            generation_latency_ms=43,
        )
    )

    generation = collector.seal().attempts[0].generation
    assert generation is not None
    assert generation.provider_failure_class == "provider_error"
    assert generation.provider_http_status == 503
    assert generation.provider_error_type == "HTTPStatusError"
    assert generation.provider_error_code == "overloaded"
    assert generation.stage_timings_ms == {"prompt_assembly": 12, "generation": 31}


def test_snapshot_bound_evaluation_executor_retains_attempt_result(
    tmp_path, monkeypatch
):
    from offline_rag.app.workspace.semantic_catalog import CatalogMetadataBuildResult
    from offline_rag.domain.generation import GroundedAnswerResult
    from offline_rag.generation.attempt_observation import GenerationAttemptEventV1

    settings = _settings(recovery_enabled=True)
    settings.retrieval_recovery.experimental_strategy = "r1"
    settings.retrieval_recovery.rewriter.catalog_aware_query_rewrite = True
    binding = SimpleNamespace(
        corpus_name="well-logging",
        snapshot_id="snapshot-test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        dense_index_id="dense_x",
        lexical_index_id="lex_x",
        source_name_by_document_id=lambda: {"doc1": "source.pdf"},
    )
    result = GroundedAnswerResult(
        query="original intent",
        status="insufficient_evidence",
        abstention_reason="model_abstain",
        product_abstention_reason="insufficient_support",
        generation_config_hash="generation-config-v1",
        generator_invoked=True,
    )
    runtime = SimpleNamespace(binding=binding, settings=settings)
    catalog_result = CatalogMetadataBuildResult(
        metadata_json='{"sources":[{"source":1,"metadata":[]}]}',
        catalog_id="semcat_" + "f" * 64,
        source_count=1,
        metadata_candidate_count=4,
        metadata_included_count=3,
        metadata_omitted_count=1,
        input_tokens=91,
    )
    monkeypatch.setattr(
        "offline_rag.evaluation.conditional_recovery_execution.build_scoped_rewrite_catalog_metadata",
        lambda *args, **kwargs: catalog_result,
    )
    catalog_observation = {}

    def answer(**kwargs):
        catalog_observation.update(kwargs["semantic_catalog_provider"]())
        kwargs["attempt_observer"](
            GenerationAttemptEventV1(
                request_id=kwargs["provider_correlation_id"],
                attempt_id="initial",
                role="initial",
                retrieval_query=kwargs["retrieval_question"],
                context=_context([_unit("initial_unit", "initial passage")]),
                result=result,
                input_candidate_chunk_ids=("candidate-1", "candidate-2"),
                input_candidates=(),
                fused_candidates=(),
                dense_candidates=(),
                lexical_candidates=(),
                context_latency_ms=10,
                generation_latency_ms=20,
                semantic_catalog_id=catalog_result.catalog_id,
                semantic_catalog_snapshot_id="snapshot-test",
                semantic_catalog_document_count=1,
                catalog_metadata_candidate_count=4,
                catalog_metadata_included_count=3,
                catalog_metadata_omitted_count=1,
                rewrite_input_tokens=91,
            )
        )
        return result

    runtime.answer = answer
    case_bindings = EvaluationSnapshotBindingV1(
        workspace_id="workspace-test",
        workspace_revision=4,
        snapshot_id="snapshot-test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        dense_index_id="dense_x",
        lexical_index_id="lex_x",
        selected_document_ids=["doc1"],
    )
    execution = execute_conditional_recovery_case(
        runtime,
        case_id="case-test",
        original_question="original intent",
        bindings=case_bindings,
        document_ids=frozenset({"doc1"}),
        checkpoint=lambda _stage: None,
        remaining_seconds=lambda: 60.0,
    )
    assert execution.result is result
    assert execution.observation is not None
    assert execution.observation.attempts[0].input_candidate_chunk_ids == [
        "candidate-1",
        "candidate-2",
    ]
    assert catalog_observation["catalog_id"] == catalog_result.catalog_id
    assert catalog_observation["snapshot_id"] == "snapshot-test"
    assert catalog_observation["catalog_document_count"] == 1
    assert (
        execution.observation.attempts[0].semantic_catalog_id
        == catalog_result.catalog_id
    )
    assert execution.observation.attempts[0].rewrite_input_tokens == 91
    stored = persist_conditional_recovery_observation(
        execution.observation,
        tmp_path / "isolated-run",
    )
    persisted = json.loads(stored.read_text(encoding="utf-8"))
    assert persisted["attempts"][0]["evidence_units"][0]["text"] == ("initial passage")
    assert "prompt" not in persisted["attempts"][0]


def test_snapshot_bound_evaluation_executor_rejects_wrong_snapshot():
    settings = _settings(recovery_enabled=True)
    settings.retrieval_recovery.experimental_strategy = "r1"
    runtime = SimpleNamespace(
        binding=SimpleNamespace(
            snapshot_id="snapshot-actual",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            dense_index_id="dense_x",
            lexical_index_id="lex_x",
            source_name_by_document_id=lambda: {"doc1": "source.pdf"},
        ),
        settings=settings,
        answer=MagicMock(),
    )
    with pytest.raises(ValueError, match="does not match acquired snapshot"):
        execute_conditional_recovery_case(
            runtime,
            case_id="case-test",
            original_question="original intent",
            bindings=EvaluationSnapshotBindingV1(
                workspace_id="workspace-test",
                workspace_revision=4,
                snapshot_id="snapshot-other",
                corpus_id="corpus_test",
                chunk_set_id="chunkset_test",
                dense_index_id="dense_x",
                lexical_index_id="lex_x",
                selected_document_ids=["doc1"],
            ),
            document_ids=frozenset({"doc1"}),
            checkpoint=lambda _stage: None,
            remaining_seconds=lambda: 60.0,
        )
    runtime.answer.assert_not_called()

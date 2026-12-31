"""P1 QualifiedEmbeddingRuntime lifecycle tests."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from offline_rag.core.ids import MODEL_QUERY_PROMPT_V1, RAW_QUERY_V1
from offline_rag.dense.embedding_artifacts import (
    RepresentationInspection,
    RepresentationReadiness,
    RepresentationReasonCode,
)
from offline_rag.dense.embedding_runtime import (
    QualifiedEmbeddingRuntime,
    QualifiedEmbeddingRuntimeError,
    RuntimeFailureKind,
    RuntimeState,
)
from offline_rag.dense.execution_profile import (
    CPU_ONNX_FP32_V1,
    CUDA_FP16_V1,
    EmbeddingProfileResolution,
)
from offline_rag.retrieval.computations import RetrievalComputations


def _resolution() -> EmbeddingProfileResolution:
    return EmbeddingProfileResolution(
        configured_device="cpu",
        configured_precision="native",
        profile=CPU_ONNX_FP32_V1,
        selection_reason="explicit_cpu_onnx_fp32",
        cuda_available=False,
        torch_cuda_build=None,
        selected_representation_status="ready",
    )


def _rep() -> RepresentationInspection:
    return RepresentationInspection(
        representation_id="onnx_fp32_v1",
        readiness=RepresentationReadiness.READY,
        reason_code=RepresentationReasonCode.OK,
        reason="ok",
        root=Path("/tmp"),
        instance_path=Path("/tmp"),
        graph_file_name="onnx/model.onnx",
    )


class _FakeBackend:
    def __init__(self, *, fail_init: bool = False, fail_exec: bool = False) -> None:
        if fail_init:
            raise RuntimeError("init boom")
        self.fail_exec = fail_exec
        self.calls = 0

    def embed_documents(self, texts):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self.fail_exec:
            raise RuntimeError("exec boom")
        return [[0.1] * 8 for _ in texts]

    def embed_query(self, text):  # type: ignore[no-untyped-def]
        self.calls += 1
        if self.fail_exec:
            raise RuntimeError("exec boom")
        return [0.1] * 8

    def release(self) -> None:
        return None


def _runtime(factory) -> QualifiedEmbeddingRuntime:  # type: ignore[no-untyped-def]
    return QualifiedEmbeddingRuntime(
        profile_resolution=_resolution(),
        representation=_rep(),
        model_id="Qwen/Qwen3-Embedding-0.6B",
        model_revision="97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        dimension=8,
        normalize=True,
        query_text_contract="raw-query-v1",
        backend_factory=factory,
    )


class _QueryObservationBackend:
    def __init__(self, *, rendered_prefix: str | None = "rendered:") -> None:
        self.rendered_prefix = rendered_prefix
        self.rendered_queries: list[str] = []
        self.embedding_queries: list[str] = []

    def effective_query_input(self, text: str) -> dict[str, str]:
        self.rendered_queries.append(text)
        if self.rendered_prefix is None:
            raise AssertionError("unsupported renderer must not be called")
        return {"model_input": self.rendered_prefix + text}

    def embed_query(self, text: str) -> list[float]:
        self.embedding_queries.append(text)
        return [0.25, 0.75]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[0.25, 0.75] for _ in texts]

    def release(self) -> None:
        return None


def _query_observation_runtime(
    backend: _QueryObservationBackend,
    *,
    query_text_contract: str = RAW_QUERY_V1,
    installed_manifest: dict[str, object] | None = None,
) -> QualifiedEmbeddingRuntime:
    representation = RepresentationInspection(
        representation_id="torch_st_v1",
        readiness=RepresentationReadiness.READY,
        reason_code=(
            RepresentationReasonCode.LEGACY_TORCH_READY
            if installed_manifest is None
            else RepresentationReasonCode.OK
        ),
        reason="legacy torch root ready" if installed_manifest is None else "ok",
        root=Path("/tmp/qwen3"),
        instance_path=Path("/tmp/qwen3"),
        installed_manifest=installed_manifest,
    )
    resolution = EmbeddingProfileResolution(
        configured_device="auto",
        configured_precision="native",
        profile=CUDA_FP16_V1,
        selection_reason="auto_cuda_fp16",
        cuda_available=True,
        torch_cuda_build="13.0",
        selected_representation_status="READY",
    )
    return QualifiedEmbeddingRuntime(
        profile_resolution=resolution,
        representation=representation,
        model_id="Qwen/Qwen3-Embedding-0.6B",
        model_revision="97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        dimension=1024,
        normalize=True,
        query_text_contract=query_text_contract,
        backend_factory=lambda: backend,
    )


@pytest.mark.parametrize("query_text_contract", [RAW_QUERY_V1, MODEL_QUERY_PROMPT_V1])
def test_legacy_torch_runtime_exposes_rendered_query_without_reuse_profile(
    query_text_contract: str,
) -> None:
    query = "magnetic resonance noise in saline fluid"
    backend = _QueryObservationBackend()
    runtime = _query_observation_runtime(
        backend, query_text_contract=query_text_contract
    )

    rendered, profile = runtime.describe_query_computation(query)

    assert rendered == {
        "model_input": f"rendered:{query}",
        "encoding": query_text_contract,
    }
    assert profile is None
    assert backend.rendered_queries == [query]
    assert backend.embedding_queries == []


def test_null_profile_records_inputs_but_never_reuses_computation() -> None:
    query = "magnetic resonance noise in saline fluid"
    backend = _QueryObservationBackend()
    runtime = _query_observation_runtime(backend)
    computations_observed = []
    computations = RetrievalComputations(
        max_entries=8, observe=computations_observed.append
    )

    for _ in range(2):
        inputs, profile = runtime.describe_query_computation(query)
        result = computations.compute(
            "query_embedding",
            runtime,
            inputs=inputs,
            profile=profile,
            work=lambda: runtime.embed_query(query),
        )
        assert result == [0.25, 0.75]

    assert len(backend.embedding_queries) == 2
    assert len(computations_observed) == 2
    assert all(
        item.inputs["model_input"] == f"rendered:{query}"
        for item in computations_observed
    )
    assert all(item.profile is None for item in computations_observed)
    assert all(
        item.identity is None and not item.reused for item in computations_observed
    )


def test_manifest_backed_runtime_preserves_qualified_computation_reuse() -> None:
    query = "magnetic resonance noise in saline fluid"
    backend = _QueryObservationBackend()
    manifest = {"representation_id": "torch_st_v1", "artifact": "verified"}
    runtime = _query_observation_runtime(backend, installed_manifest=manifest)
    computations_observed = []
    computations = RetrievalComputations(
        max_entries=8, observe=computations_observed.append
    )

    rendered, profile = runtime.describe_query_computation(query)
    assert rendered == {
        "model_input": f"rendered:{query}",
        "encoding": RAW_QUERY_V1,
    }
    assert profile is not None
    assert profile["verified_representation_manifest"] == manifest
    for _ in range(2):
        computations.compute(
            "query_embedding",
            runtime,
            inputs=rendered,
            profile=profile,
            work=lambda: runtime.embed_query(query),
        )

    assert backend.embedding_queries == [query]
    assert [item.reused for item in computations_observed] == [False, True]


def test_missing_query_renderer_remains_unsupported_and_embedding_works() -> None:
    class BackendWithoutRenderer(_QueryObservationBackend):
        effective_query_input = None

    backend = BackendWithoutRenderer()
    runtime = _query_observation_runtime(backend)

    assert runtime.describe_query_computation("query") == (None, None)
    assert backend.rendered_queries == []
    assert runtime.embed_query("query") == [0.25, 0.75]
    assert backend.embedding_queries == ["query"]


def test_construction_unloaded_and_observe_does_not_load() -> None:
    """C1 + C7: clean construction; reading classification is passive."""
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        return _FakeBackend()

    rt = _runtime(factory)
    assert rt.state is RuntimeState.UNLOADED
    assert rt.failure_kind is None
    assert rt.failure_reason is None
    assert rt.observe_execution_facts() == {"dtype": None, "attention_backend": None}
    assert rt.state is RuntimeState.UNLOADED
    assert rt.failure_kind is None
    assert rt.failure_reason is None
    assert calls["n"] == 0
    assert rt.backend_factory_calls == 0


def test_first_call_loads_ready() -> None:
    """C2: successful load leaves failure_kind None."""
    rt = _runtime(lambda: _FakeBackend())
    out = rt.embed_query("q")
    assert len(out) == 8
    assert rt.state is RuntimeState.READY
    assert rt.failure_kind is None
    assert rt.failure_reason is None
    assert rt.backend_factory_calls == 1


def test_execution_batch_facts_are_exposed_through_qualified_runtime() -> None:
    backend = _FakeBackend()
    backend.last_execution_batch_sizes = [20, 3, 9]
    backend.last_execution_padded_token_workload = 121
    rt = _runtime(lambda: backend)

    assert rt.embed_documents(["a", "b"])

    assert rt.last_execution_batch_sizes == [20, 3, 9]
    assert rt.last_execution_padded_token_workload == 121


def test_concurrent_first_calls_single_factory() -> None:
    barrier = threading.Barrier(2)
    started = threading.Event()

    class SlowBackend(_FakeBackend):
        def __init__(self) -> None:
            started.set()
            time.sleep(0.05)
            super().__init__()

    rt = _runtime(SlowBackend)
    results: list[object] = []
    errors: list[BaseException] = []

    def worker() -> None:
        barrier.wait()
        try:
            results.append(rt.embed_query("q"))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=worker) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(results) == 2
    assert rt.backend_factory_calls == 1
    assert rt.state is RuntimeState.READY
    assert rt.failure_kind is None


def test_init_failure_is_terminal() -> None:
    """C3 + C5: initialization failure classification is typed and immutable."""
    rt = _runtime(lambda: _FakeBackend(fail_init=True))
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="initialization failed"):
        rt.embed_query("q")
    assert rt.state is RuntimeState.FAILED
    assert rt.failure_kind is RuntimeFailureKind.INITIALIZATION
    assert rt.failure_reason is not None
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="FAILED"):
        rt.embed_query("q")
    assert rt.state is RuntimeState.FAILED
    assert rt.failure_kind is RuntimeFailureKind.INITIALIZATION
    assert rt.backend_factory_calls == 1


def test_deferred_heavy_init_failure_is_initialization() -> None:
    """IR-001 F001: heavy materialization after wrapper construct stays INITIALIZATION."""

    class DeferredHeavyBackend:
        def __init__(self) -> None:
            self.materialized = False

        def ensure_initialized(self) -> None:
            raise RuntimeError("heavy session construct failed")

        def embed_query(self, text):  # type: ignore[no-untyped-def]
            raise AssertionError("encode must not run after init failure")

        def embed_documents(self, texts):  # type: ignore[no-untyped-def]
            raise AssertionError("encode must not run after init failure")

        def release(self) -> None:
            return None

    rt = _runtime(DeferredHeavyBackend)
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="initialization failed"):
        rt.embed_query("q")
    assert rt.state is RuntimeState.FAILED
    assert rt.failure_kind is RuntimeFailureKind.INITIALIZATION
    assert "heavy session construct failed" in (rt.failure_reason or "")


def test_exec_failure_after_successful_heavy_init() -> None:
    """IR-001 F001: only post-READY encode failures are EXECUTION."""

    class HeavyThenExecFail:
        def __init__(self) -> None:
            self.ready = False

        def ensure_initialized(self) -> None:
            self.ready = True

        def embed_query(self, text):  # type: ignore[no-untyped-def]
            assert self.ready
            raise RuntimeError("encode boom")

        def embed_documents(self, texts):  # type: ignore[no-untyped-def]
            assert self.ready
            raise RuntimeError("encode boom")

        def release(self) -> None:
            return None

    rt = _runtime(HeavyThenExecFail)
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="execution failed"):
        rt.embed_query("q")
    assert rt.state is RuntimeState.FAILED
    assert rt.failure_kind is RuntimeFailureKind.EXECUTION


def test_exec_failure_is_terminal() -> None:
    """C4 + C5: execution failure classification is typed and immutable."""
    rt = _runtime(lambda: _FakeBackend(fail_exec=True))
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="execution failed"):
        rt.embed_query("q")
    assert rt.state is RuntimeState.FAILED
    assert rt.failure_kind is RuntimeFailureKind.EXECUTION
    assert rt.failure_reason is not None
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="FAILED"):
        rt.embed_documents(["a"])
    assert rt.state is RuntimeState.FAILED
    assert rt.failure_kind is RuntimeFailureKind.EXECUTION
    assert rt.backend_factory_calls == 1


def test_caller_validation_does_not_poison() -> None:
    """C6: caller validation must not set failure_kind or FAILED."""
    rt = _runtime(lambda: _FakeBackend())
    with pytest.raises(TypeError):
        rt.embed_query(123)  # type: ignore[arg-type]
    assert rt.state is RuntimeState.UNLOADED
    assert rt.failure_kind is None
    assert rt.failure_reason is None
    with pytest.raises(TypeError):
        rt.embed_documents("not-a-sequence")  # type: ignore[arg-type]
    assert rt.state is RuntimeState.UNLOADED
    assert rt.failure_kind is None
    assert rt.embed_query("ok")
    assert rt.state is RuntimeState.READY
    assert rt.failure_kind is None
    with pytest.raises(TypeError):
        rt.embed_documents(["ok", 1])  # type: ignore[list-item]
    assert rt.state is RuntimeState.READY
    assert rt.failure_kind is None


def test_close_does_not_manufacture_failure_kind() -> None:
    rt = _runtime(lambda: _FakeBackend())
    rt.embed_query("q")
    rt.close()
    assert rt.state is RuntimeState.CLOSED
    assert rt.failure_kind is None
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="CLOSED"):
        rt.embed_query("q")
    assert rt.failure_kind is None


def test_close_is_terminal() -> None:
    rt = _runtime(lambda: _FakeBackend())
    rt.embed_query("q")
    rt.close()
    assert rt.state is RuntimeState.CLOSED
    with pytest.raises(QualifiedEmbeddingRuntimeError, match="CLOSED"):
        rt.embed_query("q")


def test_no_global_inference_mutex_attribute() -> None:
    rt = _runtime(lambda: _FakeBackend())
    assert not hasattr(rt, "_inference_lock")
    assert not hasattr(rt, "_encode_lock")

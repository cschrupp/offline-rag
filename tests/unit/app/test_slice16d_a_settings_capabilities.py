"""Slice 16D-A — capabilities, product settings precedence, endpoint policy."""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from fastapi.testclient import TestClient
from starlette.requests import Request

from offline_rag.api.app import create_app
from offline_rag.api.settings import (
    GenerationProbeRequest,
    GenerationSaveRequest,
    get_generation_settings,
    probe_generation_settings,
    save_generation_settings,
)
from offline_rag.app.endpoint_policy import (
    EndpointPolicyError,
    validate_endpoint_network_policy,
)
from offline_rag.app.errors import AppError, ErrorCode
from offline_rag.app.product_settings import (
    SenecaGenerationBody,
    SenecaGenerationSettingsFile,
    generation_field_locks,
    generation_overlay_from_product_settings,
    generation_settings_mode,
    read_product_generation_settings,
    write_product_generation_settings,
)
from offline_rag.app.runtime import (
    ApplicationRuntime,
    ResourceFactories,
    RuntimeState,
)
from offline_rag.config import ConfigError, load_settings
from offline_rag.config.models import AppSettings
from offline_rag.dense.embedder import FakeEmbedder
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.generation.protocol import GeneratorProbeResult
from offline_rag.ingestion.docling_artifacts import write_provisioning_manifest

REPO_ROOT = Path(__file__).resolve().parents[3]
BASE_YAML = REPO_ROOT / "config" / "base.yaml"
TIKTOKEN_SRC = REPO_ROOT / "models" / "tokenizers" / "tiktoken"
APPROVED_MODEL = "local-test-model"
APPROVED_ENDPOINT = "http://127.0.0.1:11434/v1"


class _Closeable:
    def close(self) -> None:
        return None


def _provision_assets(settings: AppSettings) -> None:
    settings.paths.docling_artifacts.mkdir(parents=True, exist_ok=True)
    (settings.paths.docling_artifacts / "placeholder.bin").write_bytes(b"unit")
    write_provisioning_manifest(settings.paths.docling_artifacts, docling_version="test")
    if not (TIKTOKEN_SRC / "offline-rag-tokenizer.json").exists():
        pytest.skip("tiktoken artifacts not provisioned")
    import shutil

    if settings.paths.tokenizer_artifacts.exists():
        shutil.rmtree(settings.paths.tokenizer_artifacts)
    shutil.copytree(TIKTOKEN_SRC, settings.paths.tokenizer_artifacts)


def _settings(
    tmp_path: Path,
    *,
    environ: dict[str, str] | None = None,
    yaml_paths: list[Path] | None = None,
) -> AppSettings:
    env = {
        "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
        "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
        "OFFLINE_RAG_STRICT_OFFLINE": "true",
        **(environ or {}),
    }
    settings = load_settings(
        yaml_paths=yaml_paths if yaml_paths is not None else [BASE_YAML],
        environ=env,
    )
    generation = settings.generation.model_copy(
        update={
            "enabled": True,
            "base_url": APPROVED_ENDPOINT,
            "model": APPROVED_MODEL,
            "approved_endpoints": [APPROVED_ENDPOINT],
            "approved_models": [APPROVED_MODEL],
        }
    )
    settings = settings.model_copy(
        update={
            "generation": generation,
            "reranker": settings.reranker.model_copy(update={"enabled": False}),
        }
    )
    _provision_assets(settings)
    return settings


def _settings_for_settings_api(
    tmp_path: Path,
    *,
    environ: dict[str, str],
    overrides: dict[str, object] | None = None,
) -> AppSettings:
    """Build Settings API inputs without provisioned model assets."""
    settings = load_settings(
        yaml_paths=[BASE_YAML], environ=environ, overrides=overrides
    )
    return settings.model_copy(
        update={"reranker": settings.reranker.model_copy(update={"enabled": False})}
    )


def _runtime(settings: AppSettings) -> ApplicationRuntime:
    embedder = FakeEmbedder(dimension=8, normalize=True)

    def _qdrant(s: AppSettings) -> QdrantLocalBackend:
        return QdrantLocalBackend(s.paths.qdrant_storage)

    return ApplicationRuntime(
        settings=settings,
        factories=ResourceFactories(
            embedder=lambda _s: embedder,
            reranker=lambda _s: None,
            generator_client=lambda _s: _Closeable(),
            qdrant=_qdrant,
        ),
    )


def _client(settings: AppSettings) -> TestClient:
    return TestClient(create_app(runtime=_runtime(settings)))


def _settings_api_request(settings: AppSettings) -> tuple[ApplicationRuntime, Request]:
    """Build a ready fake runtime request without app startup or model assets."""
    runtime = _runtime(settings)
    runtime.state = RuntimeState.READY
    app = create_app(runtime=runtime)
    request = Request(
        {
            "type": "http",
            "app": app,
            "method": "GET",
            "path": "/v1/settings/generation",
            "headers": [],
            "query_string": b"",
        }
    )
    return runtime, request


def test_base_yaml_exposes_capacity_defaults() -> None:
    payload = yaml.safe_load(BASE_YAML.read_text(encoding="utf-8"))
    api = payload["api"]
    assert api["max_files_per_ingest"] == 32
    assert api["max_bytes_per_document"] == 26_214_400
    assert api["max_pdf_bytes_per_document"] == 94_371_840
    assert api["max_total_upload_bytes"] == 104_857_600
    assert api["max_active_source_bytes_per_workspace"] is None
    assert payload["paths"]["product_settings"] == "data/settings"


@pytest.mark.parametrize("input_k", [29, 31])
def test_nomination_policy_rejects_incompatible_reranker_budget(input_k: int) -> None:
    with pytest.raises(ValueError, match="reranker.input_k=30"):
        AppSettings.model_validate(
            {
                "retrieval_quality": {
                    "candidate_depth": 256,
                    "candidate_nomination_enabled": True,
                },
                "reranker": {"enabled": True, "input_k": input_k},
            }
        )


def test_nomination_policy_requires_enabled_reranker() -> None:
    with pytest.raises(ValueError, match="reranker to be enabled"):
        AppSettings.model_validate(
            {
                "retrieval_quality": {
                    "candidate_depth": 256,
                    "candidate_nomination_enabled": True,
                },
                "reranker": {"enabled": False, "input_k": 30},
            }
        )


def test_nomination_policy_accepts_exact_24_plus_6_budget() -> None:
    settings = AppSettings.model_validate(
        {
            "retrieval_quality": {
                "candidate_depth": 256,
                "candidate_nomination_enabled": True,
            },
            "reranker": {"enabled": True, "input_k": 30},
        }
    )

    assert settings.retrieval_quality.candidate_nomination_enabled is True
    assert settings.reranker.input_k == 30


def test_env_capacity_overrides(tmp_path: Path) -> None:
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_MAX_FILES_PER_INGEST": "7",
            "OFFLINE_RAG_MAX_BYTES_PER_DOCUMENT": "1048576",
            "OFFLINE_RAG_MAX_PDF_BYTES_PER_DOCUMENT": "8388608",
            "OFFLINE_RAG_MAX_TOTAL_UPLOAD_BYTES": "2097152",
            "OFFLINE_RAG_MAX_ACTIVE_SOURCE_BYTES_PER_WORKSPACE": "16777216",
        },
    )
    assert settings.api.max_files_per_ingest == 7
    assert settings.api.max_bytes_per_document == 1_048_576
    assert settings.api.max_pdf_bytes_per_document == 8_388_608
    assert settings.api.max_total_upload_bytes == 2_097_152
    assert settings.api.max_active_source_bytes_per_workspace == 16_777_216


def test_product_settings_precede_yaml_but_lose_to_env(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    product_dir = data_dir / "settings"
    write_product_generation_settings(
        product_dir,
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                enabled=True,
                base_url="http://10.0.0.5:11434/v1",
                model="product-model",
                timeout_seconds=90,
                api_key="product-secret",
            )
        ),
        manage_api_key=True,
    )
    # YAML defaults + product overlay, no LLM env.
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data_dir),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
        },
    )
    assert settings.generation.base_url == "http://10.0.0.5:11434/v1"
    assert settings.generation.model == "product-model"
    assert settings.generation.timeout_seconds == 90
    assert settings.generation.api_key == "product-secret"
    assert settings.generation.approved_endpoints == ["http://10.0.0.5:11434/v1"]
    assert settings.generation.approved_models == ["product-model"]

    # Env wins over product; product approvals must not silently approve env endpoint.
    shadowed = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data_dir),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": "http://127.0.0.1:9999/v1",
            "OFFLINE_RAG_LLM_MODEL": "env-model",
        },
    )
    assert shadowed.generation.base_url == "http://127.0.0.1:9999/v1"
    assert shadowed.generation.model == "env-model"
    assert shadowed.generation.approved_endpoints == ["http://10.0.0.5:11434/v1"]
    assert shadowed.generation.approved_models == ["product-model"]


def test_product_overlay_generation_only(tmp_path: Path) -> None:
    root = tmp_path / "settings"
    write_product_generation_settings(
        root,
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://127.0.0.1:11434/v1",
                model="m",
            )
        ),
    )
    overlay = generation_overlay_from_product_settings(root, strict_offline=True)
    assert set(overlay.keys()) == {"generation"}
    assert set(overlay["generation"].keys()) <= {
        "enabled",
        "base_url",
        "model",
        "timeout_seconds",
        "api_key",
        "approved_endpoints",
        "approved_models",
    }


def test_malformed_product_file_fails_closed(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    root = data_dir / "settings"
    root.mkdir(parents=True)
    (root / "seneca-generation.json").write_text("{not-json", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(
            yaml_paths=[BASE_YAML],
            environ={"OFFLINE_RAG_DATA_DIR": str(data_dir)},
        )


def test_atomic_persistence_and_permissions(tmp_path: Path) -> None:
    root = tmp_path / "settings"
    path = write_product_generation_settings(
        root,
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://127.0.0.1:11434/v1",
                model="m",
                api_key="secret-key",
            )
        ),
        manage_api_key=True,
    )
    assert path.is_file()
    assert not list(root.glob(".seneca-generation.json.*.tmp"))
    mode = path.stat().st_mode & 0o777
    assert mode == 0o600 or os.name == "nt"
    loaded = read_product_generation_settings(root)
    assert loaded is not None
    assert loaded.generation.api_key == "secret-key"


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("http://127.0.0.1:11434/v1", True),
        ("http://localhost:11434/v1", True),
        ("http://[::1]:11434/v1", True),
        ("http://host.docker.internal:11434/v1", True),
        ("http://10.1.2.3:11434/v1", True),
        ("http://192.168.1.9:11434/v1", True),
        ("http://172.16.5.1:11434/v1", True),
        ("http://8.8.8.8:11434/v1", False),
        ("http://example.com:11434/v1", False),
        ("ftp://127.0.0.1:11434/v1", False),
        ("http://user:pass@127.0.0.1:11434/v1", False),
    ],
)
def test_strict_offline_endpoint_policy(url: str, ok: bool) -> None:
    if ok:
        assert validate_endpoint_network_policy(url, strict_offline=True)
    else:
        with pytest.raises(EndpointPolicyError):
            validate_endpoint_network_policy(url, strict_offline=True)


def test_capabilities_active_only_no_secrets(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    settings.paths.product_settings.mkdir(parents=True, exist_ok=True)
    write_product_generation_settings(
        settings.paths.product_settings,
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://10.0.0.9:11434/v1",
                model="pending-model",
                api_key="should-never-appear",
            )
        ),
        manage_api_key=True,
    )
    with _client(settings) as client:
        response = client.get("/v1/capabilities")
        assert response.status_code == 200
        body = response.json()
        assert body["product"]["name"] == "Seneca"
        # 16K-C: transport vs workspace capacity are distinct; unset workspace
        # ceilings project as null (no unmeasured support claim).
        assert body["transport_limits"]["max_files_per_upload_request"] == 32
        assert body["transport_limits"]["max_bytes_per_uploaded_file"] == 26_214_400
        assert body["transport_limits"]["max_bytes_per_upload_request"] == 104_857_600
        assert body["workspace_capacity"]["max_active_sources"] is None
        assert body["workspace_capacity"]["max_searchable_child_chunks"] is None
        assert body["source_limits"]["max_active_sources"] is None
        assert body["source_limits"]["max_bytes_per_source"] == 26_214_400
        assert body["source_limits"]["max_active_source_bytes"] == 104_857_600
        assert body["generation"]["model"] == settings.generation.model
        text = json.dumps(body)
        assert "should-never-appear" not in text
        # Safe boolean flag may appear; never a secret-bearing api_key field.
        assert '"api_key":' not in text
        assert "pending-model" not in text
        assert "authoring" in body
        assert "api_key_configured" in body["authoring"]


def test_settings_get_never_returns_api_key(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    write_product_generation_settings(
        settings.paths.product_settings,
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://127.0.0.1:11434/v1",
                model="pending-model",
                api_key="super-secret",
            )
        ),
        manage_api_key=True,
    )
    with _client(settings) as client:
        response = client.get("/v1/settings/generation")
        assert response.status_code == 200
        body = response.json()
        blob = json.dumps(body)
        assert "super-secret" not in blob
        assert "api_key" not in blob or "api_key_configured" in blob
        assert body["active"]["api_key_configured"] is False or isinstance(
            body["active"]["api_key_configured"], bool
        )
        assert body["restart_required"] is True
        assert body["pending"]["model"] == "pending-model"


def test_probe_does_not_persist_or_mutate_runtime(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    original_model = settings.generation.model
    product_path = settings.paths.product_settings / "seneca-generation.json"
    assert not product_path.exists()

    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        return_value=GeneratorProbeResult(
            ok=True, reason="ok", available_models=(APPROVED_MODEL,)
        ),
    ), _client(settings) as client:
        response = client.post(
            "/v1/settings/generation/probe",
            json={
                "enabled": True,
                "base_url": "http://127.0.0.1:11434/v1",
                "model": APPROVED_MODEL,
                "timeout_seconds": 30,
                "api_key_action": "keep",
            },
        )
        assert response.status_code == 200
        assert response.json()["ok"] is True
        assert not product_path.exists()
        assert settings.generation.model == original_model


def test_save_persists_without_mutating_runtime(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    original_model = settings.generation.model
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        return_value=GeneratorProbeResult(
            ok=True, reason="ok", available_models=("saved-model",)
        ),
    ), _client(settings) as client:
        response = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": "http://127.0.0.1:11434/v1",
                "model": "saved-model",
                "timeout_seconds": 45,
                "api_key_action": "set",
                "api_key": "new-secret",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["saved"] is True
        assert body["restart_required"] is True
        assert settings.generation.model == original_model
        loaded = read_product_generation_settings(settings.paths.product_settings)
        assert loaded is not None
        assert loaded.generation.model == "saved-model"
        assert loaded.generation.api_key == "new-secret"


def test_operator_locked_field_cannot_be_overridden(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OFFLINE_RAG_LLM_MODEL", "locked-model")
    settings = _settings(
        tmp_path,
        environ={"OFFLINE_RAG_LLM_MODEL": "locked-model"},
    )
    with _client(settings) as client:
        response = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": settings.generation.base_url,
                "model": "attempted-override",
                "timeout_seconds": settings.generation.timeout_seconds,
                "api_key_action": "keep",
            },
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "settings_locked"


def test_env_shadowing_active_not_pending_as_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "data"
    write_product_generation_settings(
        data_dir / "settings",
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://10.0.0.5:11434/v1",
                model="product-model",
            )
        ),
    )
    monkeypatch.setenv("OFFLINE_RAG_LLM_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("OFFLINE_RAG_LLM_MODEL", "env-model")
    monkeypatch.setenv("OFFLINE_RAG_APPROVED_LLM_ENDPOINTS", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("OFFLINE_RAG_APPROVED_LLM_MODELS", "env-model")
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data_dir),
            "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": "http://127.0.0.1:11434/v1",
            "OFFLINE_RAG_LLM_MODEL": "env-model",
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": "http://127.0.0.1:11434/v1",
            "OFFLINE_RAG_APPROVED_LLM_MODELS": "env-model",
        },
    )
    settings = settings.model_copy(
        update={"reranker": settings.reranker.model_copy(update={"enabled": False})}
    )
    _provision_assets(settings)
    with _client(settings) as client:
        body = client.get("/v1/settings/generation").json()
        assert body["active"]["base_url"] == "http://127.0.0.1:11434/v1"
        assert body["active"]["model"] == "env-model"
        assert body["locks"]["base_url"] is True
        assert body["locks"]["model"] is True
        assert body["restart_required"] is False
        assert body["pending"] is None


def test_fresh_load_applies_product_settings(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    write_product_generation_settings(
        data_dir / "settings",
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://192.168.0.10:11434/v1",
                model="restarted-model",
                timeout_seconds=77,
            )
        ),
    )
    reloaded = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data_dir),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
        },
    )
    assert reloaded.generation.model == "restarted-model"
    assert reloaded.generation.timeout_seconds == 77
    assert reloaded.generation.base_url == "http://192.168.0.10:11434/v1"


def test_public_endpoint_rejected_on_probe(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    with _client(settings) as client:
        response = client.post(
            "/v1/settings/generation/probe",
            json={
                "enabled": True,
                "base_url": "http://8.8.8.8:11434/v1",
                "model": "x",
                "timeout_seconds": 30,
                "api_key_action": "keep",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["ok"] is False
        assert body["reason"] == "policy_rejected"


def test_save_disabled_skips_reachability(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    with _client(settings) as client:
        response = client.put(
            "/v1/settings/generation",
            json={
                "enabled": False,
                "base_url": "http://127.0.0.1:11434/v1",
                "model": "offline-model",
                "timeout_seconds": 60,
                "api_key_action": "clear",
            },
        )
        assert response.status_code == 200
        loaded = read_product_generation_settings(settings.paths.product_settings)
        assert loaded is not None
        assert loaded.generation.enabled is False


# ---------------------------------------------------------------------------
# Independent review rework — F1 / F2 / F6
# ---------------------------------------------------------------------------


def test_f1_tampered_public_product_endpoint_rejected_under_strict_offline(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    root = data_dir / "settings"
    root.mkdir(parents=True)
    (root / "seneca-generation.json").write_text(
        json.dumps(
            {
                "schema_version": "seneca-generation-settings-v1",
                "generation": {
                    "enabled": True,
                    "base_url": "https://api.openai.com/v1",
                    "model": "gpt-4o",
                    "timeout_seconds": 60,
                },
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="endpoint_policy|public_endpoint"):
        load_settings(
            yaml_paths=[BASE_YAML],
            environ={
                "OFFLINE_RAG_DATA_DIR": str(data_dir),
                "OFFLINE_RAG_STRICT_OFFLINE": "true",
            },
        )


def test_f1_private_product_endpoint_loads_under_strict_offline(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    write_product_generation_settings(
        data_dir / "settings",
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="http://10.0.0.8:11434/v1",
                model="private-model",
            )
        ),
    )
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data_dir),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
        },
    )
    assert settings.generation.base_url == "http://10.0.0.8:11434/v1"


def test_f1_public_allowed_only_when_strict_offline_false(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    write_product_generation_settings(
        data_dir / "settings",
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="https://api.openai.com/v1",
                model="public-model",
            )
        ),
    )
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data_dir),
            "OFFLINE_RAG_STRICT_OFFLINE": "false",
        },
    )
    assert settings.generation.base_url == "https://api.openai.com/v1"
    assert settings.project.strict_offline is False


def test_f1_env_public_endpoint_with_approval_still_rejected_by_active_generator(
    tmp_path: Path,
) -> None:
    from offline_rag.generation.openai_compatible import (
        OpenAICompatibleGenerator,
        OpenAICompatibleGeneratorError,
    )
    from offline_rag.generation.status import validate_generation_static_config

    public = "https://api.openai.com/v1"
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": public,
            "OFFLINE_RAG_LLM_MODEL": "gpt-public",
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": public,
            "OFFLINE_RAG_APPROVED_LLM_MODELS": "gpt-public",
        },
    )
    assert settings.generation.base_url == public
    assert public in settings.generation.approved_endpoints
    with pytest.raises(RuntimeError, match="network policy"):
        validate_generation_static_config(settings)
    generator = OpenAICompatibleGenerator(settings)
    try:
        with pytest.raises(OpenAICompatibleGeneratorError, match="network policy"):
            generator._assert_authorized()
        probe = generator.probe()
        assert probe.ok is False
        assert "network policy" in (probe.reason or "")
    finally:
        generator.close()


def test_f2_operator_locked_selection_cannot_gain_product_approval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Env selects B/M without lasting approval → Save must not invent product approval."""
    yaml_path = tmp_path / "approvals.yaml"
    yaml_path.write_text(
        yaml.dump(
            {
                "generation": {
                    "enabled": True,
                    "base_url": "http://127.0.0.1:11434/v1",
                    "model": "model-A",
                    "approved_endpoints": ["http://127.0.0.1:11434/v1"],
                    "approved_models": ["model-A"],
                }
            }
        ),
        encoding="utf-8",
    )
    env_endpoint = "http://10.0.0.50:11434/v1"
    env_model = "model-B"
    # Temporarily approve B so the process can become ready; then strip approval
    # to mirror the fail-closed operator selection without approval lists.
    environ = {
        "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
        "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
        "OFFLINE_RAG_STRICT_OFFLINE": "true",
        "OFFLINE_RAG_LLM_BASE_URL": env_endpoint,
        "OFFLINE_RAG_LLM_MODEL": env_model,
        "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": env_endpoint,
        "OFFLINE_RAG_APPROVED_LLM_MODELS": env_model,
    }
    monkeypatch.setenv("OFFLINE_RAG_LLM_BASE_URL", env_endpoint)
    monkeypatch.setenv("OFFLINE_RAG_LLM_MODEL", env_model)
    # Locks come from selection envs; approval envs are removed after load.
    monkeypatch.delenv("OFFLINE_RAG_APPROVED_LLM_ENDPOINTS", raising=False)
    monkeypatch.delenv("OFFLINE_RAG_APPROVED_LLM_MODELS", raising=False)
    settings = load_settings(yaml_paths=[BASE_YAML, yaml_path], environ=environ)
    assert settings.generation.base_url == env_endpoint
    assert settings.generation.model == env_model
    # After load, strip product/env approvals so active generation is unapproved.
    settings = settings.model_copy(
        update={
            "generation": settings.generation.model_copy(
                update={
                    "approved_endpoints": ["http://127.0.0.1:11434/v1"],
                    "approved_models": ["model-A"],
                }
            ),
            "reranker": settings.reranker.model_copy(update={"enabled": False}),
        }
    )
    assert env_endpoint not in settings.generation.approved_endpoints
    assert env_model not in settings.generation.approved_models
    _provision_assets(settings)

    with patch(
        "offline_rag.app.startup_validation.validate_generation_static_config"
    ), _client(settings) as client:
        get_body = client.get("/v1/settings/generation").json()
        assert "locks" in get_body, get_body
        locks = get_body["locks"]
        assert locks["base_url"] is True
        assert locks["model"] is True

        probe = client.post(
            "/v1/settings/generation/probe",
            json={
                "enabled": True,
                "base_url": env_endpoint,
                "model": env_model,
                "timeout_seconds": 30,
                "api_key_action": "keep",
            },
        )
        assert probe.status_code == 200
        # Probe must not treat B/M as product-approved.
        assert probe.json()["ok"] is False
        assert probe.json()["reason"] == "policy_rejected"

        save = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": env_endpoint,
                "model": env_model,
                "timeout_seconds": 30,
                "api_key_action": "keep",
            },
        )
        # Both selections locked + unapproved: Save may persist unlocked
        # controls (timeout/enabled) but must not product-approve B/M.
        assert save.status_code == 200, save.text
        product_path = settings.paths.product_settings / "seneca-generation.json"
        assert product_path.is_file()
        raw = json.loads(product_path.read_text(encoding="utf-8"))
        assert "base_url" not in raw["generation"]
        assert "model" not in raw["generation"]

    # Restart with selection but no approval remains fail-closed.
    reloaded = load_settings(
        yaml_paths=[BASE_YAML, yaml_path],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": env_endpoint,
            "OFFLINE_RAG_LLM_MODEL": env_model,
        },
    )
    assert env_endpoint not in reloaded.generation.approved_endpoints
    assert env_model not in reloaded.generation.approved_models


def test_f2_operator_approved_env_selection_remains_valid(tmp_path: Path) -> None:
    env_endpoint = "http://10.0.0.51:11434/v1"
    env_model = "model-B-approved"
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": env_endpoint,
            "OFFLINE_RAG_LLM_MODEL": env_model,
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": env_endpoint,
            "OFFLINE_RAG_APPROVED_LLM_MODELS": env_model,
        },
    )
    assert settings.generation.base_url == env_endpoint
    assert settings.generation.model == env_model
    assert settings.generation.approved_endpoints == [env_endpoint]
    assert settings.generation.approved_models == [env_model]


def test_f6_pending_api_key_keep_preserves_yaml_key(tmp_path: Path) -> None:
    yaml_path = tmp_path / "with_key.yaml"
    yaml_path.write_text(
        yaml.dump(
            {
                "generation": {
                    "api_key": "yaml-secret-key",
                    "base_url": APPROVED_ENDPOINT,
                    "model": APPROVED_MODEL,
                    "approved_endpoints": [APPROVED_ENDPOINT],
                    "approved_models": [APPROVED_MODEL],
                    "enabled": True,
                }
            }
        ),
        encoding="utf-8",
    )
    settings = _settings(tmp_path, yaml_paths=[BASE_YAML, yaml_path])
    assert settings.generation.api_key == "yaml-secret-key"
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        return_value=GeneratorProbeResult(
            ok=True, reason="ok", available_models=(APPROVED_MODEL,)
        ),
    ), _client(settings) as client:
        response = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": APPROVED_ENDPOINT,
                "model": APPROVED_MODEL,
                "timeout_seconds": 120,
                "api_key_action": "keep",
            },
        )
        assert response.status_code == 200
        body = response.json()
        # Keep must not clear YAML key: pending/future remains configured.
        pending = body.get("pending")
        if pending is not None:
            assert pending["api_key_configured"] is True
        loaded = read_product_generation_settings(settings.paths.product_settings)
        assert loaded is not None
        raw = json.loads(
            (settings.paths.product_settings / "seneca-generation.json").read_text(
                encoding="utf-8"
            )
        )
        assert "api_key" not in raw["generation"]
        reloaded = load_settings(
            yaml_paths=[BASE_YAML, yaml_path],
            environ={
                "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
                "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
                "OFFLINE_RAG_STRICT_OFFLINE": "true",
            },
        )
        assert reloaded.generation.api_key == "yaml-secret-key"


def test_f6_product_clear_overrides_yaml_key(tmp_path: Path) -> None:
    yaml_path = tmp_path / "with_key.yaml"
    yaml_path.write_text(
        yaml.dump(
            {
                "generation": {
                    "api_key": "yaml-secret-key",
                    "base_url": APPROVED_ENDPOINT,
                    "model": APPROVED_MODEL,
                    "approved_endpoints": [APPROVED_ENDPOINT],
                    "approved_models": [APPROVED_MODEL],
                    "enabled": True,
                }
            }
        ),
        encoding="utf-8",
    )
    settings = _settings(tmp_path, yaml_paths=[BASE_YAML, yaml_path])
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        return_value=GeneratorProbeResult(
            ok=True, reason="ok", available_models=(APPROVED_MODEL,)
        ),
    ), _client(settings) as client:
        response = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": APPROVED_ENDPOINT,
                "model": APPROVED_MODEL,
                "timeout_seconds": 120,
                "api_key_action": "clear",
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["pending"] is not None
        assert body["pending"]["api_key_configured"] is False
        blob = json.dumps(body)
        assert "yaml-secret-key" not in blob
        raw = json.loads(
            (settings.paths.product_settings / "seneca-generation.json").read_text(
                encoding="utf-8"
            )
        )
        assert "api_key" in raw["generation"]
        assert raw["generation"]["api_key"] is None
        reloaded = load_settings(
            yaml_paths=[BASE_YAML, yaml_path],
            environ={
                "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
                "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
                "OFFLINE_RAG_STRICT_OFFLINE": "true",
            },
        )
        assert reloaded.generation.api_key is None


def test_f6_env_api_key_lock_blocks_product_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OFFLINE_RAG_LLM_API_KEY", "env-locked-key")
    settings = _settings(
        tmp_path,
        environ={"OFFLINE_RAG_LLM_API_KEY": "env-locked-key"},
    )
    assert settings.generation.api_key == "env-locked-key"
    with _client(settings) as client:
        response = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": settings.generation.base_url,
                "model": settings.generation.model,
                "timeout_seconds": settings.generation.timeout_seconds,
                "api_key_action": "clear",
            },
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "settings_locked"


# ---------------------------------------------------------------------------
# Independent review rework 2 — F9 field-specific authority
# ---------------------------------------------------------------------------


def test_f9a_locked_endpoint_unlocked_model_can_save_model_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_endpoint = APPROVED_ENDPOINT
    monkeypatch.setenv("OFFLINE_RAG_LLM_BASE_URL", env_endpoint)
    monkeypatch.setenv("OFFLINE_RAG_APPROVED_LLM_ENDPOINTS", env_endpoint)
    settings = _settings(
        tmp_path,
        environ={
            "OFFLINE_RAG_LLM_BASE_URL": env_endpoint,
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": env_endpoint,
            "OFFLINE_RAG_LLM_MODEL": APPROVED_MODEL,
            "OFFLINE_RAG_APPROVED_LLM_MODELS": APPROVED_MODEL,
        },
    )
    # Model lock from APPROVED_LLM_MODELS — remove so only endpoint stays locked.
    monkeypatch.delenv("OFFLINE_RAG_APPROVED_LLM_MODELS", raising=False)
    monkeypatch.delenv("OFFLINE_RAG_LLM_MODEL", raising=False)
    settings = settings.model_copy(
        update={
            "generation": settings.generation.model_copy(
                update={
                    "base_url": env_endpoint,
                    "model": APPROVED_MODEL,
                    "approved_endpoints": [env_endpoint],
                    "approved_models": [APPROVED_MODEL],
                }
            )
        }
    )
    new_model = "product-only-model"
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        return_value=GeneratorProbeResult(
            ok=True, reason="ok", available_models=(new_model,)
        ),
    ), _client(settings) as client:
        body = client.get("/v1/settings/generation").json()
        assert body["locks"]["base_url"] is True
        assert body["locks"]["model"] is False
        assert not (settings.paths.product_settings / "seneca-generation.json").exists()

        probe = client.post(
            "/v1/settings/generation/probe",
            json={
                "enabled": True,
                "base_url": env_endpoint,
                "model": new_model,
                "timeout_seconds": 60,
                "api_key_action": "keep",
            },
        )
        assert probe.status_code == 200
        assert probe.json()["ok"] is True

        save = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": env_endpoint,
                "model": new_model,
                "timeout_seconds": 60,
                "api_key_action": "keep",
            },
        )
        assert save.status_code == 200, save.text
        pending = save.json()["pending"]
        assert pending is not None
        assert pending["base_url"] == env_endpoint
        assert pending["model"] == new_model

    raw = json.loads(
        (settings.paths.product_settings / "seneca-generation.json").read_text(
            encoding="utf-8"
        )
    )
    assert raw["generation"]["model"] == new_model
    assert "base_url" not in raw["generation"]

    reloaded = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": env_endpoint,
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": env_endpoint,
        },
    )
    assert reloaded.generation.model == new_model
    assert reloaded.generation.approved_models == [new_model]
    assert reloaded.generation.base_url == env_endpoint
    # Product must not have invented endpoint approval beyond operator authority.
    assert reloaded.generation.approved_endpoints == [env_endpoint]


def test_f9b_locked_model_unlocked_endpoint_can_save_endpoint_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_model = APPROVED_MODEL
    monkeypatch.setenv("OFFLINE_RAG_LLM_MODEL", env_model)
    monkeypatch.setenv("OFFLINE_RAG_APPROVED_LLM_MODELS", env_model)
    settings = _settings(
        tmp_path,
        environ={
            "OFFLINE_RAG_LLM_MODEL": env_model,
            "OFFLINE_RAG_APPROVED_LLM_MODELS": env_model,
            "OFFLINE_RAG_LLM_BASE_URL": APPROVED_ENDPOINT,
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": APPROVED_ENDPOINT,
        },
    )
    monkeypatch.delenv("OFFLINE_RAG_APPROVED_LLM_ENDPOINTS", raising=False)
    monkeypatch.delenv("OFFLINE_RAG_LLM_BASE_URL", raising=False)
    new_endpoint = "http://10.0.0.77:11434/v1"
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        return_value=GeneratorProbeResult(
            ok=True, reason="ok", available_models=(env_model,)
        ),
    ), _client(settings) as client:
        body = client.get("/v1/settings/generation").json()
        assert body["locks"]["model"] is True
        assert body["locks"]["base_url"] is False

        probe = client.post(
            "/v1/settings/generation/probe",
            json={
                "enabled": True,
                "base_url": new_endpoint,
                "model": env_model,
                "timeout_seconds": 45,
                "api_key_action": "keep",
            },
        )
        assert probe.status_code == 200
        assert probe.json()["ok"] is True

        save = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": new_endpoint,
                "model": env_model,
                "timeout_seconds": 45,
                "api_key_action": "keep",
            },
        )
        assert save.status_code == 200, save.text
        pending = save.json()["pending"]
        assert pending["base_url"] == new_endpoint
        assert pending["model"] == env_model

    raw = json.loads(
        (settings.paths.product_settings / "seneca-generation.json").read_text(
            encoding="utf-8"
        )
    )
    assert raw["generation"]["base_url"] == new_endpoint
    assert "model" not in raw["generation"]

    reloaded = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_MODEL": env_model,
            "OFFLINE_RAG_APPROVED_LLM_MODELS": env_model,
        },
    )
    assert reloaded.generation.base_url == new_endpoint
    assert reloaded.generation.approved_endpoints == [new_endpoint]
    assert reloaded.generation.model == env_model
    assert reloaded.generation.approved_models == [env_model]


def test_f9d_both_locked_and_approved_no_product_approval_required(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_endpoint = "http://10.0.0.88:11434/v1"
    env_model = "ops-model"
    monkeypatch.setenv("OFFLINE_RAG_LLM_BASE_URL", env_endpoint)
    monkeypatch.setenv("OFFLINE_RAG_LLM_MODEL", env_model)
    monkeypatch.setenv("OFFLINE_RAG_APPROVED_LLM_ENDPOINTS", env_endpoint)
    monkeypatch.setenv("OFFLINE_RAG_APPROVED_LLM_MODELS", env_model)
    settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
            "OFFLINE_RAG_STRICT_OFFLINE": "true",
            "OFFLINE_RAG_LLM_BASE_URL": env_endpoint,
            "OFFLINE_RAG_LLM_MODEL": env_model,
            "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": env_endpoint,
            "OFFLINE_RAG_APPROVED_LLM_MODELS": env_model,
        },
    )
    settings = settings.model_copy(
        update={"reranker": settings.reranker.model_copy(update={"enabled": False})}
    )
    _provision_assets(settings)
    assert settings.generation.base_url == env_endpoint
    assert settings.generation.model == env_model
    with _client(settings) as client:
        # Timeout remains unlocked — must not be blocked by endpoint/model locks.
        save = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": env_endpoint,
                "model": env_model,
                "timeout_seconds": 33,
                "api_key_action": "keep",
            },
        )
        assert save.status_code == 200, save.text
        pending = save.json()["pending"]
        assert pending is not None
        assert pending["timeout_seconds"] == 33
        assert pending["base_url"] == env_endpoint
        assert pending["model"] == env_model

    raw = json.loads(
        (settings.paths.product_settings / "seneca-generation.json").read_text(
            encoding="utf-8"
        )
    )
    assert raw["generation"]["timeout_seconds"] == 33
    assert "base_url" not in raw["generation"]
    assert "model" not in raw["generation"]


def test_f10_probe_keep_honors_explicit_product_api_key_clear(tmp_path: Path) -> None:
    """Keep after product null clear must not resurrect the ACTIVE YAML secret."""
    yaml_path = tmp_path / "with_key.yaml"
    yaml_path.write_text(
        yaml.dump(
            {
                "generation": {
                    "api_key": "yaml-secret",
                    "base_url": APPROVED_ENDPOINT,
                    "model": APPROVED_MODEL,
                    "approved_endpoints": [APPROVED_ENDPOINT],
                    "approved_models": [APPROVED_MODEL],
                    "enabled": True,
                }
            }
        ),
        encoding="utf-8",
    )
    settings = _settings(tmp_path, yaml_paths=[BASE_YAML, yaml_path])
    assert settings.generation.api_key == "yaml-secret"

    captured_keys: list[str | None] = []

    def _recording_probe(self):  # type: ignore[no-untyped-def]
        captured_keys.append(self.settings.generation.api_key)
        headers = self._request_headers()
        assert "Authorization" not in headers
        assert "yaml-secret" not in json.dumps(headers)
        return GeneratorProbeResult(ok=True, reason="ok", available_models=(APPROVED_MODEL,))

    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        _recording_probe,
    ), _client(settings) as client:
        get_active = client.get("/v1/settings/generation").json()
        assert get_active["active"]["api_key_configured"] is True

        cleared = client.put(
            "/v1/settings/generation",
            json={
                "enabled": True,
                "base_url": APPROVED_ENDPOINT,
                "model": APPROVED_MODEL,
                "timeout_seconds": 120,
                "api_key_action": "clear",
            },
        )
        assert cleared.status_code == 200, cleared.text
        assert cleared.json()["pending"]["api_key_configured"] is False

        raw = json.loads(
            (settings.paths.product_settings / "seneca-generation.json").read_text(
                encoding="utf-8"
            )
        )
        assert "api_key" in raw["generation"]
        assert raw["generation"]["api_key"] is None

        after_save = client.get("/v1/settings/generation").json()
        assert after_save["pending"]["api_key_configured"] is False
        assert after_save["active"]["api_key_configured"] is True

        probe = client.post(
            "/v1/settings/generation/probe",
            json={
                "enabled": True,
                "base_url": APPROVED_ENDPOINT,
                "model": APPROVED_MODEL,
                "timeout_seconds": 120,
                "api_key_action": "keep",
                "api_key": None,
            },
        )
        assert probe.status_code == 200
        assert probe.json()["ok"] is True

    assert captured_keys
    assert all(key is None for key in captured_keys)
    assert "yaml-secret" not in captured_keys


def test_generation_settings_mode_defaults_to_operator_and_rejects_unknown() -> None:
    env = {
        "OFFLINE_RAG_LLM_BASE_URL": "http://127.0.0.1:11434/v1",
        "OFFLINE_RAG_LLM_MODEL": "operator-model",
    }
    assert generation_settings_mode({}) == "operator"
    assert generation_settings_mode(env) == "operator"
    assert generation_field_locks(env)["base_url"] is True
    assert generation_field_locks(env)["model"] is True

    user_env = {**env, "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "user"}
    assert generation_settings_mode(user_env) == "user"
    assert not any(generation_field_locks(user_env).values())
    assert (
        generation_field_locks(user_env, programmatic_override_fields={"model"})[
            "model"
        ]
        is True
    )

    with pytest.raises(ConfigError, match="OFFLINE_RAG_GENERATION_SETTINGS_MODE"):
        load_settings(
            yaml_paths=[BASE_YAML],
            environ={"OFFLINE_RAG_GENERATION_SETTINGS_MODE": "hybrid"},
        )


def test_user_mode_bootstrap_save_restart_and_api_key_actions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bootstrap_endpoint = "http://127.0.0.1:11435/v1"
    bootstrap_model = "bootstrap-model"
    bootstrap_key = "bootstrap-secret-for-test"
    env = {
        "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "user",
        "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
        "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
        "OFFLINE_RAG_STRICT_OFFLINE": "true",
        "OFFLINE_RAG_LLM_BASE_URL": bootstrap_endpoint,
        "OFFLINE_RAG_LLM_MODEL": bootstrap_model,
        "OFFLINE_RAG_LLM_TIMEOUT_SECONDS": "333",
        "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": bootstrap_endpoint,
        "OFFLINE_RAG_APPROVED_LLM_MODELS": bootstrap_model,
        "OFFLINE_RAG_LLM_API_KEY": bootstrap_key,
        "OFFLINE_RAG_MAX_FILES_PER_INGEST": "7",
    }
    monkeypatch.setenv("OFFLINE_RAG_GENERATION_SETTINGS_MODE", "user")

    settings = _settings_for_settings_api(tmp_path, environ=env)
    generation = settings.generation.model_copy(
        update={
            "enabled": True,
            "base_url": bootstrap_endpoint,
            "model": bootstrap_model,
            "timeout_seconds": 333,
            "api_key": bootstrap_key,
            "approved_endpoints": [bootstrap_endpoint],
            "approved_models": [bootstrap_model],
        }
    )
    settings = settings.model_copy(update={"generation": generation})

    next_endpoint = "http://127.0.0.1:11436/v1"
    next_model = "settings-selected-model"
    probed_keys: list[str | None] = []

    def _recording_probe(self):  # type: ignore[no-untyped-def]
        probed_keys.append(self.settings.generation.api_key)
        return GeneratorProbeResult(
            ok=True, reason="ok", available_models=(next_model,)
        )

    _, request = _settings_api_request(settings)
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        _recording_probe,
    ):
        initial = get_generation_settings(request)
        assert initial["active"]["base_url"] == bootstrap_endpoint
        assert initial["active"]["model"] == bootstrap_model
        assert initial["active"]["timeout_seconds"] == 333
        assert initial["active"]["api_key_configured"] is True
        assert not any(initial["locks"].values())

        probe = probe_generation_settings(
            request,
            GenerationProbeRequest(
                enabled=True,
                base_url=next_endpoint,
                model=next_model,
                timeout_seconds=45,
                api_key_action="keep",
            ),
        )
        assert probe["ok"] is True

        save = save_generation_settings(
            request,
            GenerationSaveRequest(
                enabled=True,
                base_url=next_endpoint,
                model=next_model,
                timeout_seconds=45,
                api_key_action="keep",
            ),
        )
        saved = save
        assert saved["restart_required"] is True
        assert saved["active"]["base_url"] == bootstrap_endpoint
        assert saved["pending"]["base_url"] == next_endpoint
        assert saved["pending"]["model"] == next_model
        assert saved["pending"]["timeout_seconds"] == 45
        assert saved["pending"]["api_key_configured"] is True

        settings_path = settings.paths.product_settings / "seneca-generation.json"
        raw = json.loads(settings_path.read_text(encoding="utf-8"))
        assert raw["generation"]["base_url"] == next_endpoint
        assert raw["generation"]["model"] == next_model
        assert raw["generation"]["timeout_seconds"] == 45
        assert "api_key" not in raw["generation"]
        assert settings_path.stat().st_mode & 0o777 == 0o600
        assert settings.api.max_files_per_ingest == 7

        set_key = save_generation_settings(
            request,
            GenerationSaveRequest(
                enabled=True,
                base_url=next_endpoint,
                model=next_model,
                timeout_seconds=45,
                api_key="user-owned-secret-for-test",
                api_key_action="set",
            ),
        )
        assert "user-owned-secret-for-test" not in json.dumps(set_key)
        get_after_set = get_generation_settings(request)
        assert "user-owned-secret-for-test" not in json.dumps(get_after_set)
        assert "api_key" not in get_after_set["active"]

        raw_after_set = json.loads(settings_path.read_text(encoding="utf-8"))
        assert raw_after_set["generation"]["api_key"] == "user-owned-secret-for-test"
        reloaded_after_set = load_settings(yaml_paths=[BASE_YAML], environ=env)
        assert reloaded_after_set.generation.api_key == "user-owned-secret-for-test"

        clear_key = save_generation_settings(
            request,
            GenerationSaveRequest(
                enabled=True,
                base_url=next_endpoint,
                model=next_model,
                timeout_seconds=45,
                api_key_action="clear",
            ),
        )
        assert clear_key["pending"]["api_key_configured"] is False
        raw_after_clear = json.loads(settings_path.read_text(encoding="utf-8"))
        assert raw_after_clear["generation"]["api_key"] is None

    assert probed_keys[:2] == [bootstrap_key, bootstrap_key]
    assert "user-owned-secret-for-test" in probed_keys
    assert probed_keys[-1] is None

    restarted = load_settings(yaml_paths=[BASE_YAML], environ=env)
    assert restarted.generation.base_url == next_endpoint
    assert restarted.generation.model == next_model
    assert restarted.generation.timeout_seconds == 45
    assert restarted.generation.approved_endpoints == [next_endpoint]
    assert restarted.generation.approved_models == [next_model]
    assert restarted.generation.api_key is None
    assert restarted.api.max_files_per_ingest == 7


def test_user_mode_activates_previously_shadowed_settings_without_data_loss(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    product_root = data_dir / "settings"
    prior_endpoint = "http://127.0.0.1:11437/v1"
    prior_model = "previous-settings-model"
    write_product_generation_settings(
        product_root,
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                enabled=True,
                base_url=prior_endpoint,
                model=prior_model,
                timeout_seconds=91,
            )
        ),
    )
    env = {
        "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "operator",
        "OFFLINE_RAG_DATA_DIR": str(data_dir),
        "OFFLINE_RAG_STRICT_OFFLINE": "true",
        "OFFLINE_RAG_LLM_BASE_URL": APPROVED_ENDPOINT,
        "OFFLINE_RAG_LLM_MODEL": "operator-model",
        "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": APPROVED_ENDPOINT,
        "OFFLINE_RAG_APPROVED_LLM_MODELS": "operator-model",
    }

    operator_settings = load_settings(yaml_paths=[BASE_YAML], environ=env)
    assert operator_settings.generation.base_url == APPROVED_ENDPOINT
    assert operator_settings.generation.model == "operator-model"

    user_settings = load_settings(
        yaml_paths=[BASE_YAML],
        environ={**env, "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "user"},
    )
    assert user_settings.generation.base_url == prior_endpoint
    assert user_settings.generation.model == prior_model
    assert user_settings.generation.timeout_seconds == 91
    assert user_settings.generation.approved_endpoints == [prior_endpoint]
    assert user_settings.generation.approved_models == [prior_model]

    explicit = load_settings(
        yaml_paths=[BASE_YAML],
        environ={**env, "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "user"},
        overrides={
            "generation": {
                "model": "programmatic-override",
                "approved_models": ["programmatic-override"],
            }
        },
    )
    assert explicit.generation.model == "programmatic-override"
    assert explicit.generation.approved_models == ["programmatic-override"]

    stored = read_product_generation_settings(product_root)
    assert stored is not None
    assert stored.generation.base_url == prior_endpoint
    assert stored.generation.model == prior_model


def test_user_mode_locks_programmatic_generation_overrides_and_reports_pending_truthfully(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bootstrap_endpoint = "http://127.0.0.1:11434/v1"
    selected_endpoint = "http://127.0.0.1:11436/v1"
    programmatic_model = "programmatic-model"
    environ = {
        "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "user",
        "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
        "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
        "OFFLINE_RAG_STRICT_OFFLINE": "true",
        "OFFLINE_RAG_LLM_BASE_URL": bootstrap_endpoint,
        "OFFLINE_RAG_LLM_MODEL": "bootstrap-model",
        "OFFLINE_RAG_APPROVED_LLM_ENDPOINTS": bootstrap_endpoint,
        "OFFLINE_RAG_APPROVED_LLM_MODELS": "bootstrap-model",
    }
    monkeypatch.setenv("OFFLINE_RAG_GENERATION_SETTINGS_MODE", "user")
    settings = _settings_for_settings_api(
        tmp_path,
        environ=environ,
        overrides={
            "generation": {
                "enabled": True,
                "model": programmatic_model,
                "approved_models": [programmatic_model],
                "timeout_seconds": 77,
            }
        },
    )
    assert settings._explicit_generation_override_fields == frozenset(
        {"enabled", "model", "timeout_seconds"}
    )
    assert "_explicit_generation_override_fields" not in settings.model_dump()
    approval_only = load_settings(
        yaml_paths=[BASE_YAML],
        environ=environ,
        overrides={"generation": {"approved_models": [programmatic_model]}},
    )
    assert approval_only._explicit_generation_override_fields == frozenset({"model"})

    def _successful_probe(self):  # type: ignore[no-untyped-def]
        return GeneratorProbeResult(
            ok=True, reason="ok", available_models=(programmatic_model,)
        )

    _, request = _settings_api_request(settings)
    with patch(
        "offline_rag.api.settings.OpenAICompatibleGenerator.probe",
        _successful_probe,
    ):
        initial = get_generation_settings(request)
        assert initial["locks"]["model"] is True
        assert initial["locks"]["timeout_seconds"] is True
        assert initial["locks"]["base_url"] is False
        assert initial["active"]["model"] == programmatic_model

        with pytest.raises(AppError) as error:
            save_generation_settings(
                request,
                GenerationSaveRequest(
                    enabled=True,
                    base_url=selected_endpoint,
                    model="user-selected-model",
                    timeout_seconds=120,
                    api_key_action="keep",
                ),
            )
        assert error.value.code is ErrorCode.SETTINGS_LOCKED

        saved = save_generation_settings(
            request,
            GenerationSaveRequest(
                enabled=True,
                base_url=selected_endpoint,
                model=programmatic_model,
                timeout_seconds=77,
                api_key_action="keep",
            ),
        )
        pending = saved["pending"]
        assert pending["base_url"] == selected_endpoint
        assert pending["model"] == programmatic_model
        assert pending["timeout_seconds"] == 77

    restarted = load_settings(
        yaml_paths=[BASE_YAML],
        environ=environ,
        overrides={
            "generation": {
                "enabled": True,
                "model": programmatic_model,
                "approved_models": [programmatic_model],
                "timeout_seconds": 77,
            }
        },
    )
    assert restarted.generation.base_url == selected_endpoint
    assert restarted.generation.model == programmatic_model
    assert restarted.generation.timeout_seconds == 77


def test_user_mode_keeps_strict_offline_policy_for_saved_endpoint(
    tmp_path: Path,
) -> None:
    data_dir = tmp_path / "data"
    write_product_generation_settings(
        data_dir / "settings",
        SenecaGenerationSettingsFile(
            generation=SenecaGenerationBody(
                base_url="https://api.openai.com/v1",
                model="public-model",
            )
        ),
    )
    with pytest.raises(ConfigError, match="endpoint_policy|public_endpoint"):
        load_settings(
            yaml_paths=[BASE_YAML],
            environ={
                "OFFLINE_RAG_GENERATION_SETTINGS_MODE": "user",
                "OFFLINE_RAG_DATA_DIR": str(data_dir),
                "OFFLINE_RAG_STRICT_OFFLINE": "true",
            },
        )

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_review_only_startup_does_not_import_model_or_index_packages(
    tmp_path: Path,
) -> None:
    repository_root = Path(__file__).resolve().parents[3]
    script = r"""
import importlib.abc
import sys
from pathlib import Path

blocked = {
    "docling", "docling_core", "huggingface_hub", "onnxruntime",
    "qdrant_client", "sentence_transformers", "tiktoken", "torch",
    "transformers",
}

class BlockModelAndIndexImports(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in blocked:
            raise ImportError(f"model/index dependency imported: {fullname}")
        return None

sys.meta_path.insert(0, BlockModelAndIndexImports())

from offline_rag.api.app import create_app
from offline_rag.app.runtime import ApplicationRuntime, ResourceFactories
from offline_rag.config import load_settings
from offline_rag.config.models import PathSettings
from fastapi.testclient import TestClient

root = Path(sys.argv[1])
config = Path(sys.argv[2])
settings = load_settings(yaml_paths=[config], environ={})
settings = settings.model_copy(update={
    "paths": PathSettings.model_validate({
        name: root / name for name in PathSettings.model_fields
    })
})
assert settings.generation.enabled is False
assert settings.authoring.enabled is False

def forbidden_factory(_settings):
    raise AssertionError("review-only startup constructed an inference resource")

factories = ResourceFactories(
    embedder=forbidden_factory,
    reranker=forbidden_factory,
    generator_client=forbidden_factory,
    qdrant=forbidden_factory,
)
runtime = ApplicationRuntime(settings=settings, factories=factories, review_only=True)
app = create_app(settings=settings, runtime=runtime)
with TestClient(app) as client:
    assert client.get("/health/ready").json() == {"status": "ready"}
    assert client.get("/v1/gold-lab/portable-assignments").json()["review_only"] is True
    assert client.get("/v1/runtime/revision").json() == {
        "source_sha": "f" * 40
    }
    assert client.get("/v1/workspaces").status_code == 404
    assert runtime.is_ready
    assert "torch" not in sys.modules
    assert "qdrant_client" not in sys.modules
    assert app.state.runtime.review_only is True
"""
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(repository_root / "src")
    environment["SENECA_SOURCE_SHA"] = "f" * 40
    subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            str(tmp_path / "review-data"),
            str(repository_root / "packaging/offline-review/config/base.yaml"),
        ],
        cwd=repository_root,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

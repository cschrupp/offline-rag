"""Provider-free admission and stage parity for unpublished diagnostics."""

from pathlib import Path

import pytest
from tests.unit.test_dense_indexing import _prepare_corpus, _settings

from offline_rag.app.retrieval_engine import (
    RetrievalAdmissionError,
    open_diagnostic_retrieval,
)
from offline_rag.chunking.persistence import chunk_state_path
from offline_rag.dense.pipeline import run_indexing
from offline_rag.dense.retrieve import DenseRetrievalError
from offline_rag.lexical.pipeline import run_lexical_indexing


def _fixture(tmp_path):
    settings = _settings(tmp_path)
    settings.paths.lexical_indexes = tmp_path / "lexical"
    settings.paths.lexical_index_manifests = tmp_path / "lexical-manifests"
    _prepare_corpus(settings, tmp_path / "docs")
    return settings


def test_dense_only_pins_artifacts_and_checks_child_bytes(tmp_path):
    settings = _fixture(tmp_path)
    assert run_indexing(settings=settings, corpus_name="eng").status.value == "success"
    with open_diagnostic_retrieval(settings, "eng", "dense") as operation:
        expected = operation.retrieve(query="Beta tool")
        assert expected.candidates
        # The admitted operation no longer consults the mutable selector.
        chunk_state_path(settings.paths.corpora, "eng").unlink()
        assert operation.retrieve(query="Beta tool").candidates == expected.candidates
        with pytest.raises(RetrievalAdmissionError, match="scope"):
            operation.retrieve(query="Beta tool", document_ids=frozenset({"foreign"}))
        hit = expected.candidates[0]
        artifact = Path(settings.paths.chunks) / f"{hit.chunk_artifact_id}.json"
        artifact.write_bytes(artifact.read_bytes() + b" ")
        with pytest.raises(DenseRetrievalError, match="checksum"):
            operation.retrieve(query="Beta tool")
    with pytest.raises(RetrievalAdmissionError, match="closed"):
        operation.retrieve(query="Beta tool")


def test_lexical_only_does_not_open_dense_storage(tmp_path):
    settings = _fixture(tmp_path)
    assert (
        run_lexical_indexing(settings=settings, corpus_name="eng").status.value
        == "success"
    )
    settings.paths.qdrant_storage = tmp_path / "missing-dense"
    with open_diagnostic_retrieval(settings, "eng", "lexical") as operation:
        result = operation.retrieve(query="pressure")
        assert result.candidates
    assert not settings.paths.qdrant_storage.exists()


def test_hybrid_uses_pinned_branch_results_and_requires_both_indexes(tmp_path):
    settings = _fixture(tmp_path)
    assert run_indexing(settings=settings, corpus_name="eng").status.value == "success"
    with (
        pytest.raises(RetrievalAdmissionError, match="prerequisites"),
        open_diagnostic_retrieval(settings, "eng", "hybrid"),
    ):
        pytest.fail("hybrid admitted without lexical artifacts")
    assert (
        run_lexical_indexing(settings=settings, corpus_name="eng").status.value
        == "success"
    )
    query = "Beta tool pressure"
    with open_diagnostic_retrieval(settings, "eng", "dense") as operation:
        dense = operation.retrieve(query=query, top_k=settings.fusion.dense_top_k)
    with open_diagnostic_retrieval(settings, "eng", "lexical") as operation:
        lexical = operation.retrieve(query=query, top_k=settings.fusion.lexical_top_k)
    observations = []
    with open_diagnostic_retrieval(settings, "eng", "hybrid") as operation:
        result = operation.retrieve(query=query)
        observed = operation.retrieve(
            query=query,
            observe_candidates=lambda *branches: observations.append(branches),
        )
    assert observed.candidates == result.candidates
    assert observations[0][:2] == (tuple(dense.candidates), tuple(lexical.candidates))


def test_maintained_workflows_do_not_construct_retrieval_stages():
    import ast

    root = Path(__file__).resolve().parents[3]
    stages = {
        "DenseRetriever",
        "LexicalRetriever",
        "HybridRetriever",
        "HybridRerankRetriever",
        "HybridRerankContextAssembler",
        "GroundedAnswerOrchestrator",
    }
    stage_files = {
        "src/offline_rag/app/retrieval_engine.py",
        "src/offline_rag/app/query_runtime.py",
        "src/offline_rag/hybrid/retrieve.py",
        "src/offline_rag/rerank/retrieve.py",
        "src/offline_rag/context/assemble.py",
    }
    violations = []
    for subtree in ("src", "scripts"):
        for path in (root / subtree).rglob("*.py"):
            relative = path.relative_to(root).as_posix()
            if relative in stage_files:
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            aliases = {}
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    aliases.update(
                        (item.asname or item.name, item.name) for item in node.names
                    )
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                if isinstance(node.func, ast.Name):
                    name = aliases.get(node.func.id, node.func.id)
                elif isinstance(node.func, ast.Attribute):
                    name = node.func.attr
                else:
                    continue
                if name in stages:
                    violations.append(f"{relative}:{node.lineno}: {name}")
    assert not violations, violations

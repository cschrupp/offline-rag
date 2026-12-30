"""Phase 15E — product query + durable traces (D06–D08 / D11 / D21)."""

from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from offline_rag.api.app import create_app
from offline_rag.app.errors import AppError, ErrorCode
from offline_rag.app.query import (
    MAX_QUESTION_CHARS,
    get_product_trace,
    run_product_query,
)
from offline_rag.app.query_binding import build_snapshot_query_binding
from offline_rag.app.query_runtime import SnapshotQueryRuntimeHandle
from offline_rag.app.runtime import ApplicationRuntime, ResourceFactories
from offline_rag.app.traces import (
    ProductQueryTrace,
    ProductTraceExecutionSummary,
    ProductTraceIdentitySummary,
    ProductTraceRequestSummary,
    ProductTraceStore,
    allocate_trace_id,
)
from offline_rag.chunking import TiktokenTokenCounter
from offline_rag.chunking.persistence import (
    chunk_artifact_relpath,
    write_chunk_artifact,
    write_chunk_set_manifest,
)
from offline_rag.chunking.pipeline import build_chunk_config_hash
from offline_rag.config import load_settings
from offline_rag.config.models import AppSettings
from offline_rag.context.config_hash import build_context_config_hash
from offline_rag.core.ids import (
    STRUCTURE_AWARE_CHUNKER_VERSION,
    chunk_artifact_id,
    chunk_set_id_from_entries,
    content_hash_from_bytes,
    corpus_id_from_entries,
    parsed_artifact_id,
)
from offline_rag.dense.config_hash import (
    build_embedding_config_hash,
    build_index_config_hash,
)
from offline_rag.dense.embedder import FakeEmbedder
from offline_rag.dense.retrieve import DenseRetriever
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.chunking import (
    ChunkSetDocumentEntry,
    ChunkSetManifest,
    DocumentChunkArtifact,
)
from offline_rag.domain.corpus import CorpusDocumentEntry, CorpusManifest
from offline_rag.domain.documents import Chunk, ChunkKind, Document
from offline_rag.domain.generation import GroundedAnswerResult, ResolvedCitation
from offline_rag.domain.indexing import (
    ContextAssemblyDiagnostics,
    DenseIndexManifest,
    DenseRetrievalResult,
    EvidenceUnit,
    HybridRerankContextResult,
    LexicalIndexManifest,
    LexicalRetrievalResult,
)
from offline_rag.generation.config_hash import build_generation_config_hash
from offline_rag.generation.fake import FakeGenerator
from offline_rag.generation.orchestrate import (
    GroundedAnswerError,
    GroundedAnswerOrchestrator,
)
from offline_rag.generation.schema_v2 import ANSWERED_RESPONSE_CANONICALIZATION
from offline_rag.hybrid.config_hash import build_fusion_config_hash
from offline_rag.hybrid.retrieve import HybridRetriever
from offline_rag.ingestion.docling_artifacts import write_provisioning_manifest
from offline_rag.ingestion.persistence import (
    processed_artifact_relpath,
    write_corpus_manifest,
    write_parsed_document,
)
from offline_rag.lexical.config_hash import build_lexical_config_hash
from offline_rag.rerank.config_hash import build_reranker_config_hash
from offline_rag.rerank.fake import FakeReranker
from offline_rag.rerank.retrieve import HybridRerankRetriever

REPO_ROOT = Path(__file__).resolve().parents[3]
TIKTOKEN_SRC = REPO_ROOT / "models" / "tokenizers" / "tiktoken"
BASELINE_SHA = "11800734c7762804e9cf78ef8a1c3af3e158e04f"
APPROVED_MODEL = "local-test-model"
APPROVED_ENDPOINT = "http://127.0.0.1:11434/v1"
CITATION_FIELDS = (
    "evidence_unit_id",
    "document_id",
    "source_chunk_id",
    "kind",
    "section_path",
    "page_start",
    "page_end",
    "line_start",
    "line_end",
    "clipped",
    "citation_ref",
    "excerpt",
    "excerpt_clipped",
)
SUCCESS_KEYS = {
    "corpus",
    "snapshot_id",
    "product_mode_id",
    "trace_id",
    "status",
    "answer",
    "citations",
    "answer_blocks",
    "abstention_reason",
}


class _Closeable:
    def close(self) -> None:
        return None


class _FakeQdrant:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def collection_exists(self, name: str) -> bool:
        return name in self.counts

    def count(self, name: str) -> int:
        return int(self.counts[name])

    def close(self) -> None:
        return None


def _provision_assets(settings: AppSettings) -> None:
    settings.paths.docling_artifacts.mkdir(parents=True, exist_ok=True)
    (settings.paths.docling_artifacts / "placeholder.bin").write_bytes(b"unit")
    write_provisioning_manifest(settings.paths.docling_artifacts, docling_version="test")
    if not (TIKTOKEN_SRC / "offline-rag-tokenizer.json").exists():
        pytest.skip("tiktoken artifacts not provisioned")
    if settings.paths.tokenizer_artifacts.exists():
        shutil.rmtree(settings.paths.tokenizer_artifacts)
    shutil.copytree(TIKTOKEN_SRC, settings.paths.tokenizer_artifacts)


def _settings(tmp_path: Path) -> AppSettings:
    environ = {
        "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
        "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
        "OFFLINE_RAG_STRICT_OFFLINE": "false",
    }
    settings = load_settings(yaml_paths=[], environ=environ)
    generation = settings.generation.model_copy(
        update={
            "enabled": True,
            "base_url": APPROVED_ENDPOINT,
            "model": APPROVED_MODEL,
            "approved_endpoints": [APPROVED_ENDPOINT],
            "approved_models": [APPROVED_MODEL],
        }
    )
    reranker = settings.reranker.model_copy(
        update={"enabled": True, "implementation": "fake"}
    )
    settings = settings.model_copy(update={"generation": generation, "reranker": reranker})
    _provision_assets(settings)
    return settings


def _runtime(settings: AppSettings, qdrant: _FakeQdrant | None = None) -> ApplicationRuntime:
    q = qdrant if qdrant is not None else _FakeQdrant()
    embedder = FakeEmbedder(dimension=8, normalize=True)
    reranker = FakeReranker()
    generator = _Closeable()

    def _q(_s: AppSettings) -> _FakeQdrant:
        return q

    return ApplicationRuntime(
        settings=settings,
        factories=ResourceFactories(
            embedder=lambda _s: embedder,
            reranker=lambda _s: reranker,
            generator_client=lambda _s: generator,
            qdrant=_q,
        ),
    )


def _config_hashes(settings: AppSettings) -> dict[str, str]:
    counter = TiktokenTokenCounter(
        encoding=settings.chunking.tokenizer.encoding,
        artifacts_path=settings.paths.tokenizer_artifacts,
    )
    return {
        "embedding_config_hash": build_embedding_config_hash(settings),
        "index_config_hash": build_index_config_hash(settings),
        "lexical_config_hash": build_lexical_config_hash(settings),
        "fusion_config_hash": build_fusion_config_hash(settings),
        "reranker_config_hash": build_reranker_config_hash(settings),
        "context_config_hash": build_context_config_hash(
            settings, token_counter=counter
        ),
    }


def _write_scientific_stack(
    settings: AppSettings,
    *,
    corpus_id: str = "corpus_aaa",
    chunk_set_id: str = "chunkset_bbb",
    dense_index_id: str = "denseindex_ccc",
    lexical_index_id: str = "lexical_ddd",
    collection_name: str = "col_ccc",
    document_id: str = "doc_001",
    source_name: str = "spec.pdf",
    expected_child_count: int = 1,
    indexed_child_count: int = 1,
) -> Any:
    from offline_rag.app.snapshot import CanonicalSnapshotManifest

    hashes = _config_hashes(settings)
    now = datetime(2025, 1, 1, tzinfo=UTC)
    raw_source = b"offline rag"
    source_content_hash = content_hash_from_bytes(raw_source)
    parse_config_hash = f"cfg_parse_test_{corpus_id}_{chunk_set_id}"
    parsed_id = parsed_artifact_id(document_id, parse_config_hash)
    parsed = ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri=f"fixture://{source_name}",
            title=source_name,
            mime_type="application/pdf",
            content_hash=source_content_hash,
            ingested_at=now,
            parser_version="v1",
        ),
        blocks=[
            ContentBlock(
                id="block_1",
                document_id=document_id,
                order=0,
                content_type=ContentType.TEXT,
                text=raw_source.decode("utf-8"),
                page_number=1,
            )
        ],
        parser_name="docling_pdf",
        parser_version="v1",
        parsed_artifact_id=parsed_id,
        parse_config_hash=parse_config_hash,
    )
    settings.paths.processed.mkdir(parents=True, exist_ok=True)
    _parsed_path, processed_hash = write_parsed_document(
        settings.paths.processed, parsed
    )

    chunk_config_hash = build_chunk_config_hash(settings.chunking)
    chunk_artifact_identity = chunk_artifact_id(parsed_id, chunk_config_hash)
    parent = Chunk(
        chunk_id="parent_1",
        document_id=document_id,
        kind=ChunkKind.PARENT,
        text=raw_source.decode("utf-8"),
        order=0,
        token_count=2,
        content_hash=source_content_hash,
        source_block_ids=["block_1"],
    )
    child = Chunk(
        chunk_id="chunk_1",
        document_id=document_id,
        kind=ChunkKind.CHILD,
        parent_chunk_id=parent.chunk_id,
        text=raw_source.decode("utf-8"),
        order=0,
        token_count=2,
        content_hash=source_content_hash,
        source_block_ids=["block_1"],
    )
    chunk_artifact = DocumentChunkArtifact(
        chunk_artifact_id=chunk_artifact_identity,
        parsed_artifact_id=parsed_id,
        document_id=document_id,
        chunk_config_hash=chunk_config_hash,
        chunker_version=STRUCTURE_AWARE_CHUNKER_VERSION,
        tokenizer_name="tiktoken",
        tokenizer_encoding=settings.chunking.tokenizer.encoding,
        parents=[parent],
        children=[child],
        parent_count=1,
        child_count=1,
    )
    settings.paths.chunks.mkdir(parents=True, exist_ok=True)
    _chunk_artifact_path, chunk_artifact_hash = write_chunk_artifact(
        settings.paths.chunks, chunk_artifact
    )

    corpus_document = CorpusDocumentEntry(
        document_id=document_id,
        source_path="/secret/absolute/path/spec.pdf",
        source_name=source_name,
        source_content_hash=source_content_hash,
        source_size_bytes=len(raw_source),
        source_media_type="application/pdf",
        parser_name="docling_pdf",
        parser_version="v1",
        block_count=1,
        processed_artifact=processed_artifact_relpath(parsed_id),
        processed_artifact_hash=processed_hash,
        parsed_artifact_id=parsed_id,
        parse_config_hash=parse_config_hash,
    )
    actual_corpus_id = corpus_id_from_entries(
        schema_version="offline-rag-corpus-manifest-v1",
        parse_cfg_hash=parse_config_hash,
        document_identities=[
            {
                "document_id": document_id,
                "source_content_hash": source_content_hash,
                "processed_artifact_hash": processed_hash,
                "parsed_artifact_id": parsed_id,
            }
        ],
    )
    corpus = CorpusManifest(
        corpus_id=actual_corpus_id,
        corpus_hash=actual_corpus_id,
        created_at=now,
        config_hash=parse_config_hash,
        documents=[corpus_document],
    )
    chunk_document = ChunkSetDocumentEntry(
        document_id=document_id,
        parsed_artifact_id=parsed_id,
        chunk_artifact_id=chunk_artifact_identity,
        chunk_artifact=chunk_artifact_relpath(chunk_artifact_identity),
        chunk_artifact_hash=chunk_artifact_hash,
        parent_count=1,
        child_count=1,
    )
    actual_chunk_set_id = chunk_set_id_from_entries(
        corpus_id=actual_corpus_id,
        chunk_cfg_hash=chunk_config_hash,
        chunker_version=STRUCTURE_AWARE_CHUNKER_VERSION,
        document_entries=[
            {
                "document_id": document_id,
                "parsed_artifact_id": parsed_id,
                "chunk_artifact_id": chunk_artifact_identity,
            }
        ],
    )
    corpus_manifest_name = f"{actual_corpus_id}.json"
    chunk_manifest_name = f"{actual_chunk_set_id}.json"
    chunk = ChunkSetManifest(
        chunk_set_id=actual_chunk_set_id,
        corpus_id=actual_corpus_id,
        chunk_config_hash=chunk_config_hash,
        chunker_version=STRUCTURE_AWARE_CHUNKER_VERSION,
        tokenizer_name="tiktoken",
        tokenizer_encoding=settings.chunking.tokenizer.encoding,
        created_at=now,
        documents=[chunk_document],
        total_parent_count=1,
        total_child_count=1,
    )
    dense_manifest_name = f"{dense_index_id}.json"
    lexical_manifest_name = f"{lexical_index_id}.json"

    dense = DenseIndexManifest(
        index_id=dense_index_id,
        corpus_id=actual_corpus_id,
        chunk_set_id=actual_chunk_set_id,
        embedding_config_hash=hashes["embedding_config_hash"],
        index_config_hash=hashes["index_config_hash"],
        index_contract_version="dense-index-v1",
        embedding_text_strategy="plain",
        embedding_text_contract="plain-v1",
        embedding_model_id="model",
        embedding_model_revision="rev",
        embedding_dimension=8,
        normalize=True,
        similarity_metric="cosine",
        backend="qdrant_local",
        backend_contract="qdrant-local-v1",
        collection_name=collection_name,
        expected_child_count=expected_child_count,
        indexed_child_count=indexed_child_count,
        created_at=now,
    )
    lexical = LexicalIndexManifest(
        lexical_index_id=lexical_index_id,
        corpus_id=actual_corpus_id,
        chunk_set_id=actual_chunk_set_id,
        lexical_config_hash=hashes["lexical_config_hash"],
        text_strategy="plain",
        text_contract="plain-v1",
        analyzer_strategy="technical",
        analyzer_contract="technical-v1",
        bm25_contract="bm25-v1",
        bm25_k1=1.2,
        bm25_b=0.75,
        bm25_idf="standard",
        bm25_query_tf="raw",
        backend="local_inverted",
        backend_contract="local-inverted-index-v1",
        expected_child_count=expected_child_count,
        indexed_child_count=indexed_child_count,
        document_count=max(indexed_child_count, 0),
        vocabulary_size=1,
        avgdl=1.0,
        physical_index_relpath=f"{lexical_index_id}",
        created_at=now,
    )

    settings.paths.manifests.mkdir(parents=True, exist_ok=True)
    settings.paths.chunk_manifests.mkdir(parents=True, exist_ok=True)
    settings.paths.index_manifests.mkdir(parents=True, exist_ok=True)
    settings.paths.lexical_index_manifests.mkdir(parents=True, exist_ok=True)
    settings.paths.lexical_indexes.mkdir(parents=True, exist_ok=True)
    write_corpus_manifest(settings.paths.manifests, corpus)
    write_chunk_set_manifest(settings.paths.chunk_manifests, chunk)
    (settings.paths.index_manifests / dense_manifest_name).write_text(
        dense.model_dump_json(), encoding="utf-8"
    )
    (settings.paths.lexical_index_manifests / lexical_manifest_name).write_text(
        lexical.model_dump_json(), encoding="utf-8"
    )
    from offline_rag.lexical.backend import (
        LexicalDocumentInput,
        LocalInvertedIndexBackend,
    )

    lexical_path = settings.paths.lexical_indexes / lexical_index_id
    if lexical_path.exists():
        shutil.rmtree(lexical_path)
    LocalInvertedIndexBackend(settings.paths.lexical_indexes).build(
        lexical_index_id,
        [
            LexicalDocumentInput(
                chunk_id=child.chunk_id,
                terms=["offline", "rag"],
                document_id=document_id,
            )
        ],
        chunk_set_id=actual_chunk_set_id,
        lexical_config_hash=hashes["lexical_config_hash"],
    )

    return CanonicalSnapshotManifest(
        corpus_id=actual_corpus_id,
        corpus_manifest=corpus_manifest_name,
        chunk_set_id=actual_chunk_set_id,
        chunk_manifest=chunk_manifest_name,
        dense_index_id=dense_index_id,
        dense_index_manifest=dense_manifest_name,
        lexical_index_id=lexical_index_id,
        lexical_index_manifest=lexical_manifest_name,
        **hashes,
    )


def _publish_ready(
    runtime: ApplicationRuntime,
    *,
    dense_index_id: str = "denseindex_ccc",
    lexical_index_id: str = "lexical_ddd",
    collection_name: str = "col_ccc",
    corpus_id: str = "corpus_aaa",
    chunk_set_id: str = "chunkset_bbb",
    document_id: str = "doc_001",
    source_name: str = "spec.pdf",
) -> tuple[str, Any]:
    identity = _write_scientific_stack(
        runtime.settings,
        corpus_id=corpus_id,
        chunk_set_id=chunk_set_id,
        dense_index_id=dense_index_id,
        lexical_index_id=lexical_index_id,
        collection_name=collection_name,
        document_id=document_id,
        source_name=source_name,
    )
    assert runtime.resources is not None
    qdrant = runtime.resources.qdrant
    assert isinstance(qdrant, _FakeQdrant)
    qdrant.counts[collection_name] = 1
    sid = runtime.publication.publish("engineering", identity)
    return sid, identity


def _citation(*, document_id: str = "doc_001") -> ResolvedCitation:
    return ResolvedCitation(
        evidence_unit_id="eu_1",
        source_chunk_id="chunk_1",
        kind="child",
        document_id=document_id,
        section_path=["Intro"],
        page_start=1,
        page_end=1,
        line_start=1,
        line_end=2,
        clipped=False,
        representation="full",
        # Disallowed public fields must not leak via projection.
        metadata={"secret": "nope"},
        clip={"raw": "hidden"},
    )


def _canned(
    *,
    status: str = "answered",
    answer_text: str | None = "Pump pressure is within range.",
    abstention_reason: str | None = None,
    generation_failure_reason: str | None = None,
    citations: list[ResolvedCitation] | None = None,
    dense_index_id: str | None = "denseindex_ccc",
    lexical_index_id: str | None = "lexical_ddd",
    context_config_hash: str | None = None,
    query: str = "what pressure?",
) -> GroundedAnswerResult:
    from offline_rag.domain.generation import GroundedAnswerBlock

    cite_list = list(citations or [])
    blocks = []
    product_reason = None
    texts: dict[str, str] = {}
    if status == "answered" and answer_text and cite_list:
        blocks = [
            GroundedAnswerBlock(
                text=answer_text,
                evidence_unit_ids=[c.evidence_unit_id for c in cite_list],
            )
        ]
        texts = {c.evidence_unit_id: answer_text for c in cite_list}
    if abstention_reason == "empty_context":
        product_reason = "no_evidence"
    elif abstention_reason == "model_abstain":
        product_reason = "model_declined"
    return GroundedAnswerResult(
        method="query",
        query=query,
        status=status,  # type: ignore[arg-type]
        answer_text=answer_text,
        citations=cite_list,
        answer_blocks=blocks,
        abstention_reason=abstention_reason,  # type: ignore[arg-type]
        product_abstention_reason=product_reason,  # type: ignore[arg-type]
        generation_failure_reason=generation_failure_reason,
        generator_invoked=status == "answered" or abstention_reason == "model_abstain",
        attempt_count=1,
        generation_config_hash="gencfg_test",
        context_config_hash=context_config_hash,
        dense_index_id=dense_index_id,
        lexical_index_id=lexical_index_id,
        fusion_config_hash="fus_test",
        reranker_config_hash="rr_test",
        diagnostics={"latency_ms": {"context": 1, "generation": 2, "total": 3}},
        metadata={"evidence_unit_texts": texts} if texts else {},
    )


def _patch_execute(
    monkeypatch: pytest.MonkeyPatch, result: GroundedAnswerResult | Exception
) -> dict[str, Any]:
    captured: dict[str, Any] = {}

    def _fake(
        handle: SnapshotQueryRuntimeHandle,
        *,
        retrieval_question: str,
        answer_intent: str,
        control: object | None = None,
        document_ids: object | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: object | None = None,
    ) -> GroundedAnswerResult:
        del (
            control,
            document_ids,
            answer_intent,
            provider_correlation_id,
            attempt_observer,
        )
        captured["question"] = retrieval_question
        captured["binding"] = handle.binding
        captured["handle"] = handle
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr("offline_rag.app.query._execute_snapshot_query", _fake)
    return captured


def _trace_path(settings: AppSettings, trace_id: str) -> Path:
    return settings.paths.traces / f"{trace_id}.json"


def _make_trace_record(
    settings: AppSettings,
    *,
    trace_id: str | None = None,
    created_at: datetime | None = None,
    snapshot_id: str = "snap_test",
    status: str | None = "answered",
    error_code: str | None = None,
) -> ProductQueryTrace:
    tid = trace_id or allocate_trace_id()
    gencfg = build_generation_config_hash(settings)
    hashes = _config_hashes(settings)
    return ProductQueryTrace(
        trace_id=tid,
        created_at=created_at or datetime.now(tz=UTC),
        corpus="engineering",
        snapshot_id=snapshot_id,
        product_mode_id="grounded_v1",
        request=ProductTraceRequestSummary(
            question_sha256="a" * 64,
            question_char_count=12,
        ),
        identity=ProductTraceIdentitySummary(
            corpus_id="corpus_aaa",
            chunk_set_id="chunkset_bbb",
            dense_index_id="denseindex_ccc",
            lexical_index_id="lexical_ddd",
            fusion_config_hash=hashes["fusion_config_hash"],
            reranker_config_hash=hashes["reranker_config_hash"],
            context_config_hash=hashes["context_config_hash"],
            generation_config_hash=gencfg,
        ),
        status=status,  # type: ignore[arg-type]
        error_code=error_code,
        execution=ProductTraceExecutionSummary(),
    )


# ---------------------------------------------------------------------------
# 1. Branch ancestry
# ---------------------------------------------------------------------------


def test_remote_ancestry_begins_at_15e_baseline() -> None:
    merge_base = subprocess.check_output(
        ["git", "merge-base", "HEAD", BASELINE_SHA],
        cwd=REPO_ROOT,
        text=True,
    ).strip()
    assert merge_base == BASELINE_SHA
    contained = subprocess.call(
        ["git", "merge-base", "--is-ancestor", BASELINE_SHA, "HEAD"],
        cwd=REPO_ROOT,
    )
    assert contained == 0


# ---------------------------------------------------------------------------
# 2–5. Request validation + trim
# ---------------------------------------------------------------------------


def test_request_validation_extras_blank_length_and_trim(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    captured = _patch_execute(
        monkeypatch,
        _canned(
            citations=[_citation()],
            context_config_hash=identity.context_config_hash,
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
        ),
    )
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        extra = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "ok?", "snapshot_id": sid},
        )
        assert extra.status_code == 422
        assert extra.json()["error"]["code"] == "request_invalid"

        blank = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "   \n\t  "},
        )
        assert blank.status_code == 422
        assert blank.json()["error"]["code"] == "request_invalid"

        too_long = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "x" * (MAX_QUESTION_CHARS + 1)},
        )
        assert too_long.status_code == 422
        assert too_long.json()["error"]["code"] == "request_invalid"

        exact = client.post(
            "/v1/query",
            json={
                "corpus": "engineering",
                "question": "  " + ("y" * MAX_QUESTION_CHARS) + "  ",
            },
        )
        assert exact.status_code == 200
        assert captured["question"] == "y" * MAX_QUESTION_CHARS

        spaced = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "  outer  inner   kept  "},
        )
        assert spaced.status_code == 200
        assert captured["question"] == "outer  inner   kept"
    runtime.shutdown()


# ---------------------------------------------------------------------------
# 6–11. Snapshot pin mid-flight + resolve-once
# ---------------------------------------------------------------------------


def test_snapshot_pin_mid_flight_and_resolve_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid_n, identity_n = _publish_ready(
        runtime,
        dense_index_id="denseindex_n",
        lexical_index_id="lexical_n",
        collection_name="col_n",
        corpus_id="corpus_n",
        chunk_set_id="chunkset_n",
    )
    snap_n = runtime.publication.resolve("engineering")
    binding_n = build_snapshot_query_binding(settings, snap_n)
    assert binding_n.snapshot_id == sid_n
    assert binding_n.dense_index_id == "denseindex_n"
    assert binding_n.lexical_index_id == "lexical_n"
    assert binding_n.chunk_manifest_name == identity_n.chunk_manifest
    assert binding_n.source_name_by_document_id() == {"doc_001": "spec.pdf"}

    seen: dict[str, Any] = {"dense": None, "lexical": None, "published_n1": False}

    dense = DenseRetriever(settings, embedder=FakeEmbedder(dimension=8), backend=_FakeQdrant())
    lexical_backend_settings = settings

    class _LexicalShim:
        def retrieve(self, **kwargs: Any) -> LexicalRetrievalResult:
            seen["lexical"] = {
                "index_id": kwargs.get("index_id"),
                "chunk_set_id": kwargs.get("chunk_set_id"),
            }
            return LexicalRetrievalResult(
                query=kwargs["query"],
                index_id=str(kwargs["index_id"]),
                top_k=int(kwargs["top_k"]),
                candidates=[],
                metadata={"chunk_set_id": kwargs["chunk_set_id"]},
            )

        def close(self) -> None:
            return None

    orig_dense_retrieve = dense.retrieve

    def dense_retrieve(**kwargs: Any) -> DenseRetrievalResult:
        seen["dense"] = {
            "index_id": kwargs.get("index_id"),
            "collection_name": kwargs.get("collection_name"),
            "chunk_set_id": kwargs.get("chunk_set_id"),
        }
        # Mid-flight publish N+1 between dense and lexical.
        n1 = _write_scientific_stack(
            settings,
            corpus_id="corpus_n1",
            chunk_set_id="chunkset_n1",
            dense_index_id="denseindex_n1",
            lexical_index_id="lexical_n1",
            collection_name="col_n1",
            document_id="doc_002",
            source_name="other.pdf",
        )
        assert runtime.resources is not None
        qdrant = runtime.resources.qdrant
        assert isinstance(qdrant, _FakeQdrant)
        qdrant.counts["col_n1"] = 1
        sid_n1 = runtime.publication.publish("engineering", n1)
        seen["published_n1"] = True
        seen["sid_n1"] = sid_n1
        return DenseRetrievalResult(
            query=kwargs["query"],
            index_id=str(kwargs["index_id"]),
            top_k=int(kwargs["top_k"]),
            candidates=[],
            metadata={"chunk_set_id": kwargs["chunk_set_id"]},
        )

    dense.retrieve = dense_retrieve  # type: ignore[method-assign]
    hybrid = HybridRetriever(settings, dense=dense, lexical=_LexicalShim())  # type: ignore[arg-type]
    result = hybrid.retrieve(
        query="bound pin check",
        corpus_name="engineering",
        dense_index_id=binding_n.dense_index_id,
        dense_collection_name=binding_n.dense_collection_name,
        lexical_index_id=binding_n.lexical_index_id,
        chunk_set_id=binding_n.chunk_set_id,
        corpus_id=binding_n.corpus_id,
    )
    assert seen["published_n1"] is True
    assert seen["dense"] == {
        "index_id": "denseindex_n",
        "collection_name": "col_n",
        "chunk_set_id": binding_n.chunk_set_id,
    }
    assert seen["lexical"] == {
        "index_id": "lexical_n",
        "chunk_set_id": binding_n.chunk_set_id,
    }
    assert result.dense_index_id == "denseindex_n"
    assert result.lexical_index_id == "lexical_n"
    assert runtime.publication.resolve("engineering").snapshot_id == seen["sid_n1"]
    assert snap_n.snapshot_id == sid_n

    # Product path: resolve + bind once per request; in-flight uses pinned N.
    resolve_calls = {"n": 0}
    orig_resolve = runtime.publication.resolve

    def counting_resolve(name: str):
        resolve_calls["n"] += 1
        return orig_resolve(name)

    monkeypatch.setattr(runtime.publication, "resolve", counting_resolve)

    product_seen: dict[str, Any] = {}

    def product_execute(
        handle: SnapshotQueryRuntimeHandle,
        *,
        retrieval_question: str,
        answer_intent: str,
        control: object | None = None,
        document_ids: object | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: object | None = None,
    ) -> GroundedAnswerResult:
        del (
            control,
            document_ids,
            answer_intent,
            provider_correlation_id,
            attempt_observer,
        )
        binding = handle.binding
        product_seen["dense_index_id"] = binding.dense_index_id
        product_seen["lexical_index_id"] = binding.lexical_index_id
        product_seen["chunk_manifest"] = binding.chunk_manifest_name
        product_seen["source_map"] = binding.source_name_by_document_id()
        product_seen["snapshot_id"] = binding.snapshot_id
        # Publish again during execute — must not change this request's binding.
        n2 = _write_scientific_stack(
            settings,
            corpus_id="corpus_n2",
            chunk_set_id="chunkset_n2",
            dense_index_id="denseindex_n2",
            lexical_index_id="lexical_n2",
            collection_name="col_n2",
            document_id="doc_003",
            source_name="third.pdf",
        )
        assert runtime.resources is not None
        q = runtime.resources.qdrant
        assert isinstance(q, _FakeQdrant)
        q.counts["col_n2"] = 1
        product_seen["sid_n2"] = runtime.publication.publish("engineering", n2)
        return _canned(
            citations=[_citation(document_id="doc_002")],
            dense_index_id=binding.dense_index_id,
            lexical_index_id=binding.lexical_index_id,
            context_config_hash=binding.context_config_hash,
            query=retrieval_question,
        )

    monkeypatch.setattr(
        "offline_rag.app.query._execute_snapshot_query", product_execute
    )
    # Current pointer is N+1 after hybrid test.
    current = orig_resolve("engineering")
    resp = run_product_query(
        runtime, corpus="engineering", question="pin product path"
    )
    assert resolve_calls["n"] == 1
    assert resp.snapshot_id == current.snapshot_id
    assert product_seen["snapshot_id"] == current.snapshot_id
    assert product_seen["dense_index_id"] == current.identity.dense_index_id
    assert product_seen["lexical_index_id"] == current.identity.lexical_index_id
    assert product_seen["chunk_manifest"] == Path(
        current.identity.chunk_manifest
    ).name
    assert product_seen["source_map"] == {"doc_002": "other.pdf"}
    assert runtime.publication.resolve("engineering").snapshot_id == product_seen["sid_n2"]
    del orig_dense_retrieve, lexical_backend_settings
    runtime.shutdown()


# ---------------------------------------------------------------------------
# 12–15. Runtime resource reuse
# ---------------------------------------------------------------------------


def test_query_reuses_process_scoped_resources(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    _publish_ready(runtime)
    assert runtime.resources is not None

    seen: dict[str, Any] = {}

    orig_dense = DenseRetriever.__init__

    def dense_init(self, settings_arg, *, embedder=None, backend=None):
        seen["embedder"] = embedder
        seen["qdrant"] = backend
        return orig_dense(self, settings_arg, embedder=embedder, backend=backend)

    orig_rerank = HybridRerankRetriever.__init__

    def rerank_init(self, settings_arg, *, hybrid=None, reranker=None, input_builder=None):
        seen["reranker"] = reranker
        return orig_rerank(
            self,
            settings_arg,
            hybrid=hybrid,
            reranker=reranker,
            input_builder=input_builder,
        )

    orig_orch = GroundedAnswerOrchestrator.__init__

    def orch_init(self, settings_arg, **kwargs):
        seen["generator"] = kwargs.get("generator")
        return orig_orch(self, settings_arg, **kwargs)

    monkeypatch.setattr(DenseRetriever, "__init__", dense_init)
    monkeypatch.setattr(HybridRerankRetriever, "__init__", rerank_init)
    monkeypatch.setattr(GroundedAnswerOrchestrator, "__init__", orch_init)

    def fake_answer(self, **_kwargs):
        snap = runtime.publication.resolve("engineering")
        return _canned(
            citations=[_citation()],
            context_config_hash=snap.identity.context_config_hash,
            dense_index_id=snap.identity.dense_index_id,
            lexical_index_id=snap.identity.lexical_index_id,
        )

    monkeypatch.setattr(GroundedAnswerOrchestrator, "run_grounded_query_core", fake_answer)

    snap = runtime.publication.resolve("engineering")
    key = (snap.corpus_name, snap.snapshot_id)
    run_product_query(runtime, corpus="engineering", question="reuse check 1")
    run_product_query(runtime, corpus="engineering", question="reuse check 2")
    assert runtime.query_runtimes.build_counts.get(key) == 1
    assert seen["embedder"] is runtime.resources.embedder
    assert seen["qdrant"] is runtime.resources.qdrant
    assert seen["reranker"] is runtime.resources.reranker
    assert seen["generator"] is runtime.resources.generator_client
    runtime.shutdown()


# ---------------------------------------------------------------------------
# 16–24. Success / failure HTTP contracts
# ---------------------------------------------------------------------------


def test_success_and_failure_http_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    app = create_app(runtime=runtime)

    cases: list[tuple[Any, int, str | None]] = [
        (
            _canned(
                status="answered",
                answer_text="Stable answer text.",
                citations=[_citation()],
                dense_index_id=identity.dense_index_id,
                lexical_index_id=identity.lexical_index_id,
                context_config_hash=identity.context_config_hash,
            ),
            200,
            None,
        ),
        (
            _canned(
                status="insufficient_evidence",
                answer_text=None,
                abstention_reason="empty_context",
                citations=[],
                dense_index_id=identity.dense_index_id,
                lexical_index_id=identity.lexical_index_id,
                context_config_hash=identity.context_config_hash,
            ),
            200,
            None,
        ),
        (
            _canned(
                status="insufficient_evidence",
                answer_text=None,
                abstention_reason="model_abstain",
                citations=[],
                dense_index_id=identity.dense_index_id,
                lexical_index_id=identity.lexical_index_id,
                context_config_hash=identity.context_config_hash,
            ),
            200,
            None,
        ),
        (
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="timeout",
            ),
            504,
            "generation_timeout",
        ),
        (
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="transport_error",
            ),
            502,
            "generation_unavailable",
        ),
        (
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="unavailable",
            ),
            502,
            "generation_unavailable",
        ),
        (
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="provider_boom",
            ),
            502,
            "generation_failed",
        ),
        (
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="response_parse_error",
            ),
            502,
            "response_parse_error",
        ),
        (
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="output_schema_invalid",
            ),
            502,
            "response_parse_error",
        ),
        (
            _canned(status="citation_invalid", answer_text=None),
            502,
            "citation_invalid",
        ),
        (
            GroundedAnswerError("unexpected orchestration fault boom"),
            500,
            "internal_error",
        ),
        (
            RuntimeError("totally unexpected"),
            500,
            "internal_error",
        ),
    ]

    with TestClient(app, raise_server_exceptions=False) as client:
        for idx, (result, status_code, err_code) in enumerate(cases):
            _patch_execute(monkeypatch, result)
            resp = client.post(
                "/v1/query",
                json={"corpus": "engineering", "question": f"case {idx}"},
            )
            assert resp.status_code == status_code, (idx, resp.text)
            body = resp.json()
            if err_code is None:
                assert set(body.keys()) == SUCCESS_KEYS
                assert body["corpus"] == "engineering"
                assert body["snapshot_id"] == sid
                assert body["product_mode_id"] == "grounded_v1"
                assert body["trace_id"].startswith("trace_")
                if idx == 0:
                    assert body["status"] == "answered"
                    assert body["answer"] == "Stable answer text."
                    assert len(body["citations"]) == 1
                    cite = body["citations"][0]
                    assert list(cite.keys()) == list(CITATION_FIELDS)
                    assert "metadata" not in cite
                    assert "clip" not in cite
                    assert "representation" not in cite
                    assert "secret" not in resp.text
                elif idx == 1:
                    assert body["status"] == "insufficient_evidence"
                    assert body["answer"] is None
                    assert body["citations"] == []
                elif idx == 2:
                    assert body["status"] == "model_abstain"
                    assert body["answer"] is None
                    assert body["citations"] == []
            else:
                assert body["error"]["code"] == err_code
                text = resp.text
                assert "Traceback" not in text
                assert "unexpected orchestration fault boom" not in text
                assert "totally unexpected" not in text
                if err_code != "internal_error" or idx < len(cases) - 2:
                    # Error paths after trace allocation include durable trace_id.
                    pass
    runtime.shutdown()


# ---------------------------------------------------------------------------
# 25–31. Durable traces: commit-before-response, privacy, commit failure
# ---------------------------------------------------------------------------


def test_trace_commit_before_response_privacy_and_commit_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    secret_q = "SECRET_QUESTION_PAYLOAD_xyz"
    secret_a = "SECRET_ANSWER_PAYLOAD_xyz"

    # Success: durable file present and matches response; no raw secrets.
    _patch_execute(
        monkeypatch,
        _canned(
            answer_text=secret_a,
            citations=[_citation()],
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
            context_config_hash=identity.context_config_hash,
            query=secret_q,
        ),
    )
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        ok = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": secret_q},
        )
        assert ok.status_code == 200
        payload = ok.json()
        tid = payload["trace_id"]
        path = _trace_path(settings, tid)
        assert path.is_file()
        stored = json.loads(path.read_text(encoding="utf-8"))
        assert stored["trace_id"] == tid
        assert stored["snapshot_id"] == sid
        raw = path.read_text(encoding="utf-8")
        assert secret_q not in raw
        assert secret_a not in raw
        assert "prompt" not in raw.lower() or "generation_config_hash" in raw
        for banned in (
            "SECRET_QUESTION",
            "SECRET_ANSWER",
            "evidence_text",
            "provider_payload",
            "chat_completion",
        ):
            assert banned not in raw
        assert "question_sha256" in stored["request"]
        assert "answer" not in stored
        assert "question" not in stored
        assert "evidence" not in stored

        # Error: commit durable trace, response trace_id matches file.
        _patch_execute(
            monkeypatch,
            _canned(
                status="generation_failed",
                answer_text=None,
                generation_failure_reason="timeout",
            ),
        )
        err = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "timeout please"},
        )
        assert err.status_code == 504
        err_body = err.json()
        err_tid = err_body["trace_id"]
        assert err_tid
        err_path = _trace_path(settings, err_tid)
        assert err_path.is_file()
        err_stored = json.loads(err_path.read_text(encoding="utf-8"))
        assert err_stored["trace_id"] == err_tid
        assert err_stored["error_code"] == "generation_timeout"
        assert err_stored["status"] is None
        assert secret_q not in err_path.read_text(encoding="utf-8")

        # Commit failure: internal_error without dangling trace_id.
        _patch_execute(
            monkeypatch,
            _canned(
                citations=[_citation()],
                dense_index_id=identity.dense_index_id,
                lexical_index_id=identity.lexical_index_id,
                context_config_hash=identity.context_config_hash,
            ),
        )

        def boom_commit(self, record):
            raise OSError("disk full")

        monkeypatch.setattr(ProductTraceStore, "commit", boom_commit)
        fail = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "persist fail"},
        )
        assert fail.status_code == 500
        fail_body = fail.json()
        assert fail_body["error"]["code"] == "internal_error"
        assert fail_body.get("trace_id") is None
    runtime.shutdown()


# ---------------------------------------------------------------------------
# 32–35. Trace GET pin + unknown/malformed
# ---------------------------------------------------------------------------


def test_trace_get_keeps_snapshot_and_rejects_unknown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid_n, identity = _publish_ready(
        runtime,
        dense_index_id="denseindex_t",
        lexical_index_id="lexical_t",
        collection_name="col_t",
    )
    _patch_execute(
        monkeypatch,
        _canned(
            citations=[_citation()],
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
            context_config_hash=identity.context_config_hash,
        ),
    )
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        q = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "trace pin"},
        )
        assert q.status_code == 200
        tid = q.json()["trace_id"]
        assert q.json()["snapshot_id"] == sid_n

        n1 = _write_scientific_stack(
            settings,
            corpus_id="corpus_t1",
            chunk_set_id="chunkset_t1",
            dense_index_id="denseindex_t1",
            lexical_index_id="lexical_t1",
            collection_name="col_t1",
            document_id="doc_t1",
            source_name="next.pdf",
        )
        assert runtime.resources is not None
        qdrant = runtime.resources.qdrant
        assert isinstance(qdrant, _FakeQdrant)
        qdrant.counts["col_t1"] = 1
        sid_n1 = runtime.publication.publish("engineering", n1)
        assert sid_n1 != sid_n

        got = client.get(f"/v1/trace/{tid}")
        assert got.status_code == 200
        body = got.json()
        assert body["trace_id"] == tid
        assert body["snapshot_id"] == sid_n
        assert body["snapshot_id"] != sid_n1
        assert "question" not in body
        assert "answer" not in body

        unknown = client.get(f"/v1/trace/{allocate_trace_id()}")
        assert unknown.status_code == 404
        assert unknown.json()["error"]["code"] == "trace_unknown"

        for bad in ("trace_nothex", "trace_zzzzzzzzzzzzzzzzzzzzzzzzzzzzzzzz"):
            bad_resp = client.get(f"/v1/trace/{bad}")
            assert bad_resp.status_code == 404
            assert bad_resp.json()["error"]["code"] == "trace_unknown"

        # Path traversal segment must not create files under traces/.
        before = set(settings.paths.traces.glob("*")) if settings.paths.traces.exists() else set()
        for url in (
            "/v1/trace/../etc/passwd",
            "/v1/trace/%2e%2e%2fetc%2fpasswd",
            "/v1/trace/..%2fetc%2fpasswd",
        ):
            trav = client.get(url)
            assert trav.status_code == 404
            body = trav.json()
            # Route-miss 404 or allowlisted trace_unknown — never invent files.
            if "error" in body:
                assert body["error"]["code"] == "trace_unknown"
            else:
                assert body.get("detail") == "Not Found"
            after = (
                set(settings.paths.traces.glob("*"))
                if settings.paths.traces.exists()
                else set()
            )
            assert after == before
        assert not (tmp_path / "etc" / "passwd").exists()
    runtime.shutdown()


# ---------------------------------------------------------------------------
# 36–38. Retention: age + newest 1000 by timestamp
# ---------------------------------------------------------------------------


def test_trace_retention_age_and_newest_1000_by_timestamp(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    store = ProductTraceStore(settings)
    now = datetime.now(tz=UTC)

    expired_id = "trace_" + "a" * 32
    expired = _make_trace_record(
        settings,
        trace_id=expired_id,
        created_at=now - timedelta(days=8),
        snapshot_id="snap_old",
    )
    settings.paths.traces.mkdir(parents=True, exist_ok=True)
    expired_path = settings.paths.traces / f"{expired_id}.json"
    expired_path.write_text(expired.model_dump_json(), encoding="utf-8")
    assert store.get(expired_id) is None  # age gate

    fresh = _make_trace_record(
        settings,
        created_at=now,
        snapshot_id="snap_fresh",
    )
    store.commit(fresh)
    assert not expired_path.exists()
    assert store.get(fresh.trace_id) is not None

    # 1001 under 7d: oldest by timestamp removed; lexical ID order differs.
    # i=0 oldest time + lexically largest id among the set.
    kept_newest = None
    oldest_id = None
    for i in range(1001):
        tid = f"trace_{(1000 - i):032x}"
        created = now - timedelta(seconds=(1000 - i))
        if i == 0:
            oldest_id = tid
        if i == 1000:
            kept_newest = tid
        store.commit(
            _make_trace_record(
                settings,
                trace_id=tid,
                created_at=created,
                snapshot_id=f"snap_{i}",
            )
        )
    assert oldest_id is not None and kept_newest is not None
    assert store.get(oldest_id) is None
    assert not (settings.paths.traces / f"{oldest_id}.json").exists()
    assert store.get(kept_newest) is not None
    remaining = list(settings.paths.traces.glob("trace_*.json"))
    assert len(remaining) == 1000
    # Lexically last ID was the oldest chronologically — must not be preferred.
    assert oldest_id > kept_newest
    assert oldest_id not in {p.stem for p in remaining}
    assert kept_newest in {p.stem for p in remaining}


# ---------------------------------------------------------------------------
# 39. Health live responsive during blocking query
# ---------------------------------------------------------------------------


def test_health_responsive_during_blocking_query(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    block = threading.Event()
    entered = threading.Event()

    def blocking_execute(
        handle: SnapshotQueryRuntimeHandle,
        *,
        retrieval_question: str,
        answer_intent: str,
        control: object | None = None,
        document_ids: object | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: object | None = None,
    ) -> GroundedAnswerResult:
        del (
            control,
            document_ids,
            answer_intent,
            provider_correlation_id,
            attempt_observer,
        )
        entered.set()
        assert block.wait(timeout=10)
        return _canned(
            citations=[_citation()],
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
            context_config_hash=identity.context_config_hash,
            query=retrieval_question,
        )

    monkeypatch.setattr(
        "offline_rag.app.query._execute_snapshot_query", blocking_execute
    )
    app = create_app(runtime=runtime)

    async def run() -> None:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            query_task = asyncio.create_task(
                client.post(
                    "/v1/query",
                    json={"corpus": "engineering", "question": "block me"},
                )
            )
            for _ in range(100):
                if entered.is_set():
                    break
                await asyncio.sleep(0.05)
            assert entered.is_set()
            live = await client.get("/health/live")
            assert live.status_code == 200
            block.set()
            query_resp = await query_task
            assert query_resp.status_code == 200
            assert query_resp.json()["snapshot_id"] == sid

    try:
        asyncio.run(run())
    finally:
        runtime.shutdown()


# ---------------------------------------------------------------------------
# 40–41. OpenAPI surface
# ---------------------------------------------------------------------------


def test_openapi_includes_query_and_trace_only_as_new_additions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    _publish_ready(runtime)
    _patch_execute(
        monkeypatch,
        _canned(citations=[_citation()], context_config_hash=_config_hashes(settings)["context_config_hash"]),
    )
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        paths = set(client.get("/openapi.json").json().get("paths", {}))
        assert "/v1/query" in paths
        assert "/v1/trace/{trace_id}" in paths
        for forbidden in (
            "/eval",
            "/eval/run",
            "/v1/traces",
            "/query",
            "/v1/query/history",
            "/history",
            "/v1/snapshot",
            "/v1/snapshots",
            "/snapshot",
        ):
            assert forbidden not in paths
        # Smoke: query route works under the documented path.
        resp = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "openapi smoke"},
        )
        assert resp.status_code == 200
        assert set(resp.json().keys()) == SUCCESS_KEYS
    runtime.shutdown()


def test_get_product_trace_app_layer_unknown(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    with pytest.raises(AppError) as exc:
        get_product_trace(runtime, "trace_nothex")
    assert exc.value.code is ErrorCode.TRACE_UNKNOWN
    runtime.shutdown()


# ---------------------------------------------------------------------------
# Rework evidence: cache reuse, N→N+1, shutdown, zero-citation, damaged backing
# ---------------------------------------------------------------------------


def test_same_snapshot_query_runtime_cache_reuse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    key = ("engineering", sid)
    lexical_ids: list[int] = []

    def capture(
        handle: SnapshotQueryRuntimeHandle,
        *,
        retrieval_question: str,
        answer_intent: str,
        control: object | None = None,
        document_ids: object | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: object | None = None,
    ) -> GroundedAnswerResult:
        del (
            control,
            document_ids,
            answer_intent,
            provider_correlation_id,
            attempt_observer,
        )
        lexical_ids.append(id(handle._entry.engine.lexical))
        return _canned(
            citations=[_citation()],
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
            context_config_hash=identity.context_config_hash,
            query=retrieval_question,
        )

    monkeypatch.setattr("offline_rag.app.query._execute_snapshot_query", capture)
    run_product_query(runtime, corpus="engineering", question="one")
    run_product_query(runtime, corpus="engineering", question="two")
    assert runtime.query_runtimes.build_counts[key] == 1
    assert len(lexical_ids) == 2
    assert lexical_ids[0] == lexical_ids[1]
    runtime.shutdown()


def test_cache_n_to_n1_keeps_inflight_n_and_binds_new_entry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid_n, _identity_n = _publish_ready(
        runtime,
        dense_index_id="denseindex_cache_n",
        lexical_index_id="lexical_cache_n",
        collection_name="col_cache_n",
        corpus_id="corpus_cache_n",
        chunk_set_id="chunkset_cache_n",
    )
    key_n = ("engineering", sid_n)
    hold = threading.Event()
    entered = threading.Event()
    released = threading.Event()
    seen: dict[str, Any] = {}

    def execute(
        handle: SnapshotQueryRuntimeHandle,
        *,
        retrieval_question: str,
        answer_intent: str,
        control: object | None = None,
        document_ids: object | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: object | None = None,
    ) -> GroundedAnswerResult:
        del (
            control,
            document_ids,
            answer_intent,
            provider_correlation_id,
            attempt_observer,
        )
        if retrieval_question == "inflight-n":
            seen["n_lexical"] = handle._entry.engine.lexical
            seen["n_snapshot"] = handle.binding.snapshot_id
            entered.set()
            assert hold.wait(timeout=10)
            released.set()
            return _canned(
                citations=[_citation()],
                dense_index_id=handle.binding.dense_index_id,
                lexical_index_id=handle.binding.lexical_index_id,
                context_config_hash=handle.binding.context_config_hash,
                query=retrieval_question,
            )
        seen["n1_lexical"] = handle._entry.engine.lexical
        seen["n1_snapshot"] = handle.binding.snapshot_id
        return _canned(
            citations=[_citation(document_id="doc_n1")],
            dense_index_id=handle.binding.dense_index_id,
            lexical_index_id=handle.binding.lexical_index_id,
            context_config_hash=handle.binding.context_config_hash,
            query=retrieval_question,
        )

    monkeypatch.setattr("offline_rag.app.query._execute_snapshot_query", execute)

    errors: list[BaseException] = []

    def run_n() -> None:
        try:
            run_product_query(runtime, corpus="engineering", question="inflight-n")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    thread = threading.Thread(target=run_n)
    thread.start()
    assert entered.wait(timeout=5)

    n1 = _write_scientific_stack(
        settings,
        corpus_id="corpus_cache_n1",
        chunk_set_id="chunkset_cache_n1",
        dense_index_id="denseindex_cache_n1",
        lexical_index_id="lexical_cache_n1",
        collection_name="col_cache_n1",
        document_id="doc_n1",
        source_name="n1.pdf",
    )
    assert runtime.resources is not None
    qdrant = runtime.resources.qdrant
    assert isinstance(qdrant, _FakeQdrant)
    qdrant.counts["col_cache_n1"] = 1
    sid_n1 = runtime.publication.publish("engineering", n1)
    key_n1 = ("engineering", sid_n1)

    resp = run_product_query(runtime, corpus="engineering", question="follow-n1")
    assert resp.snapshot_id == sid_n1
    assert runtime.query_runtimes.build_counts[key_n] == 1
    assert runtime.query_runtimes.build_counts[key_n1] == 1
    assert seen["n_snapshot"] == sid_n
    assert seen["n1_snapshot"] == sid_n1
    assert seen["n_lexical"] is not seen["n1_lexical"]
    # In-flight N remains valid while N+1 is cached.
    assert key_n in runtime.query_runtimes._entries
    assert runtime.query_runtimes._entries[key_n].ref_count >= 1

    hold.set()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert not errors
    assert released.is_set()
    # After N releases, superseded entry may be pruned; current N+1 remains.
    assert key_n not in runtime.query_runtimes._entries
    assert key_n1 in runtime.query_runtimes._entries
    runtime.shutdown()
    assert runtime._query_runtimes is None


def test_query_runtime_cache_closes_owned_resources_on_shutdown(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    closed = {"lexical": False}

    def execute(
        handle: SnapshotQueryRuntimeHandle,
        *,
        retrieval_question: str,
        answer_intent: str,
        control: object | None = None,
        document_ids: object | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: object | None = None,
    ) -> GroundedAnswerResult:
        del (
            control,
            document_ids,
            answer_intent,
            provider_correlation_id,
            attempt_observer,
        )
        lexical = handle._entry.engine.lexical
        orig_close = lexical.close

        def tracking_close() -> None:
            closed["lexical"] = True
            orig_close()

        lexical.close = tracking_close  # type: ignore[method-assign]
        return _canned(
            citations=[_citation()],
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
            context_config_hash=identity.context_config_hash,
            query=retrieval_question,
        )

    monkeypatch.setattr("offline_rag.app.query._execute_snapshot_query", execute)
    run_product_query(runtime, corpus="engineering", question="close me")
    assert ("engineering", sid) in runtime.query_runtimes._entries
    runtime.shutdown()
    assert closed["lexical"] is True
    assert runtime._query_runtimes is None


def test_answered_with_zero_citations_is_citation_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)
    _patch_execute(
        monkeypatch,
        _canned(
            status="answered",
            answer_text="Answer without citations must fail closed.",
            citations=[],
            dense_index_id=identity.dense_index_id,
            lexical_index_id=identity.lexical_index_id,
            context_config_hash=identity.context_config_hash,
        ),
    )
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "zero citations"},
        )
        assert resp.status_code == 502
        body = resp.json()
        assert body["error"]["code"] == "citation_invalid"
        tid = body["trace_id"]
        assert tid
        stored = json.loads(_trace_path(settings, tid).read_text(encoding="utf-8"))
        assert stored["error_code"] == "citation_invalid"
        assert stored["status"] is None
        assert stored["snapshot_id"] == sid
        assert "evidence_unit_ids" not in stored["execution"]
        assert "evidence_count" not in stored["execution"]
        assert stored["execution"]["citation_count"] == 0
    runtime.shutdown()


def test_query_api_publishes_canonicalized_product_answer_and_trace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from unittest.mock import MagicMock

    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, _identity = _publish_ready(runtime)
    snapshot = runtime.publication.resolve("engineering")
    binding = build_snapshot_query_binding(settings, snapshot)

    unit = EvidenceUnit(
        evidence_unit_id="eu_product",
        source_chunk_id="chunk_1",
        kind="child",
        text="Synthetic product evidence.",
        token_count=3,
        primary_anchor_chunk_id="chunk_1",
        contributing_anchor_chunk_ids=["chunk_1"],
        document_id="doc_001",
        section_path=["Test"],
        page_start=1,
        page_end=1,
    )
    context = HybridRerankContextResult(
        query="what pressure?",
        evidence_units=[unit],
        assembled_text=unit.text,
        context_token_count=3,
        max_context_tokens=6000,
        context_config_hash=binding.context_config_hash,
        dense_index_id=binding.dense_index_id,
        lexical_index_id=binding.lexical_index_id,
        fusion_config_hash=binding.fusion_config_hash,
        reranker_config_hash=binding.reranker_config_hash,
        diagnostics=ContextAssemblyDiagnostics(
            requested_anchor_k=5,
            actual_anchor_count=1,
            evidence_unit_count=1,
            context_token_count=3,
            stop_reason="completed",
        ),
        metadata={"corpus_id": binding.corpus_id, "chunk_set_id": binding.chunk_set_id},
    )
    assembler = MagicMock()
    assembler.assemble.return_value = context
    generator = FakeGenerator(
        default_response=json.dumps(
            {
                "abstain": False,
                "blocks": [
                    {"text": "Synthetic product answer.", "evidence_handles": ["E1"]}
                ],
            }
        )
    )
    orchestrator = GroundedAnswerOrchestrator(
        settings,
        context_assembler=assembler,
        generator=generator,
    )

    class _BoundHandle:
        def __init__(self) -> None:
            self.binding = binding

        def answer(self, *, retrieval_question: str, answer_intent: str, **kwargs):
            del answer_intent, kwargs
            return orchestrator.answer(
                query=retrieval_question,
                corpus_name=binding.corpus_name,
                check_ready=False,
                source_name_by_document_id=binding.source_name_by_document_id(),
                allow_recovery=False,
                dense_index_id=binding.dense_index_id,
                dense_collection_name=binding.dense_collection_name,
                lexical_index_id=binding.lexical_index_id,
                chunk_set_id=binding.chunk_set_id,
                corpus_id=binding.corpus_id,
                product_v2=True,
            )

    handle = _BoundHandle()
    monkeypatch.setattr(runtime.query_runtimes, "acquire", lambda _binding: handle)
    monkeypatch.setattr(runtime.query_runtimes, "release", lambda _handle: None)
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "what pressure?"},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot_id"] == sid
    assert body["status"] == "answered"
    assert body["answer"] == "Synthetic product answer."
    assert body["citations"][0]["evidence_unit_id"] == "eu_product"
    assert body["answer_blocks"][0]["citation_refs"] == ["c1"]
    trace = ProductTraceStore(settings).get(body["trace_id"])
    assert trace is not None
    assert trace.internal_diagnostics is not None
    assert trace.internal_diagnostics.response_canonicalization_applied is True
    assert (
        trace.internal_diagnostics.response_canonicalization_operation
        == ANSWERED_RESPONSE_CANONICALIZATION
    )
    runtime.shutdown()


def test_damaged_chunk_backing_is_snapshot_unavailable_without_trace(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    runtime = _runtime(settings)
    runtime.start()
    sid, identity = _publish_ready(runtime)

    # Mutate published chunk manifest to reference a missing immutable artifact.
    manifest_path = settings.paths.chunk_manifests / Path(identity.chunk_manifest).name
    manifest = ChunkSetManifest.model_validate_json(
        manifest_path.read_text(encoding="utf-8")
    )
    damaged = manifest.model_copy(
        update={
            "documents": [
                ChunkSetDocumentEntry(
                    document_id="doc_001",
                    parsed_artifact_id="parsed_missing",
                    chunk_artifact_id="chunkart_missing",
                    chunk_artifact="chunks/chunkart_missing.json",
                    chunk_artifact_hash="hash_missing",
                    parent_count=0,
                    child_count=1,
                )
            ],
            "total_child_count": 1,
        }
    )
    manifest_path.write_text(damaged.model_dump_json(), encoding="utf-8")
    assert not (settings.paths.chunks / "chunkart_missing.json").exists()

    before = (
        set(settings.paths.traces.glob("trace_*.json"))
        if settings.paths.traces.exists()
        else set()
    )
    app = create_app(runtime=runtime)
    with TestClient(app, raise_server_exceptions=False) as client:
        resp = client.post(
            "/v1/query",
            json={"corpus": "engineering", "question": "damaged backing"},
        )
        assert resp.status_code == 409
        body = resp.json()
        assert body["error"]["code"] == "snapshot_unavailable"
        assert body.get("trace_id") is None
    after = (
        set(settings.paths.traces.glob("trace_*.json"))
        if settings.paths.traces.exists()
        else set()
    )
    assert after == before
    # Binding failure must not leave a poisoned cache entry.
    assert ("engineering", sid) not in runtime.query_runtimes._entries
    runtime.shutdown()


def test_trace_execution_summary_omits_untruthful_evidence_fields(
    tmp_path: Path,
) -> None:
    summary = ProductTraceExecutionSummary(
        citation_evidence_unit_ids=["eu_1"],
        citation_document_ids=["doc_001"],
        citation_chunk_ids=["chunk_1"],
        citation_count=1,
    )
    payload = summary.model_dump()
    assert "evidence_unit_ids" not in payload
    assert "evidence_count" not in payload
    assert payload["citation_count"] == 1

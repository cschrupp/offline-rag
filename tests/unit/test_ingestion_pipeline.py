"""Ingestion pipeline unit tests for TXT/Markdown (no Docling artifacts)."""

from __future__ import annotations

import hashlib
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

from offline_rag.config import load_settings
from offline_rag.core.ids import parsed_artifact_id
from offline_rag.domain.blocks import (
    ContentBlock,
    ContentType,
    ParsedDocument,
    ParseWarning,
    WarningCategory,
)
from offline_rag.domain.documents import Document
from offline_rag.domain.ingestion import FileIngestionStatus, IngestionStatus
from offline_rag.ingestion.docling_artifacts import write_provisioning_manifest
from offline_rag.ingestion.docling_parser import (
    DoclingNativeStructureCaptureError,
    DoclingNativeStructureCaptureTelemetry,
    DoclingNativeStructureParseResult,
    DoclingPdfParser,
)
from offline_rag.ingestion.docling_structure import (
    build_docling_native_structure_sidecar,
    load_docling_native_structure_sidecar,
    load_native_capture_receipt,
)
from offline_rag.ingestion.persistence import (
    load_corpus_manifest,
    load_corpus_state,
    write_parsed_document,
)
from offline_rag.ingestion.pipeline import run_ingestion


def _settings(tmp_path: Path):
    settings = load_settings(yaml_paths=[], environ={})
    return settings.model_copy(
        update={
            "paths": settings.paths.model_copy(
                update={
                    "processed": tmp_path / "processed",
                    "manifests": tmp_path / "manifests",
                    "corpora": tmp_path / "corpora",
                    "chunks": tmp_path / "chunks",
                    "chunk_manifests": tmp_path / "chunk_manifests",
                    "docling_artifacts": tmp_path / "docling",
                }
            )
        }
    )


def test_ingest_idempotent_reuse(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.txt").write_text("hello world\n\nsecond\n", encoding="utf-8")
    settings = _settings(tmp_path)

    first = run_ingestion(settings=settings, inputs=[docs], corpus_name="default")
    assert first.status == IngestionStatus.SUCCESS
    assert first.files_parsed == 1
    assert first.corpus_id

    second = run_ingestion(settings=settings, inputs=[docs], corpus_name="default")
    assert second.status == IngestionStatus.NO_OP
    assert second.files_reused == 1
    assert second.files_parsed == 0
    assert second.corpus_id == first.corpus_id


def test_additive_corpus_and_isolation(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "a.txt").write_text("aaa\n", encoding="utf-8")
    (docs / "b.txt").write_text("bbb\n", encoding="utf-8")
    settings = _settings(tmp_path)

    first = run_ingestion(
        settings=settings, inputs=[docs / "a.txt"], corpus_name="alpha"
    )
    assert first.files_added == 1
    second = run_ingestion(
        settings=settings, inputs=[docs / "b.txt"], corpus_name="alpha"
    )
    assert second.status == IngestionStatus.SUCCESS
    assert second.corpus_id != first.corpus_id

    # Partial re-ingest of A must keep B.
    third = run_ingestion(
        settings=settings, inputs=[docs / "a.txt"], corpus_name="alpha"
    )
    assert third.status == IngestionStatus.NO_OP
    assert third.corpus_id == second.corpus_id

    other = run_ingestion(
        settings=settings, inputs=[docs / "a.txt"], corpus_name="beta"
    )
    assert other.corpus_id  # may match content snapshot, but state is isolated
    assert (tmp_path / "corpora" / "alpha" / "state.json").exists()
    assert (tmp_path / "corpora" / "beta" / "state.json").exists()


def test_failed_file_does_not_commit_state(tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "ok.txt").write_text("ok\n", encoding="utf-8")
    (docs / "bad.pdf").write_bytes(b"%PDF-1.4 broken")
    settings = _settings(tmp_path)

    report = run_ingestion(settings=settings, inputs=[docs], corpus_name="default")
    assert report.status == IngestionStatus.FAILED
    assert report.corpus_id is None
    assert any(item.status == FileIngestionStatus.FAILED for item in report.files)
    assert not (tmp_path / "corpora" / "default" / "state.json").exists()


def _parsed_pdf(
    *,
    path: Path,
    document_id: str,
    content_hash: str,
    body: str | None,
    include_ocr_warning: bool,
    parse_config_hash: str = "f" * 64,
) -> ParsedDocument:
    blocks = []
    if body:
        blocks.append(
            ContentBlock(
                id=f"{document_id}_block_0",
                document_id=document_id,
                order=0,
                content_type=ContentType.TEXT,
                text=body,
            )
        )
    warnings = []
    if include_ocr_warning:
        warnings.append(
            ParseWarning(
                category=WarningCategory.OCR_REQUIRED,
                message="OCR is disabled.",
                source_path=path.name,
            )
        )
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri=path.name,
            title=path.stem,
            mime_type="application/pdf",
            content_hash=content_hash,
            ingested_at=datetime(1970, 1, 1, tzinfo=UTC),
            parser_version="synthetic",
        ),
        blocks=blocks,
        parser_name="docling_pdf",
        parser_version="synthetic",
        warnings=warnings,
        parse_config_hash=parse_config_hash,
    )


def _patch_pdf_parser(monkeypatch: pytest.MonkeyPatch, parsed_factory) -> None:
    monkeypatch.setattr(DoclingPdfParser, "parse_config_hash", lambda self: "f" * 64)

    def parse(self, path, *, document_id, content_hash):
        return parsed_factory(path, document_id, content_hash)

    monkeypatch.setattr(DoclingPdfParser, "parse", parse)


def test_empty_ocr_required_pdf_rejects_mixed_batch_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from offline_rag.app.ingest import _map_ingestion_failure

    docs = tmp_path / "docs"
    docs.mkdir()
    existing = docs / "existing.txt"
    existing.write_text("Previously published source.\n", encoding="utf-8")
    settings = _settings(tmp_path)
    initial = run_ingestion(settings=settings, inputs=[existing], corpus_name="default")
    assert initial.status == IngestionStatus.SUCCESS
    state_path = tmp_path / "corpora" / "default" / "state.json"
    state_before = state_path.read_bytes()

    added = docs / "valid-new.txt"
    added.write_text("A valid additional source.\n", encoding="utf-8")
    scanned = docs / "scanned.pdf"
    scanned.write_bytes(b"%PDF synthetic scanned file")

    def parsed_factory(path: Path, document_id: str, content_hash: str):
        if path.suffix == ".pdf":
            return _parsed_pdf(
                path=path,
                document_id=document_id,
                content_hash=content_hash,
                body=None,
                include_ocr_warning=True,
            )
        raise AssertionError("TXT parser is not replaced")

    _patch_pdf_parser(monkeypatch, parsed_factory)
    report = run_ingestion(
        settings=settings, inputs=[added, scanned], corpus_name="default"
    )

    assert report.status == IngestionStatus.FAILED
    assert report.metadata["failure_class"] == "document"
    assert report.metadata["failure_reason"] == "ocr_required"
    failed_pdf = next(
        item for item in report.files if item.source_name == "scanned.pdf"
    )
    assert failed_pdf.metadata["failure_reason"] == "ocr_required"
    error = _map_ingestion_failure(report)
    assert error.code.value == "document_invalid"
    assert error.details["reason"] == "ocr_required"
    assert "ocr tool" in failed_pdf.error.lower()
    assert state_path.read_bytes() == state_before


def test_cached_empty_ocr_required_pdf_is_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from offline_rag.core.ids import content_hash_from_path, parsed_artifact_id

    docs = tmp_path / "docs"
    docs.mkdir()
    scanned = docs / "scanned.pdf"
    scanned.write_bytes(b"%PDF synthetic scanned file")
    settings = _settings(tmp_path)
    content_hash = content_hash_from_path(scanned)
    document_id = f"doc_{content_hash}"
    cfg_hash = "f" * 64
    parsed = _parsed_pdf(
        path=scanned,
        document_id=document_id,
        content_hash=content_hash,
        body=None,
        include_ocr_warning=True,
        parse_config_hash=cfg_hash,
    ).model_copy(
        update={
            "parsed_artifact_id": parsed_artifact_id(document_id, cfg_hash),
        }
    )
    write_parsed_document(settings.paths.processed, parsed)

    _patch_pdf_parser(
        monkeypatch,
        lambda *_args: (_ for _ in ()).throw(
            AssertionError("cached parsed artifact should be reused")
        ),
    )
    report = run_ingestion(settings=settings, inputs=[scanned], corpus_name="default")
    assert report.status == IngestionStatus.FAILED
    assert report.files_reused == 0
    assert report.metadata["failure_reason"] == "ocr_required"
    assert not (tmp_path / "corpora" / "default" / "state.json").exists()


@pytest.mark.parametrize(
    ("body", "warning"),
    [
        ("Short but useful.", True),
        ("Partial native text from one page of a larger scan.", False),
    ],
)
def test_pdf_with_usable_blocks_remains_eligible(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    body: str,
    warning: bool,
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    pdf = docs / "partially-readable.pdf"
    pdf.write_bytes(b"%PDF synthetic text-bearing file")
    settings = _settings(tmp_path)

    _patch_pdf_parser(
        monkeypatch,
        lambda path, document_id, content_hash: _parsed_pdf(
            path=path,
            document_id=document_id,
            content_hash=content_hash,
            body=body,
            include_ocr_warning=warning,
        ),
    )
    report = run_ingestion(settings=settings, inputs=[pdf], corpus_name="default")
    assert report.status == IngestionStatus.SUCCESS
    assert report.files_parsed == 1
    assert report.blocks_total == 1


def test_native_structure_capture_uses_ingestion_custody_and_reuses_receipt(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from test_semantic_profile_sp02_execution import qualify_profile_lineage

    from offline_rag.chunking.pipeline import chunking_status_for_corpus, run_chunking
    from offline_rag.chunking.tokenize import FakeTokenCounter
    from offline_rag.domain.chunking import ChunkingStatus
    from offline_rag.ingestion import docling_structure

    docs = tmp_path / "docs"
    docs.mkdir()
    pdf = docs / "native.pdf"
    pdf.write_bytes(b"%PDF synthetic native-structure test")
    settings = _settings(tmp_path)
    parser_stack = {
        "backend_identity": "docling-test-backend",
        "docling_version": "2.test",
        "docling_core_version": "2.test",
        "docling_parse_version": "7.test",
        "ocr_enabled": False,
    }
    model_root = settings.paths.docling_artifacts
    model_root.mkdir(parents=True)
    model_file = model_root / "tableformer.bin"
    model_file.write_bytes(b"fixture model")
    write_provisioning_manifest(model_root, docling_version="test")
    model_artifacts = docling_structure.fingerprint_docling_artifacts(model_root)
    parse_cfg = "f" * 64
    calls = 0

    def parser_stack_identity(self):
        return parser_stack

    def parse_config(self):
        return parse_cfg

    def parse_with_structure(self, path, *, document_id, content_hash):
        nonlocal calls
        calls += 1
        parsed = _parsed_pdf(
            path=path,
            document_id=document_id,
            content_hash=content_hash,
            body="Native source text for a custody regression.",
            include_ocr_warning=False,
            parse_config_hash=parse_cfg,
        )
        parsed = parsed.model_copy(
            update={
                "blocks": [
                    parsed.blocks[0].model_copy(
                        update={"section_path": ["First section"]}
                    ),
                    parsed.blocks[0].model_copy(
                        update={
                            "id": f"{document_id}_block_1",
                            "order": 1,
                            "section_path": ["Second section"],
                            "text": "Another example has no initialism.",
                        }
                    ),
                ],
                "parser_version": DoclingPdfParser.version,
                "parsed_artifact_id": parsed_artifact_id(document_id, parse_cfg),
                "metadata": {"parser_stack": parser_stack},
                "document": parsed.document.model_copy(
                    update={
                        "parser_version": DoclingPdfParser.version,
                        "metadata": {"parser_stack": parser_stack},
                    }
                ),
            }
        )
        native = {
            "texts": [{"self_ref": "#/texts/0", "text": parsed.blocks[0].text}],
            "tables": [],
            "pictures": [],
            "key_value_items": [],
            "form_items": [],
            "field_regions": [],
            "field_items": [],
            "groups": [],
        }
        sidecar = build_docling_native_structure_sidecar(
            docling_document=type(
                "NativeDocumentFixture",
                (),
                {"model_dump": lambda _self, *, mode: native},
            )(),
            parsed=parsed,
            parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
            parser_stack=parser_stack,
            model_artifacts=model_artifacts,
            parsed_block_ids_by_native_ref={"#/texts/0": [parsed.blocks[0].id]},
        )
        return DoclingNativeStructureParseResult(
            parsed_document=parsed,
            sidecar=sidecar,
            telemetry=DoclingNativeStructureCaptureTelemetry(
                stage_durations_ms={"docling_conversion": 12},
                conversion_warning_count=1,
                conversion_warning_classes={"FixtureWarning": 1},
                table_markdown_fallback_count=0,
                unsupported_label_count=0,
            ),
        )

    monkeypatch.setattr(
        DoclingPdfParser, "parser_stack_provenance", parser_stack_identity
    )
    monkeypatch.setattr(DoclingPdfParser, "parse_config_hash", parse_config)
    monkeypatch.setattr(
        DoclingPdfParser, "parse_with_native_structure", parse_with_structure
    )
    monkeypatch.setattr(
        docling_structure,
        "fingerprint_docling_artifacts",
        lambda _root: model_artifacts,
    )

    monkeypatch.setattr(
        DoclingPdfParser,
        "parse",
        lambda self, *args, **kwargs: (
            parse_with_structure(self, *args, **kwargs).parsed_document
        ),
    )
    baseline = run_ingestion(
        settings=settings, inputs=[pdf], corpus_name="native-capture"
    )
    manifest_path = settings.paths.manifests / f"{baseline.corpus_id}.json"
    manifest_bytes = manifest_path.read_bytes()
    assert (
        run_chunking(
            settings=settings,
            corpus_name="native-capture",
            token_counter=FakeTokenCounter(),
        ).status
        is ChunkingStatus.SUCCESS
    )

    first = run_ingestion(
        settings=settings,
        inputs=[pdf],
        corpus_name="native-capture",
        capture_docling_native_structure=True,
    )
    assert first.status is IngestionStatus.SUCCESS
    assert calls == 2
    assert first.corpus_id == baseline.corpus_id
    assert manifest_path.read_bytes() == manifest_bytes
    assert chunking_status_for_corpus(settings, "native-capture") == "CURRENT"

    state_path = settings.paths.corpora / "native-capture" / "state.json"
    state = load_corpus_state(state_path)
    source_entry = next(iter(state.sources.values()))
    assert source_entry.native_structure_sidecar_id
    assert source_entry.native_capture_receipt_id
    parsed = ParsedDocument.model_validate_json(
        (
            settings.paths.processed / f"{source_entry.parsed_artifact_id}.json"
        ).read_bytes()
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    sidecar = load_docling_native_structure_sidecar(
        settings.paths.processed,
        source_entry.native_structure_sidecar_id,
        parsed,
        parsed_sha256=parsed_sha256,
    )
    receipt = load_native_capture_receipt(
        settings.paths.processed, source_entry.native_capture_receipt_id, sidecar
    )
    assert receipt.conversion_warning_count == 1
    assert receipt.conversion_warning_classes == {"FixtureWarning": 1}
    manifest_path = settings.paths.manifests / f"{first.corpus_id}.json"
    manifest = load_corpus_manifest(manifest_path)
    assert manifest.documents[0].native_structure_sidecar_id is None

    second = run_ingestion(
        settings=settings,
        inputs=[pdf],
        corpus_name="native-capture",
        capture_docling_native_structure=True,
    )
    assert second.status is IngestionStatus.NO_OP
    assert calls == 2

    qualify_profile_lineage(parsed, tmp_path)
    for filename in (
        f"{sidecar.sidecar_id}.json",
        f"{receipt.receipt_id}.capture.json",
        f"{parsed.parsed_artifact_id}.json",
    ):
        path = settings.paths.processed / filename
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        rejected = run_ingestion(
            settings=settings,
            inputs=[pdf],
            corpus_name="native-capture",
            capture_docling_native_structure=True,
        )
        assert rejected.status is IngestionStatus.FAILED
        assert state_path.read_bytes() == state.model_dump_json().encode()
        path.write_bytes(original)
    assert calls == 2


@pytest.mark.parametrize(
    ("failure_stage", "expected_conversion_count", "expected_fallback_parse_count"),
    [
        ("preflight", 1, 1),
        ("after_conversion", 1, 0),
    ],
)
def test_optional_native_capture_failure_preserves_one_canonical_conversion(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    failure_stage: str,
    expected_conversion_count: int,
    expected_fallback_parse_count: int,
) -> None:
    docs = tmp_path / "docs"
    docs.mkdir()
    pdf = docs / "capture-failure.pdf"
    pdf.write_bytes(b"%PDF synthetic optional capture failure")
    settings = _settings(tmp_path)
    parse_config = "f" * 64
    conversion_count = 0
    fallback_parse_count = 0

    def build_parsed(document_id: str, content_hash: str) -> ParsedDocument:
        parsed = _parsed_pdf(
            path=pdf,
            document_id=document_id,
            content_hash=content_hash,
            body="Canonical parsed content survives optional native capture failure.",
            include_ocr_warning=False,
            parse_config_hash=parse_config,
        )
        return parsed.model_copy(
            update={
                "parser_name": DoclingPdfParser.name,
                "parser_version": DoclingPdfParser.version,
                "metadata": {"parser_stack": {"docling_version": "fixture"}},
                "document": parsed.document.model_copy(
                    update={"parser_version": DoclingPdfParser.version}
                ),
            }
        )

    def parse(self, _path, *, document_id, content_hash):
        nonlocal conversion_count, fallback_parse_count
        conversion_count += 1
        fallback_parse_count += 1
        return build_parsed(document_id, content_hash)

    def parse_with_native(self, _path, *, document_id, content_hash):
        nonlocal conversion_count
        if failure_stage == "preflight":
            raise DoclingNativeStructureCaptureError("capture_preflight_failed")
        conversion_count += 1
        raise DoclingNativeStructureCaptureError(
            "capture_validation_failed",
            parsed_document=build_parsed(document_id, content_hash),
        )

    monkeypatch.setattr(
        DoclingPdfParser, "parse_config_hash", lambda _self: parse_config
    )
    monkeypatch.setattr(DoclingPdfParser, "parse", parse)
    monkeypatch.setattr(
        DoclingPdfParser, "parse_with_native_structure", parse_with_native
    )

    report = run_ingestion(
        settings=settings,
        inputs=[pdf],
        corpus_name="optional-native-failure",
        capture_native_structure_during_fresh_pdf_conversion=True,
    )

    assert report.status is IngestionStatus.SUCCESS
    assert report.files_parsed == 1
    assert conversion_count == expected_conversion_count
    assert fallback_parse_count == expected_fallback_parse_count
    result = report.files[0]
    assert result.metadata["native_structure_capture_status"] == (
        "failed_optional_capture"
    )
    assert result.metadata["native_structure_capture_failure_class"] in {
        "capture_preflight_failed",
        "capture_validation_failed",
    }
    persisted = ParsedDocument.model_validate_json(
        (settings.paths.processed / f"{result.parsed_artifact_id}.json").read_bytes()
    )
    assert persisted.blocks[0].text.startswith("Canonical parsed content")


@pytest.mark.parametrize(
    ("required_capture", "expected_status"),
    [
        (False, IngestionStatus.SUCCESS),
        (True, IngestionStatus.FAILED),
    ],
)
def test_docling_telemetry_iteration_failure_is_capture_only(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    required_capture: bool,
    expected_status: IngestionStatus,
) -> None:
    from enum import Enum

    from offline_rag.ingestion import docling_parser, docling_structure, pipeline

    class ConversionStatus(Enum):
        SUCCESS = "success"
        FAILURE = "failure"

    class ConversionError(Exception):
        pass

    labels = SimpleNamespace(
        TITLE="title",
        SECTION_HEADER="section_header",
        LIST_ITEM="list_item",
        CODE="code",
        TABLE="table",
        TEXT="text",
        PARAGRAPH="paragraph",
        CAPTION="caption",
        FOOTNOTE="footnote",
        PAGE_HEADER="page_header",
        PAGE_FOOTER="page_footer",
    )

    class TextItem:
        label = labels.TEXT
        text = "Canonical parsed paragraph remains available after telemetry failure."
        prov = ()
        self_ref = "#/texts/0"

    class BrokenWarningCollection:
        def __bool__(self):
            return True

        def __iter__(self):
            yield RuntimeError("fixture warning")
            raise RuntimeError("telemetry enumeration failed")

    class FakeDoclingDocument:
        def iterate_items(self):
            return iter(((TextItem(), 0),))

    class FakeConverter:
        calls = 0

        def convert(self, _path):
            self.calls += 1
            return SimpleNamespace(
                status=ConversionStatus.SUCCESS,
                document=FakeDoclingDocument(),
                errors=BrokenWarningCollection(),
            )

    fake_packages = {
        "docling": ModuleType("docling"),
        "docling.datamodel": ModuleType("docling.datamodel"),
        "docling.datamodel.base_models": ModuleType("docling.datamodel.base_models"),
        "docling.exceptions": ModuleType("docling.exceptions"),
        "docling_core": ModuleType("docling_core"),
        "docling_core.types": ModuleType("docling_core.types"),
        "docling_core.types.doc": ModuleType("docling_core.types.doc"),
    }
    for package_name in (
        "docling",
        "docling.datamodel",
        "docling_core",
        "docling_core.types",
    ):
        fake_packages[package_name].__path__ = []
    fake_packages["docling.datamodel.base_models"].ConversionStatus = ConversionStatus
    fake_packages["docling.exceptions"].ConversionError = ConversionError
    fake_packages["docling_core.types.doc"].DocItemLabel = labels
    fake_packages["docling_core.types.doc"].TextItem = TextItem
    fake_packages["docling_core.types.doc"].TableItem = type("TableItem", (), {})
    for module_name, module in fake_packages.items():
        monkeypatch.setitem(sys.modules, module_name, module)

    docs = tmp_path / "docs"
    docs.mkdir()
    pdf = docs / "telemetry-failure.pdf"
    pdf.write_bytes(b"%PDF synthetic telemetry failure")
    settings = _settings(tmp_path)
    parser = DoclingPdfParser(artifacts_path=settings.paths.docling_artifacts)
    converter = FakeConverter()
    parse_config = "f" * 64
    parser_stack = {
        "backend_identity": "docling-test-backend",
        "docling_version": "2.test",
        "docling_core_version": "2.test",
        "docling_parse_version": "7.test",
        "ocr_enabled": False,
    }
    monkeypatch.setattr(
        DoclingPdfParser, "_converter_instance", lambda _self: converter
    )
    monkeypatch.setattr(
        DoclingPdfParser, "parser_stack_provenance", lambda _self: parser_stack
    )
    monkeypatch.setattr(
        DoclingPdfParser, "parse_config_hash", lambda _self: parse_config
    )
    monkeypatch.setattr(
        docling_parser, "require_docling_artifacts", lambda _path: tmp_path
    )
    monkeypatch.setattr(
        docling_structure, "fingerprint_docling_artifacts", lambda _root: {}
    )
    monkeypatch.setattr(
        pipeline,
        "_parser_for_media",
        lambda _media_type, _settings: (
            DoclingPdfParser.name,
            DoclingPdfParser.version,
            parser,
            False,
        ),
    )

    report = run_ingestion(
        settings=settings,
        inputs=[pdf],
        corpus_name="telemetry-failure",
        capture_docling_native_structure=required_capture,
        capture_native_structure_during_fresh_pdf_conversion=not required_capture,
    )

    assert report.status is expected_status
    assert converter.calls == 1
    state_path = settings.paths.corpora / "telemetry-failure" / "state.json"
    if required_capture:
        assert not state_path.exists()
        assert report.files[0].status is FileIngestionStatus.FAILED
    else:
        assert state_path.exists()
        assert report.files_parsed == 1
        assert report.files[0].metadata["native_structure_capture_status"] == (
            "failed_optional_capture"
        )
        assert (
            report.files[0].metadata["native_structure_capture_failure_class"]
            == "conversion_telemetry_unavailable"
        )
        state = load_corpus_state(state_path)
        source_entry = next(iter(state.sources.values()))
        assert source_entry.native_structure_sidecar_id is None
        assert source_entry.native_capture_receipt_id is None
        persisted = ParsedDocument.model_validate_json(
            (
                settings.paths.processed / f"{source_entry.parsed_artifact_id}.json"
            ).read_bytes()
        )
        assert persisted.blocks[0].text.startswith("Canonical parsed paragraph")

    assert not list(settings.paths.processed.glob("docstruct_*.json"))
    assert not list(settings.paths.processed.glob("doccap_*.capture.json"))

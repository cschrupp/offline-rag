from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from offline_rag.app.errors import AppError
from offline_rag.app.workspace import source_inspection
from offline_rag.app.workspace.models import WorkspaceStatus
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.ingestion.docling_parser import PdfOutlineEntry, PdfOutlineReadResult
from offline_rag.ingestion.semantic_source_analysis import NativeDocumentAnalysis


def _parsed() -> ParsedDocument:
    document_id = "doc_" + "a" * 64
    source_bytes = b"synthetic PDF bytes"
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="fixture://manual.pdf",
            title="Synthetic manual",
            content_hash=hashlib.sha256(source_bytes).hexdigest(),
            ingested_at=datetime(2026, 12, 16, tzinfo=UTC),
            parser_version="fixture-1",
        ),
        blocks=[
            ContentBlock(
                id="heading_1",
                document_id=document_id,
                order=0,
                content_type=ContentType.HEADING,
                text="1 Scope",
                page_number=1,
                section_path=["1 Scope"],
            )
        ],
        parser_name="fixture-parser",
        parser_version="1.0",
        parsed_artifact_id="parsed_" + "c" * 64,
        parse_config_hash="cfg_" + "d" * 64,
    )


def _outline() -> PdfOutlineReadResult:
    return PdfOutlineReadResult(
        page_count=10,
        entries=(
            PdfOutlineEntry(
                ordinal=0,
                level=0,
                label="1 Scope",
                original_label="1 Scope",
                marker=None,
                parent_ordinal=None,
                physical_page_number=1,
                destination_kind="XYZ",
                destination_x=1.0,
                destination_y=2.0,
            ),
        ),
    )


def _test_inputs():
    parsed = _parsed()
    parsed_bytes = parsed.model_dump_json().encode("utf-8")
    source_bytes = b"synthetic PDF bytes"
    source = SimpleNamespace(
        active=True,
        source_id="src_fixture",
        version=2,
        document_id=parsed.document.document_id,
        content_hash=parsed.document.content_hash,
        byte_size=len(source_bytes),
        vault_object_id="vault_fixture",
    )
    record = SimpleNamespace(
        status=WorkspaceStatus.ACTIVE,
        revision=4,
        current_snapshot_id="snap_fixture",
        backing_corpus_name="corpus_fixture",
        sources=[source],
    )
    entry = SimpleNamespace(
        document_id=parsed.document.document_id,
        source_content_hash=parsed.document.content_hash,
        parsed_artifact_id=parsed.parsed_artifact_id,
        parse_config_hash=parsed.parse_config_hash,
        processed_artifact_hash=artifact_bytes_hash(parsed_bytes),
        native_structure_sidecar_id=None,
        native_structure_sidecar_hash=None,
    )
    snapshot = SimpleNamespace(corpus_manifest=SimpleNamespace(documents=[entry]))
    settings = SimpleNamespace(paths=SimpleNamespace(processed=None))
    return settings, record, snapshot, source_bytes, parsed_bytes


def _publication(snapshot):
    return SimpleNamespace(resolve_snapshot=lambda _corpus, _snapshot: snapshot)


def test_load_source_inspection_is_read_only_and_snapshot_bound(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, record, snapshot, source_bytes, parsed_bytes = _test_inputs()
    monkeypatch.setattr(
        source_inspection,
        "WorkspaceStore",
        lambda _settings: SimpleNamespace(get=lambda _workspace_id: record),
    )
    monkeypatch.setattr(
        source_inspection,
        "load_active_source_content",
        lambda *_args, **_kwargs: SimpleNamespace(
            data=source_bytes,
            content_type="application/pdf",
        ),
    )
    monkeypatch.setattr(
        source_inspection,
        "read_pinned_artifact",
        lambda *_args, **_kwargs: parsed_bytes,
    )
    monkeypatch.setattr(
        source_inspection,
        "read_pdf_outline_metadata",
        lambda _data: _outline(),
    )
    inspection = source_inspection.load_source_inspection(
        settings,
        publication=_publication(snapshot),
        workspace_id="ws_fixture",
        source_id="src_fixture",
        expected_snapshot_id="snap_fixture",
    )

    assert inspection.navigation.source_binding.workspace_revision == 4
    assert inspection.navigation.source_binding.snapshot_id == "snap_fixture"
    assert inspection.navigation.source_binding.source_version == 2
    assert inspection.navigation.outline_observations[0].heading_block_id == "heading_1"
    assert inspection.navigation.projection_id.startswith("navproj_")
    assert inspection.terminology.native_structure_status == "unavailable"
    assert inspection.terminology.parsed_blocks_scanned_for_abbreviations == 1
    assert inspection.inspection_id.startswith("srcinspect_")


def test_load_source_inspection_rejects_stale_snapshot_before_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, record, _snapshot, _source_bytes, _parsed_bytes = _test_inputs()
    monkeypatch.setattr(
        source_inspection,
        "WorkspaceStore",
        lambda _settings: SimpleNamespace(get=lambda _workspace_id: record),
    )
    monkeypatch.setattr(
        source_inspection,
        "load_active_source_content",
        lambda *_args, **_kwargs: pytest.fail(
            "stale snapshot must fail before source read"
        ),
    )

    with pytest.raises(AppError) as error:
        source_inspection.load_source_inspection(
            settings,
            publication=_publication(_snapshot),
            workspace_id="ws_fixture",
            source_id="src_fixture",
            expected_snapshot_id="snap_stale",
        )

    assert error.value.details["reason"] == "source_navigation_snapshot_mismatch"


def test_source_bytes_are_verified_before_outline_inspection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, record, snapshot, _source_bytes, _parsed_bytes = _test_inputs()
    monkeypatch.setattr(
        source_inspection,
        "WorkspaceStore",
        lambda _settings: SimpleNamespace(get=lambda _workspace_id: record),
    )
    monkeypatch.setattr(
        source_inspection,
        "load_active_source_content",
        lambda *_args, **_kwargs: SimpleNamespace(
            data=b"different source",
            content_type="application/pdf",
        ),
    )
    monkeypatch.setattr(
        source_inspection,
        "read_pdf_outline_metadata",
        lambda _data: pytest.fail("unverified source bytes must not be parsed"),
    )

    with pytest.raises(AppError) as error:
        source_inspection.load_source_inspection(
            settings,
            publication=_publication(snapshot),
            workspace_id="ws_fixture",
            source_id="src_fixture",
            expected_snapshot_id="snap_fixture",
        )

    assert error.value.details["reason"] == "source_navigation_unavailable"


def test_published_native_sidecar_is_pinned_into_both_products(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings, record, snapshot, source_bytes, parsed_bytes = _test_inputs()
    sidecar_id = "docstruct_" + "f" * 64
    sidecar_hash = "art_" + "a" * 64
    snapshot.corpus_manifest.documents[0].native_structure_sidecar_id = sidecar_id
    snapshot.corpus_manifest.documents[0].native_structure_sidecar_hash = sidecar_hash
    sidecar = SimpleNamespace(sidecar_id=sidecar_id)
    monkeypatch.setattr(
        source_inspection,
        "WorkspaceStore",
        lambda _settings: SimpleNamespace(get=lambda _workspace_id: record),
    )
    monkeypatch.setattr(
        source_inspection,
        "load_active_source_content",
        lambda *_args, **_kwargs: SimpleNamespace(
            data=source_bytes,
            content_type="application/pdf",
        ),
    )
    monkeypatch.setattr(
        source_inspection,
        "read_pinned_artifact",
        lambda *_args, **_kwargs: parsed_bytes,
    )
    monkeypatch.setattr(
        source_inspection,
        "read_pdf_outline_metadata",
        lambda _data: _outline(),
    )
    monkeypatch.setattr(
        source_inspection,
        "load_docling_native_structure_sidecar",
        lambda _root, actual_id, _parsed, *, parsed_sha256, expected_digest: (
            sidecar
            if actual_id == sidecar_id
            and expected_digest == sidecar_hash
            and len(parsed_sha256) == 64
            else pytest.fail("native sidecar must use pinned identities")
        ),
    )
    monkeypatch.setattr(
        source_inspection,
        "analyze_native_document_structure",
        lambda _sidecar, _parsed, *, parsed_sha256: NativeDocumentAnalysis(
            tables=(),
            headings=(),
            continuation_candidates=(),
            native_structure_sidecar_id=sidecar_id,
        ),
    )

    inspection = source_inspection.load_source_inspection(
        settings,
        publication=_publication(snapshot),
        workspace_id="ws_fixture",
        source_id="src_fixture",
        expected_snapshot_id="snap_fixture",
    )

    expected_sha256 = sidecar_hash.removeprefix("art_")
    assert (
        inspection.navigation.source_binding.native_structure_sidecar_id == sidecar_id
    )
    assert (
        inspection.navigation.source_binding.native_structure_sidecar_sha256
        == expected_sha256
    )
    assert inspection.terminology.native_structure_status == "available"
    assert inspection.terminology.native_structure_sidecar_sha256 == expected_sha256

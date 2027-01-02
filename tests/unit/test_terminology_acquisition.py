from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from offline_rag.app import query as query_module
from offline_rag.app.query import _workspace_native_terminology_records
from offline_rag.context.store import ChunkStructureStore
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.corpus import CorpusDocumentEntry, CorpusManifest
from offline_rag.domain.documents import Chunk, ChunkKind, Document
from offline_rag.domain.indexing import FusionProvenance, HybridCandidate
from offline_rag.hybrid import terminology as terminology_module
from offline_rag.hybrid.terminology import (
    TERMINOLOGY_NOMINEE_LIMIT,
    TerminologyAcquisitionError,
    TerminologyAcquisitionIndex,
    TerminologyEvidenceRecord,
    interleave_complementary_candidates,
    records_from_native_projection,
)
from offline_rag.ingestion.semantic_source_analysis import (
    extract_literal_identifier_occurrences,
)


def _chunk(
    chunk_id: str,
    *,
    document_id: str,
    block_id: str,
    text: str,
    order: int,
) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        document_id=document_id,
        kind=ChunkKind.CHILD,
        parent_chunk_id=f"parent_{document_id}",
        text=text,
        order=order,
        token_count=len(text.split()),
        content_hash=f"hash_{chunk_id}",
        source_block_ids=[block_id],
    )


def _candidate(chunk_id: str, rank: int, channel: str) -> HybridCandidate:
    document_id = "doc_a" if chunk_id.startswith("a") else "doc_b"
    return HybridCandidate(
        rank=rank,
        score=float(rank),
        chunk_id=chunk_id,
        document_id=document_id,
        parent_chunk_id=f"parent_{document_id}",
        text=f"passage {chunk_id}",
        token_count=2,
        fusion=FusionProvenance(rrf_score=0.0),
        metadata={"acquisition_channel": channel},
    )


def _record(
    record_id: str,
    *,
    document_id: str = "doc_a",
    block_id: str = "block_a",
    identifier: str = "NPHI",
    snapshot_id: str = "snap_test",
    source_hash: str = "a" * 64,
    parsed_id: str = "parsed_a",
) -> TerminologyEvidenceRecord:
    return TerminologyEvidenceRecord(
        record_id=record_id,
        document_id=document_id,
        source_name="source-a.pdf",
        source_content_hash=source_hash,
        parsed_artifact_id=parsed_id,
        source_block_id=block_id,
        page_number=3,
        section_path=("Porosity",),
        observed_identifier=identifier,
        search_values=(identifier,),
        record_kind="literal_identifier_occurrence",
        support_state="candidate_not_classified",
        snapshot_id=snapshot_id,
    )


def _empty_store(
    *,
    chunk_set_id: str = "chunkset_test",
    corpus_id: str = "corpus_test",
) -> ChunkStructureStore:
    return ChunkStructureStore(
        children={},
        parents={},
        chunk_set_id=chunk_set_id,
        corpus_id=corpus_id,
    )


def _parsed_document(
    block_texts: tuple[str, ...],
    *,
    document_id: str = "doc_a",
) -> ParsedDocument:
    document = Document(
        document_id=document_id,
        source_uri="fixture.pdf",
        content_hash="a" * 64,
        ingested_at=datetime(2026, 1, 1, tzinfo=UTC),
        parser_version="fixture-v1",
    )
    return ParsedDocument(
        document=document,
        blocks=[
            ContentBlock(
                id=f"block_{index}",
                document_id=document_id,
                order=index,
                content_type=ContentType.TEXT,
                text=text,
                page_number=index + 1,
            )
            for index, text in enumerate(block_texts)
        ],
        parser_name="fixture",
        parser_version="fixture-v1",
        parsed_artifact_id="parsed_fixture",
        parse_config_hash="parsecfg_fixture",
    )


def _manifest_entry(parsed: ParsedDocument, data: bytes) -> CorpusDocumentEntry:
    return CorpusDocumentEntry(
        document_id=parsed.document.document_id,
        source_path="fixture.pdf",
        source_name="fixture.pdf",
        source_content_hash=parsed.document.content_hash,
        source_size_bytes=1,
        source_media_type="application/pdf",
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
        block_count=len(parsed.blocks),
        processed_artifact="parsed_fixture.json",
        processed_artifact_hash=artifact_bytes_hash(data),
        parsed_artifact_id=parsed.parsed_artifact_id,
        parse_config_hash=parsed.parse_config_hash,
    )


def _snapshot_inputs(
    parsed: ParsedDocument, processed_root: Path
) -> tuple[SimpleNamespace, CorpusManifest]:
    data = parsed.model_dump_json().encode("utf-8")
    processed_root.mkdir(parents=True, exist_ok=True)
    (processed_root / f"{parsed.parsed_artifact_id}.json").write_bytes(data)
    manifest = CorpusManifest(
        corpus_id="corpus_test",
        corpus_hash="corpus_hash_test",
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
        config_hash="config_test",
        documents=[_manifest_entry(parsed, data)],
    )
    settings = SimpleNamespace(paths=SimpleNamespace(processed=processed_root))
    return settings, manifest


def test_literal_identifier_occurrences_keep_exact_spans_and_unclassified_state() -> (
    None
):
    document = Document(
        document_id="doc_a",
        source_uri="fixture.pdf",
        content_hash="a" * 64,
        ingested_at="2026-01-01T00:00:00Z",
        parser_version="fixture-v1",
    )
    parsed = ParsedDocument(
        document=document,
        blocks=[
            ContentBlock(
                id="block_a",
                document_id="doc_a",
                order=0,
                content_type=ContentType.TEXT,
                text="NPHI, T2, CMR-Plus, and MReX. The tool is in use.",
                page_number=4,
            )
        ],
        parser_name="fixture",
        parser_version="fixture-v1",
        parsed_artifact_id="parsed_fixture",
        parse_config_hash="parsecfg_fixture",
    )

    occurrences = extract_literal_identifier_occurrences(parsed)

    assert [item.observed_spelling for item in occurrences] == [
        "NPHI",
        "T2",
        "CMR-Plus",
        "MReX",
    ]
    assert all(
        item.concept_id is None and item.sense_id is None for item in occurrences
    )
    assert all(
        item.identifier_kind.value == "unclassified_candidate" for item in occurrences
    )
    assert all(
        parsed.blocks[0].text[item.locator.char_start : item.locator.char_end]
        == item.observed_spelling
        for item in occurrences
    )


def test_repeated_literal_occurrences_keep_distinct_identity_and_exact_spans() -> None:
    document = Document(
        document_id="doc_a",
        source_uri="fixture.pdf",
        content_hash="a" * 64,
        ingested_at="2026-01-01T00:00:00Z",
        parser_version="fixture-v1",
    )
    parsed = ParsedDocument(
        document=document,
        blocks=[
            ContentBlock(
                id="block_repeated",
                document_id="doc_a",
                order=0,
                content_type=ContentType.TEXT,
                text="NPHI and NPHI",
                page_number=4,
            )
        ],
        parser_name="fixture",
        parser_version="fixture-v1",
        parsed_artifact_id="parsed_fixture",
        parse_config_hash="parsecfg_fixture",
    )

    occurrences = extract_literal_identifier_occurrences(parsed)

    assert [item.observed_spelling for item in occurrences] == ["NPHI", "NPHI"]
    assert occurrences[0].occurrence_id != occurrences[1].occurrence_id
    assert [
        parsed.blocks[0].text[item.locator.char_start : item.locator.char_end]
        for item in occurrences
    ] == ["NPHI", "NPHI"]
    assert [item.locator.char_start for item in occurrences] == [0, 9]


def test_lookup_is_snapshot_bound_scope_limited_and_exact_for_literal_labels() -> None:
    child_a = _chunk(
        "a_nphi",
        document_id="doc_a",
        block_id="block_nphi",
        text="NPHI is present in this source passage.",
        order=0,
    )
    child_b = _chunk(
        "b_magnetic",
        document_id="doc_b",
        block_id="block_magnetic",
        text="MAGNETIC appears as uppercase source text.",
        order=1,
    )
    store = ChunkStructureStore(
        children={child_a.chunk_id: child_a, child_b.chunk_id: child_b},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    records = (
        TerminologyEvidenceRecord(
            record_id="record_nphi",
            document_id="doc_a",
            source_name="source-a.pdf",
            source_content_hash="a" * 64,
            parsed_artifact_id="parsed_a",
            source_block_id="block_nphi",
            page_number=3,
            section_path=("Porosity",),
            observed_identifier="NPHI",
            search_values=("NPHI",),
            record_kind="literal_identifier_occurrence",
            support_state="candidate_not_classified",
            snapshot_id="snap_test",
        ),
        TerminologyEvidenceRecord(
            record_id="record_magnetic",
            document_id="doc_b",
            source_name="source-b.pdf",
            source_content_hash="b" * 64,
            parsed_artifact_id="parsed_b",
            source_block_id="block_magnetic",
            page_number=7,
            section_path=(),
            observed_identifier="MAGNETIC",
            search_values=("MAGNETIC",),
            record_kind="literal_identifier_occurrence",
            support_state="candidate_not_classified",
            snapshot_id="snap_test",
        ),
    )
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=records,
        store=store,
        scanned_block_count=2,
    )

    exact = index.lookup("What does NPHI mean?", document_ids=frozenset({"doc_a"}))
    phrase_only = index.lookup(
        "magnetic noise in saline fluid", document_ids=frozenset({"doc_b"})
    )
    wrong_scope = index.lookup("NPHI meaning", document_ids=frozenset({"doc_b"}))

    assert [item.chunk_id for item in exact.candidates] == ["a_nphi"]
    assert exact.candidates[0].metadata["terminology_source_content_hash"] == "a" * 64
    assert phrase_only.candidates == ()
    assert wrong_scope.candidates == ()


def test_lookup_matches_only_source_corroborated_orthographic_variants() -> None:
    dashed = _chunk(
        "a_dls_dashed",
        document_id="doc_a",
        block_id="block_dls_dashed",
        text="The DLS-400 wet connector is specified here.",
        order=0,
    )
    plain = _chunk(
        "a_dls_plain",
        document_id="doc_a",
        block_id="block_dls_plain",
        text="DLS400 is listed as the same connector label here.",
        order=1,
    )
    store = ChunkStructureStore(
        children={dashed.chunk_id: dashed, plain.chunk_id: plain},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    records = (
        TerminologyEvidenceRecord(
            record_id="record_dls_dashed",
            document_id="doc_a",
            source_name="source-a.pdf",
            source_content_hash="a" * 64,
            parsed_artifact_id="parsed_a",
            source_block_id="block_dls_dashed",
            page_number=23,
            section_path=("Wet Connectors",),
            observed_identifier="DLS-400",
            search_values=("DLS-400",),
            record_kind="literal_identifier_occurrence",
            support_state="candidate_not_classified",
            snapshot_id="snap_test",
        ),
        TerminologyEvidenceRecord(
            record_id="record_dls_plain",
            document_id="doc_a",
            source_name="source-a.pdf",
            source_content_hash="a" * 64,
            parsed_artifact_id="parsed_a",
            source_block_id="block_dls_plain",
            page_number=31,
            section_path=("Wet Connectors",),
            observed_identifier="DLS400",
            search_values=("DLS400",),
            record_kind="literal_identifier_occurrence",
            support_state="candidate_not_classified",
            snapshot_id="snap_test",
        ),
    )
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=records,
        store=store,
        scanned_block_count=2,
    )

    result = index.lookup("DLS400", document_ids=frozenset({"doc_a"}))

    assert [item.chunk_id for item in result.candidates] == [
        "a_dls_plain",
        "a_dls_dashed",
    ]
    assert result.orthographic_match_count == 1
    assert result.candidates[0].metadata["terminology_match_kind"] == (
        "exact_identifier"
    )
    assert result.candidates[1].metadata["terminology_match_kind"] == (
        "source_corroborated_orthographic_variant"
    )


def test_lookup_matches_corroborated_punctuation_variant_without_digits() -> None:
    plain = _chunk(
        "a_od_plain",
        document_id="doc_a",
        block_id="block_od_plain",
        text="The source uses OD in this section.",
        order=0,
    )
    punctuated = _chunk(
        "a_od_punctuated",
        document_id="doc_a",
        block_id="block_od_punctuated",
        text="The source also uses O.D. in this section.",
        order=1,
    )
    store = ChunkStructureStore(
        children={plain.chunk_id: plain, punctuated.chunk_id: punctuated},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    records = tuple(
        TerminologyEvidenceRecord(
            record_id=f"record_{label}",
            document_id="doc_a",
            source_name="source-a.pdf",
            source_content_hash="a" * 64,
            parsed_artifact_id="parsed_a",
            source_block_id=block_id,
            page_number=6,
            section_path=("Instrument definitions",),
            observed_identifier=label,
            search_values=(label,),
            record_kind="literal_identifier_occurrence",
            support_state="candidate_not_classified",
            snapshot_id="snap_test",
        )
        for label, block_id in (
            ("OD", "block_od_plain"),
            ("O.D", "block_od_punctuated"),
        )
    )
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=records,
        store=store,
        scanned_block_count=2,
    )

    result = index.lookup("O.D.", document_ids=frozenset({"doc_a"}))

    assert [item.chunk_id for item in result.candidates] == [
        "a_od_punctuated",
        "a_od_plain",
    ]
    assert result.orthographic_match_count == 1
    assert result.candidates[1].metadata["terminology_match_kind"] == (
        "source_corroborated_orthographic_variant"
    )


def test_lookup_does_not_merge_orthographic_forms_across_sections() -> None:
    dashed = _chunk(
        "a_dls_dashed",
        document_id="doc_a",
        block_id="block_dls_dashed",
        text="The DLS-400 connector is specified here.",
        order=0,
    )
    plain = _chunk(
        "a_dls_plain",
        document_id="doc_a",
        block_id="block_dls_plain",
        text="DLS400 is specified in another section.",
        order=1,
    )
    store = ChunkStructureStore(
        children={dashed.chunk_id: dashed, plain.chunk_id: plain},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    records = tuple(
        TerminologyEvidenceRecord(
            record_id=f"record_{label}",
            document_id="doc_a",
            source_name="source-a.pdf",
            source_content_hash="a" * 64,
            parsed_artifact_id="parsed_a",
            source_block_id=block_id,
            page_number=23,
            section_path=(section,),
            observed_identifier=label,
            search_values=(label,),
            record_kind="literal_identifier_occurrence",
            support_state="candidate_not_classified",
            snapshot_id="snap_test",
        )
        for label, section, block_id in (
            ("DLS-400", "Connectors", "block_dls_dashed"),
            ("DLS400", "Testing", "block_dls_plain"),
        )
    )
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=records,
        store=store,
        scanned_block_count=2,
    )

    result = index.lookup("DLS400", document_ids=frozenset({"doc_a"}))

    assert [item.chunk_id for item in result.candidates] == ["a_dls_plain"]
    assert result.orthographic_match_count == 0


def test_index_rejects_excessive_child_mapping_edges(monkeypatch) -> None:
    child_a = _chunk(
        "a_first",
        document_id="doc_a",
        block_id="block_first",
        text="First source block.",
        order=0,
    )
    child_b = _chunk(
        "a_second",
        document_id="doc_a",
        block_id="block_second",
        text="Second source block.",
        order=1,
    )
    store = ChunkStructureStore(
        children={child_a.chunk_id: child_a, child_b.chunk_id: child_b},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_CHILD_MAPPING_LIMIT", 1)

    with pytest.raises(TerminologyAcquisitionError, match="mapping ceiling"):
        TerminologyAcquisitionIndex(
            snapshot_id="snap_test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            records=(),
            store=store,
            scanned_block_count=2,
        )


def test_index_accepts_child_mapping_edge_at_ceiling(monkeypatch) -> None:
    child = _chunk(
        "a_only",
        document_id="doc_a",
        block_id="block_only",
        text="NPHI is present in this source passage.",
        order=0,
    )
    store = ChunkStructureStore(
        children={child.chunk_id: child},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_CHILD_MAPPING_LIMIT", 1)

    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=(),
        store=store,
        scanned_block_count=1,
    )

    assert index.child_mapping_edge_count == 1


def test_snapshot_document_ceiling_fails_before_reading_source(
    monkeypatch, tmp_path
) -> None:
    parsed = _parsed_document(("NPHI",))
    settings, manifest = _snapshot_inputs(parsed, tmp_path)
    second_entry = manifest.documents[0].model_copy(update={"document_id": "doc_b"})
    manifest = manifest.model_copy(
        update={"documents": [manifest.documents[0], second_entry]}
    )
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_DOCUMENT_LIMIT", 1)

    def fail_if_source_read(*args, **kwargs):
        raise AssertionError("source read occurred before document ceiling check")

    monkeypatch.setattr(
        terminology_module, "processed_artifact_path", fail_if_source_read
    )

    with pytest.raises(TerminologyAcquisitionError, match="document ceiling"):
        TerminologyAcquisitionIndex.from_snapshot(
            settings,
            snapshot_id="snap_test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            corpus_manifest=manifest,
            store=_empty_store(),
        )


def test_snapshot_block_ceiling_checks_before_source_block_processing(
    monkeypatch, tmp_path
) -> None:
    parsed = _parsed_document(("NPHI", "T2"))
    settings, manifest = _snapshot_inputs(parsed, tmp_path)
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_BLOCK_SCAN_LIMIT", 1)

    def fail_if_identifier_extraction_starts(*args, **kwargs):
        raise AssertionError("block extraction started before block ceiling check")

    monkeypatch.setattr(
        terminology_module,
        "extract_literal_identifier_occurrences",
        fail_if_identifier_extraction_starts,
    )

    with pytest.raises(TerminologyAcquisitionError, match="source scan ceiling"):
        TerminologyAcquisitionIndex.from_snapshot(
            settings,
            snapshot_id="snap_test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            corpus_manifest=manifest,
            store=_empty_store(),
        )


def test_snapshot_block_scan_accepts_exact_ceiling(monkeypatch, tmp_path) -> None:
    parsed = _parsed_document(("NPHI",))
    settings, manifest = _snapshot_inputs(parsed, tmp_path)
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_BLOCK_SCAN_LIMIT", 1)

    index = TerminologyAcquisitionIndex.from_snapshot(
        settings,
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        corpus_manifest=manifest,
        store=_empty_store(),
    )

    assert index.scanned_block_count == 1


def test_snapshot_record_ceiling_stops_accumulation_at_boundary(
    monkeypatch, tmp_path
) -> None:
    parsed = _parsed_document(("NPHI and T2",))
    settings, manifest = _snapshot_inputs(parsed, tmp_path)
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_RECORD_SCAN_LIMIT", 1)
    observed_record_counts: list[int] = []
    original_append_record = terminology_module._append_record

    def count_before_append(records, **kwargs):
        observed_record_counts.append(len(records))
        original_append_record(records, **kwargs)

    monkeypatch.setattr(terminology_module, "_append_record", count_before_append)

    with pytest.raises(TerminologyAcquisitionError, match="record ceiling"):
        TerminologyAcquisitionIndex.from_snapshot(
            settings,
            snapshot_id="snap_test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            corpus_manifest=manifest,
            store=_empty_store(),
        )

    assert observed_record_counts == [0, 1]


def test_snapshot_record_accumulation_accepts_exact_ceiling(
    monkeypatch, tmp_path
) -> None:
    parsed = _parsed_document(("NPHI",))
    settings, manifest = _snapshot_inputs(parsed, tmp_path)
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_RECORD_SCAN_LIMIT", 1)

    index = TerminologyAcquisitionIndex.from_snapshot(
        settings,
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        corpus_manifest=manifest,
        store=_empty_store(),
    )

    assert len(index.records) == 1


def test_lookup_rejects_combined_base_and_additional_record_overflow(
    monkeypatch,
) -> None:
    child = _chunk(
        "a_nphi",
        document_id="doc_a",
        block_id="block_nphi",
        text="NPHI appears in the source passage.",
        order=0,
    )
    store = ChunkStructureStore(
        children={child.chunk_id: child},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    base_record = _record("record_base", block_id="block_nphi")
    additional_record = _record("record_extra", block_id="block_nphi")
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=(base_record,),
        store=store,
        scanned_block_count=1,
    )
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_RECORD_SCAN_LIMIT", 1)

    with pytest.raises(TerminologyAcquisitionError, match="combined.*record"):
        index.lookup(
            "NPHI",
            document_ids=frozenset({"doc_a"}),
            extra_records=(additional_record,),
        )


def test_disabled_workspace_terminology_does_not_open_companion(monkeypatch) -> None:
    runtime = SimpleNamespace(
        settings=SimpleNamespace(
            retrieval_quality=SimpleNamespace(terminology_evidence_enabled=False)
        )
    )
    record = SimpleNamespace(
        inspection_companion_id="companion_test",
        current_snapshot_id="snap_test",
        workspace_id="workspace_test",
        sources=[],
    )

    def fail_if_companion_loaded(*args, **kwargs):
        raise AssertionError("disabled terminology opened an inspection companion")

    monkeypatch.setattr(
        query_module, "InspectionCompanionStore", fail_if_companion_loaded
    )

    assert (
        _workspace_native_terminology_records(
            runtime,
            record=record,
            document_ids=frozenset({"doc_a"}),
            control=None,
        )
        == ()
    )


def test_lookup_enforces_nominee_ceiling_before_work() -> None:
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=(),
        store=_empty_store(),
        scanned_block_count=0,
    )

    with pytest.raises(TerminologyAcquisitionError, match="nominee ceiling"):
        index.lookup("NPHI", document_ids=frozenset({"doc_a"}), limit=31)

    assert (
        index.lookup("", document_ids=frozenset({"doc_a"}), limit=30).candidates == ()
    )


def test_lookup_enforces_child_mapping_ceiling_before_mapping_overflow(
    monkeypatch,
) -> None:
    child = _chunk(
        "a_nphi",
        document_id="doc_a",
        block_id="block_nphi",
        text="NPHI and PHI appear in this source passage.",
        order=0,
    )
    store = ChunkStructureStore(
        children={child.chunk_id: child},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    records = (
        _record("record_nphi", block_id="block_nphi", identifier="NPHI"),
        _record("record_phi", block_id="block_nphi", identifier="PHI"),
    )
    index = TerminologyAcquisitionIndex(
        snapshot_id="snap_test",
        corpus_id="corpus_test",
        chunk_set_id="chunkset_test",
        records=records,
        store=store,
        scanned_block_count=1,
    )
    monkeypatch.setattr(terminology_module, "TERMINOLOGY_CHILD_MAPPING_LIMIT", 1)

    with pytest.raises(TerminologyAcquisitionError, match="query child mapping"):
        index.lookup("NPHI PHI", document_ids=frozenset({"doc_a"}))


def test_native_projection_record_accumulation_stops_at_remaining_limit(
    monkeypatch,
) -> None:
    binding = SimpleNamespace(
        snapshot_id="snap_test",
        native_structure_sidecar_id="docstruct_" + "a" * 64,
        native_structure_sidecar_sha256="b" * 64,
        source_id="source_a",
        source_version=1,
        source=SimpleNamespace(
            source_sha256="a" * 64,
            parsed_artifact_id="parsed_a",
            document_id="doc_a",
        ),
    )
    row = SimpleNamespace(
        support_state="parser_observed_candidate",
        table_block_binding_status="exact_block_bound",
        cell_association_status="available",
        cell_locators={
            "identifier": SimpleNamespace(
                source_block_id="block_identifier",
                block_binding_status="exact_block_bound",
                physical_pages=[4],
                cell_ref="cell_identifier",
            ),
            "description": SimpleNamespace(
                source_block_id="block_description",
                block_binding_status="exact_block_bound",
                physical_pages=[4],
                cell_ref="cell_description",
            ),
        },
        observed_identifier="NPHI",
        source_description="Neutron porosity.",
        explicit_row_mode=None,
        record_id="termrec_fixture",
        parsed_section_path=["Porosity"],
        table_ref="table_fixture",
    )
    projection = SimpleNamespace(
        source_binding=binding,
        native_structure_status="available",
        dictionary_records=[row],
    )
    identities_created = 0
    original_identity = terminology_module._record_identity

    def count_identity(payload: dict[str, object]) -> str:
        nonlocal identities_created
        identities_created += 1
        return original_identity(payload)

    monkeypatch.setattr(terminology_module, "_record_identity", count_identity)

    with pytest.raises(TerminologyAcquisitionError, match="native terminology record"):
        records_from_native_projection(
            projection,
            source_name="source-a.pdf",
            snapshot_id="snap_test",
            max_records=1,
        )

    assert identities_created == 1


def test_interleave_rejects_candidates_over_each_channel_ceiling() -> None:
    over_limit = tuple(
        _candidate(f"a_term_{rank}", rank, "terminology") for rank in range(1, 32)
    )

    with pytest.raises(ValueError, match="per-channel"):
        interleave_complementary_candidates(direct=(), terminology=over_limit, c3=())


def test_index_rejects_record_from_another_snapshot() -> None:
    child = _chunk(
        "a_nphi",
        document_id="doc_a",
        block_id="block_nphi",
        text="NPHI appears in the source passage.",
        order=0,
    )
    store = ChunkStructureStore(
        children={child.chunk_id: child},
        parents={},
        chunk_set_id="chunkset_test",
        corpus_id="corpus_test",
    )
    record = TerminologyEvidenceRecord(
        record_id="record_nphi",
        document_id="doc_a",
        source_name="source-a.pdf",
        source_content_hash="a" * 64,
        parsed_artifact_id="parsed_a",
        source_block_id="block_nphi",
        page_number=3,
        section_path=("Porosity",),
        observed_identifier="NPHI",
        search_values=("NPHI",),
        record_kind="literal_identifier_occurrence",
        support_state="candidate_not_classified",
        snapshot_id="snap_other",
    )

    with pytest.raises(TerminologyAcquisitionError, match="pinned source snapshot"):
        TerminologyAcquisitionIndex(
            snapshot_id="snap_test",
            corpus_id="corpus_test",
            chunk_set_id="chunkset_test",
            records=(record,),
            store=store,
            scanned_block_count=1,
        )


def test_interleave_preserves_order_deduplicates_and_records_both_paths() -> None:
    direct = (_candidate("a_direct", 1, "direct"),)
    terminology = (
        _candidate("a_direct", 1, "terminology"),
        _candidate("a_term_1", 2, "terminology"),
        _candidate("a_shared", 3, "terminology").model_copy(
            update={
                "metadata": {
                    "acquisition_channel": "terminology",
                    "terminology_record_id": "termrec_shared",
                    "terminology_record_kind": "literal_identifier_occurrence",
                    "terminology_match_kind": "exact_identifier",
                    "terminology_support_state": "candidate_not_classified",
                }
            }
        ),
    )
    c3 = (
        _candidate("b_c3_1", 1, "c3"),
        _candidate("a_shared", 2, "c3").model_copy(
            update={
                "fusion": FusionProvenance(
                    rrf_score=0.25,
                    dense_rank=8,
                    dense_score=0.7,
                    lexical_rank=5,
                    lexical_score=2.1,
                )
            }
        ),
        _candidate("b_c3_2", 3, "c3"),
    )

    selected = interleave_complementary_candidates(
        direct=direct, terminology=terminology, c3=c3, limit=3
    )

    assert [item.chunk_id for item in selected] == [
        "b_c3_1",
        "a_term_1",
        "a_shared",
    ]
    assert selected[2].metadata["acquisition_channels"] == ["c3", "terminology"]
    assert selected[2].score == 2.0
    assert selected[2].metadata["terminology_record_id"] == "termrec_shared"
    assert selected[2].metadata["terminology_match_kind"] == "exact_identifier"
    assert selected[2].metadata["acquisition_lineages"] == [
        {
            "channel": "terminology",
            "original_channel_rank": 3,
            "channel_position": 3,
            "record_id": "termrec_shared",
            "record_kind": "literal_identifier_occurrence",
            "match_kind": "exact_identifier",
        },
        {
            "channel": "c3",
            "original_channel_rank": 2,
            "channel_position": 2,
            "dense_rank": 8,
            "lexical_rank": 5,
        },
    ]
    assert all(item.rank == rank for rank, item in enumerate(selected, start=1))


def test_product_attempt_trace_retains_dual_channel_terminology_lineage() -> None:
    context = SimpleNamespace(
        metadata={
            "terminology_evidence": {
                "nominations": [
                    {
                        "chunk_id": "a_shared",
                        "document_id": "doc_a",
                        "rank": 3,
                        "record_id": "termrec_shared",
                        "record_kind": "literal_identifier_occurrence",
                        "match_kind": "exact_identifier",
                        "channels": ["c3", "terminology"],
                        "acquisition_lineages": [
                            {
                                "channel": "terminology",
                                "original_channel_rank": 3,
                                "channel_position": 3,
                                "record_id": "termrec_shared",
                                "record_kind": "literal_identifier_occurrence",
                                "match_kind": "exact_identifier",
                            },
                            {
                                "channel": "c3",
                                "original_channel_rank": 2,
                                "channel_position": 2,
                                "dense_rank": 8,
                                "lexical_rank": 5,
                            },
                        ],
                        "outcome": "assembled",
                    }
                ]
            }
        },
        evidence_units=[],
        fusion_config_hash="fusion_hash",
        reranker_config_hash="reranker_hash",
    )
    event = SimpleNamespace(
        attempt_id="attempt_initial",
        role="initial",
        retrieval_query="NPHI meaning",
        context=context,
        result=None,
        input_candidates=(),
        fused_candidates=(),
        dense_candidates=(),
        lexical_candidates=(),
        context_latency_ms=1,
        generation_latency_ms=None,
        rewrite_latency_ms=None,
        failure_stage=None,
        failure_class=None,
    )

    observation = query_module._generation_attempt_observation(event)

    assert len(observation.terminology_nominations) == 1
    nomination = observation.terminology_nominations[0]
    assert nomination.record_id == "termrec_shared"
    assert nomination.match_kind == "exact_identifier"
    assert [item.channel for item in nomination.acquisition_lineages] == [
        "terminology",
        "c3",
    ]
    assert [item.original_channel_rank for item in nomination.acquisition_lineages] == [
        3,
        2,
    ]


def test_interleave_backfills_after_one_channel_exhausts_and_enforces_ceiling() -> None:
    selected = interleave_complementary_candidates(
        direct=(),
        terminology=(_candidate("a_term_1", 1, "terminology"),),
        c3=tuple(_candidate(f"b_c3_{rank}", rank, "c3") for rank in range(1, 31)),
    )

    assert len(selected) == TERMINOLOGY_NOMINEE_LIMIT
    assert selected[0].chunk_id == "a_term_1"
    assert [item.rank for item in selected] == list(range(1, 31))


def test_source_priority_promotes_past_ceiling_preserving_both_lineages():
    terminology = tuple(
        _candidate(f"a_{rank}", rank, "terminology") for rank in range(1, 30)
    )
    shared = _candidate("b_shared", 30, "terminology")
    c3 = tuple(_candidate(f"a_c3_{rank}", rank, "c3") for rank in range(1, 30))
    direct = (_candidate("a_1", 1, "direct"),)
    inputs = {
        "direct": direct,
        "terminology": (*terminology, shared),
        "c3": (*c3, _candidate("b_shared", 30, "c3")),
    }
    baseline = interleave_complementary_candidates(**inputs)
    prioritized = interleave_complementary_candidates(
        **inputs, preferred_document_ids=frozenset({"doc_b"})
    )
    assert "b_shared" not in {item.chunk_id for item in baseline}
    assert prioritized[0].chunk_id == "b_shared"
    assert prioritized[0].metadata["acquisition_channels"] == ["c3", "terminology"]
    assert [
        item["original_channel_rank"]
        for item in prioritized[0].metadata["acquisition_lineages"]
    ] == [30, 30]
    assert [item.chunk_id for item in prioritized[1:]] == [
        item.chunk_id for item in baseline[:-1]
    ]

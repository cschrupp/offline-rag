from __future__ import annotations

import pytest

from offline_rag.context.store import ChunkStructureStore
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Chunk, ChunkKind, Document
from offline_rag.domain.indexing import FusionProvenance, HybridCandidate
from offline_rag.hybrid import terminology as terminology_module
from offline_rag.hybrid.terminology import (
    TERMINOLOGY_NOMINEE_LIMIT,
    TerminologyAcquisitionError,
    TerminologyAcquisitionIndex,
    TerminologyEvidenceRecord,
    interleave_complementary_candidates,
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
        _candidate("a_shared", 3, "terminology"),
    )
    c3 = (
        _candidate("b_c3_1", 1, "c3"),
        _candidate("a_shared", 2, "c3"),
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
    assert all(item.rank == rank for rank, item in enumerate(selected, start=1))


def test_interleave_backfills_after_one_channel_exhausts_and_enforces_ceiling() -> None:
    selected = interleave_complementary_candidates(
        direct=(),
        terminology=(_candidate("a_term_1", 1, "terminology"),),
        c3=tuple(_candidate(f"b_c3_{rank}", rank, "c3") for rank in range(1, 40)),
    )

    assert len(selected) == TERMINOLOGY_NOMINEE_LIMIT
    assert selected[0].chunk_id == "a_term_1"
    assert [item.rank for item in selected] == list(range(1, 31))

from __future__ import annotations

from types import SimpleNamespace

import pytest

from offline_rag.evaluation.ssc_semantic_section_catalog import (
    RankedSectionRecord,
    SectionRecordBinding,
    SemanticSectionRecord,
    acquire_candidates_with_catalog,
    bind_section_to_children,
    build_semantic_section_records,
    render_section_metadata_value,
)


def _binding(
    *,
    section: str = "Section A",
    document: str = "doc-a",
    source_blocks: tuple[str, ...] = ("block-a", "block-b"),
    child_ids: tuple[str, ...] = ("child-a",),
    description: str | None = None,
    snapshot: str = "snapshot-a",
) -> SectionRecordBinding:
    return SectionRecordBinding(
        workspace_id="workspace-a",
        workspace_revision=10,
        snapshot_id=snapshot,
        source_document_id=document,
        source_name=f"{document}.pdf",
        source_version_hash=f"hash-{document}",
        parsed_artifact_id=f"parsed-{document}",
        profile_id=f"profile-{document}",
        profile_sha256=("a" if document == "doc-a" else "b") * 64,
        profile_coverage_status=("partial" if description else "structural-only"),
        section_identity=f"{snapshot}:{document}:{section}",
        section_ordinal=0,
        heading_path=("Chapter 1", section),
        page_start=1,
        page_end=2,
        section_source_block_ids=source_blocks,
        heading_source_block_ids=(source_blocks[0],),
        description=description,
        description_source_block_ids=(source_blocks[1],) if description else (),
        description_validation_status=(
            "schema-valid-unreviewed" if description else "heading-only"
        ),
        eligible_child_ids=child_ids,
    )


def _record(binding: SectionRecordBinding, record_id: str = "record-a"):
    description = binding.description
    text = "Section headings: " + " > ".join(binding.heading_path)
    if description:
        text += "\nSection description: " + description
    import hashlib

    digest = hashlib.sha256(text.encode()).hexdigest()
    return SemanticSectionRecord(
        record_id=record_id,
        representation_text=text,
        representation_sha256=digest,
        bindings=(binding,),
    )


def test_section_identity_binds_snapshot_and_exact_source_version() -> None:
    first = _binding(snapshot="snapshot-a")
    second = _binding(snapshot="snapshot-b")
    assert first.section_identity != second.section_identity
    assert first.source_version_hash == second.source_version_hash


def test_section_mapping_requires_document_page_path_and_source_blocks() -> None:
    source = {
        "document_id": "doc-a",
        "source_name": "source.pdf",
        "content_hash": "source-version-a",
        "parsed_artifact_id": "parsed-a",
    }
    profile = {
        "profile_id": "profile-a",
        "document_id": "doc-a",
        "content_hash": "source-version-a",
        "parsed_artifact_id": "parsed-a",
        "coverage": {"status": "partial"},
        "fields": {
            "headings": {
                "value": [
                    {
                        "text": "Section A",
                        "source_block_id": "heading-a",
                        "page": 1,
                    }
                ]
            }
        },
    }
    section = {
        "heading_path": ["Chapter 1", "Section A"],
        "page_start": 1,
        "page_end": 2,
        "source_block_ids": ["heading-a", "body-a"],
        "summary": "A validated but unreviewed description.",
        "summary_status": "derived",
        "summary_source_block_ids": ["body-a"],
        "_section_ordinal": 4,
    }
    children = [
        SimpleNamespace(
            document_id="doc-a",
            chunk_id="child-valid",
            page_start=2,
            page_end=2,
            section_path=["Chapter 1", "Section A", "Subsection A.1"],
            source_block_ids=["body-a", "body-2"],
        ),
        SimpleNamespace(
            document_id="doc-a",
            chunk_id="child-wrong-block",
            page_start=2,
            page_end=2,
            section_path=["Chapter 1", "Section A"],
            source_block_ids=["unrelated"],
        ),
    ]

    binding = bind_section_to_children(
        section=section,
        source=source,
        profile=profile,
        profile_sha256="c" * 64,
        workspace_id="workspace-a",
        workspace_revision=10,
        snapshot_id="snapshot-a",
        children=children,
    )

    assert binding.eligible_child_ids == ("child-valid",)
    assert binding.heading_source_block_ids == ("heading-a",)
    assert binding.description_source_block_ids == ("body-a",)
    assert binding.description_validation_status == "schema-valid-unreviewed"

    with pytest.raises(ValueError, match="source version"):
        bind_section_to_children(
            section=section,
            source={**source, "content_hash": "different"},
            profile=profile,
            profile_sha256="c" * 64,
            workspace_id="workspace-a",
            workspace_revision=10,
            snapshot_id="snapshot-a",
            children=children,
        )


def test_equivalent_values_deduplicate_but_keep_all_provenance_mappings() -> None:
    first = _binding(section="Shared", document="doc-a", child_ids=("child-a",))
    second = _binding(section="Shared", document="doc-b", child_ids=("child-b",))
    records = build_semantic_section_records((first, second))

    assert len(records) == 1
    assert len(records[0].bindings) == 2
    assert records[0].eligible_child_ids == ("child-a", "child-b")
    assert records[0].representation_text == "Chapter 1 > Shared"


def test_description_records_remain_distinct_from_heading_only_records() -> None:
    heading_only = _binding(section="Measurements")
    described = _binding(
        section="Measurements", description="The section explains measurement units."
    )
    records = build_semantic_section_records((heading_only, described))
    assert len(records) == 2
    assert {record.representation_text for record in records} == {
        "Chapter 1 > Measurements",
        "Chapter 1 > Measurements\nThe section explains measurement units.",
    }


def test_rewrite_metadata_value_contains_only_bound_headings_and_description() -> None:
    binding = _binding(
        description="The section explains measurement units.",
    )

    assert render_section_metadata_value(binding) == {
        "headings": ["Chapter 1", "Section A"],
        "description": "The section explains measurement units.",
    }


def test_nomination_keeps_direct_order_caps_additions_and_preserves_overlap_paths() -> (
    None
):
    direct = tuple(f"direct-{index:02d}" for index in range(30))
    bindings = []
    vectors = {}
    for section_index in range(11):
        children = (
            f"direct-{24 + section_index % 6:02d}",
            f"new-{section_index:02d}-a",
            f"new-{section_index:02d}-b",
        )
        binding = _binding(
            section=f"Section {section_index:02d}",
            child_ids=children,
        )
        bindings.append(binding)
        # The final child is always ranked below the two selected children.
        vectors[children[0]] = [0.9 - section_index * 0.001]
        vectors[children[1]] = [0.8 - section_index * 0.001]
        vectors[children[2]] = [0.1]
    records = build_semantic_section_records(bindings)
    record_by_id = {record.record_id: record for record in records}
    ranked = [
        RankedSectionRecord(record_id=record.record_id, rank=index)
        for index, record in enumerate(records, start=1)
    ]

    result = acquire_candidates_with_catalog(
        direct_candidate_ids=direct,
        ranked_section_records=ranked,
        records_by_id=record_by_id,
        child_vectors=vectors,
        query_vector=[1.0],
        source_scope_document_ids=frozenset({"doc-a"}),
    )

    assert len(result.candidate_ids) == 30
    assert len(result.additional_catalog_candidate_ids) == 6
    assert result.candidate_ids[:24] == direct[:24]
    assert result.candidate_ids[24:30] == result.additional_catalog_candidate_ids
    assert result.displaced_direct_candidate_ids == direct[24:]
    assert (
        tuple(candidate for candidate in direct if candidate in result.candidate_ids)
        == direct[:24]
    )
    assert result.nomination_provenance["direct-24"][0].section_identity


def test_overlapping_candidate_keeps_both_paths_without_charging_a_slot() -> None:
    direct = tuple(f"direct-{index:02d}" for index in range(30))
    first = _binding(section="A", child_ids=("direct-00", "extra-a"))
    second = _binding(section="B", child_ids=("direct-00", "extra-b"))
    records = build_semantic_section_records((first, second))
    record_by_id = {record.record_id: record for record in records}
    result = acquire_candidates_with_catalog(
        direct_candidate_ids=direct,
        ranked_section_records=[
            RankedSectionRecord(record_id=record.record_id, rank=index)
            for index, record in enumerate(records, start=1)
        ],
        records_by_id=record_by_id,
        child_vectors={"direct-00": [1.0], "extra-a": [0.9], "extra-b": [0.8]},
        query_vector=[1.0],
        source_scope_document_ids=frozenset({"doc-a"}),
    )

    assert result.additional_catalog_candidate_ids == ("extra-a", "extra-b")
    assert len(result.nomination_provenance["direct-00"]) == 2
    assert result.candidate_ids[:24] == direct[:24]
    assert result.candidate_ids[24:26] == ("extra-a", "extra-b")
    assert result.candidate_ids[26:] == direct[24:28]


def test_unused_nomination_capacity_backfills_direct_candidates() -> None:
    direct = tuple(f"direct-{index:02d}" for index in range(30))
    binding = _binding(child_ids=("direct-00",))
    record = _record(binding)
    result = acquire_candidates_with_catalog(
        direct_candidate_ids=direct,
        ranked_section_records=[RankedSectionRecord(record.record_id, 1)],
        records_by_id={record.record_id: record},
        child_vectors={"direct-00": [1.0]},
        query_vector=[1.0],
        source_scope_document_ids=frozenset({"doc-a"}),
    )

    assert result.additional_catalog_candidate_ids == ()
    assert result.candidate_ids == direct
    assert result.displaced_direct_candidate_ids == ()


def test_each_ranked_section_nominates_at_most_two_children() -> None:
    binding = _binding(
        section="One section",
        child_ids=("child-a", "child-b", "child-c"),
    )
    record = _record(binding)
    result = acquire_candidates_with_catalog(
        direct_candidate_ids=(),
        ranked_section_records=[RankedSectionRecord(record.record_id, 1)],
        records_by_id={record.record_id: record},
        child_vectors={"child-a": [0.9], "child-b": [0.8], "child-c": [0.7]},
        query_vector=[1.0],
        source_scope_document_ids=frozenset({"doc-a"}),
        direct_candidate_limit=30,
        section_record_limit=10,
        children_per_section=2,
        additional_catalog_limit=6,
    )

    assert result.candidate_ids == ("child-a", "child-b")
    assert "child-c" not in result.nomination_provenance


def test_section_after_frozen_top_ten_window_cannot_nominate_children() -> None:
    bindings = [
        _binding(section=f"Section {index:02d}", child_ids=()) for index in range(10)
    ]
    bindings.append(_binding(section="Section 10", child_ids=("late-child",)))
    records = build_semantic_section_records(bindings)
    by_id = {record.record_id: record for record in records}
    record_by_heading = {
        record.bindings[0].heading_path[-1]: record for record in records
    }
    ranked = [
        RankedSectionRecord(
            record_id=record_by_heading[f"Section {index:02d}"].record_id,
            rank=index + 1,
        )
        for index in range(11)
    ]

    result = acquire_candidates_with_catalog(
        direct_candidate_ids=(),
        ranked_section_records=ranked,
        records_by_id=by_id,
        child_vectors={"late-child": [1.0]},
        query_vector=[1.0],
        source_scope_document_ids=frozenset({"doc-a"}),
    )

    assert ranked[-1].record_id == record_by_heading["Section 10"].record_id
    assert result.candidate_ids == ()
    assert "late-child" not in result.nomination_provenance


def test_nomination_is_stable_for_equal_scores_and_rejects_scope_leaks() -> None:
    direct = tuple(f"direct-{index:02d}" for index in range(30))
    binding_a = _binding(section="A", child_ids=("new-z", "new-a"))
    binding_b = _binding(section="B", document="doc-b", child_ids=("new-b",))
    records = build_semantic_section_records((binding_a, binding_b))
    by_id = {record.record_id: record for record in records}
    record_for_section = {
        record.bindings[0].heading_path[-1]: record for record in records
    }
    ranked = [
        RankedSectionRecord(record_for_section["A"].record_id, 1),
        RankedSectionRecord(record_for_section["B"].record_id, 2),
    ]

    def run():
        return acquire_candidates_with_catalog(
            direct_candidate_ids=direct,
            ranked_section_records=ranked,
            records_by_id=by_id,
            child_vectors={"new-z": [0.5], "new-a": [0.5], "new-b": [0.5]},
            query_vector=[1.0],
            source_scope_document_ids=frozenset({"doc-a", "doc-b"}),
        )

    first = run()
    second = run()
    assert first.candidate_ids == second.candidate_ids
    assert first.additional_catalog_candidate_ids[:3] == (
        "new-a",
        "new-z",
        "new-b",
    )

    with pytest.raises(ValueError, match="escapes selected source scope"):
        acquire_candidates_with_catalog(
            direct_candidate_ids=direct,
            ranked_section_records=ranked,
            records_by_id=by_id,
            child_vectors={"new-z": [0.5], "new-a": [0.5], "new-b": [0.5]},
            query_vector=[1.0],
            source_scope_document_ids=frozenset({"doc-a"}),
        )


def test_disabled_catalog_reproduces_direct_candidate_order() -> None:
    direct = tuple(f"direct-{index:02d}" for index in range(30))
    result = acquire_candidates_with_catalog(
        direct_candidate_ids=direct,
        ranked_section_records=(),
        records_by_id={},
        child_vectors={},
        query_vector=[1.0],
        source_scope_document_ids=frozenset({"doc-a"}),
    )
    assert result.candidate_ids == direct
    assert result.additional_catalog_candidate_ids == ()
    assert result.displaced_direct_candidate_ids == ()

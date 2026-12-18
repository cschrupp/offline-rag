from __future__ import annotations

from datetime import UTC, datetime

import pytest

from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.ingestion.docling_parser import PdfOutlineEntry
from offline_rag.ingestion.semantic_profile_discovery import source_identity_for_parsed
from offline_rag.ingestion.semantic_source_analysis import NativeHeadingObservation
from offline_rag.ingestion.source_native_navigation import (
    NavigationSourceBindingV1,
    build_source_native_navigation_projection,
)


def _parsed(
    heading_rows: list[tuple[str, int, list[str]]],
) -> ParsedDocument:
    document_id = "doc_" + "a" * 64
    blocks = []
    for heading_index, (text, page, section_path) in enumerate(heading_rows):
        order = len(blocks)
        blocks.append(
            ContentBlock(
                id=f"block_{heading_index}",
                document_id=document_id,
                order=order,
                content_type=ContentType.HEADING,
                text=text,
                page_number=page,
                section_path=section_path,
            )
        )
        blocks.append(
            ContentBlock(
                id=f"body_{heading_index}",
                document_id=document_id,
                order=len(blocks),
                content_type=ContentType.TEXT,
                text=f"Body for {text}",
                page_number=page,
                section_path=section_path,
            )
        )
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="fixture://manual.pdf",
            title="Synthetic manual",
            content_hash="b" * 64,
            ingested_at=datetime(2026, 12, 16, tzinfo=UTC),
            parser_version="fixture-1",
        ),
        blocks=blocks,
        parser_name="fixture-parser",
        parser_version="1.0",
        parsed_artifact_id="parsed_" + "c" * 64,
        parse_config_hash="cfg_" + "d" * 64,
    )


def _binding(parsed: ParsedDocument) -> NavigationSourceBindingV1:
    return NavigationSourceBindingV1(
        workspace_id="ws_fixture",
        workspace_revision=4,
        snapshot_id="snap_fixture",
        source_id="src_fixture",
        source_version=2,
        source=source_identity_for_parsed(parsed, parsed_sha256="e" * 64),
        native_structure_sidecar_id=None,
        native_structure_sidecar_sha256=None,
    )


def _outline(
    ordinal: int,
    label: str,
    page: int | None,
    *,
    level: int = 0,
    parent: int | None = None,
) -> PdfOutlineEntry:
    return PdfOutlineEntry(
        ordinal=ordinal,
        level=level,
        label=label,
        original_label=label,
        marker=None,
        parent_ordinal=parent,
        physical_page_number=page,
        destination_kind="XYZ" if page is not None else None,
        destination_x=12.0 if page is not None else None,
        destination_y=34.0 if page is not None else None,
    )


def _build(
    parsed: ParsedDocument,
    entries: tuple[PdfOutlineEntry, ...] = (),
    *,
    page_count: int = 20,
):
    return build_source_native_navigation_projection(
        source_binding=_binding(parsed),
        parsed=parsed,
        page_count=page_count,
        outline_entries=entries,
    )


def test_nested_outline_binds_exact_headings_and_parsed_section_coverage() -> None:
    parsed = _parsed(
        [
            ("1 Operations", 1, ["1 Operations"]),
            ("1.1 Tool setup", 2, ["1 Operations", "1.1 Tool setup"]),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1 Operations", 1),
            _outline(1, "1.1 Tool setup", 2, level=1, parent=0),
        ),
    )

    assert projection.availability == "available"
    assert projection.heading_observation_status == "complete"
    assert projection.hierarchy_status == "resolved"
    assert projection.block_coverage_status == "established"
    assert [
        item.heading_binding_status for item in projection.outline_observations
    ] == [
        "unique_exact",
        "unique_exact",
    ]
    assert projection.sections[1].parent_section_id == projection.sections[0].section_id
    assert projection.sections[0].child_section_ids == [
        projection.sections[1].section_id
    ]
    assert set(projection.sections[0].descendant_block_ids) >= {
        "block_0",
        "body_0",
        "block_1",
        "body_1",
    }
    assert projection.sections[0].direct_block_ids == ["block_0", "body_0"]
    assert projection.sections[0].printed_page_label is None


def test_reconciled_sibling_outline_overrides_wrong_parsed_parent_path() -> None:
    parsed = _parsed(
        [
            ("1 Operations", 1, ["1 Operations"]),
            ("1.1 Tool setup", 3, ["1 Operations", "1.1 Tool setup"]),
            ("2 Service", 4, ["1 Operations", "2 Service"]),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1 Operations", 1),
            _outline(1, "1.1 Tool setup", 3, level=1, parent=0),
            _outline(2, "2 Service", 4),
        ),
    )

    operations = next(
        item for item in projection.sections if item.label == "1 Operations"
    )
    tools = next(item for item in projection.sections if item.label == "1.1 Tool setup")
    service = next(item for item in projection.sections if item.label == "2 Service")

    assert service.parent_status == "root"
    assert service.parent_section_id is None
    assert "block_0" not in service.descendant_block_ids
    assert service.direct_block_ids == ["block_2", "body_2"]
    assert operations.direct_block_ids == ["block_0", "body_0"]
    assert tools.section_id in operations.child_section_ids
    assert tools.direct_block_ids == ["block_1", "body_1"]
    assert service.parser_path_conflict_block_ids == ["block_2", "body_2"]
    assert service.observed_parsed_section_path == ["1 Operations", "2 Service"]
    assert projection.hierarchy_status == "resolved"


def test_numbering_conflict_preserves_authored_parent_only_as_observation() -> None:
    parsed = _parsed(
        [
            ("2 Other", 1, ["2 Other"]),
            ("1.1 Child", 2, ["2 Other", "1.1 Child"]),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "2 Other", 1),
            _outline(1, "1.1 Child", 2, level=1, parent=0),
        ),
    )

    child = next(item for item in projection.sections if item.label == "1.1 Child")
    assert child.parent_section_id is None
    assert child.parent_status == "unresolved"
    assert child.parent_basis == "unresolved"
    assert projection.outline_observations[1].parent_observation_id == (
        projection.outline_observations[0].observation_id
    )
    assert "2 Other" in (child.observed_parsed_section_path or [])
    assert projection.hierarchy_status == "partial"
    assert "block_1" not in projection.sections[0].descendant_block_ids


def test_complete_heading_representation_does_not_claim_complete_structure() -> None:
    parsed = _parsed(
        [
            ("Overview", 3, ["Overview"]),
            ("Overview", 3, ["Overview"]),
        ]
    )
    projection = _build(parsed, (_outline(0, "Overview", 3),))

    assert projection.heading_observation_status == "complete"
    assert projection.expected_heading_block_count == len(
        projection.represented_heading_block_ids
    )
    assert projection.hierarchy_status == "partial"
    assert projection.block_coverage_status == "partial"
    assert projection.availability == "partial"


def test_stale_outline_destination_keeps_exact_parsed_heading_separate() -> None:
    parsed = _parsed(
        [
            ("1 Main", 1, ["1 Main"]),
            ("1.1 Child", 2, ["1 Main", "1.1 Child"]),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1 Main", 1),
            _outline(1, "1.1 Child", 5, level=1, parent=0),
        ),
    )

    authored_child = projection.sections[1]
    parsed_child = next(
        item
        for item in projection.sections
        if item.origin == "parsed_heading" and item.section_number == "1.1"
    )
    assert (
        projection.outline_observations[1].heading_binding_status == "exact_other_page"
    )
    assert authored_child.heading_block_id is None
    assert authored_child.direct_block_ids == []
    assert parsed_child.heading_block_id == "block_1"
    assert parsed_child.direct_coverage_status == "reconciled"
    assert projection.heading_observation_status == "complete"
    assert projection.availability == "partial"


def test_duplicate_title_on_same_page_is_ambiguous_and_not_bound() -> None:
    parsed = _parsed([("Overview", 3, ["Overview"]), ("Overview", 3, ["Overview"])])
    projection = _build(parsed, (_outline(0, "Overview", 3),))

    assert projection.availability == "partial"
    assert (
        projection.outline_observations[0].heading_binding_status == "ambiguous_exact"
    )
    assert projection.outline_observations[0].heading_block_id is None
    assert projection.sections[0].direct_coverage_status == "unavailable"
    assert projection.sections[0].descendant_coverage_status == "unavailable"
    assert len(projection.sections) == 3


def test_conflicting_numbering_is_not_bound_and_heading_fallback_is_retained() -> None:
    parsed = _parsed([("1.3 Background", 5, ["1.3 Background"])])
    projection = _build(parsed, (_outline(0, "1.2 Background", 5),))

    assert (
        projection.outline_observations[0].heading_binding_status == "number_conflict"
    )
    assert projection.outline_observations[0].heading_block_id is None
    assert any(section.section_number == "1.3" for section in projection.sections)
    assert projection.omitted_heading_block_ids == []
    assert projection.availability == "partial"


def test_unmatched_valid_bookmark_is_preserved_as_page_only_navigation() -> None:
    parsed = _parsed([])
    projection = _build(parsed, (_outline(0, "Absorbed heading", 9),))

    assert projection.outline_observations[0].destination_status == "resolved"
    assert projection.outline_observations[0].heading_binding_status == "page_only"
    assert projection.sections[0].physical_page_number == 9
    assert projection.sections[0].heading_block_id is None
    assert projection.sections[0].direct_coverage_status == "unavailable"
    assert projection.sections[0].descendant_coverage_status == "unavailable"
    assert projection.availability == "partial"
    assert projection.block_coverage_status == "unavailable"


def test_page_only_bookmark_does_not_assign_exact_block_membership() -> None:
    parsed = _parsed(
        [
            ("1 Main", 1, ["1 Main"]),
            ("1.1 Detail", 3, ["1 Main", "1.1 Detail"]),
        ]
    )
    parsed = parsed.model_copy(
        update={
            "blocks": [
                block.model_copy(update={"page_number": 2})
                if block.id == "body_0"
                else block
                for block in parsed.blocks
            ]
        }
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1 Main", 1),
            _outline(1, "Legacy destination", 2, level=1, parent=0),
            _outline(2, "1.1 Detail", 3, level=1, parent=0),
        ),
    )

    main = next(item for item in projection.sections if item.label == "1 Main")
    detail = next(item for item in projection.sections if item.label == "1.1 Detail")
    page_only = next(
        item for item in projection.sections if item.label == "Legacy destination"
    )

    assert page_only.heading_block_id is None
    assert page_only.direct_coverage_status == "unavailable"
    assert "body_0" not in main.direct_block_ids
    assert "body_0" not in main.descendant_block_ids
    assert main.direct_coverage_status == "partial"
    assert main.descendant_coverage_status == "partial"
    assert detail.direct_coverage_status == "reconciled"


def test_invalid_and_missing_destinations_remain_explicit() -> None:
    parsed = _parsed([("Preface", 1, ["Preface"])])
    projection = _build(
        parsed,
        (_outline(0, "Stale destination", 21), _outline(1, "No destination", None)),
        page_count=20,
    )

    assert [item.destination_status for item in projection.outline_observations] == [
        "invalid",
        "missing",
    ]
    assert [
        item.heading_binding_status for item in projection.outline_observations
    ] == [
        "invalid_destination",
        "missing_destination",
    ]
    assert projection.availability == "partial"


def test_numbered_fallback_builds_parent_relationship_without_outline() -> None:
    parsed = _parsed(
        [
            ("Appendix A", 9, ["Appendix A"]),
            ("A.3 Curve definitions", 10, ["Appendix A", "A.3 Curve definitions"]),
            (
                "A.3.1 Gamma ray",
                11,
                ["Appendix A", "A.3 Curve definitions", "A.3.1 Gamma ray"],
            ),
        ]
    )
    projection = _build(parsed)

    appendix, parent, child = projection.sections
    assert projection.outline_status == "absent"
    assert projection.availability == "available"
    assert projection.hierarchy_status == "resolved"
    assert appendix.section_number == "A"
    assert parent.section_number == "A.3"
    assert child.section_number == "A.3.1"
    assert parent.parent_section_id == appendix.section_id
    assert child.parent_section_id == parent.section_id
    assert parent.child_section_ids == [child.section_id]
    assert projection.omitted_heading_block_ids == []


def test_integer_root_numbering_supports_authored_decimal_children() -> None:
    parsed = _parsed(
        [
            ("1 OVERVIEW", 1, ["1 OVERVIEW"]),
            ("1.1 BASIC PRINCIPLE", 2, ["1 OVERVIEW", "1.1 BASIC PRINCIPLE"]),
            ("1.2 TOOL OPERATION", 3, ["1 OVERVIEW", "1.2 TOOL OPERATION"]),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1 OVERVIEW", 1),
            _outline(1, "1.1 BASIC PRINCIPLE", 2, level=1, parent=0),
            _outline(2, "1.2 TOOL OPERATION", 3, level=1, parent=0),
        ),
    )

    root, first, second = projection.sections
    assert root.section_number == "1"
    assert root.parent_status == "root"
    assert first.parent_section_id == root.section_id
    assert second.parent_section_id == root.section_id
    assert root.child_section_ids == [first.section_id, second.section_id]


def test_decimal_root_numbering_supports_authored_children() -> None:
    parsed = _parsed(
        [
            ("1.0 OVERVIEW", 1, ["1.0 OVERVIEW"]),
            ("1.1 BASIC PRINCIPLE", 2, ["1.0 OVERVIEW", "1.1 BASIC PRINCIPLE"]),
            ("1.2 TOOL OPERATION", 3, ["1.0 OVERVIEW", "1.2 TOOL OPERATION"]),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1.0 OVERVIEW", 1),
            _outline(1, "1.1 BASIC PRINCIPLE", 2, level=1, parent=0),
            _outline(2, "1.2 TOOL OPERATION", 3, level=1, parent=0),
        ),
    )

    root, first, second = projection.sections
    assert root.section_number == "1.0"
    assert root.parent_status == "root"
    assert first.parent_section_id == root.section_id
    assert second.parent_section_id == root.section_id
    assert root.child_section_ids == [first.section_id, second.section_id]


def test_decimal_root_numbering_supports_nested_decimal_sections() -> None:
    parsed = _parsed(
        [
            ("1.0 OVERVIEW", 1, ["1.0 OVERVIEW"]),
            ("1.1 BASIC PRINCIPLE", 2, ["1.0 OVERVIEW", "1.1 BASIC PRINCIPLE"]),
            (
                "1.1.1 SIGNAL ACQUISITION",
                3,
                ["1.0 OVERVIEW", "1.1 BASIC PRINCIPLE", "1.1.1 SIGNAL ACQUISITION"],
            ),
        ]
    )
    projection = _build(
        parsed,
        (
            _outline(0, "1.0 OVERVIEW", 1),
            _outline(1, "1.1 BASIC PRINCIPLE", 2, level=1, parent=0),
            _outline(2, "1.1.1 SIGNAL ACQUISITION", 3, level=2, parent=1),
        ),
    )

    root, first, nested = projection.sections
    assert first.parent_section_id == root.section_id
    assert nested.parent_section_id == first.section_id
    assert projection.hierarchy_status == "resolved"


def test_ambiguous_integer_and_decimal_root_conventions_remain_unresolved() -> None:
    parsed = _parsed(
        [
            ("1 OVERVIEW", 1, ["1 OVERVIEW"]),
            ("1.0 GENERAL", 2, ["1.0 GENERAL"]),
            ("1.1 BASIC PRINCIPLE", 3, ["1.1 BASIC PRINCIPLE"]),
        ]
    )
    projection = _build(parsed)

    child = next(item for item in projection.sections if item.section_number == "1.1")
    assert child.parent_status == "ambiguous"
    assert child.parent_section_id is None
    assert projection.hierarchy_status == "partial"


def test_decimal_root_convention_can_be_inferred_from_ordered_headings() -> None:
    parsed = _parsed(
        [
            ("1.0 OVERVIEW", 1, ["1.0 OVERVIEW"]),
            ("1.1 BASIC PRINCIPLE", 2, ["1.0 OVERVIEW", "1.1 BASIC PRINCIPLE"]),
            ("1.2 TOOL OPERATION", 3, ["1.0 OVERVIEW", "1.2 TOOL OPERATION"]),
        ]
    )
    projection = _build(parsed)

    root, first, second = projection.sections
    assert root.parent_status == "root"
    assert first.parent_section_id == root.section_id
    assert second.parent_section_id == root.section_id


def test_flat_native_heading_observations_do_not_erase_authored_hierarchy() -> None:
    parsed = _parsed(
        [
            ("1.0 OVERVIEW", 1, ["1.0 OVERVIEW"]),
            ("1.1 BASIC PRINCIPLE", 2, ["1.0 OVERVIEW", "1.1 BASIC PRINCIPLE"]),
        ]
    )
    sidecar_id = "docstruct_" + "f" * 64
    binding = _binding(parsed).model_copy(
        update={
            "native_structure_sidecar_id": sidecar_id,
            "native_structure_sidecar_sha256": "a" * 64,
        }
    )
    native_headings = (
        NativeHeadingObservation(
            native_ref="#/texts/0",
            text="1.0 OVERVIEW",
            level=1,
            physical_pages=(1,),
            native_parent_ref=None,
            ancestor_heading_refs=(),
            source_block_id="block_0",
        ),
        NativeHeadingObservation(
            native_ref="#/texts/1",
            text="1.1 BASIC PRINCIPLE",
            level=1,
            physical_pages=(2,),
            native_parent_ref=None,
            ancestor_heading_refs=(),
            source_block_id="block_1",
        ),
    )
    projection = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(
            _outline(0, "1.0 OVERVIEW", 1),
            _outline(1, "1.1 BASIC PRINCIPLE", 2, level=1, parent=0),
        ),
        native_headings=native_headings,
        native_structure_sidecar_id=sidecar_id,
    )

    root, child = projection.sections
    assert child.parent_section_id == root.section_id
    assert child.parent_basis == "authored_outline"
    assert projection.hierarchy_status == "resolved"


def test_parsed_section_path_fallback_and_multiple_headings_on_one_page() -> None:
    parsed = _parsed(
        [
            ("Preface", 1, ["Front matter", "Preface"]),
            ("Scope", 1, ["1 Scope"]),
        ]
    )
    projection = _build(parsed, (_outline(0, "Scope", 1),))

    assert projection.outline_observations[0].heading_binding_status == "unique_exact"
    assert any(section.label == "Preface" for section in projection.sections)
    assert projection.omitted_heading_block_ids == []


def test_no_hierarchy_is_unavailable_and_headings_are_accounted_as_omitted() -> None:
    parsed = _parsed([("Untitled heading", 3, [])])
    projection = _build(parsed)

    assert projection.availability == "unavailable"
    assert projection.omitted_heading_block_ids == ["block_0"]
    assert projection.expected_heading_block_count == 1


def test_source_replacement_mismatch_fails_closed() -> None:
    parsed = _parsed([("1 Scope", 1, ["1 Scope"])])
    binding = _binding(parsed).model_copy(
        update={
            "source": _binding(parsed).source.model_copy(
                update={"source_sha256": "f" * 64}
            )
        }
    )

    with pytest.raises(ValueError, match="source digest"):
        build_source_native_navigation_projection(
            source_binding=binding,
            parsed=parsed,
            page_count=10,
            outline_entries=(),
        )


def test_projection_identity_is_deterministic_and_source_bound() -> None:
    parsed = _parsed([("1 Scope", 1, ["1 Scope"])])
    first = _build(parsed, (_outline(0, "1 Scope", 1),))
    second = _build(parsed, (_outline(0, "1 Scope", 1),))

    assert first.projection_id == second.projection_id
    changed = _binding(parsed).model_copy(update={"source_version": 3})
    third = build_source_native_navigation_projection(
        source_binding=changed,
        parsed=parsed,
        page_count=10,
        outline_entries=(_outline(0, "1 Scope", 1),),
    )
    assert third.projection_id != first.projection_id


def test_unmapped_native_heading_preserves_sidecar_hierarchy() -> None:
    parsed = _parsed([("1 Scope", 1, ["1 Scope"])])
    sidecar_id = "docstruct_" + "f" * 64
    binding = _binding(parsed).model_copy(
        update={
            "native_structure_sidecar_id": sidecar_id,
            "native_structure_sidecar_sha256": "a" * 64,
        }
    )
    headings = (
        NativeHeadingObservation(
            native_ref="#/texts/0",
            text="1 Scope",
            level=1,
            physical_pages=(1,),
            native_parent_ref=None,
            ancestor_heading_refs=(),
            source_block_id="block_0",
        ),
        NativeHeadingObservation(
            native_ref="#/texts/1",
            text="Native child without a parsed block",
            level=2,
            physical_pages=(2,),
            native_parent_ref="#/texts/0",
            ancestor_heading_refs=("#/texts/0",),
            source_block_id=None,
        ),
    )

    projection = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=headings,
        native_structure_sidecar_id=sidecar_id,
    )

    parent = next(
        section for section in projection.sections if section.section_number == "1"
    )
    child = next(
        section
        for section in projection.sections
        if section.label == "Native child without a parsed block"
    )
    assert child.parent_section_id == parent.section_id
    assert child.section_id in parent.child_section_ids
    assert child.heading_binding_status == "not_applicable"
    assert child.physical_page_number == 2
    assert projection.availability == "partial"


def test_native_headings_require_the_bound_sidecar_identity() -> None:
    parsed = _parsed([("1 Scope", 1, ["1 Scope"])])
    heading = NativeHeadingObservation(
        native_ref="#/texts/0",
        text="1 Scope",
        level=1,
        physical_pages=(1,),
        native_parent_ref=None,
        ancestor_heading_refs=(),
        source_block_id="block_0",
    )

    with pytest.raises(ValueError, match="bound structure sidecar"):
        build_source_native_navigation_projection(
            source_binding=_binding(parsed),
            parsed=parsed,
            page_count=20,
            outline_entries=(),
            native_headings=(heading,),
        )


def test_native_parent_conflict_with_outline_keeps_shared_heading_identity() -> None:
    parsed = _parsed(
        [
            ("1 Operations", 1, ["1 Operations"]),
            ("2 Service", 2, ["1 Operations", "2 Service"]),
        ]
    )
    sidecar_id = "docstruct_" + "f" * 64
    binding = _binding(parsed).model_copy(
        update={
            "native_structure_sidecar_id": sidecar_id,
            "native_structure_sidecar_sha256": "a" * 64,
        }
    )
    headings = (
        NativeHeadingObservation(
            native_ref="#/texts/0",
            text="1 Operations",
            level=1,
            physical_pages=(1,),
            native_parent_ref=None,
            ancestor_heading_refs=(),
            source_block_id="block_0",
        ),
        NativeHeadingObservation(
            native_ref="#/texts/1",
            text="2 Service",
            level=1,
            physical_pages=(2,),
            native_parent_ref="#/texts/0",
            ancestor_heading_refs=("#/texts/0",),
            source_block_id="block_1",
        ),
    )
    projection = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(
            _outline(0, "1 Operations", 1),
            _outline(1, "2 Service", 2),
        ),
        native_headings=headings,
        native_structure_sidecar_id=sidecar_id,
    )

    operations = next(
        item for item in projection.sections if item.label == "1 Operations"
    )
    service = next(item for item in projection.sections if item.label == "2 Service")
    service_observation = projection.outline_observations[1]

    assert len(projection.sections) == 2
    assert "#/texts/1" in service.source_observation_ids
    assert service.parent_status == "root"
    assert service.parent_section_id is None
    assert "#/texts/1" in service.conflict_observation_ids
    assert service_observation.observation_id in service.conflict_observation_ids
    assert "body_1" not in operations.descendant_block_ids
    assert service.direct_block_ids == ["block_1", "body_1"]
    assert operations.descendant_coverage_status == "partial"
    assert projection.hierarchy_status == "partial"


def test_flat_native_observation_preserves_unresolved_numbered_ancestry() -> None:
    parsed = _parsed([("1.1 Unresolved child", 1, ["1.1 Unresolved child"])])
    sidecar_id = "docstruct_" + "f" * 64
    binding = _binding(parsed).model_copy(
        update={
            "native_structure_sidecar_id": sidecar_id,
            "native_structure_sidecar_sha256": "a" * 64,
        }
    )
    projection = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=(
            NativeHeadingObservation(
                native_ref="#/texts/0",
                text="1.1 Unresolved child",
                level=1,
                physical_pages=(1,),
                native_parent_ref=None,
                ancestor_heading_refs=(),
                source_block_id="block_0",
            ),
        ),
        native_structure_sidecar_id=sidecar_id,
    )

    child = next(
        item for item in projection.sections if item.label == "Unresolved child"
    )

    assert child.section_number == "1.1"
    assert child.parent_status == "unresolved"
    assert child.parent_basis == "unresolved"
    assert child.parent_section_id is None


def test_native_only_numbered_heading_preserves_unresolved_parent_and_page() -> None:
    parsed = _parsed([("Unnumbered parsed heading", 2, ["Unnumbered parsed heading"])])
    sidecar_id = "docstruct_" + "f" * 64
    binding = _binding(parsed).model_copy(
        update={
            "native_structure_sidecar_id": sidecar_id,
            "native_structure_sidecar_sha256": "a" * 64,
        }
    )

    projection = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=(
            NativeHeadingObservation(
                native_ref="#/texts/4",
                text="1.1 Native-only child",
                level=1,
                physical_pages=(4,),
                native_parent_ref=None,
                ancestor_heading_refs=(),
                source_block_id=None,
            ),
        ),
        native_structure_sidecar_id=sidecar_id,
    )

    child = next(
        item for item in projection.sections if item.label == "Native-only child"
    )
    assert child.origin == "native_heading"
    assert child.section_number == "1.1"
    assert child.heading_binding_status == "not_applicable"
    assert child.parent_status == "unresolved"
    assert child.parent_basis == "unresolved"
    assert child.parent_section_id is None
    assert child.physical_page_number == 4
    assert projection.hierarchy_status == "partial"


def test_native_only_corroborated_decimal_root_remains_a_root() -> None:
    parsed = _parsed(
        [
            ("1.0 OVERVIEW", 1, ["1.0 OVERVIEW"]),
            ("1.1 BASIC PRINCIPLE", 2, ["1.0 OVERVIEW", "1.1 BASIC PRINCIPLE"]),
        ]
    )
    sidecar_id = "docstruct_" + "f" * 64
    binding = _binding(parsed).model_copy(
        update={
            "native_structure_sidecar_id": sidecar_id,
            "native_structure_sidecar_sha256": "a" * 64,
        }
    )

    projection = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=(
            NativeHeadingObservation(
                native_ref="#/texts/7",
                text="1.0 Native decimal root",
                level=1,
                physical_pages=(3,),
                native_parent_ref=None,
                ancestor_heading_refs=(),
                source_block_id=None,
            ),
        ),
        native_structure_sidecar_id=sidecar_id,
    )

    root = next(
        item
        for item in projection.sections
        if item.origin == "native_heading" and item.label == "Native decimal root"
    )
    assert root.section_number == "1.0"
    assert root.parent_status == "root"
    assert root.parent_basis == "root"
    assert root.parent_section_id is None
    assert root.physical_page_number == 3

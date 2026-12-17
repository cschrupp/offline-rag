"""Provider-free tests for source-bound structural/terminology analysis."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import (
    ContentBlock,
    ContentType,
    ParsedDocument,
)
from offline_rag.domain.documents import Document
from offline_rag.ingestion.docling_artifacts import write_provisioning_manifest
from offline_rag.ingestion.docling_parser import DoclingPdfParser
from offline_rag.ingestion.docling_structure import (
    DOCLING_ARTIFACT_TREE_CONTRACT,
    DoclingArtifactFileV1,
    DoclingModelArtifactsV1,
    DoclingNativeStructureSidecarV1,
    NativeBlockAssociationV1,
    NativeStructureCaptureReceiptV1,
    _canonical_sha256,
    build_docling_native_structure_sidecar,
    build_native_associations,
    fingerprint_docling_artifacts,
    load_docling_native_structure_sidecar,
    load_native_capture_receipt,
    native_structure_identity,
    seal_native_capture_receipt,
    validate_docling_native_structure_sidecar,
    write_docling_native_structure_sidecar,
    write_native_capture_receipt,
)
from offline_rag.ingestion.semantic_profile_discovery import source_identity_for_parsed
from offline_rag.ingestion.semantic_source_analysis import (
    analyze_native_document_structure,
    extract_explicit_abbreviation_candidates,
    extract_mnemonic_dictionary_candidates,
    find_exact_text_matches,
    find_identifier_occurrences,
    find_literal_occurrences,
    group_abbreviation_candidates,
    unresolved_term_evidence_package,
)
from offline_rag.ingestion.source_native_navigation import (
    NavigationSourceBindingV1,
    build_source_native_navigation_projection,
)
from offline_rag.ingestion.source_native_terminology import (
    ReviewedTableContinuationV1,
    SourceNativeTerminologyProjectionV2,
    build_source_native_terminology_projection,
)


class _NativeDocument:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def model_dump(self, *, mode: str) -> dict[str, Any]:
        assert mode == "json"
        return self.payload


def _parsed(blocks: list[tuple[str, ContentType, int, list[str]]]) -> ParsedDocument:
    document_id = "doc_" + "a" * 64
    parsed_config = "cfg_" + "b" * 64
    parser_stack = {
        "backend_identity": "docling-test-backend",
        "docling_version": "2.test",
        "docling_core_version": "2.test",
        "docling_parse_version": "7.test",
        "ocr_enabled": False,
    }
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="synthetic.pdf",
            title="synthetic",
            mime_type="application/pdf",
            content_hash="c" * 64,
            ingested_at="1970-01-01T00:00:00Z",
            parser_version="parser-v1",
            metadata={"parser_stack": parser_stack},
        ),
        blocks=[
            ContentBlock(
                id=f"block_{index}",
                document_id=document_id,
                order=index,
                content_type=kind,
                text=text,
                page_number=page,
                section_path=section,
            )
            for index, (text, kind, page, section) in enumerate(blocks)
        ],
        parser_name="docling_pdf",
        parser_version="parser-v1",
        parsed_artifact_id="parsed_" + "d" * 64,
        parse_config_hash=parsed_config,
        metadata={"parser_stack": parser_stack},
    )


def _model_artifacts() -> DoclingModelArtifactsV1:
    files = [
        DoclingArtifactFileV1(
            relative_path="models/tableformer.bin",
            size_bytes=10,
            sha256="1" * 64,
        )
    ]
    manifest_sha256 = "2" * 64
    payload = {
        "contract": DOCLING_ARTIFACT_TREE_CONTRACT,
        "provisioning_manifest_sha256": manifest_sha256,
        "files": [item.model_dump(mode="json") for item in files],
    }
    return DoclingModelArtifactsV1(
        contract=DOCLING_ARTIFACT_TREE_CONTRACT,
        provisioning_manifest_sha256=manifest_sha256,
        tree_sha256=_canonical_sha256(payload),
        files=files,
    )


def _table(
    ref: str,
    *,
    page: int,
    parent: str = "#/body",
) -> dict[str, Any]:
    cells = [
        (0, 0, "Curve"),
        (0, 1, "Description"),
        (0, 2, "Mode"),
        (1, 0, "GR"),
        (1, 1, "Gamma ray response"),
        (1, 2, "Open hole"),
    ]
    return {
        "self_ref": ref,
        "parent": {"cref": parent},
        "children": [],
        "label": "table",
        "prov": [
            {
                "page_no": page,
                "bbox": {"l": 1.0, "t": 2.0, "r": 3.0, "b": 4.0},
                "charspan": {"start": 0, "end": 1},
            }
        ],
        "data": {
            "num_rows": 2,
            "num_cols": 3,
            "table_cells": [
                {
                    "start_row_offset_idx": row,
                    "end_row_offset_idx": row + 1,
                    "start_col_offset_idx": column,
                    "end_col_offset_idx": column + 1,
                    "row_span": 1,
                    "col_span": 1,
                    "column_header": row == 0,
                    "row_header": False,
                    "text": text,
                    "bbox": {"l": column, "t": row, "r": column + 1, "b": row + 1},
                }
                for row, column, text in cells
            ],
        },
    }


def _sidecar(
    parsed: ParsedDocument,
    native: dict[str, Any],
    associations: dict[str, list[str]],
) -> DoclingNativeStructureSidecarV1:
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode("utf-8")).hexdigest()
    return build_docling_native_structure_sidecar(
        docling_document=_NativeDocument(native),
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        parser_stack={
            "backend_identity": "docling-test-backend",
            "docling_version": "2.test",
            "docling_core_version": "2.test",
            "docling_parse_version": "7.test",
            "ocr_enabled": False,
        },
        model_artifacts=_model_artifacts(),
        parsed_block_ids_by_native_ref=associations,
    )


def test_native_association_requires_exact_explicit_states() -> None:
    native = {
        "texts": [
            {"self_ref": "#/texts/0"},
            {"self_ref": "#/texts/1"},
            {"self_ref": "#/texts/2"},
        ],
        "tables": [],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
    }
    associations = build_native_associations(
        native,
        {"#/texts/0": ["block_0"], "#/texts/1": ["block_0", "block_1"]},
    )
    assert [item.status for item in associations] == [
        "exact_block_bound",
        "ambiguous",
        "unmapped",
    ]
    assert associations[1].ambiguity_reason == "multiple_parsed_block_targets"
    with pytest.raises(ValidationError):
        NativeBlockAssociationV1(
            native_path="/texts/0",
            native_ref="#/texts/0",
            parsed_block_ids=["block_0"],
            status="ambiguous",
        )


def test_sidecar_binds_parsed_and_native_bytes_and_rejects_drift() -> None:
    parsed = _parsed([("Gamma ray response", ContentType.TABLE, 10, ["Logging"])])
    native = {
        "texts": [],
        "tables": [_table("#/tables/0", page=10)],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(parsed, native, {"#/tables/0": ["block_0"]})
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode("utf-8")).hexdigest()
    validate_docling_native_structure_sidecar(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    assert sidecar.sidecar_id == native_structure_identity(sidecar)
    changed = parsed.model_copy(
        update={"blocks": [parsed.blocks[0].model_copy(update={"text": "changed"})]}
    )
    with pytest.raises(ValueError, match="source identity"):
        validate_docling_native_structure_sidecar(
            sidecar,
            changed,
            parsed_sha256=hashlib.sha256(
                changed.model_dump_json().encode()
            ).hexdigest(),
        )


def test_sidecar_artifact_manifest_rejects_tampered_tree_hash() -> None:
    with pytest.raises(ValidationError):
        DoclingModelArtifactsV1(
            contract=DOCLING_ARTIFACT_TREE_CONTRACT,
            provisioning_manifest_sha256="2" * 64,
            tree_sha256="0" * 64,
            files=[
                DoclingArtifactFileV1(
                    relative_path="models/../escape.bin",
                    size_bytes=1,
                    sha256="1" * 64,
                )
            ],
        )


def test_native_capture_rejects_wrong_source_digest_before_conversion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source.pdf"
    source.write_bytes(b"source bytes")
    parser = DoclingPdfParser(artifacts_path=tmp_path / "models")
    called = False

    def unexpected_conversion(*_args: Any, **_kwargs: Any) -> Any:
        nonlocal called
        called = True
        raise AssertionError("conversion must not start for a mismatched source")

    monkeypatch.setattr(parser, "_parse_document_with_native", unexpected_conversion)
    with pytest.raises(ValueError, match="source file checksum"):
        parser.parse_with_native_structure(
            source,
            document_id="doc_" + "a" * 64,
            content_hash="0" * 64,
        )
    assert called is False


def test_native_grid_geometry_and_exact_text_mapping_are_preserved() -> None:
    parsed = _parsed(
        [
            ("Logging", ContentType.HEADING, 9, ["Logging"]),
            ("Curves", ContentType.HEADING, 9, ["Logging", "Curves"]),
            (
                (
                    "| Curve | Description | Mode |\n|---|---|---|\n"
                    "| GR | Gamma ray response | Open hole |"
                ),
                ContentType.TABLE,
                10,
                ["Logging", "Curves"],
            ),
        ]
    )
    native = {
        "texts": [
            {
                "self_ref": "#/texts/0",
                "parent": {"cref": "#/body"},
                "label": "section_header",
                "text": "Logging",
                "level": 1,
                "prov": [{"page_no": 10}],
            },
            {
                "self_ref": "#/texts/1",
                "parent": {"cref": "#/texts/0"},
                "label": "section_header",
                "text": "Curves",
                "level": 2,
                "prov": [{"page_no": 10}],
            },
        ],
        "tables": [_table("#/tables/0", page=10, parent="#/texts/1")],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(
        parsed,
        native,
        {
            "#/texts/0": ["block_0"],
            "#/texts/1": ["block_1"],
            "#/tables/0": ["block_2"],
        },
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    analysis = analyze_native_document_structure(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    assert analysis.tables[0].row_count == 2
    assert analysis.tables[0].column_count == 3
    assert analysis.tables[0].section_heading_refs == ("#/texts/0", "#/texts/1")
    assert analysis.tables[0].parsed_section_path == ("Logging", "Curves")
    gamma_cell = next(
        cell for cell in analysis.tables[0].cells if cell.text == "Gamma ray response"
    )
    assert gamma_cell.source_match.status == "exact"
    assert gamma_cell.source_match.locators[0].char_start is not None
    assert (gamma_cell.row_start, gamma_cell.column_start) == (1, 1)
    assert gamma_cell.bbox is not None
    assert analysis.headings[1].source_block_id == "block_1"
    assert analysis.headings[1].ancestor_heading_refs == ("#/texts/0",)
    candidates = extract_mnemonic_dictionary_candidates(analysis)
    assert len(candidates) == 1
    assert candidates[0].identifier_candidate == "GR"
    assert candidates[0].description == "Gamma ray response"
    assert candidates[0].acquisition_mode == "Open hole"
    assert candidates[0].applicability_status == "explicit"
    assert candidates[0].native_structure_sidecar_id == sidecar.sidecar_id
    locators = dict(candidates[0].cell_locators)
    assert locators["identifier"].table_ref == "#/tables/0"
    assert locators["identifier"].row_start == 1
    assert locators["identifier"].column_start == 0
    assert locators["identifier"].physical_pages == (10,)
    assert locators["identifier"].cell_ref.endswith("cell_4")


def test_missing_native_cell_positions_remain_unknown() -> None:
    parsed = _parsed(
        [
            (
                (
                    "| Curve | Description | Mode |\n|---|---|---|\n"
                    "| GR | Gamma ray response | Open hole |"
                ),
                ContentType.TABLE,
                10,
                [],
            )
        ]
    )
    table = _table("#/tables/0", page=10)
    for cell in table["data"]["table_cells"]:
        cell.pop("start_row_offset_idx")
        cell.pop("end_row_offset_idx")
        cell.pop("start_col_offset_idx")
        cell.pop("end_col_offset_idx")
    sidecar = _sidecar(parsed, {"tables": [table]}, {"#/tables/0": ["block_0"]})
    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )

    assert all(
        cell.row_start is None and cell.column_start is None
        for cell in analysis.tables[0].cells
    )
    candidates = extract_mnemonic_dictionary_candidates(analysis)
    assert len(candidates) == 1
    assert candidates[0].status == "unresolved"
    assert candidates[0].row_index is None
    assert candidates[0].unresolved_reason == "cell_positions_unavailable"
    assert len(candidates[0].cell_matches) == 6


def test_inconsistent_native_span_remains_an_explicit_unresolved_row() -> None:
    block_text = (
        "| Curve | Description | Mode |\n|---|---|---|\n"
        "| GR | Gamma ray response | Open hole |"
    )
    parsed = _parsed([(block_text, ContentType.TABLE, 10, [])])
    table = _table("#/tables/0", page=10)
    table["data"]["table_cells"][3]["end_row_offset_idx"] = 3
    sidecar = _sidecar(parsed, {"tables": [table]}, {"#/tables/0": ["block_0"]})

    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )
    cell = analysis.tables[0].cells[3]
    assert cell.cell_position_status == "invalid"
    assert cell.cell_position_issue == "cell_span_disagrees_with_coordinates"
    assert cell.row_start is None
    candidates = extract_mnemonic_dictionary_candidates(analysis)
    assert len(candidates) == 1
    assert candidates[0].status == "unresolved"
    assert candidates[0].unresolved_reason == "invalid_cell_coordinates"
    locator = dict(candidates[0].cell_locators)["cell_3"]
    assert locator.cell_position_status == "invalid"
    assert locator.row_start is None


def test_repeated_cell_text_is_ambiguous_and_geometry_never_creates_span() -> None:
    parsed = _parsed([("| X | X |\n|---|---|", ContentType.TABLE, 4, [])])
    result = find_exact_text_matches(parsed, block_id="block_0", literal="X")
    assert result.status == "ambiguous"
    assert len(result.locators) == 2
    assert all(locator.char_start is not None for locator in result.locators)
    missing = find_exact_text_matches(parsed, block_id="block_0", literal="outside")
    assert missing.status == "unmapped"


def test_table_candidate_survives_repeated_flattened_text_with_block_evidence() -> None:
    block_text = (
        "| Curve | Description | Mode |\n|---|---|---|\n"
        "| GR | Gamma ray response | Open hole |\n"
        "| SP | Gamma ray response | Cased hole |"
    )
    parsed = _parsed(
        [
            ("Acquisition curves", ContentType.HEADING, 9, ["Acquisition curves"]),
            (block_text, ContentType.TABLE, 10, ["Acquisition curves"]),
        ]
    )
    table = _table("#/tables/0", page=10, parent="#/texts/0")
    table["data"]["num_rows"] = 3
    table["data"]["table_cells"].extend(
        [
            {
                "start_row_offset_idx": 2,
                "end_row_offset_idx": 3,
                "start_col_offset_idx": 0,
                "end_col_offset_idx": 1,
                "row_span": 1,
                "col_span": 1,
                "column_header": False,
                "row_header": False,
                "text": "SP",
            },
            {
                "start_row_offset_idx": 2,
                "end_row_offset_idx": 3,
                "start_col_offset_idx": 1,
                "end_col_offset_idx": 2,
                "row_span": 1,
                "col_span": 1,
                "column_header": False,
                "row_header": False,
                "text": "Gamma ray response",
            },
            {
                "start_row_offset_idx": 2,
                "end_row_offset_idx": 3,
                "start_col_offset_idx": 2,
                "end_col_offset_idx": 3,
                "row_span": 1,
                "col_span": 1,
                "column_header": False,
                "row_header": False,
                "text": "Cased hole",
            },
        ]
    )
    native = {
        "texts": [
            {
                "self_ref": "#/texts/0",
                "parent": {"cref": "#/body"},
                "label": "section_header",
                "text": "Acquisition curves",
                "level": 1,
                "prov": [{"page_no": 9}],
            }
        ],
        "tables": [table],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(
        parsed,
        native,
        {"#/texts/0": ["block_0"], "#/tables/0": ["block_1"]},
    )
    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )

    candidates = extract_mnemonic_dictionary_candidates(analysis)
    assert len(candidates) == 2
    assert all(item.status == "candidate" for item in candidates)
    assert all(item.block_binding_status == "exact_block_bound" for item in candidates)
    assert all(item.cell_association_status == "available" for item in candidates)
    assert all(item.literal_span_status == "ambiguous" for item in candidates)
    assert all(
        item.section_heading_evidence[0].text == "Acquisition curves"
        for item in candidates
    )
    description_locator = dict(candidates[0].cell_locators)["description"]
    assert description_locator.literal_span_status == "ambiguous"
    assert len(description_locator.literal_span_locators) == 2


def test_native_grid_dictionary_survives_missing_flattened_block_binding() -> None:
    parsed = _parsed([])
    table = _table("#/tables/0", page=10)
    native = {
        "texts": [],
        "tables": [table],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(parsed, native, {})
    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )

    candidates = extract_mnemonic_dictionary_candidates(analysis)

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate.status == "candidate"
    assert candidate.block_binding_status == "unmapped"
    assert candidate.literal_span_status == "unmapped"
    assert candidate.cell_association_status == "available"
    assert candidate.identifier_candidate == "GR"
    assert candidate.description == "Gamma ray response"
    assert candidate.applicability_status == "explicit"
    identifier_locator = dict(candidate.cell_locators)["identifier"]
    assert identifier_locator.native_structure_sidecar_id == sidecar.sidecar_id
    assert identifier_locator.cell_ref.endswith("cell_4")
    assert identifier_locator.row_start == 1
    assert identifier_locator.native_text == "GR"

    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    sidecar_sha256 = artifact_bytes_hash(
        sidecar.model_dump_json().encode()
    ).removeprefix("art_")
    binding = NavigationSourceBindingV1(
        workspace_id="ws_fixture",
        workspace_revision=1,
        snapshot_id="snap_fixture",
        source_id="src_fixture",
        source_version=1,
        source=source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256),
        native_structure_sidecar_id=sidecar.sidecar_id,
        native_structure_sidecar_sha256=sidecar_sha256,
    )
    navigation = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=analysis.headings,
        native_structure_sidecar_id=sidecar.sidecar_id,
    )
    projection = build_source_native_terminology_projection(
        source_binding=binding,
        parsed=parsed,
        native_analysis=analysis,
        navigation=navigation,
    )
    assert projection.dictionary_candidate_count == 1
    projected = projection.dictionary_records[0]
    assert projected.support_state == "parser_observed_candidate"
    assert projected.table_block_binding_status == "unmapped"
    assert projected.flattened_text_correspondence == "unmapped"
    assert projected.cell_locators["identifier"].native_text == "GR"
    assert projected.cell_locators["identifier"].cell_position_status == "available"
    assert projected.navigation_projection_id == navigation.projection_id
    assert projected.section_scope_status == "unavailable"
    assert projected.inherited_section_ids == []
    assert projected.explicit_row_mode == "Open hole"
    assert projected.applicability_status == "explicit"

    mismatched_record = projected.model_copy(
        update={"native_structure_sidecar_id": "docstruct_" + "0" * 64}
    )
    mismatched_projection = projection.model_copy(
        update={"dictionary_records": [mismatched_record]}
    )
    with pytest.raises(ValueError, match="different native structure sidecar"):
        SourceNativeTerminologyProjectionV2.model_validate(
            mismatched_projection.model_dump(mode="json")
        )


def test_dictionary_inherits_scope_from_exact_table_block_binding() -> None:
    parsed = _parsed(
        [
            ("Acquisition curves", ContentType.HEADING, 9, ["Acquisition curves"]),
            ("Table 1", ContentType.TABLE, 10, ["Acquisition curves"]),
        ]
    )
    table = _table("#/tables/0", page=10, parent="#/texts/0")
    native = {
        "texts": [
            {
                "self_ref": "#/texts/0",
                "parent": {"cref": "#/body"},
                "label": "section_header",
                "text": "Acquisition curves",
                "level": 1,
                "prov": [{"page_no": 9}],
            }
        ],
        "tables": [table],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(
        parsed,
        native,
        {"#/texts/0": ["block_0"], "#/tables/0": ["block_1"]},
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=parsed_sha256,
    )
    binding = NavigationSourceBindingV1(
        workspace_id="ws_fixture",
        workspace_revision=1,
        snapshot_id="snap_fixture",
        source_id="src_fixture",
        source_version=1,
        source=source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256),
        native_structure_sidecar_id=sidecar.sidecar_id,
        native_structure_sidecar_sha256=artifact_bytes_hash(
            sidecar.model_dump_json().encode()
        ).removeprefix("art_"),
    )
    navigation = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=analysis.headings,
        native_structure_sidecar_id=sidecar.sidecar_id,
    )

    projection = build_source_native_terminology_projection(
        source_binding=binding,
        parsed=parsed,
        native_analysis=analysis,
        navigation=navigation,
    )

    record = projection.dictionary_records[0]
    assert record.table_block_binding_status == "exact_block_bound"
    assert record.section_scope_status == "inherited"
    assert record.inherited_section_ids == [navigation.sections[0].section_id]


def test_dictionary_scope_uses_reconciled_heading_boundaries_not_parser_paths() -> None:
    parsed = _parsed(
        [
            ("Operations", ContentType.HEADING, 9, ["Operations"]),
            ("Operations dictionary", ContentType.TABLE, 10, ["Operations"]),
            ("Services", ContentType.HEADING, 11, ["Operations", "Services"]),
            ("Services dictionary", ContentType.TABLE, 12, ["Operations", "Services"]),
        ]
    )
    native = {
        "texts": [
            {
                "self_ref": "#/texts/0",
                "parent": {"cref": "#/body"},
                "label": "section_header",
                "text": "Operations",
                "level": 1,
                "prov": [{"page_no": 9}],
            },
            {
                "self_ref": "#/texts/1",
                "parent": {"cref": "#/body"},
                "label": "section_header",
                "text": "Services",
                "level": 1,
                "prov": [{"page_no": 11}],
            },
        ],
        "tables": [
            _table("#/tables/0", page=10),
            _table("#/tables/1", page=12),
        ],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(
        parsed,
        native,
        {
            "#/texts/0": ["block_0"],
            "#/tables/0": ["block_1"],
            "#/texts/1": ["block_2"],
            "#/tables/1": ["block_3"],
        },
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    analysis = analyze_native_document_structure(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    binding = NavigationSourceBindingV1(
        workspace_id="ws_fixture",
        workspace_revision=1,
        snapshot_id="snap_fixture",
        source_id="src_fixture",
        source_version=1,
        source=source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256),
        native_structure_sidecar_id=sidecar.sidecar_id,
        native_structure_sidecar_sha256=artifact_bytes_hash(
            sidecar.model_dump_json().encode()
        ).removeprefix("art_"),
    )
    navigation = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=20,
        outline_entries=(),
        native_headings=analysis.headings,
        native_structure_sidecar_id=sidecar.sidecar_id,
    )

    projection = build_source_native_terminology_projection(
        source_binding=binding,
        parsed=parsed,
        native_analysis=analysis,
        navigation=navigation,
    )

    operations, services = navigation.sections
    operations_record, services_record = projection.dictionary_records
    assert services.parent_status == "root"
    assert operations.section_id not in services.descendant_block_ids
    assert operations_record.section_scope_status == "inherited"
    assert operations_record.inherited_section_ids == [operations.section_id]
    assert services_record.section_scope_status == "inherited"
    assert services_record.inherited_section_ids == [services.section_id]
    assert operations_record.explicit_row_mode == "Open hole"
    assert services_record.explicit_row_mode == "Open hole"


def test_parameter_description_table_is_not_auto_classified_as_dictionary() -> None:
    parsed = _parsed([])
    table = _table("#/tables/0", page=10)
    table["data"]["table_cells"][0]["text"] = "Parameter"
    sidecar = _sidecar(parsed, {"tables": [table]}, {})
    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )

    assert extract_mnemonic_dictionary_candidates(analysis) == ()


def test_merged_dictionary_header_remains_unresolved() -> None:
    parsed = _parsed([])
    table = _table("#/tables/0", page=10)
    table["data"]["table_cells"][0]["end_col_offset_idx"] = 2
    table["data"]["table_cells"][0]["col_span"] = 2
    sidecar = _sidecar(parsed, {"tables": [table]}, {})
    analysis = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )

    candidates = extract_mnemonic_dictionary_candidates(analysis)

    assert len(candidates) == 1
    assert candidates[0].status == "unresolved"
    assert candidates[0].unresolved_reason == "unsupported_cell_span"
    assert candidates[0].identifier_candidate is None


def test_continuation_candidates_are_unresolved_not_merged() -> None:
    block_text = (
        "| Curve | Description | Mode |\n|---|---|---|\n"
        "| GR | Gamma ray response | Open hole |"
    )
    parsed = _parsed(
        [
            (block_text, ContentType.TABLE, 10, []),
            (block_text, ContentType.TABLE, 11, []),
        ]
    )
    native = {
        "texts": [],
        "tables": [
            _table("#/tables/0", page=10),
            _table("#/tables/1", page=11),
        ],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
        "body": {"self_ref": "#/body", "children": []},
    }
    sidecar = _sidecar(
        parsed,
        native,
        {"#/tables/0": ["block_0"], "#/tables/1": ["block_1"]},
    )
    result = analyze_native_document_structure(
        sidecar,
        parsed,
        parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
    )
    assert len(result.continuation_candidates) == 1
    assert result.continuation_candidates[0].status == "unresolved_candidate"
    assert "matching_header_cells" in result.continuation_candidates[0].reasons
    assert len(result.tables) == 2
    candidates = extract_mnemonic_dictionary_candidates(result)
    assert candidates
    assert candidates[0].continuation_candidates[0].status == "unresolved_candidate"

    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    binding = NavigationSourceBindingV1(
        workspace_id="ws_fixture",
        workspace_revision=1,
        snapshot_id="snap_fixture",
        source_id="src_fixture",
        source_version=1,
        source=source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256),
        native_structure_sidecar_id=sidecar.sidecar_id,
        native_structure_sidecar_sha256=artifact_bytes_hash(
            sidecar.model_dump_json().encode()
        ).removeprefix("art_"),
    )
    reviewed = ReviewedTableContinuationV1(
        review_record_sha256="e" * 64,
        source_sha256=binding.source.source_sha256,
        native_structure_sidecar_id=sidecar.sidecar_id,
        earlier_table_ref="#/tables/0",
        later_table_ref="#/tables/1",
        earlier_physical_pages=[10],
        later_physical_pages=[11],
    )
    projection = build_source_native_terminology_projection(
        source_binding=binding,
        parsed=parsed,
        native_analysis=result,
        reviewed_continuations=(reviewed,),
    )

    assert [record.table_ref for record in projection.dictionary_records] == [
        "#/tables/0",
        "#/tables/1",
    ]
    assert len(projection.logical_dictionary_continuations) == 1
    logical = projection.logical_dictionary_continuations[0]
    assert logical.status == "source_confirmed"
    assert logical.earlier_table_ref == "#/tables/0"
    assert logical.later_table_ref == "#/tables/1"
    assert logical.earlier_physical_pages == [10]
    assert logical.later_physical_pages == [11]

    wrong_source = reviewed.model_copy(update={"source_sha256": "f" * 64})
    with pytest.raises(ValueError, match="another source"):
        build_source_native_terminology_projection(
            source_binding=binding,
            parsed=parsed,
            native_analysis=result,
            reviewed_continuations=(wrong_source,),
        )


def test_schwartz_hearst_candidates_keep_exact_occurrences_and_senses() -> None:
    parsed = _parsed(
        [
            (
                "Nuclear magnetic resonance (NMR) is used. NMR stays exact.",
                ContentType.TEXT,
                3,
                ["Measurements"],
            ),
            (
                "National Medical Register (NMR) is a separate meaning.",
                ContentType.TEXT,
                8,
                ["Administration"],
            ),
        ]
    )
    candidates = extract_explicit_abbreviation_candidates(parsed)
    assert [
        (item.occurrence.observed_spelling, item.expansion) for item in candidates
    ] == [
        ("NMR", "Nuclear magnetic resonance"),
        ("NMR", "National Medical Register"),
    ]
    for item in candidates:
        occurrence = item.occurrence
        block = next(
            block for block in parsed.blocks if block.id == occurrence.locator.block_id
        )
        assert (
            block.text[occurrence.locator.char_start : occurrence.locator.char_end]
            == "NMR"
        )
        expansion = next(
            block
            for block in parsed.blocks
            if block.id == item.expansion_locator.block_id
        )
        assert (
            expansion.text[
                item.expansion_locator.char_start : item.expansion_locator.char_end
            ]
            == item.expansion
        )
    groups = group_abbreviation_candidates(candidates)
    assert len(groups) == 2
    assert groups[0].observed_label == groups[1].observed_label == "NMR"
    assert groups[0].contextual_section_path != groups[1].contextual_section_path


def test_abbreviation_group_deduplicates_exact_observations_only() -> None:
    parsed = _parsed(
        [
            ("Magnetic resonance (MR) applies.", ContentType.TEXT, 1, ["A"]),
            ("Magnetic resonance (MR) also applies.", ContentType.TEXT, 2, ["A"]),
            ("Medical record (MR) differs.", ContentType.TEXT, 3, ["B"]),
        ]
    )
    groups = group_abbreviation_candidates(
        extract_explicit_abbreviation_candidates(parsed)
    )
    assert len(groups) == 2
    first = next(
        group for group in groups if group.candidate_expansion == "Magnetic resonance"
    )
    assert len(first.occurrences) == 2
    assert all(item.occurrence.concept_id is None for item in first.occurrences)


def test_literal_occurrence_search_is_case_sensitive_and_unbounded() -> None:
    parsed = _parsed(
        [
            ("GR and GR", ContentType.TEXT, 1, []),
            ("gr", ContentType.TEXT, 2, []),
        ]
    )
    matches = find_literal_occurrences(parsed, "GR")
    assert [(item.block_id, item.char_start) for item in matches] == [
        ("block_0", 0),
        ("block_0", 7),
    ]


def test_identifier_search_rejects_prefixes_and_preserves_source_spans() -> None:
    text = "MPHEA2 MPHE-A2 MPHE, (mphe) MPHE."
    parsed = _parsed([(text, ContentType.TEXT, 1, [])])

    exact = find_identifier_occurrences(parsed, "MPHE")
    assert [
        text[item.locator.char_start : item.locator.char_end] for item in exact
    ] == [
        "MPHE",
        "MPHE",
    ]
    assert [item.match_mode for item in exact] == ["exact", "exact"]
    assert all(item.locator.char_start is not None for item in exact)

    normalized = find_identifier_occurrences(
        parsed, " mphe ", match_mode="casefold_whitespace"
    )
    assert [
        text[item.locator.char_start : item.locator.char_end] for item in normalized
    ] == ["MPHE", "mphe", "MPHE"]
    assert all(item.match_mode == "casefold_whitespace" for item in normalized)


def test_unresolved_evidence_package_reuses_sp01_sp02_contracts() -> None:
    parsed = _parsed(
        [
            ("The GR signal and NMR tools are listed.", ContentType.TEXT, 1, []),
            (
                "This context has no deterministic identifier candidate.",
                ContentType.TEXT,
                2,
                [],
            ),
        ]
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    package = unresolved_term_evidence_package(
        parsed,
        parsed_sha256=parsed_sha256,
        resolved_occurrence_ids=set(),
    )
    assert (
        package.task_input.schema_version == "semantic-source-terminology-task-input-v2"
    )
    assert package.task_input.candidates
    assert package.private_context_bindings[0].source_block_id == "block_0"
    assert set(package.candidate_id_to_occurrence_id) == {
        candidate.candidate_id for candidate in package.task_input.candidates
    }
    assert len(package.task_input.source_contexts) == 2
    assert package.expected_source_block_count == 2
    assert package.inspected_source_block_ids == ("block_0", "block_1")
    assert package.candidate_context_block_ids == ("block_0",)
    assert len(package.private_context_bindings) == 2


def test_sidecar_write_is_content_addressed_and_immutable(tmp_path: Path) -> None:
    parsed = _parsed([("Text", ContentType.TEXT, 1, [])])
    native = {
        "texts": [],
        "tables": [],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
    }
    sidecar = _sidecar(parsed, native, {})
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    path, digest = write_docling_native_structure_sidecar(
        tmp_path,
        sidecar,
        parsed,
        parsed_sha256=parsed_sha256,
    )
    assert path.name == f"{sidecar.sidecar_id}.json"
    assert artifact_bytes_hash(path.read_bytes()) == digest
    loaded = DoclingNativeStructureSidecarV1.model_validate_json(path.read_text())
    validate_docling_native_structure_sidecar(
        loaded, parsed, parsed_sha256=parsed_sha256
    )


def test_native_sidecar_and_receipt_round_trip_with_exact_bindings(
    tmp_path: Path,
) -> None:
    parsed = _parsed([("Bound source text", ContentType.TEXT, 1, [])])
    native = {
        "texts": [{"self_ref": "#/texts/0", "text": "Bound source text"}],
        "tables": [],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
    }
    sidecar = _sidecar(parsed, native, {"#/texts/0": ["block_0"]})
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    sidecar_path, sidecar_hash = write_docling_native_structure_sidecar(
        tmp_path, sidecar, parsed, parsed_sha256=parsed_sha256
    )
    loaded = load_docling_native_structure_sidecar(
        tmp_path,
        sidecar.sidecar_id,
        parsed,
        parsed_sha256=parsed_sha256,
    )
    assert loaded == sidecar

    receipt = seal_native_capture_receipt(
        NativeStructureCaptureReceiptV1(
            schema_version="docling-native-capture-receipt-v1",
            receipt_id="doccap_" + "0" * 64,
            sidecar_id=sidecar.sidecar_id,
            sidecar_sha256=hashlib.sha256(sidecar_path.read_bytes()).hexdigest(),
            source_sha256=sidecar.source_identity.source_sha256,
            parsed_sha256=parsed_sha256,
            parse_config_hash=parsed.parse_config_hash,
            model_artifact_tree_sha256=sidecar.model_artifacts.tree_sha256,
            stage_durations_ms={"docling_conversion": 42},
            conversion_warning_count=1,
            conversion_warning_classes={"FallbackWarning": 1},
            table_markdown_fallback_count=0,
            unsupported_label_count=0,
        )
    )
    receipt_path, receipt_hash = write_native_capture_receipt(
        tmp_path, receipt, sidecar
    )
    reloaded_receipt = load_native_capture_receipt(tmp_path, receipt.receipt_id, loaded)
    assert reloaded_receipt == receipt
    assert artifact_bytes_hash(receipt_path.read_bytes()) == receipt_hash
    assert artifact_bytes_hash(sidecar_path.read_bytes()) == sidecar_hash
    assert reloaded_receipt.stage_durations_ms == {"docling_conversion": 42}


def test_sidecar_concurrent_publication_is_immutable(tmp_path: Path) -> None:
    parsed = _parsed([("Concurrent source text", ContentType.TEXT, 1, [])])
    native = {
        "texts": [],
        "tables": [],
        "pictures": [],
        "key_value_items": [],
        "form_items": [],
        "field_regions": [],
        "field_items": [],
        "groups": [],
    }
    sidecar = _sidecar(parsed, native, {})
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()

    def write_one(_index: int) -> tuple[str, str]:
        path, digest = write_docling_native_structure_sidecar(
            tmp_path, sidecar, parsed, parsed_sha256=parsed_sha256
        )
        return path.name, digest

    with ThreadPoolExecutor(max_workers=6) as executor:
        outcomes = list(executor.map(write_one, range(12)))

    assert len(set(outcomes)) == 1
    assert list(tmp_path.glob("*.tmp")) == []
    assert len(list(tmp_path.glob("docstruct_*.json"))) == 1


def test_sidecar_load_rejects_symlink_root_and_artifact_path(
    tmp_path: Path,
) -> None:
    parsed = _parsed([("Source text", ContentType.TEXT, 1, [])])
    sidecar = _sidecar(
        parsed,
        {
            "texts": [],
            "tables": [],
            "pictures": [],
            "key_value_items": [],
            "form_items": [],
            "field_regions": [],
            "field_items": [],
            "groups": [],
        },
        {},
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    artifact_root = tmp_path / "artifacts"
    artifact_root.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text(sidecar.model_dump_json(), encoding="utf-8")
    (artifact_root / f"{sidecar.sidecar_id}.json").symlink_to(outside)

    with pytest.raises(ValueError, match="not a regular file"):
        load_docling_native_structure_sidecar(
            artifact_root,
            sidecar.sidecar_id,
            parsed,
            parsed_sha256=parsed_sha256,
        )

    root_alias = tmp_path / "alias"
    root_alias.symlink_to(artifact_root, target_is_directory=True)
    with pytest.raises(ValueError, match="root cannot be a symlink"):
        load_docling_native_structure_sidecar(
            root_alias,
            sidecar.sidecar_id,
            parsed,
            parsed_sha256=parsed_sha256,
        )


def test_sidecar_write_cleans_partial_file_after_interrupted_link(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from offline_rag.ingestion import docling_structure

    parsed = _parsed([("Interrupted publication", ContentType.TEXT, 1, [])])
    sidecar = _sidecar(
        parsed,
        {
            "texts": [],
            "tables": [],
            "pictures": [],
            "key_value_items": [],
            "form_items": [],
            "field_regions": [],
            "field_items": [],
            "groups": [],
        },
        {},
    )
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()

    def interrupt_link(*_args: Any, **_kwargs: Any) -> None:
        raise OSError("simulated publication interruption")

    monkeypatch.setattr(docling_structure.os, "link", interrupt_link)
    with pytest.raises(OSError, match="publication interruption"):
        write_docling_native_structure_sidecar(
            tmp_path, sidecar, parsed, parsed_sha256=parsed_sha256
        )
    assert list(tmp_path.iterdir()) == []


def test_sidecar_validation_detects_stale_docling_model_artifacts(
    tmp_path: Path,
) -> None:
    parsed = _parsed([("Model-bound source", ContentType.TEXT, 1, [])])
    artifact_root = tmp_path / "models"
    artifact_root.mkdir()
    model_file = artifact_root / "tableformer.bin"
    model_file.write_bytes(b"first model artifact")
    write_provisioning_manifest(artifact_root, docling_version="test")
    artifacts = fingerprint_docling_artifacts(artifact_root)
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    sidecar = build_docling_native_structure_sidecar(
        docling_document=_NativeDocument(
            {
                "texts": [],
                "tables": [],
                "pictures": [],
                "key_value_items": [],
                "form_items": [],
                "field_regions": [],
                "field_items": [],
                "groups": [],
            }
        ),
        parsed=parsed,
        parsed_sha256=parsed_sha256,
        parser_stack={
            "backend_identity": "docling-test-backend",
            "docling_version": "2.test",
            "docling_core_version": "2.test",
            "docling_parse_version": "7.test",
            "ocr_enabled": False,
        },
        model_artifacts=artifacts,
        parsed_block_ids_by_native_ref={},
    )
    validate_docling_native_structure_sidecar(
        sidecar,
        parsed,
        parsed_sha256=parsed_sha256,
        model_artifact_root=artifact_root,
    )
    model_file.write_bytes(b"changed model artifact")
    with pytest.raises(ValueError, match="model artifacts are stale"):
        validate_docling_native_structure_sidecar(
            sidecar,
            parsed,
            parsed_sha256=parsed_sha256,
            model_artifact_root=artifact_root,
        )

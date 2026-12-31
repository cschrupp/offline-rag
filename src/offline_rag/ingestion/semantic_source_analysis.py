"""Deterministic analysis over source-bound Docling structure.

The return values in this module are transient analysis results, not another
persisted profile format. Source cells and structure remain in the opt-in
Docling sidecar; only literal evidence with verified block offsets is promoted
to the existing SP01 domain objects.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from itertools import pairwise
from typing import Any, Literal

from offline_rag.domain.blocks import ParsedDocument
from offline_rag.ingestion.docling_structure import (
    DoclingNativeStructureSidecarV1,
    validate_docling_native_structure_sidecar,
)
from offline_rag.ingestion.source_evidence import (
    EvidenceLocatorV1,
    IdentifierKind,
    TermOccurrenceV1,
)


@dataclass(frozen=True)
class LiteralTextMatch:
    """Exact source-block match result for one literal string."""

    status: Literal["exact", "ambiguous", "unmapped"]
    locators: tuple[EvidenceLocatorV1, ...]


@dataclass(frozen=True)
class NativeCellObservation:
    """One native cell with separate grid, block, and literal-span bindings."""

    structural_cell_id: str
    table_ref: str
    row_start: int | None
    row_end: int | None
    column_start: int | None
    column_end: int | None
    row_span: int | None
    column_span: int | None
    column_header: bool
    row_header: bool
    text: str
    bbox: dict[str, Any] | None
    source_block_id: str | None
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    cell_position_status: Literal["available", "unavailable", "invalid"]
    cell_position_issue: str | None
    source_match: LiteralTextMatch


@dataclass(frozen=True)
class ContextualHeadingEvidence:
    """A native heading related to a table, without inferred applicability."""

    native_ref: str
    text: str
    source_block_id: str | None
    physical_pages: tuple[int, ...]
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]


@dataclass(frozen=True)
class NativeTableObservation:
    """One table as represented by Docling, without flattening its grid."""

    native_ref: str
    native_parent_ref: str | None
    physical_pages: tuple[int, ...]
    row_count: int
    column_count: int
    section_heading_refs: tuple[str, ...]
    section_heading_evidence: tuple[ContextualHeadingEvidence, ...]
    parsed_section_path: tuple[str, ...] | None
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    cells: tuple[NativeCellObservation, ...]


@dataclass(frozen=True)
class NativeCellEvidenceLocator:
    """Source-bound native grid location, independent of flattened text spans."""

    native_structure_sidecar_id: str
    table_ref: str
    cell_ref: str
    row_start: int | None
    row_end: int | None
    column_start: int | None
    column_end: int | None
    row_span: int | None
    column_span: int | None
    native_text: str
    physical_pages: tuple[int, ...]
    bbox: dict[str, Any] | None
    source_block_id: str | None
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    literal_span_status: Literal["exact", "ambiguous", "unmapped"]
    literal_span_locators: tuple[EvidenceLocatorV1, ...]
    cell_position_status: Literal["available", "unavailable", "invalid"]
    cell_position_issue: str | None


@dataclass(frozen=True)
class TableContinuationCandidate:
    """Two adjacent compatible tables that may continue; never auto-joined."""

    earlier_table_ref: str
    later_table_ref: str
    status: Literal["unresolved_candidate"]
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class NativeHeadingObservation:
    """Native heading and its Docling hierarchy/provenance."""

    native_ref: str
    text: str
    level: int | None
    physical_pages: tuple[int, ...]
    native_parent_ref: str | None
    ancestor_heading_refs: tuple[str, ...]
    source_block_id: str | None


@dataclass(frozen=True)
class NativeDocumentAnalysis:
    """Reusable, source-bound structural observations."""

    tables: tuple[NativeTableObservation, ...]
    headings: tuple[NativeHeadingObservation, ...]
    continuation_candidates: tuple[TableContinuationCandidate, ...]
    native_structure_sidecar_id: str


@dataclass(frozen=True)
class ExplicitAbbreviationCandidate:
    """A deterministic parenthetical definition candidate, not a verified sense."""

    occurrence: TermOccurrenceV1
    expansion: str
    expansion_locator: EvidenceLocatorV1
    contextual_section_path: tuple[str, ...]
    derivation: Literal["schwartz_hearst_candidate"]


@dataclass(frozen=True)
class ContextualAbbreviationGroup:
    """Exact-label/expansion observations grouped only within source context."""

    group_id: str
    observed_label: str
    candidate_expansion: str
    contextual_section_path: tuple[str, ...]
    occurrences: tuple[ExplicitAbbreviationCandidate, ...]


@dataclass(frozen=True)
class MnemonicDictionaryCandidate:
    """An unclassified row mapped by explicit table column headers."""

    table_ref: str
    identifier_header: str | None
    description_header: str | None
    mode_header: str | None
    source_block_id: str | None
    physical_pages: tuple[int, ...]
    parsed_section_path: tuple[str, ...] | None
    row_index: int | None
    identifier_candidate: str | None
    description: str | None
    acquisition_mode: str | None
    applicability_status: Literal["explicit", "unknown", "ambiguous"]
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    cell_association_status: Literal["available", "unavailable", "ambiguous"]
    literal_span_status: Literal["exact", "ambiguous", "unmapped"]
    section_heading_evidence: tuple[ContextualHeadingEvidence, ...]
    continuation_candidates: tuple[TableContinuationCandidate, ...]
    cell_matches: tuple[tuple[str, LiteralTextMatch], ...]
    native_structure_sidecar_id: str
    cell_locators: tuple[tuple[str, NativeCellEvidenceLocator], ...]
    status: Literal["candidate", "unresolved"]
    unresolved_reason: (
        Literal[
            "cell_positions_unavailable",
            "row_positions_unavailable",
            "ambiguous_header_mapping",
            "ambiguous_cell_mapping",
            "invalid_cell_coordinates",
            "unsupported_cell_span",
            "native_cell_text_unavailable",
        ]
        | None
    ) = None


_PARENTHETICAL = re.compile(r"\(([^()]*)\)")
_IDENTIFIER_PUNCTUATION = frozenset("&/.-")
_LITERAL_IDENTIFIER = re.compile(
    r"(?<!\w)(?P<label>[A-Za-z][A-Za-z0-9]*(?:[&/.-][A-Za-z0-9]+)*)(?!\w)"
)
_COMMON_SHORT_WORDS = frozenset(
    {
        "AN",
        "AS",
        "AT",
        "BE",
        "BY",
        "DO",
        "IF",
        "IN",
        "IS",
        "IT",
        "NO",
        "OF",
        "ON",
        "OR",
        "TO",
        "UP",
    }
)


def is_literal_identifier_candidate(spelling: str) -> bool:
    """Return whether a spelling has a conservative identifier shape."""
    return (
        (len(spelling) >= 2 and spelling.upper() == spelling)
        or any(character.isdigit() for character in spelling)
        or any(character in _IDENTIFIER_PUNCTUATION for character in spelling)
        or any(character.isupper() for character in spelling[1:])
    )


_DICTIONARY_IDENTIFIER_HEADERS = frozenset(
    {
        "abbreviation",
        "acronym",
        "curve",
        "identifier",
        "mnemonic",
        "symbol",
    }
)
_DICTIONARY_DESCRIPTION_HEADERS = frozenset(
    {"definition", "description", "meaning", "measurement", "property"}
)
_MODE_HEADERS = frozenset({"acquisition mode", "logging mode", "mode"})
_IDENTIFIER_CONNECTORS = frozenset("-/.&")


def _canonical_id(prefix: str, value: object) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return f"{prefix}_{hashlib.sha256(payload).hexdigest()}"


def _plain_ref(value: object) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        ref = value.get("cref") or value.get("self_ref")
        return ref if isinstance(ref, str) else None
    return None


def _item_map(native: dict[str, Any]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for collection_name in (
        "texts",
        "tables",
        "pictures",
        "key_value_items",
        "form_items",
        "field_regions",
        "field_items",
        "groups",
    ):
        collection = native.get(collection_name, [])
        if not isinstance(collection, list):
            raise TypeError(f"native {collection_name} must be a list")
        for item in collection:
            if not isinstance(item, dict):
                raise TypeError("native document items must be objects")
            ref = item.get("self_ref")
            if isinstance(ref, str) and ref:
                # A duplicate ref is not silently resolved; caller validation
                # already records duplicate references as ambiguous.
                result.setdefault(ref, item)
    return result


def _association_by_path(
    sidecar: DoclingNativeStructureSidecarV1,
) -> dict[str, Any]:
    return {item.native_path: item for item in sidecar.associations}


def _pages(item: dict[str, Any]) -> tuple[int, ...]:
    pages: list[int] = []
    provenance = item.get("prov", [])
    if isinstance(provenance, list):
        for entry in provenance:
            if not isinstance(entry, dict):
                continue
            page = entry.get("page_no")
            if isinstance(page, int) and not isinstance(page, bool) and page > 0:
                pages.append(page)
    return tuple(sorted(set(pages)))


def _parent_ref(item: dict[str, Any]) -> str | None:
    return _plain_ref(item.get("parent"))


def _section_ancestors(
    item: dict[str, Any],
    item_by_ref: dict[str, dict[str, Any]],
) -> tuple[str, ...]:
    """Return section-heading refs only when Docling ancestry proves them."""
    ancestors: list[str] = []
    seen: set[str] = set()
    ref = _parent_ref(item)
    while ref and ref not in seen:
        seen.add(ref)
        parent = item_by_ref.get(ref)
        if parent is None:
            break
        label = parent.get("label")
        label_value = label.get("value") if isinstance(label, dict) else label
        if label_value in {"section_header", "title"}:
            ancestors.append(ref)
        ref = _parent_ref(parent)
    return tuple(reversed(ancestors))


def find_exact_text_matches(
    parsed: ParsedDocument,
    *,
    block_id: str,
    literal: str,
) -> LiteralTextMatch:
    """Bind text only to exact, unique character spans in one parsed block."""
    if not literal:
        return LiteralTextMatch("unmapped", ())
    block = next((item for item in parsed.blocks if item.id == block_id), None)
    if block is None:
        raise ValueError("source block does not belong to the ParsedDocument")
    starts: list[int] = []
    offset = 0
    while True:
        start = block.text.find(literal, offset)
        if start < 0:
            break
        starts.append(start)
        offset = start + 1
    locators = tuple(
        EvidenceLocatorV1(
            block_id=block.id,
            page_number=block.page_number,
            char_start=start,
            char_end=start + len(literal),
        )
        for start in starts
    )
    if len(locators) == 1:
        return LiteralTextMatch("exact", locators)
    if locators:
        return LiteralTextMatch("ambiguous", locators)
    return LiteralTextMatch("unmapped", ())


def find_literal_occurrences(
    parsed: ParsedDocument,
    literal: str,
) -> tuple[EvidenceLocatorV1, ...]:
    """Return literal substring matches; this is not identifier-token search."""
    if not literal:
        return ()
    occurrences: list[EvidenceLocatorV1] = []
    for block in parsed.blocks:
        matches = find_exact_text_matches(parsed, block_id=block.id, literal=literal)
        occurrences.extend(matches.locators)
    return tuple(occurrences)


@dataclass(frozen=True)
class IdentifierOccurrenceMatch:
    """A complete identifier token with the source's exact character span."""

    locator: EvidenceLocatorV1
    match_mode: Literal["exact", "casefold_whitespace"]


def _is_identifier_connector_part(
    text: str, boundary_index: int, *, direction: Literal["left", "right"]
) -> bool:
    """Treat punctuation as identifier syntax only when it joins token text."""
    if boundary_index < 0 or boundary_index >= len(text):
        return False
    character = text[boundary_index]
    if character.isalnum() or character == "_":
        return True
    if character not in _IDENTIFIER_CONNECTORS:
        return False
    adjacent_index = boundary_index + 1 if direction == "right" else boundary_index - 1
    return 0 <= adjacent_index < len(text) and (
        text[adjacent_index].isalnum() or text[adjacent_index] == "_"
    )


def _fold_with_source_offsets(text: str) -> tuple[str, list[int], list[int]]:
    """Case-fold and collapse whitespace while retaining source offsets."""
    folded: list[str] = []
    starts: list[int] = []
    ends: list[int] = []
    for index, character in enumerate(text):
        value = character.casefold()
        for folded_character in value:
            normalized = " " if folded_character.isspace() else folded_character
            if normalized == " " and folded and folded[-1] == " ":
                ends[-1] = index + 1
                continue
            folded.append(normalized)
            starts.append(index)
            ends.append(index + 1)
    left = 0
    right = len(folded)
    while left < right and folded[left] == " ":
        left += 1
    while right > left and folded[right - 1] == " ":
        right -= 1
    return "".join(folded[left:right]), starts[left:right], ends[left:right]


def find_identifier_occurrences(
    parsed: ParsedDocument,
    identifier: str,
    *,
    match_mode: Literal["exact", "casefold_whitespace"] = "exact",
) -> tuple[IdentifierOccurrenceMatch, ...]:
    """Find complete identifier tokens without accepting prefix collisions.

    Exact mode preserves case and whitespace. ``casefold_whitespace`` provides
    only case-folding and whitespace collapse; it does not invent spelling
    aliases or remove identifier punctuation. Returned spans always identify
    the literal source spelling.
    """
    if not identifier or not identifier.strip():
        return ()
    if match_mode not in {"exact", "casefold_whitespace"}:
        raise ValueError("unsupported identifier matching contract")

    matches: list[IdentifierOccurrenceMatch] = []
    query = identifier
    if match_mode == "casefold_whitespace":
        query = " ".join(identifier.split()).casefold()
    for block in parsed.blocks:
        if match_mode == "exact":
            source = block.text
            starts = list(range(len(source)))
            ends = [index + 1 for index in range(len(source))]
            needle = query
        else:
            source, starts, ends = _fold_with_source_offsets(block.text)
            needle = query
        search_offset = 0
        while True:
            found = source.find(needle, search_offset)
            if found < 0:
                break
            folded_end = found + len(needle)
            source_start = starts[found]
            source_end = ends[folded_end - 1]
            left_is_part = _is_identifier_connector_part(
                block.text, source_start - 1, direction="left"
            )
            right_is_part = _is_identifier_connector_part(
                block.text, source_end, direction="right"
            )
            if not left_is_part and not right_is_part:
                matches.append(
                    IdentifierOccurrenceMatch(
                        locator=EvidenceLocatorV1(
                            block_id=block.id,
                            page_number=block.page_number,
                            char_start=source_start,
                            char_end=source_end,
                        ),
                        match_mode=match_mode,
                    )
                )
            search_offset = found + 1
    return tuple(matches)


def _cell_bbox(cell: dict[str, Any]) -> dict[str, Any] | None:
    bbox = cell.get("bbox")
    return bbox if isinstance(bbox, dict) else None


def _native_cell_observations(
    *,
    table_ref: str,
    table: dict[str, Any],
    parsed_block_id: str | None,
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"],
    parsed: ParsedDocument,
    table_pages: tuple[int, ...],
    table_row_count: int,
    table_column_count: int,
) -> tuple[NativeCellObservation, ...]:
    data = table.get("data")
    if not isinstance(data, dict):
        return ()
    cells = data.get("table_cells", [])
    if not isinstance(cells, list):
        raise TypeError("native table_data.table_cells must be a list")
    block_by_id = {block.id: block for block in parsed.blocks}
    block = block_by_id.get(parsed_block_id or "")
    output: list[NativeCellObservation] = []
    for cell_index, cell in enumerate(cells, start=1):
        if not isinstance(cell, dict):
            raise TypeError("native table cells must be objects")
        text = cell.get("text", "")
        if not isinstance(text, str):
            raise TypeError("native table cell text must be a string")
        start_row = cell.get("start_row_offset_idx")
        end_row = cell.get("end_row_offset_idx")
        start_col = cell.get("start_col_offset_idx")
        end_col = cell.get("end_col_offset_idx")
        row_span = cell.get("row_span")
        col_span = cell.get("col_span")
        column_header = cell.get("column_header", False)
        row_header = cell.get("row_header", False)
        if not isinstance(column_header, bool) or not isinstance(row_header, bool):
            raise TypeError("native table header flags must be booleans")
        numeric = (start_row, end_row, start_col, end_col, row_span, col_span)
        position_issue: str | None = None
        if any(
            value is not None
            and (not isinstance(value, int) or isinstance(value, bool))
            for value in numeric
        ):
            position_issue = "non_integer_cell_coordinate"
        elif (start_row is None) != (end_row is None) or (start_col is None) != (
            end_col is None
        ):
            position_issue = "incomplete_cell_coordinate_pair"
        known_offsets = [
            value
            for value in (start_row, end_row, start_col, end_col)
            if isinstance(value, int) and not isinstance(value, bool)
        ]
        known_spans = [
            value
            for value in (row_span, col_span)
            if isinstance(value, int) and not isinstance(value, bool)
        ]
        if position_issue is None and (
            any(value < 0 for value in known_offsets)
            or any(value < 1 for value in known_spans)
        ):
            position_issue = "negative_coordinate_or_nonpositive_span"
        if position_issue is None and (
            (start_row is not None and end_row is not None and end_row < start_row + 1)
            or (
                start_col is not None
                and end_col is not None
                and end_col < start_col + 1
            )
        ):
            position_issue = "invalid_cell_end_coordinate"
        if (
            position_issue is None
            and (
                start_row is not None
                and end_row is not None
                and row_span is not None
                and row_span != end_row - start_row
            )
            or (
                start_col is not None
                and end_col is not None
                and col_span is not None
                and col_span != end_col - start_col
            )
        ):
            position_issue = "cell_span_disagrees_with_coordinates"
        if position_issue is None and (
            end_row is not None
            and end_row > table_row_count
            or end_col is not None
            and end_col > table_column_count
        ):
            position_issue = "cell_coordinate_exceeds_table_dimensions"
        if position_issue is not None:
            start_row = end_row = start_col = end_col = row_span = col_span = None
        if block is None or not text:
            source_match = LiteralTextMatch("unmapped", ())
        else:
            source_match = find_exact_text_matches(
                parsed, block_id=block.id, literal=text
            )
        output.append(
            NativeCellObservation(
                structural_cell_id=f"{table_ref}/cell_{cell_index}",
                table_ref=table_ref,
                row_start=start_row,
                row_end=end_row,
                column_start=start_col,
                column_end=end_col,
                row_span=row_span,
                column_span=col_span,
                column_header=column_header,
                row_header=row_header,
                text=text,
                bbox=_cell_bbox(cell),
                source_block_id=block.id if block is not None else None,
                block_binding_status=block_binding_status,
                cell_position_status=(
                    "invalid"
                    if position_issue is not None
                    else "available"
                    if start_row is not None and start_col is not None
                    else "unavailable"
                ),
                cell_position_issue=position_issue,
                source_match=source_match,
            )
        )
    # `table_pages` is accepted explicitly to document that cells do not get a
    # guessed physical page when the native table spans multiple pages.
    _ = table_pages
    return tuple(output)


def _header_row(cells: tuple[NativeCellObservation, ...]) -> tuple[str, ...]:
    headers = [cell for cell in cells if cell.column_header]
    if not headers or any(cell.column_start is None for cell in headers):
        return ()
    columns = [cell.column_start for cell in headers]
    if len(columns) != len(set(columns)):
        return ()
    return tuple(
        cell.text.strip().casefold()
        for cell in sorted(headers, key=lambda item: item.column_start)
    )


def _continuation_candidates(
    tables: tuple[NativeTableObservation, ...],
) -> tuple[TableContinuationCandidate, ...]:
    candidates: list[TableContinuationCandidate] = []
    for earlier, later in pairwise(tables):
        if not earlier.physical_pages or not later.physical_pages:
            continue
        reasons: list[str] = []
        if later.physical_pages[0] == earlier.physical_pages[-1] + 1:
            reasons.append("adjacent_physical_pages")
        if earlier.column_count > 0 and earlier.column_count == later.column_count:
            reasons.append("same_column_count")
        earlier_header = _header_row(earlier.cells)
        later_header = _header_row(later.cells)
        if earlier_header and earlier_header == later_header:
            reasons.append("matching_header_cells")
        if len(reasons) >= 2:
            candidates.append(
                TableContinuationCandidate(
                    earlier_table_ref=earlier.native_ref,
                    later_table_ref=later.native_ref,
                    status="unresolved_candidate",
                    reasons=tuple(reasons),
                )
            )
    return tuple(candidates)


def analyze_native_document_structure(
    sidecar: DoclingNativeStructureSidecarV1,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
) -> NativeDocumentAnalysis:
    """Expose tables/headings and unresolved continuation candidates."""
    validate_docling_native_structure_sidecar(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    native = sidecar.native_document
    item_by_ref = _item_map(native)
    associations = _association_by_path(sidecar)
    tables: list[NativeTableObservation] = []
    native_tables = native.get("tables", [])
    if not isinstance(native_tables, list):
        raise TypeError("native tables must be a list")
    for index, table in enumerate(native_tables):
        if not isinstance(table, dict):
            raise TypeError("native table entries must be objects")
        table_ref = table.get("self_ref")
        if not isinstance(table_ref, str) or not table_ref:
            raise ValueError("native table is missing its self_ref")
        association = associations[f"/tables/{index}"]
        block_id = (
            association.parsed_block_ids[0]
            if association.status == "exact_block_bound"
            else None
        )
        parsed_block = next(
            (block for block in parsed.blocks if block.id == block_id), None
        )
        data = table.get("data") if isinstance(table.get("data"), dict) else {}
        row_count = data.get("num_rows", 0)
        column_count = data.get("num_cols", 0)
        if (
            not isinstance(row_count, int)
            or isinstance(row_count, bool)
            or not isinstance(column_count, int)
            or isinstance(column_count, bool)
            or row_count < 0
            or column_count < 0
        ):
            raise TypeError("native table dimensions must be integers")
        cells = _native_cell_observations(
            table_ref=table_ref,
            table=table,
            parsed_block_id=block_id,
            block_binding_status=association.status,
            parsed=parsed,
            table_pages=_pages(table),
            table_row_count=row_count,
            table_column_count=column_count,
        )
        tables.append(
            NativeTableObservation(
                native_ref=table_ref,
                native_parent_ref=_parent_ref(table),
                physical_pages=_pages(table),
                row_count=row_count,
                column_count=column_count,
                section_heading_refs=_section_ancestors(table, item_by_ref),
                section_heading_evidence=(),
                parsed_section_path=(
                    tuple(parsed_block.section_path)
                    if parsed_block is not None
                    else None
                ),
                block_binding_status=association.status,
                cells=cells,
            )
        )

    headings: list[NativeHeadingObservation] = []
    native_texts = native.get("texts", [])
    if not isinstance(native_texts, list):
        raise TypeError("native texts must be a list")
    for index, item in enumerate(native_texts):
        if not isinstance(item, dict):
            raise TypeError("native text entries must be objects")
        label = item.get("label")
        label_value = label.get("value") if isinstance(label, dict) else label
        if label_value not in {"section_header", "title"}:
            continue
        text = item.get("text")
        ref = item.get("self_ref")
        if not isinstance(text, str) or not isinstance(ref, str):
            continue
        association = associations.get(f"/texts/{index}")
        block_id = (
            association.parsed_block_ids[0]
            if association is not None and association.status == "exact_block_bound"
            else None
        )
        level = item.get("level")
        headings.append(
            NativeHeadingObservation(
                native_ref=ref,
                text=text,
                level=level
                if isinstance(level, int) and not isinstance(level, bool)
                else None,
                physical_pages=_pages(item),
                native_parent_ref=_parent_ref(item),
                ancestor_heading_refs=_section_ancestors(item, item_by_ref),
                source_block_id=block_id,
            )
        )
    headings_by_ref = {heading.native_ref: heading for heading in headings}
    table_tuple = tuple(
        NativeTableObservation(
            **{
                **table.__dict__,
                "section_heading_evidence": tuple(
                    ContextualHeadingEvidence(
                        native_ref=heading.native_ref,
                        text=heading.text,
                        source_block_id=heading.source_block_id,
                        physical_pages=heading.physical_pages,
                        block_binding_status=(
                            "exact_block_bound"
                            if heading.source_block_id is not None
                            else "unmapped"
                        ),
                    )
                    for ref in table.section_heading_refs
                    if (heading := headings_by_ref.get(ref)) is not None
                ),
            }
        )
        for table in tables
    )
    continuations = _continuation_candidates(table_tuple)
    return NativeDocumentAnalysis(
        tables=table_tuple,
        headings=tuple(headings),
        continuation_candidates=continuations,
        native_structure_sidecar_id=sidecar.sidecar_id,
    )


def _find_long_form(prefix: str, short_form: str) -> tuple[str, int] | None:
    """Apply the Schwartz-Hearst backward character alignment."""
    short_chars = [
        character.casefold() for character in short_form if character.isalnum()
    ]
    if len(short_chars) < 2:
        return None
    prefix_words = list(re.finditer(r"\b\w+\b", prefix))
    if len(prefix_words) > len(short_chars):
        prefix_start = prefix_words[-len(short_chars)].start()
        matching_prefix = prefix[prefix_start:]
    else:
        matching_prefix = prefix
    cursor = len(matching_prefix) - 1
    matched_positions: list[int] = []
    for wanted in reversed(short_chars):
        while cursor >= 0 and matching_prefix[cursor].casefold() != wanted:
            cursor -= 1
        if cursor < 0:
            return None
        matched_positions.append(cursor)
        cursor -= 1
    earliest = min(matched_positions)
    start = earliest
    while start > 0 and not matching_prefix[start - 1].isspace():
        start -= 1
    expansion = matching_prefix[start:].strip()
    if not expansion:
        return None
    # Require the leading short-form character to align to the first long-form
    # word. This rejects loose suffixes such as "of NMR" -> "MR".
    if expansion[0].casefold() != short_chars[0]:
        return None
    absolute_start = prefix.rfind(matching_prefix) + start
    return expansion, absolute_start


def extract_explicit_abbreviation_candidates(
    parsed: ParsedDocument,
) -> tuple[ExplicitAbbreviationCandidate, ...]:
    """Find parenthetical abbreviation-definition candidates with exact spans.

    This is a candidate extractor only. It does not classify every parenthetical
    label as an acronym, resolve ambiguity, or assert technical correctness.
    """
    results: list[ExplicitAbbreviationCandidate] = []
    seen: set[tuple[str, int, int, str]] = set()
    for block in parsed.blocks:
        for match in _PARENTHETICAL.finditer(block.text):
            short_form = match.group(1).strip()
            if not short_form or any(
                not character.isalnum() and character not in _IDENTIFIER_PUNCTUATION
                for character in short_form
            ):
                continue
            # Parenthetical phrases are not short-form candidates. Punctuation
            # inside identifiers remains allowed, but whitespace is not.
            if any(character.isspace() for character in short_form):
                continue
            long_result = _find_long_form(block.text[: match.start()], short_form)
            if long_result is None:
                continue
            expansion, expansion_start = long_result
            expansion_end = expansion_start + len(expansion)
            short_start = match.start(1) + (
                len(match.group(1)) - len(match.group(1).lstrip())
            )
            short_end = short_start + len(short_form)
            identity_key = (block.id, short_start, short_end, short_form)
            if identity_key in seen:
                continue
            seen.add(identity_key)
            occurrence_id = _canonical_id(
                "termocc",
                {
                    "block_id": block.id,
                    "start": short_start,
                    "end": short_end,
                    "spelling": short_form,
                },
            )
            results.append(
                ExplicitAbbreviationCandidate(
                    occurrence=TermOccurrenceV1(
                        occurrence_id=occurrence_id,
                        observed_spelling=short_form,
                        normalized_lookup_label=" ".join(short_form.casefold().split()),
                        concept_id=None,
                        sense_id=None,
                        identifier_kind=IdentifierKind.UNCLASSIFIED_CANDIDATE,
                        locator=EvidenceLocatorV1(
                            block_id=block.id,
                            page_number=block.page_number,
                            char_start=short_start,
                            char_end=short_end,
                        ),
                    ),
                    expansion=expansion,
                    expansion_locator=EvidenceLocatorV1(
                        block_id=block.id,
                        page_number=block.page_number,
                        char_start=expansion_start,
                        char_end=expansion_end,
                    ),
                    contextual_section_path=tuple(block.section_path),
                    derivation="schwartz_hearst_candidate",
                )
            )
    return tuple(results)


def extract_literal_identifier_occurrences(
    parsed: ParsedDocument,
) -> tuple[TermOccurrenceV1, ...]:
    """Extract conservative identifier-shaped literal occurrences.

    The result is an occurrence inventory only. It does not classify an
    identifier, infer an expansion, or establish a technical meaning. Candidate
    spellings must be all-uppercase, contain a digit, contain internal
    capitalization, or contain identifier punctuation. Common two-letter
    uppercase words are excluded to reduce obvious prose noise.
    """
    occurrences: list[TermOccurrenceV1] = []
    seen: set[tuple[str, int, int, str]] = set()
    for block in parsed.blocks:
        for match in _LITERAL_IDENTIFIER.finditer(block.text):
            spelling = match.group("label")
            if not is_literal_identifier_candidate(spelling):
                continue
            if spelling.upper() in _COMMON_SHORT_WORDS and len(spelling) <= 2:
                continue
            start, end = match.span("label")
            key = (block.id, start, end, spelling)
            if key in seen:
                continue
            seen.add(key)
            occurrences.append(
                TermOccurrenceV1(
                    occurrence_id=_canonical_id(
                        "termocc",
                        {
                            "block_id": block.id,
                            "start": start,
                            "end": end,
                            "spelling": spelling,
                        },
                    ),
                    observed_spelling=spelling,
                    normalized_lookup_label=" ".join(spelling.casefold().split()),
                    concept_id=None,
                    sense_id=None,
                    identifier_kind=IdentifierKind.UNCLASSIFIED_CANDIDATE,
                    locator=EvidenceLocatorV1(
                        block_id=block.id,
                        page_number=block.page_number,
                        char_start=start,
                        char_end=end,
                    ),
                )
            )
    return tuple(occurrences)


def group_abbreviation_candidates(
    candidates: tuple[ExplicitAbbreviationCandidate, ...],
) -> tuple[ContextualAbbreviationGroup, ...]:
    """Group exact spelling+expansion only within the same section context."""
    grouped: dict[
        tuple[str, str, tuple[str, ...]], list[ExplicitAbbreviationCandidate]
    ] = defaultdict(list)
    for candidate in candidates:
        grouped[
            (
                candidate.occurrence.observed_spelling,
                candidate.expansion,
                candidate.contextual_section_path,
            )
        ].append(candidate)
    result: list[ContextualAbbreviationGroup] = []
    for (label, expansion, section_path), occurrences in sorted(grouped.items()):
        unique = {item.occurrence.occurrence_id: item for item in occurrences}
        ordered = tuple(
            sorted(
                unique.values(),
                key=lambda item: (
                    item.occurrence.locator.block_id,
                    item.occurrence.locator.char_start or 0,
                    item.occurrence.occurrence_id,
                ),
            )
        )
        result.append(
            ContextualAbbreviationGroup(
                group_id=_canonical_id(
                    "termgroup",
                    {
                        "label": label,
                        "expansion": expansion,
                        "section_path": section_path,
                    },
                ),
                observed_label=label,
                candidate_expansion=expansion,
                contextual_section_path=section_path,
                occurrences=ordered,
            )
        )
    return tuple(result)


def _header_roles(text: str) -> set[str]:
    tokens = set(re.findall(r"[a-z0-9]+", text.casefold()))
    normalized = " ".join(text.casefold().split())
    roles: set[str] = set()
    if normalized in _MODE_HEADERS:
        roles.add("mode")
    if tokens & _DICTIONARY_IDENTIFIER_HEADERS:
        roles.add("identifier")
    if tokens & _DICTIONARY_DESCRIPTION_HEADERS:
        roles.add("description")
    return roles


def extract_mnemonic_dictionary_candidates(
    analysis: NativeDocumentAnalysis,
) -> tuple[MnemonicDictionaryCandidate, ...]:
    """Project rows with explicit identifier/description headers only.

    Meaning and tool applicability are not inferred from proximity. A mode is
    populated only when the row has an explicit acquisition-mode column.
    """
    output: list[MnemonicDictionaryCandidate] = []
    for table in analysis.tables:
        header_cells = [cell for cell in table.cells if cell.column_header]
        roles_by_column: dict[str, list[int]] = defaultdict(list)
        headers_by_role: dict[str, list[str]] = defaultdict(list)
        observed_header_roles: set[str] = set()
        for cell in header_cells:
            cell_roles = _header_roles(cell.text)
            observed_header_roles.update(cell_roles)
            for role in cell_roles:
                headers_by_role[role].append(cell.text)
            if cell.column_start is None:
                continue
            for role in cell_roles:
                roles_by_column[role].append(cell.column_start)
        identifier_columns = sorted(set(roles_by_column.get("identifier", [])))
        description_columns = sorted(set(roles_by_column.get("description", [])))
        mode_columns = sorted(set(roles_by_column.get("mode", [])))
        identifier_header = (
            headers_by_role["identifier"][0]
            if len(headers_by_role["identifier"]) == 1
            else None
        )
        description_header = (
            headers_by_role["description"][0]
            if len(headers_by_role["description"]) == 1
            else None
        )
        mode_header = (
            headers_by_role["mode"][0] if len(headers_by_role["mode"]) == 1 else None
        )
        if not header_cells:
            continue
        if "identifier" not in observed_header_roles:
            continue

        def unresolved_table(
            candidate_table: NativeTableObservation,
            reason: Literal[
                "cell_positions_unavailable",
                "row_positions_unavailable",
                "ambiguous_header_mapping",
                "invalid_cell_coordinates",
                "unsupported_cell_span",
            ],
            *,
            header_values: tuple[str | None, str | None, str | None],
        ) -> MnemonicDictionaryCandidate:
            unresolved_locators = tuple(
                (
                    f"cell_{index}",
                    NativeCellEvidenceLocator(
                        native_structure_sidecar_id=analysis.native_structure_sidecar_id,
                        table_ref=candidate_table.native_ref,
                        cell_ref=cell.structural_cell_id,
                        row_start=cell.row_start,
                        row_end=cell.row_end,
                        column_start=cell.column_start,
                        column_end=cell.column_end,
                        row_span=cell.row_span,
                        column_span=cell.column_span,
                        native_text=cell.text,
                        physical_pages=candidate_table.physical_pages,
                        bbox=cell.bbox,
                        source_block_id=cell.source_block_id,
                        block_binding_status=cell.block_binding_status,
                        literal_span_status=cell.source_match.status,
                        literal_span_locators=cell.source_match.locators,
                        cell_position_status=cell.cell_position_status,
                        cell_position_issue=cell.cell_position_issue,
                    ),
                )
                for index, cell in enumerate(candidate_table.cells)
            )
            return MnemonicDictionaryCandidate(
                table_ref=candidate_table.native_ref,
                identifier_header=header_values[0],
                description_header=header_values[1],
                mode_header=header_values[2],
                source_block_id=next(
                    (
                        cell.source_block_id
                        for cell in candidate_table.cells
                        if cell.source_block_id
                    ),
                    None,
                ),
                physical_pages=candidate_table.physical_pages,
                parsed_section_path=candidate_table.parsed_section_path,
                row_index=None,
                identifier_candidate=None,
                description=None,
                acquisition_mode=None,
                applicability_status="unknown",
                block_binding_status=candidate_table.block_binding_status,
                cell_association_status="unavailable",
                literal_span_status="unmapped",
                section_heading_evidence=candidate_table.section_heading_evidence,
                continuation_candidates=tuple(
                    item
                    for item in analysis.continuation_candidates
                    if candidate_table.native_ref
                    in {item.earlier_table_ref, item.later_table_ref}
                ),
                cell_matches=tuple(
                    (f"cell_{index}", cell.source_match)
                    for index, cell in enumerate(candidate_table.cells)
                ),
                native_structure_sidecar_id=analysis.native_structure_sidecar_id,
                cell_locators=unresolved_locators,
                status="unresolved",
                unresolved_reason=reason,
            )

        role_headers = [cell for cell in header_cells if _header_roles(cell.text)]
        if any(cell.row_span != 1 or cell.column_span != 1 for cell in role_headers):
            output.append(
                unresolved_table(
                    table,
                    "unsupported_cell_span",
                    header_values=(identifier_header, description_header, mode_header),
                )
            )
            continue

        if any(cell.cell_position_status == "invalid" for cell in table.cells):
            output.append(
                unresolved_table(
                    table,
                    "invalid_cell_coordinates",
                    header_values=(identifier_header, description_header, mode_header),
                )
            )
            continue
        if any(
            cell.row_start is None or cell.column_start is None for cell in table.cells
        ):
            output.append(
                unresolved_table(
                    table,
                    "cell_positions_unavailable",
                    header_values=(identifier_header, description_header, mode_header),
                )
            )
            continue

        ambiguous_mapping = (
            len(identifier_columns) != 1
            or len(description_columns) != 1
            or identifier_columns == description_columns
            or len(mode_columns) > 1
        )
        if len({cell.row_start for cell in header_cells}) != 1:
            output.append(
                unresolved_table(
                    table,
                    "ambiguous_header_mapping",
                    header_values=(identifier_header, description_header, mode_header),
                )
            )
            continue
        row_indexes = sorted(
            {
                cell.row_start
                for cell in table.cells
                if not cell.column_header and cell.row_start is not None
            }
        )
        if not row_indexes:
            output.append(
                unresolved_table(
                    table,
                    "row_positions_unavailable",
                    header_values=(identifier_header, description_header, mode_header),
                )
            )
            continue
        for row_index in row_indexes:
            row_cells = [cell for cell in table.cells if cell.row_start == row_index]
            cells_by_column: dict[int, list[NativeCellObservation]] = defaultdict(list)
            for cell in row_cells:
                if cell.column_start is not None:
                    cells_by_column[cell.column_start].append(cell)
            ambiguous_cells = any(len(cells) > 1 for cells in cells_by_column.values())
            cell_by_column = {
                column: cells[0]
                for column, cells in cells_by_column.items()
                if len(cells) == 1
            }
            identifier = (
                cell_by_column.get(identifier_columns[0])
                if len(identifier_columns) == 1
                else None
            )
            description = (
                cell_by_column.get(description_columns[0])
                if len(description_columns) == 1
                else None
            )
            mode = (
                cell_by_column.get(mode_columns[0]) if len(mode_columns) == 1 else None
            )
            valid_cells = all(
                cell is None or cell.row_span == 1 and cell.column_span == 1
                for cell in (identifier, description, mode)
            )
            native_cell_text_available = bool(
                identifier
                and description
                and identifier.text.strip()
                and description.text.strip()
            )
            status = (
                "candidate"
                if (
                    not ambiguous_mapping
                    and not ambiguous_cells
                    and valid_cells
                    and native_cell_text_available
                )
                else "unresolved"
            )
            applicability_status: Literal["explicit", "unknown", "ambiguous"]
            if len(mode_columns) > 1:
                applicability_status = "ambiguous"
            elif mode is None or not mode.text.strip():
                applicability_status = "unknown"
            else:
                applicability_status = "explicit"
            matches = tuple(
                (field_name, cell.source_match)
                for field_name, cell in (
                    ("identifier", identifier),
                    ("description", description),
                    ("mode", mode),
                )
                if cell is not None
            )
            span_statuses = {
                cell.source_match.status
                for cell in (identifier, description, mode)
                if cell is not None
            }
            literal_span_status: Literal["exact", "ambiguous", "unmapped"]
            if "unmapped" in span_statuses:
                literal_span_status = "unmapped"
            elif "ambiguous" in span_statuses:
                literal_span_status = "ambiguous"
            else:
                literal_span_status = "exact"
            position_statuses = {
                cell.cell_position_status
                for cell in (identifier, description, mode)
                if cell is not None
            }
            cell_association_status: Literal[
                "available", "unavailable", "ambiguous"
            ] = (
                "ambiguous"
                if ambiguous_cells or ambiguous_mapping
                else "available"
                if position_statuses == {"available"}
                else "unavailable"
            )
            cell_locators = tuple(
                (
                    field_name,
                    NativeCellEvidenceLocator(
                        native_structure_sidecar_id=analysis.native_structure_sidecar_id,
                        table_ref=table.native_ref,
                        cell_ref=cell.structural_cell_id,
                        row_start=cell.row_start,
                        row_end=cell.row_end,
                        column_start=cell.column_start,
                        column_end=cell.column_end,
                        row_span=cell.row_span,
                        column_span=cell.column_span,
                        native_text=cell.text,
                        physical_pages=table.physical_pages,
                        bbox=cell.bbox,
                        source_block_id=cell.source_block_id,
                        block_binding_status=cell.block_binding_status,
                        literal_span_status=cell.source_match.status,
                        literal_span_locators=cell.source_match.locators,
                        cell_position_status=cell.cell_position_status,
                        cell_position_issue=cell.cell_position_issue,
                    ),
                )
                for field_name, cell in (
                    ("identifier", identifier),
                    ("description", description),
                    ("mode", mode),
                )
                if cell is not None
            )
            unresolved_reason: str | None = None
            if status == "unresolved":
                if ambiguous_mapping:
                    unresolved_reason = "ambiguous_header_mapping"
                elif ambiguous_cells:
                    unresolved_reason = "ambiguous_cell_mapping"
                elif not valid_cells:
                    unresolved_reason = "unsupported_cell_span"
                elif not native_cell_text_available:
                    unresolved_reason = "native_cell_text_unavailable"
            output.append(
                MnemonicDictionaryCandidate(
                    table_ref=table.native_ref,
                    identifier_header=identifier_header,
                    description_header=description_header,
                    mode_header=mode_header,
                    source_block_id=(
                        identifier.source_block_id
                        if identifier is not None
                        else (description.source_block_id if description else None)
                    ),
                    physical_pages=table.physical_pages,
                    parsed_section_path=table.parsed_section_path,
                    row_index=row_index,
                    identifier_candidate=(
                        identifier.text if identifier is not None else None
                    ),
                    description=description.text if description is not None else None,
                    acquisition_mode=mode.text if mode is not None else None,
                    applicability_status=applicability_status,
                    block_binding_status=table.block_binding_status,
                    cell_association_status=cell_association_status,
                    literal_span_status=literal_span_status,
                    section_heading_evidence=table.section_heading_evidence,
                    continuation_candidates=tuple(
                        item
                        for item in analysis.continuation_candidates
                        if table.native_ref
                        in {item.earlier_table_ref, item.later_table_ref}
                    ),
                    cell_matches=matches,
                    native_structure_sidecar_id=analysis.native_structure_sidecar_id,
                    cell_locators=cell_locators,
                    status=status,
                    unresolved_reason=unresolved_reason,
                )
            )
    return tuple(output)


__all__ = [
    "ContextualAbbreviationGroup",
    "ExplicitAbbreviationCandidate",
    "IdentifierOccurrenceMatch",
    "LiteralTextMatch",
    "MnemonicDictionaryCandidate",
    "NativeCellObservation",
    "NativeDocumentAnalysis",
    "NativeHeadingObservation",
    "NativeTableObservation",
    "TableContinuationCandidate",
    "analyze_native_document_structure",
    "extract_explicit_abbreviation_candidates",
    "extract_literal_identifier_occurrences",
    "extract_mnemonic_dictionary_candidates",
    "find_exact_text_matches",
    "find_identifier_occurrences",
    "find_literal_occurrences",
    "group_abbreviation_candidates",
    "is_literal_identifier_candidate",
]

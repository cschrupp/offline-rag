"""Deterministic navigation projections over existing source artifacts."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from dataclasses import asdict
from typing import Literal

from pydantic import Field, StrictFloat, StrictInt, StrictStr, model_validator

from offline_rag.domain.blocks import ContentType, ParsedDocument
from offline_rag.ingestion.docling_parser import PdfOutlineEntry
from offline_rag.ingestion.semantic_profile_discovery import (
    Sha256,
    SourceIdentityV1,
    StrictModel,
)
from offline_rag.ingestion.semantic_source_analysis import NativeHeadingObservation

SOURCE_NATIVE_NAVIGATION_CONTRACT = "source-native-navigation-projection-v1"
SOURCE_NATIVE_NAVIGATION_IMPLEMENTATION = "source-native-navigation-reconcile-1"

_SECTION_NUMBER = re.compile(
    r"^\s*(?P<number>(?:[A-Z](?:\.\d+)+|\d+(?:\.\d+)*(?:[A-Z])?))"
    r"(?:[.)])?\s+(?P<title>\S.*?)\s*$"
)
_APPENDIX_HEADING = re.compile(r"^\s*Appendix\s+(?P<number>[A-Z])\s*$", re.IGNORECASE)


class NavigationSourceBindingV1(StrictModel):
    """Workspace publication and immutable source/parse identity."""

    workspace_id: StrictStr = Field(min_length=1)
    workspace_revision: StrictInt = Field(ge=1)
    snapshot_id: StrictStr = Field(min_length=1)
    source_id: StrictStr = Field(min_length=1)
    source_version: StrictInt = Field(ge=1)
    source: SourceIdentityV1
    native_structure_sidecar_id: StrictStr | None
    native_structure_sidecar_sha256: Sha256 | None

    @model_validator(mode="after")
    def validate_native_binding(self) -> NavigationSourceBindingV1:
        if (self.native_structure_sidecar_id is None) != (
            self.native_structure_sidecar_sha256 is None
        ):
            raise ValueError("native sidecar identity and digest must be paired")
        return self


class OutlineObservationV1(StrictModel):
    """An authored PDF outline entry, kept distinct from resolved bindings."""

    observation_id: StrictStr = Field(pattern=r"^navobs_[a-f0-9]{64}$")
    ordinal: StrictInt = Field(ge=0)
    level: StrictInt = Field(ge=0)
    authored_label: StrictStr = Field(min_length=1)
    authored_original_label: StrictStr | None
    authored_marker: StrictStr | None
    parent_observation_id: StrictStr | None
    physical_page_number: StrictInt | None = Field(default=None, ge=1)
    destination_status: Literal["resolved", "missing", "invalid"]
    destination_kind: StrictStr | None
    destination_x: StrictFloat | None
    destination_y: StrictFloat | None
    section_number: StrictStr | None
    heading_binding_status: Literal[
        "unique_exact",
        "ambiguous_exact",
        "number_conflict",
        "exact_other_page",
        "unmatched",
        "page_only",
        "invalid_destination",
        "missing_destination",
    ]
    heading_block_id: StrictStr | None
    section_id: StrictStr = Field(pattern=r"^navsec_[a-f0-9]{64}$")

    @model_validator(mode="after")
    def validate_heading_binding(self) -> OutlineObservationV1:
        if (self.heading_binding_status == "unique_exact") != (
            self.heading_block_id is not None
        ):
            raise ValueError("only a unique exact outline match may name a block")
        if self.destination_status == "invalid" and (
            self.heading_binding_status != "invalid_destination"
        ):
            raise ValueError("invalid destinations cannot bind parsed headings")
        if (
            self.destination_status == "missing"
            and self.heading_binding_status != "missing_destination"
        ):
            raise ValueError(
                "outline entries without destinations need an explicit status"
            )
        if self.destination_status == "resolved" and self.heading_binding_status in {
            "invalid_destination",
            "missing_destination",
        }:
            raise ValueError("resolved destinations cannot use missing/invalid status")
        if self.destination_status == "missing" and self.heading_block_id is not None:
            raise ValueError("outline entries without destinations cannot bind blocks")
        return self


class NavigationSectionV1(StrictModel):
    """One authored or parsed heading with conservative relationships."""

    section_id: StrictStr = Field(pattern=r"^navsec_[a-f0-9]{64}$")
    label: StrictStr = Field(min_length=1)
    section_number: StrictStr | None
    origin: Literal["pdf_outline", "parsed_heading", "native_heading"]
    source_observation_ids: list[StrictStr]
    parent_section_id: StrictStr | None
    parent_status: Literal["root", "resolved", "ambiguous", "unresolved"]
    child_section_ids: list[StrictStr]
    physical_page_number: StrictInt | None = Field(default=None, ge=1)
    printed_page_label: StrictStr | None
    heading_block_id: StrictStr | None
    heading_binding_status: Literal[
        "unique_exact",
        "ambiguous",
        "conflicting",
        "unmatched",
        "not_applicable",
    ]
    direct_block_ids: list[StrictStr]
    descendant_block_ids: list[StrictStr]
    coverage_status: Literal[
        "parsed_section_path",
        "heading_only",
        "ambiguous",
        "unavailable",
    ]
    conflict_observation_ids: list[StrictStr]


class SourceNativeNavigationProjectionV1(StrictModel):
    """Versioned navigation result; does not alter parsed or indexed artifacts."""

    schema_version: Literal[SOURCE_NATIVE_NAVIGATION_CONTRACT]
    projection_id: StrictStr = Field(pattern=r"^navproj_[a-f0-9]{64}$")
    implementation: Literal[SOURCE_NATIVE_NAVIGATION_IMPLEMENTATION]
    source_binding: NavigationSourceBindingV1
    page_count: StrictInt = Field(ge=1)
    outline_status: Literal["present", "absent", "unavailable"]
    availability: Literal["complete", "partial", "unavailable"]
    completeness_basis: Literal["parsed_structural_observations"]
    expected_heading_block_count: StrictInt = Field(ge=0)
    represented_heading_block_ids: list[StrictStr]
    omitted_heading_block_ids: list[StrictStr]
    outline_observations: list[OutlineObservationV1]
    sections: list[NavigationSectionV1]
    limitations: list[StrictStr]

    @model_validator(mode="after")
    def validate_projection(self) -> SourceNativeNavigationProjectionV1:
        if len(set(self.represented_heading_block_ids)) != len(
            self.represented_heading_block_ids
        ):
            raise ValueError("represented heading IDs must be unique")
        if len(set(self.omitted_heading_block_ids)) != len(
            self.omitted_heading_block_ids
        ):
            raise ValueError("omitted heading IDs must be unique")
        if set(self.represented_heading_block_ids) & set(
            self.omitted_heading_block_ids
        ):
            raise ValueError("represented and omitted headings must be disjoint")
        if (
            len(self.represented_heading_block_ids)
            + len(self.omitted_heading_block_ids)
            != self.expected_heading_block_count
        ):
            raise ValueError(
                "navigation coverage must account for every parsed heading"
            )
        section_ids = [item.section_id for item in self.sections]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("navigation section identities must be unique")
        available_sections = set(section_ids)
        for section in self.sections:
            if (
                section.parent_section_id
                and section.parent_section_id not in available_sections
            ):
                raise ValueError("navigation parent references an unavailable section")
            if any(
                child not in available_sections for child in section.child_section_ids
            ):
                raise ValueError("navigation child references an unavailable section")
            if len(section.child_section_ids) != len(set(section.child_section_ids)):
                raise ValueError("navigation child references must be unique")
            if section.parent_section_id:
                parent = next(
                    item
                    for item in self.sections
                    if item.section_id == section.parent_section_id
                )
                if section.section_id not in parent.child_section_ids:
                    raise ValueError("navigation parent and child links must agree")
            if any(
                next(
                    item for item in self.sections if item.section_id == child_id
                ).parent_section_id
                != section.section_id
                for child_id in section.child_section_ids
            ):
                raise ValueError("navigation child and parent links must agree")
            seen_parent_ids = {section.section_id}
            parent_id = section.parent_section_id
            while parent_id is not None:
                if parent_id in seen_parent_ids:
                    raise ValueError("navigation parent relationships must be acyclic")
                seen_parent_ids.add(parent_id)
                parent = next(
                    item for item in self.sections if item.section_id == parent_id
                )
                parent_id = parent.parent_section_id
        if self.availability == "complete" and (
            self.omitted_heading_block_ids
            or any(
                item.destination_status != "resolved"
                for item in self.outline_observations
            )
            or any(
                item.heading_binding_status in {"ambiguous", "conflicting", "unmatched"}
                for item in self.sections
            )
        ):
            raise ValueError("complete navigation cannot contain unresolved coverage")
        expected = source_native_navigation_identity(self)
        if self.projection_id != expected:
            raise ValueError("navigation projection identity is invalid")
        return self


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def source_native_navigation_identity(
    projection: SourceNativeNavigationProjectionV1,
) -> str:
    """Return the immutable projection identity excluding its own ID."""
    value = projection.model_dump(mode="json", exclude={"projection_id"})
    return f"navproj_{_canonical_sha256(value)}"


def _normalize_label(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold().replace("\u00a0", " ")
    normalized = re.sub(r"[^\w]+", " ", normalized, flags=re.UNICODE)
    return " ".join(normalized.split())


def _number_and_title(value: str) -> tuple[str | None, str]:
    appendix = _APPENDIX_HEADING.match(value)
    if appendix is not None:
        return appendix.group("number").upper(), value.strip()
    match = _SECTION_NUMBER.match(value)
    if match is None:
        return None, value.strip()
    return match.group("number"), match.group("title").strip()


def _heading_matches(
    parsed: ParsedDocument,
    entry: PdfOutlineEntry,
    page_count: int,
) -> tuple[str, str | None]:
    page = entry.physical_page_number
    if page is None:
        return "missing_destination", None
    if page < 1 or page > page_count:
        return "invalid_destination", None
    outline_number, outline_title = _number_and_title(entry.label)
    target = _normalize_label(outline_title)
    if not target:
        return "unmatched", None
    page_candidates = []
    other_page_match = False
    number_conflict = False
    for block in parsed.blocks:
        if block.content_type is not ContentType.HEADING:
            continue
        block_number, block_title = _number_and_title(block.text)
        if _normalize_label(block_title) != target:
            continue
        if block.page_number != page:
            other_page_match = True
            continue
        if outline_number and block_number and outline_number != block_number:
            number_conflict = True
            continue
        page_candidates.append(block.id)
    if number_conflict and not page_candidates:
        return "number_conflict", None
    if len(page_candidates) == 1:
        return "unique_exact", page_candidates[0]
    if len(page_candidates) > 1:
        return "ambiguous_exact", None
    if other_page_match:
        return "exact_other_page", None
    return "unmatched", None


def _section_id(
    source_binding: NavigationSourceBindingV1,
    *,
    origin: str,
    observation_id: str | None = None,
    block_id: str | None = None,
    native_ref: str | None = None,
) -> str:
    return "navsec_" + _canonical_sha256(
        {
            "source_binding": source_binding.model_dump(mode="json"),
            "origin": origin,
            "observation_id": observation_id,
            "block_id": block_id,
            "native_ref": native_ref,
        }
    )


def _observation_id(
    source_binding: NavigationSourceBindingV1,
    entry: PdfOutlineEntry,
) -> str:
    return "navobs_" + _canonical_sha256(
        {
            "source_binding": source_binding.model_dump(mode="json"),
            "entry": asdict(entry),
        }
    )


def _parsed_number_parent(number: str | None) -> str | None:
    if number is None or "." not in number:
        return None
    prefix = number.rsplit(".", 1)[0]
    return prefix


def _coverage_for_heading(
    parsed: ParsedDocument,
    heading_block_id: str | None,
    heading_path_counts: dict[tuple[str, ...], int],
) -> tuple[list[str], list[str], str]:
    if heading_block_id is None:
        return [], [], "unavailable"
    block = next((item for item in parsed.blocks if item.id == heading_block_id), None)
    if block is None:
        return [], [], "unavailable"
    path = tuple(block.section_path)
    if not path:
        return [block.id], [block.id], "heading_only"
    normalized_path = tuple(_normalize_label(part) for part in path)
    if heading_path_counts.get(normalized_path, 0) != 1:
        return [], [], "ambiguous"
    direct: list[str] = []
    descendants: list[str] = []
    for candidate in parsed.blocks:
        candidate_path = tuple(
            _normalize_label(part) for part in candidate.section_path
        )
        if candidate_path == normalized_path:
            direct.append(candidate.id)
            descendants.append(candidate.id)
        elif (
            len(candidate_path) > len(normalized_path)
            and candidate_path[: len(normalized_path)] == normalized_path
        ):
            descendants.append(candidate.id)
    if block.id not in direct:
        direct.append(block.id)
        descendants.append(block.id)
    return direct, descendants, "parsed_section_path"


def build_source_native_navigation_projection(
    *,
    source_binding: NavigationSourceBindingV1,
    parsed: ParsedDocument,
    page_count: int,
    outline_entries: tuple[PdfOutlineEntry, ...] | list[PdfOutlineEntry] | None,
    native_headings: tuple[NativeHeadingObservation, ...] = (),
    native_structure_sidecar_id: str | None = None,
) -> SourceNativeNavigationProjectionV1:
    """Build an immutable outline-first map from verified existing evidence."""
    if page_count < 1:
        raise ValueError("source page count must be positive")
    if parsed.document.document_id != source_binding.source.document_id:
        raise ValueError("parsed document does not match source binding")
    if parsed.document.content_hash != source_binding.source.source_sha256:
        raise ValueError("parsed source digest does not match source binding")
    if parsed.parsed_artifact_id != source_binding.source.parsed_artifact_id:
        raise ValueError("parsed artifact identity does not match source binding")
    if parsed.parse_config_hash != source_binding.source.parse_config_hash:
        raise ValueError("parse configuration does not match source binding")
    if native_headings and (
        source_binding.native_structure_sidecar_id is None
        or native_structure_sidecar_id != source_binding.native_structure_sidecar_id
    ):
        raise ValueError("native headings do not match the bound structure sidecar")
    if native_structure_sidecar_id is not None and (
        native_structure_sidecar_id != source_binding.native_structure_sidecar_id
    ):
        raise ValueError(
            "native structure sidecar identity does not match source binding"
        )

    headings = [
        block for block in parsed.blocks if block.content_type is ContentType.HEADING
    ]
    heading_by_id = {block.id: block for block in headings}
    path_counts: dict[tuple[str, ...], int] = defaultdict(int)
    for block in headings:
        if block.section_path:
            path_counts[
                tuple(_normalize_label(part) for part in block.section_path)
            ] += 1

    entries = tuple(outline_entries or ())
    observation_ids = [_observation_id(source_binding, item) for item in entries]
    section_ids = [
        _section_id(source_binding, origin="pdf_outline", observation_id=item_id)
        for item_id in observation_ids
    ]
    outline_obs: list[OutlineObservationV1] = []
    sections: list[NavigationSectionV1] = []
    represented: set[str] = set()
    unresolved = False
    parent_stack: list[tuple[int, int]] = []

    for index, entry in enumerate(entries):
        while parent_stack and parent_stack[-1][0] >= entry.level:
            parent_stack.pop()
        parent_index = parent_stack[-1][1] if parent_stack else None
        parent_observation_id = (
            observation_ids[parent_index] if parent_index is not None else None
        )
        parent_section_id = (
            section_ids[parent_index] if parent_index is not None else None
        )
        if parent_index is not None and entry.level > entries[parent_index].level + 1:
            parent_status: Literal["root", "resolved", "ambiguous", "unresolved"] = (
                "unresolved"
            )
            unresolved = True
        else:
            parent_status = "resolved" if parent_section_id else "root"
        parent_stack.append((entry.level, index))

        match_status, heading_id = _heading_matches(parsed, entry, page_count)
        public_match_status = (
            "page_only" if match_status == "unmatched" else match_status
        )
        destination_status: Literal["resolved", "missing", "invalid"]
        if match_status == "invalid_destination":
            destination_status = "invalid"
        elif entry.physical_page_number is None:
            destination_status = "missing"
        else:
            destination_status = "resolved"
        if heading_id is not None:
            represented.add(heading_id)
        outline_obs.append(
            OutlineObservationV1(
                observation_id=observation_ids[index],
                ordinal=entry.ordinal,
                level=entry.level,
                authored_label=entry.label,
                authored_original_label=entry.original_label,
                authored_marker=entry.marker,
                parent_observation_id=parent_observation_id,
                physical_page_number=(
                    entry.physical_page_number
                    if destination_status == "resolved"
                    else None
                ),
                destination_status=destination_status,
                destination_kind=entry.destination_kind,
                destination_x=entry.destination_x,
                destination_y=entry.destination_y,
                section_number=_number_and_title(entry.label)[0],
                heading_binding_status=public_match_status,
                heading_block_id=heading_id,
                section_id=section_ids[index],
            )
        )
        direct, descendants, coverage_status = _coverage_for_heading(
            parsed, heading_id, path_counts
        )
        sections.append(
            NavigationSectionV1(
                section_id=section_ids[index],
                label=entry.label,
                section_number=_number_and_title(entry.label)[0],
                origin="pdf_outline",
                source_observation_ids=[observation_ids[index]],
                parent_section_id=parent_section_id,
                parent_status=parent_status,
                child_section_ids=[],
                physical_page_number=(
                    entry.physical_page_number
                    if destination_status == "resolved"
                    else None
                ),
                printed_page_label=None,
                heading_block_id=heading_id,
                heading_binding_status=(
                    "unique_exact"
                    if match_status == "unique_exact"
                    else "ambiguous"
                    if match_status == "ambiguous_exact"
                    else "conflicting"
                    if match_status == "number_conflict"
                    else "unmatched"
                    if match_status in {"unmatched", "exact_other_page"}
                    else "not_applicable"
                ),
                direct_block_ids=direct,
                descendant_block_ids=descendants,
                coverage_status=coverage_status,
                conflict_observation_ids=(
                    [observation_ids[index]]
                    if match_status == "number_conflict"
                    else []
                ),
            )
        )
        unresolved = (
            unresolved
            or match_status not in {"unique_exact"}
            or (destination_status != "resolved")
        )

    # Preserve parsed numbered headings not represented by a unique authored
    # outline match. This is a local fallback, never a replacement for outline
    # observations.
    fallback_sections: list[NavigationSectionV1] = []
    sections_by_number: dict[str, list[str]] = defaultdict(list)
    for section in sections:
        if section.section_number:
            sections_by_number[section.section_number].append(section.section_id)
    for block in headings:
        if block.id in represented:
            continue
        number, title = _number_and_title(block.text)
        if number is None:
            continue
        section_id = _section_id(
            source_binding,
            origin="parsed_heading",
            block_id=block.id,
        )
        parent_number = _parsed_number_parent(number)
        parent_candidates = sections_by_number.get(parent_number or "", [])
        parent_id = parent_candidates[0] if len(parent_candidates) == 1 else None
        parent_status = (
            "root"
            if parent_number is None
            else "resolved"
            if len(parent_candidates) == 1
            else "ambiguous"
            if len(parent_candidates) > 1
            else "unresolved"
        )
        direct, descendants, coverage_status = _coverage_for_heading(
            parsed, block.id, path_counts
        )
        if parent_status in {"ambiguous", "unresolved"}:
            unresolved = True
        fallback_sections.append(
            NavigationSectionV1(
                section_id=section_id,
                label=title,
                section_number=number,
                origin="parsed_heading",
                source_observation_ids=[],
                parent_section_id=parent_id,
                parent_status=parent_status,
                child_section_ids=[],
                physical_page_number=block.page_number,
                printed_page_label=None,
                heading_block_id=block.id,
                heading_binding_status="unique_exact",
                direct_block_ids=direct,
                descendant_block_ids=descendants,
                coverage_status=coverage_status,
                conflict_observation_ids=[],
            )
        )
        sections_by_number[number].append(section_id)
        represented.add(block.id)

    # Existing ParsedDocument section paths provide a second local fallback
    # for headings that do not carry a recognized number.
    sections_by_path: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for section in sections:
        if section.heading_block_id:
            heading = heading_by_id.get(section.heading_block_id)
            if heading is not None and heading.section_path:
                sections_by_path[
                    tuple(_normalize_label(part) for part in heading.section_path)
                ].append(section.section_id)
    for section in fallback_sections:
        if section.heading_block_id:
            heading = heading_by_id.get(section.heading_block_id)
            if heading is not None and heading.section_path:
                sections_by_path[
                    tuple(_normalize_label(part) for part in heading.section_path)
                ].append(section.section_id)

    path_fallback_sections: list[NavigationSectionV1] = []
    for block in headings:
        if block.id in represented or not block.section_path:
            continue
        normalized_path = tuple(_normalize_label(part) for part in block.section_path)
        parent_path = normalized_path[:-1]
        parent_candidates = sections_by_path.get(parent_path, []) if parent_path else []
        parent_id = parent_candidates[0] if len(parent_candidates) == 1 else None
        parent_status = (
            "root"
            if not parent_path
            else "resolved"
            if len(parent_candidates) == 1
            else "ambiguous"
            if len(parent_candidates) > 1
            else "unresolved"
        )
        section_id = _section_id(
            source_binding,
            origin="parsed_heading",
            block_id=block.id,
        )
        direct, descendants, coverage_status = _coverage_for_heading(
            parsed, block.id, path_counts
        )
        path_fallback_sections.append(
            NavigationSectionV1(
                section_id=section_id,
                label=block.section_path[-1],
                section_number=None,
                origin="parsed_heading",
                source_observation_ids=[],
                parent_section_id=parent_id,
                parent_status=parent_status,
                child_section_ids=[],
                physical_page_number=block.page_number,
                printed_page_label=None,
                heading_block_id=block.id,
                heading_binding_status="unique_exact",
                direct_block_ids=direct,
                descendant_block_ids=descendants,
                coverage_status=coverage_status,
                conflict_observation_ids=[],
            )
        )
        sections_by_path[normalized_path].append(section_id)
        represented.add(block.id)
        if parent_status in {"ambiguous", "unresolved"}:
            unresolved = True

    sections.extend(fallback_sections)
    sections.extend(path_fallback_sections)

    # Native headings are an additional signal only when the caller has loaded
    # and validated the source-bound sidecar.
    native_sections: list[NavigationSectionV1] = []
    native_section_by_ref: dict[str, str] = {}
    for heading in native_headings:
        block = heading_by_id.get(heading.source_block_id or "")
        existing_sections = [
            section
            for section in sections
            if block and section.heading_block_id == block.id
        ]
        if len(existing_sections) == 1:
            existing = existing_sections[0]
            if heading.native_ref not in existing.source_observation_ids:
                updated = existing.model_copy(
                    update={
                        "source_observation_ids": [
                            *existing.source_observation_ids,
                            heading.native_ref,
                        ]
                    }
                )
                sections[sections.index(existing)] = updated
            native_section_by_ref[heading.native_ref] = existing.section_id
            continue

        section_id = _section_id(
            source_binding,
            origin="native_heading",
            block_id=block.id if block else None,
            native_ref=heading.native_ref,
        )
        number, title = _number_and_title(heading.text)
        direct, descendants, coverage_status = _coverage_for_heading(
            parsed, block.id if block else None, path_counts
        )
        if len(existing_sections) > 1:
            binding_status: Literal[
                "unique_exact",
                "ambiguous",
                "conflicting",
                "unmatched",
                "not_applicable",
            ] = "ambiguous"
            unresolved = True
        elif block is None:
            binding_status = "not_applicable"
            unresolved = True
        else:
            binding_status = "unique_exact"
            represented.add(block.id)
        native_section_by_ref[heading.native_ref] = section_id
        native_sections.append(
            NavigationSectionV1(
                section_id=section_id,
                label=title,
                section_number=number,
                origin="native_heading",
                source_observation_ids=[heading.native_ref],
                parent_section_id=None,
                parent_status="unresolved" if heading.native_parent_ref else "root",
                child_section_ids=[],
                physical_page_number=(
                    heading.physical_pages[0]
                    if len(heading.physical_pages) == 1
                    else None
                ),
                printed_page_label=None,
                heading_block_id=(
                    block.id
                    if block is not None and len(existing_sections) <= 1
                    else None
                ),
                heading_binding_status=binding_status,
                direct_block_ids=direct,
                descendant_block_ids=descendants,
                coverage_status=coverage_status,
                conflict_observation_ids=[],
            )
        )

    # Native heading ancestry is used only to fill otherwise unresolved parents.
    # Outline relationships remain authoritative when they already resolve.
    native_heading_by_ref = {item.native_ref: item for item in native_headings}
    for heading in native_headings:
        section_id = native_section_by_ref.get(heading.native_ref)
        section = next(
            (
                item
                for item in [*sections, *native_sections]
                if item.section_id == section_id
            ),
            None,
        )
        if section is None or section.parent_status in {"root", "resolved"}:
            continue
        parent_ref = (
            heading.ancestor_heading_refs[-1] if heading.ancestor_heading_refs else None
        )
        if parent_ref is None:
            if section.parent_status not in {"unresolved", "ambiguous"}:
                continue
            parent_status = "root"
            parent_id = None
        else:
            parent_heading = native_heading_by_ref.get(parent_ref)
            parent_id = native_section_by_ref.get(parent_ref)
            if parent_id is not None:
                parent_status = "resolved"
            elif parent_heading is None:
                parent_status = "unresolved"
            else:
                parent_status = "ambiguous"
        updated = section.model_copy(
            update={"parent_section_id": parent_id, "parent_status": parent_status}
        )
        if section in native_sections:
            native_sections[native_sections.index(section)] = updated
        else:
            sections[sections.index(section)] = updated
        if parent_status in {"ambiguous", "unresolved"}:
            unresolved = True

    sections.extend(native_sections)
    represented_ids = [block.id for block in headings if block.id in represented]
    omitted_ids = [block.id for block in headings if block.id not in represented]
    outline_unresolved = any(
        item.heading_binding_status != "unique_exact"
        or item.destination_status != "resolved"
        for item in outline_obs
    )
    if not sections:
        availability: Literal["complete", "partial", "unavailable"] = "unavailable"
    elif not omitted_ids and not unresolved and not outline_unresolved:
        availability = "complete"
    else:
        availability = "partial"

    # Fill child links after all section sources are collected. Relationships
    # with non-unique parent identities remain explicit and unassigned.
    by_id = {section.section_id: section for section in sections}
    for section in sections:
        if section.parent_section_id and section.parent_section_id in by_id:
            parent = by_id[section.parent_section_id]
            by_id[parent.section_id] = parent.model_copy(
                update={
                    "child_section_ids": [*parent.child_section_ids, section.section_id]
                }
            )
    sections = [by_id[section.section_id] for section in sections]
    limitations = [
        "Printed page labels are unavailable unless separately established by source evidence.",
        "Page destinations do not establish exact parsed block boundaries.",
        "Coverage describes existing parsed structural observations, not verified source completeness.",
    ]
    if outline_unresolved:
        limitations.append(
            "One or more authored outline observations are unmatched or unresolved."
        )
    if omitted_ids:
        limitations.append(
            "One or more parsed heading blocks are not represented in the projection."
        )
    if any(
        section.coverage_status in {"ambiguous", "unavailable"} for section in sections
    ):
        limitations.append("Some section block coverage is ambiguous or unavailable.")
    projection = SourceNativeNavigationProjectionV1.model_construct(
        schema_version=SOURCE_NATIVE_NAVIGATION_CONTRACT,
        projection_id="navproj_" + "0" * 64,
        implementation=SOURCE_NATIVE_NAVIGATION_IMPLEMENTATION,
        source_binding=source_binding,
        page_count=page_count,
        outline_status="present" if entries else "absent",
        availability=availability,
        completeness_basis="parsed_structural_observations",
        expected_heading_block_count=len(headings),
        represented_heading_block_ids=represented_ids,
        omitted_heading_block_ids=omitted_ids,
        outline_observations=outline_obs,
        sections=sections,
        limitations=limitations,
    )
    projection = projection.model_copy(
        update={"projection_id": source_native_navigation_identity(projection)}
    )
    return SourceNativeNavigationProjectionV1.model_validate(projection.model_dump())

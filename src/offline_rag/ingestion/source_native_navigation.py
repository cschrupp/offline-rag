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

SOURCE_NATIVE_NAVIGATION_CONTRACT = "source-native-navigation-projection-v2"
SOURCE_NATIVE_NAVIGATION_IMPLEMENTATION = "source-native-navigation-reconcile-3"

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


class NavigationSectionV2(StrictModel):
    """One authored or parsed heading with conservative relationships."""

    section_id: StrictStr = Field(pattern=r"^navsec_[a-f0-9]{64}$")
    label: StrictStr = Field(min_length=1)
    section_number: StrictStr | None
    origin: Literal["pdf_outline", "parsed_heading", "native_heading"]
    source_observation_ids: list[StrictStr]
    parent_section_id: StrictStr | None
    parent_status: Literal["root", "resolved", "ambiguous", "unresolved"]
    parent_basis: Literal[
        "root", "authored_outline", "section_number", "native_structure", "unresolved"
    ]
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
    observed_parsed_section_path: list[StrictStr] | None
    direct_block_ids: list[StrictStr]
    descendant_block_ids: list[StrictStr]
    direct_coverage_status: Literal["reconciled", "partial", "ambiguous", "unavailable"]
    descendant_coverage_status: Literal[
        "reconciled", "partial", "ambiguous", "unavailable"
    ]
    parser_path_conflict_block_ids: list[StrictStr]
    conflict_observation_ids: list[StrictStr]

    @model_validator(mode="after")
    def validate_parent_state(self) -> NavigationSectionV2:
        if self.parent_status in {"ambiguous", "unresolved"} and (
            self.parent_section_id is not None
        ):
            raise ValueError("unresolved section relationships cannot assert a parent")
        if self.parent_status == "resolved" and self.parent_section_id is None:
            raise ValueError("resolved section relationships require a parent")
        if self.parent_status == "root" and self.parent_section_id is not None:
            raise ValueError("root sections cannot name a parent")
        if self.parent_status in {"ambiguous", "unresolved"} and (
            self.parent_basis != "unresolved"
        ):
            raise ValueError("unresolved section relationships need unresolved basis")
        return self


class SourceNativeNavigationProjectionV2(StrictModel):
    """Versioned navigation result; does not alter parsed or indexed artifacts."""

    schema_version: Literal[SOURCE_NATIVE_NAVIGATION_CONTRACT]
    projection_id: StrictStr = Field(pattern=r"^navproj_[a-f0-9]{64}$")
    implementation: Literal[SOURCE_NATIVE_NAVIGATION_IMPLEMENTATION]
    source_binding: NavigationSourceBindingV1
    page_count: StrictInt = Field(ge=1)
    outline_status: Literal["present", "absent", "unavailable"]
    availability: Literal["available", "partial", "unavailable"]
    heading_observation_status: Literal["complete", "partial", "unavailable"]
    hierarchy_status: Literal["resolved", "partial", "unavailable"]
    block_coverage_status: Literal["established", "partial", "unavailable"]
    completeness_basis: Literal["bound_source_observations"]
    expected_heading_block_count: StrictInt = Field(ge=0)
    represented_heading_block_ids: list[StrictStr]
    omitted_heading_block_ids: list[StrictStr]
    outline_observations: list[OutlineObservationV1]
    sections: list[NavigationSectionV2]
    limitations: list[StrictStr]

    @model_validator(mode="after")
    def validate_projection(self) -> SourceNativeNavigationProjectionV2:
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
        if self.heading_observation_status == "complete" and (
            self.omitted_heading_block_ids
            or len(self.represented_heading_block_ids)
            != self.expected_heading_block_count
        ):
            raise ValueError(
                "complete heading observations cannot omit parsed headings"
            )
        if self.hierarchy_status == "resolved" and any(
            section.parent_status in {"ambiguous", "unresolved"}
            for section in self.sections
        ):
            raise ValueError("resolved hierarchy cannot contain unresolved parents")
        if self.block_coverage_status == "established" and any(
            section.direct_coverage_status != "reconciled"
            or section.descendant_coverage_status != "reconciled"
            for section in self.sections
        ):
            raise ValueError(
                "established block coverage cannot include incomplete sections"
            )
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
    projection: SourceNativeNavigationProjectionV2,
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


def _number_parent_candidates(number: str | None) -> tuple[str, ...]:
    """Return document-local parent-number forms compatible with a child."""
    if number is None or "." not in number:
        return ()
    parts = number.split(".")
    if len(parts) == 2 and parts[1] != "0":
        # Some manuals number the overview as 1.0 and its first-level sections
        # as 1.1, 1.2. Others use 1 as the parent of 1.1. Keep both forms and
        # let source-bound document evidence select one.
        return (parts[0], f"{parts[0]}.0")
    return (".".join(parts[:-1]),)


def _decimal_root_prefixes(
    parsed: ParsedDocument,
    entries: tuple[PdfOutlineEntry, ...],
) -> set[str]:
    """Identify decimal-root conventions from authored or ordered evidence."""
    prefixes: set[str] = set()
    stack: list[tuple[int, int]] = []
    for index, entry in enumerate(entries):
        while stack and stack[-1][0] >= entry.level:
            stack.pop()
        parent_index = stack[-1][1] if stack else None
        child_number = _number_and_title(entry.label)[0]
        parent_number = (
            _number_and_title(entries[parent_index].label)[0]
            if parent_index is not None
            else None
        )
        if (
            child_number is not None
            and len(child_number.split(".")) == 2
            and child_number.split(".")[1] != "0"
            and parent_number == f"{child_number.split('.')[0]}.0"
        ):
            prefixes.add(child_number.split(".")[0])
        stack.append((entry.level, index))

    if prefixes:
        return prefixes

    numbered_headings = [
        (_number_and_title(block.text)[0], block.order)
        for block in parsed.blocks
        if block.content_type is ContentType.HEADING
    ]
    numbers = {number for number, _ in numbered_headings if number is not None}
    decimal_roots = [
        number
        for number in numbers
        if number is not None
        and len(number.split(".")) == 2
        and number.split(".")[1] == "0"
    ]
    for decimal_root in decimal_roots:
        prefix = decimal_root.split(".")[0]
        if prefix in numbers:
            continue
        root_order = next(
            order for number, order in numbered_headings if number == decimal_root
        )
        has_later_sibling = any(
            number is not None
            and len(number.split(".")) == 2
            and number.split(".")[0] == prefix
            and number.split(".")[1] != "0"
            and order > root_order
            for number, order in numbered_headings
        )
        if has_later_sibling:
            prefixes.add(prefix)
    return prefixes


def _numbering_conflicts(parent_number: str | None, child_number: str | None) -> bool:
    """Return whether explicit numbering contradicts a proposed parent."""
    expected_parents = _number_parent_candidates(child_number)
    return (
        bool(expected_parents)
        and parent_number is not None
        and parent_number not in expected_parents
    )


def _trusted_parent_chain(
    section: NavigationSectionV2,
    sections_by_id: dict[str, NavigationSectionV2],
) -> list[str] | None:
    """Return an accepted ancestry chain, or ``None`` for unresolved links."""
    chain = [section.section_id]
    current = section
    while current.parent_status != "root":
        if current.parent_status != "resolved" or current.parent_section_id is None:
            return None
        parent = sections_by_id.get(current.parent_section_id)
        if parent is None:
            return None
        chain.append(parent.section_id)
        current = parent
    chain.reverse()
    return chain


def _parser_path_conflicts(
    path: list[str],
    expected_ancestry: list[str],
    sections_by_id: dict[str, NavigationSectionV2],
) -> bool:
    """Detect parser paths that name a known section outside accepted ancestry."""
    if not path:
        return False
    aliases: dict[str, set[str]] = defaultdict(set)
    for section in sections_by_id.values():
        aliases[_normalize_label(section.label)].add(section.section_id)
        if section.section_number:
            aliases[_normalize_label(f"{section.section_number} {section.label}")].add(
                section.section_id
            )
    for observed_label in path:
        matched = aliases.get(_normalize_label(observed_label), set())
        if matched and not matched.issubset(set(expected_ancestry)):
            return True
    return False


def _reconcile_block_coverage(
    parsed: ParsedDocument,
    sections: list[NavigationSectionV2],
    outline_observations: list[OutlineObservationV1],
    native_headings: tuple[NativeHeadingObservation, ...],
) -> list[NavigationSectionV2]:
    """Assign parsed blocks using bound heading boundaries, never parser paths."""
    sections_by_id = {section.section_id: section for section in sections}
    sections_by_heading: dict[str, list[NavigationSectionV2]] = defaultdict(list)
    for section in sections:
        if section.heading_block_id:
            sections_by_heading[section.heading_block_id].append(section)

    direct_ids: dict[str, list[str]] = {section.section_id: [] for section in sections}
    partial_sections: set[str] = set()
    ambiguous_sections: set[str] = set()
    page_only_barriers = sorted(
        {
            section.physical_page_number
            for section in sections
            if section.origin == "pdf_outline"
            and section.heading_block_id is None
            and section.physical_page_number is not None
        }
    )
    blocked_through_page = 0
    pending_barriers = iter(page_only_barriers)
    next_barrier = next(pending_barriers, None)
    active_section_id: str | None = None

    for block in sorted(parsed.blocks, key=lambda item: item.order):
        if block.page_number is not None:
            while next_barrier is not None and block.page_number >= next_barrier:
                if active_section_id is not None:
                    partial_sections.add(active_section_id)
                active_section_id = None
                blocked_through_page = max(blocked_through_page, next_barrier)
                next_barrier = next(pending_barriers, None)

        if block.content_type is ContentType.HEADING:
            matches = sections_by_heading.get(block.id, [])
            if len(matches) != 1:
                ambiguous_sections.update(section.section_id for section in matches)
                if active_section_id is not None:
                    partial_sections.add(active_section_id)
                active_section_id = None
                continue
            section = matches[0]
            if (
                block.page_number is not None
                and block.page_number <= blocked_through_page
            ):
                partial_sections.add(section.section_id)
                active_section_id = None
                continue
            direct_ids[section.section_id].append(block.id)
            active_section_id = section.section_id
            continue

        if active_section_id is None:
            continue
        if block.page_number is not None and block.page_number <= blocked_through_page:
            partial_sections.add(active_section_id)
            active_section_id = None
            continue
        direct_ids[active_section_id].append(block.id)

    # A known but unresolved outline child may belong to its authored parent;
    # preserve that uncertainty in descendant coverage without accepting the link.
    section_for_observation = {
        observation.observation_id: observation.section_id
        for observation in outline_observations
    }
    unresolved_parent_targets: set[str] = set()
    for observation in outline_observations:
        child = sections_by_id.get(observation.section_id)
        if child is None or child.parent_status not in {"ambiguous", "unresolved"}:
            continue
        if observation.parent_observation_id:
            parent_id = section_for_observation.get(observation.parent_observation_id)
            if parent_id is not None:
                unresolved_parent_targets.add(parent_id)

    aliases: dict[str, set[str]] = defaultdict(set)
    for section in sections:
        aliases[_normalize_label(section.label)].add(section.section_id)
        if section.section_number:
            aliases[_normalize_label(f"{section.section_number} {section.label}")].add(
                section.section_id
            )
    for section in sections:
        if section.parent_status not in {"ambiguous", "unresolved"}:
            continue
        for possible_parent in (section.observed_parsed_section_path or [])[:-1]:
            unresolved_parent_targets.update(
                aliases.get(_normalize_label(possible_parent), set())
            )

    section_by_native_ref = {
        reference: section.section_id
        for section in sections
        for reference in section.source_observation_ids
        if reference.startswith("#/")
    }
    for heading in native_headings:
        section_id = section_by_native_ref.get(heading.native_ref)
        section = sections_by_id.get(section_id or "")
        if (
            section is None
            or section.parent_status not in {"ambiguous", "unresolved"}
            or not heading.ancestor_heading_refs
        ):
            continue
        possible_parent_id = section_by_native_ref.get(
            heading.ancestor_heading_refs[-1]
        )
        if possible_parent_id is not None:
            unresolved_parent_targets.add(possible_parent_id)

    descendants: dict[str, list[str]] = {section.section_id: [] for section in sections}
    for section in sections:
        chain = _trusted_parent_chain(section, sections_by_id)
        if chain is None:
            chain = [section.section_id]
        for ancestor_id in chain:
            descendants[ancestor_id].extend(direct_ids[section.section_id])

    output: list[NavigationSectionV2] = []
    for section in sections:
        direct = direct_ids[section.section_id]
        heading_is_unique = (
            section.heading_block_id is not None
            and len(sections_by_heading.get(section.heading_block_id, [])) == 1
        )
        if section.heading_block_id is None:
            direct_status = "unavailable"
        elif not heading_is_unique or section.section_id in ambiguous_sections:
            direct_status = "ambiguous"
        elif not direct or section.section_id in partial_sections:
            direct_status = "partial"
        else:
            direct_status = "reconciled"

        child_sections = [
            candidate
            for candidate in sections
            if candidate.section_id != section.section_id
            and section.section_id
            in (_trusted_parent_chain(candidate, sections_by_id) or [])
        ]
        descendant_status: str
        if not descendants[section.section_id]:
            descendant_status = "unavailable"
        elif direct_status in {"ambiguous", "unavailable"} or (
            direct_status == "partial"
            or bool(section.conflict_observation_ids)
            or section.section_id in unresolved_parent_targets
            or any(
                candidate.section_id in partial_sections for candidate in child_sections
            )
        ):
            descendant_status = "partial"
        else:
            descendant_status = "reconciled"

        ancestry = _trusted_parent_chain(section, sections_by_id)
        conflicts: list[str] = []
        if ancestry is not None:
            block_by_id = {block.id: block for block in parsed.blocks}
            conflicts = [
                block_id
                for block_id in direct
                if block_by_id[block_id].section_path
                and _parser_path_conflicts(
                    block_by_id[block_id].section_path,
                    ancestry,
                    sections_by_id,
                )
            ]
        observed_path = None
        if section.heading_block_id:
            heading = next(
                (item for item in parsed.blocks if item.id == section.heading_block_id),
                None,
            )
            if heading is not None and heading.section_path:
                observed_path = list(heading.section_path)

        output.append(
            section.model_copy(
                update={
                    "observed_parsed_section_path": observed_path,
                    "direct_block_ids": direct,
                    "descendant_block_ids": descendants[section.section_id],
                    "direct_coverage_status": direct_status,
                    "descendant_coverage_status": descendant_status,
                    "parser_path_conflict_block_ids": conflicts,
                }
            )
        )

    return output


def build_source_native_navigation_projection(
    *,
    source_binding: NavigationSourceBindingV1,
    parsed: ParsedDocument,
    page_count: int,
    outline_entries: tuple[PdfOutlineEntry, ...] | list[PdfOutlineEntry] | None,
    native_headings: tuple[NativeHeadingObservation, ...] = (),
    native_structure_sidecar_id: str | None = None,
) -> SourceNativeNavigationProjectionV2:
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
    entries = tuple(outline_entries or ())
    decimal_root_prefixes = _decimal_root_prefixes(parsed, entries)
    observation_ids = [_observation_id(source_binding, item) for item in entries]
    section_ids = [
        _section_id(source_binding, origin="pdf_outline", observation_id=item_id)
        for item_id in observation_ids
    ]
    outline_obs: list[OutlineObservationV1] = []
    sections: list[NavigationSectionV2] = []
    represented: set[str] = set()
    unresolved = False
    parent_stack: list[tuple[int, int]] = []
    sections_by_number: dict[str, list[str]] = defaultdict(list)

    for index, entry in enumerate(entries):
        while parent_stack and parent_stack[-1][0] >= entry.level:
            parent_stack.pop()
        parent_index = parent_stack[-1][1] if parent_stack else None
        parent_observation_id = (
            observation_ids[parent_index] if parent_index is not None else None
        )
        section_number = _number_and_title(entry.label)[0]
        parent_section_id: str | None = None
        parent_status: Literal["root", "resolved", "ambiguous", "unresolved"]
        parent_basis: Literal[
            "root",
            "authored_outline",
            "section_number",
            "native_structure",
            "unresolved",
        ]
        conflict_ids: list[str] = []
        expected_parent_numbers = _number_parent_candidates(section_number)
        if parent_index is not None:
            authored_parent = sections[parent_index]
            skips_outline_level = entry.level > entries[parent_index].level + 1
            number_conflict = _numbering_conflicts(
                authored_parent.section_number, section_number
            )
            parent_is_trusted = authored_parent.parent_status in {"root", "resolved"}
            if skips_outline_level or number_conflict or not parent_is_trusted:
                parent_status = "unresolved"
                parent_basis = "unresolved"
                conflict_ids = [observation_ids[index]]
                unresolved = True
            else:
                parent_status = "resolved"
                parent_basis = "authored_outline"
                parent_section_id = authored_parent.section_id
        elif (
            section_number is not None
            and len(section_number.split(".")) == 2
            and section_number.split(".")[1] == "0"
            and section_number.split(".")[0] in decimal_root_prefixes
        ):
            # A source-supported decimal-root convention makes 1.0 a root,
            # rather than silently rewriting it to the integer label 1.
            parent_status = "root"
            parent_basis = "root"
        elif expected_parent_numbers:
            candidates = [
                section_id
                for expected_parent_number in expected_parent_numbers
                for section_id in sections_by_number.get(expected_parent_number, [])
                if next(
                    section for section in sections if section.section_id == section_id
                ).parent_status
                in {"root", "resolved"}
            ]
            if len(candidates) == 1:
                parent_status = "resolved"
                parent_basis = "section_number"
                parent_section_id = candidates[0]
            else:
                parent_status = "ambiguous" if len(candidates) > 1 else "unresolved"
                parent_basis = "unresolved"
                conflict_ids = [observation_ids[index]]
                unresolved = True
        else:
            parent_status = "root"
            parent_basis = "root"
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
        sections.append(
            NavigationSectionV2(
                section_id=section_ids[index],
                label=entry.label,
                section_number=_number_and_title(entry.label)[0],
                origin="pdf_outline",
                source_observation_ids=[observation_ids[index]],
                parent_section_id=parent_section_id,
                parent_status=parent_status,
                parent_basis=parent_basis,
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
                observed_parsed_section_path=None,
                direct_block_ids=[],
                descendant_block_ids=[],
                direct_coverage_status="unavailable",
                descendant_coverage_status="unavailable",
                parser_path_conflict_block_ids=[],
                conflict_observation_ids=(
                    conflict_ids
                    if conflict_ids
                    else [observation_ids[index]]
                    if match_status == "number_conflict"
                    else []
                ),
            )
        )
        if section_number:
            sections_by_number[section_number].append(section_ids[index])
        unresolved = (
            unresolved
            or match_status not in {"unique_exact"}
            or (destination_status != "resolved")
        )

    # Preserve parsed numbered headings not represented by a unique authored
    # outline match. This is a local fallback, never a replacement for outline
    # observations.
    fallback_sections: list[NavigationSectionV2] = []
    block_order = {block.id: block.order for block in parsed.blocks}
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
        parent_numbers = _number_parent_candidates(number)
        decimal_root = (
            len(number.split(".")) == 2
            and number.split(".")[1] == "0"
            and number.split(".")[0] in decimal_root_prefixes
        )
        available_parent_sections = [*sections, *fallback_sections]
        parent_candidates = (
            [
                candidate
                for candidate in available_parent_sections
                if candidate.section_number in parent_numbers
                and candidate.parent_status in {"root", "resolved"}
                and (
                    (
                        candidate.heading_block_id is not None
                        and block_order.get(candidate.heading_block_id, -1)
                        < block.order
                    )
                    or (
                        candidate.heading_block_id is None
                        and candidate.physical_page_number is not None
                        and block.page_number is not None
                        and candidate.physical_page_number < block.page_number
                    )
                )
            ]
            if parent_numbers and not decimal_root
            else []
        )
        parent_candidate_ids = {candidate.section_id for candidate in parent_candidates}
        parent_id = (
            next(iter(parent_candidate_ids)) if len(parent_candidate_ids) == 1 else None
        )
        parent_status: Literal["root", "resolved", "ambiguous", "unresolved"]
        parent_basis: Literal[
            "root",
            "authored_outline",
            "section_number",
            "native_structure",
            "unresolved",
        ]
        if not parent_numbers or decimal_root:
            parent_status = "root"
            parent_basis = "root"
        elif len(parent_candidate_ids) == 1:
            parent_status = "resolved"
            parent_basis = "section_number"
        elif len(parent_candidate_ids) > 1:
            parent_status = "ambiguous"
            parent_basis = "unresolved"
        else:
            parent_status = "unresolved"
            parent_basis = "unresolved"
        if parent_status in {"ambiguous", "unresolved"}:
            unresolved = True
        fallback_sections.append(
            NavigationSectionV2(
                section_id=section_id,
                label=title,
                section_number=number,
                origin="parsed_heading",
                source_observation_ids=[],
                parent_section_id=parent_id,
                parent_status=parent_status,
                parent_basis=parent_basis,
                child_section_ids=[],
                physical_page_number=block.page_number,
                printed_page_label=None,
                heading_block_id=block.id,
                heading_binding_status="unique_exact",
                observed_parsed_section_path=(
                    list(block.section_path) if block.section_path else None
                ),
                direct_block_ids=[],
                descendant_block_ids=[],
                direct_coverage_status="unavailable",
                descendant_coverage_status="unavailable",
                parser_path_conflict_block_ids=[],
                conflict_observation_ids=[],
            )
        )
        sections_by_number[number].append(section_id)
        represented.add(block.id)

    # Parsed paths are retained on heading observations but never establish
    # hierarchy. Numbering, authored outline links, or bound native ancestry do.
    path_fallback_sections: list[NavigationSectionV2] = []
    for block in headings:
        if block.id in represented or not block.section_path:
            continue
        parent_status = "unresolved"
        section_id = _section_id(
            source_binding,
            origin="parsed_heading",
            block_id=block.id,
        )
        path_fallback_sections.append(
            NavigationSectionV2(
                section_id=section_id,
                label=block.section_path[-1],
                section_number=None,
                origin="parsed_heading",
                source_observation_ids=[],
                parent_section_id=None,
                parent_status=parent_status,
                parent_basis="unresolved",
                child_section_ids=[],
                physical_page_number=block.page_number,
                printed_page_label=None,
                heading_block_id=block.id,
                heading_binding_status="unique_exact",
                observed_parsed_section_path=list(block.section_path),
                direct_block_ids=[],
                descendant_block_ids=[],
                direct_coverage_status="unavailable",
                descendant_coverage_status="unavailable",
                parser_path_conflict_block_ids=[],
                conflict_observation_ids=[],
            )
        )
        represented.add(block.id)
        if parent_status in {"ambiguous", "unresolved"}:
            unresolved = True

    sections.extend(fallback_sections)
    sections.extend(path_fallback_sections)

    # Native headings are an additional signal only when the caller has loaded
    # and validated the source-bound sidecar.
    native_sections: list[NavigationSectionV2] = []
    native_section_by_ref: dict[str, str] = {}
    for heading in native_headings:
        block = heading_by_id.get(heading.source_block_id or "")
        matching_sections = [
            section
            for section in [*sections, *fallback_sections]
            if block is not None and section.heading_block_id == block.id
        ]
        if len(matching_sections) != 1:
            continue
        section = matching_sections[0]
        source_observation_ids = list(section.source_observation_ids)
        if heading.native_ref not in source_observation_ids:
            source_observation_ids.append(heading.native_ref)
        conflict_ids = list(section.conflict_observation_ids)
        block = heading_by_id[block.id]
        if _normalize_label(heading.text) != _normalize_label(block.text):
            conflict_ids.append(heading.native_ref)
        updated = section.model_copy(
            update={
                "source_observation_ids": source_observation_ids,
                "conflict_observation_ids": conflict_ids,
            }
        )
        if section in sections:
            sections[sections.index(section)] = updated
        else:
            fallback_sections[fallback_sections.index(section)] = updated
        native_section_by_ref[heading.native_ref] = section.section_id

    for heading in native_headings:
        if heading.native_ref in native_section_by_ref:
            continue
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
        decimal_root = (
            number is not None
            and len(number.split(".")) == 2
            and number.split(".")[1] == "0"
            and number.split(".")[0] in decimal_root_prefixes
        )
        numbered_parent_missing = bool(_number_parent_candidates(number)) and not (
            decimal_root
        )
        parent_unresolved = (
            bool(heading.ancestor_heading_refs) or numbered_parent_missing
        )
        native_section_by_ref[heading.native_ref] = section_id
        native_sections.append(
            NavigationSectionV2(
                section_id=section_id,
                label=title,
                section_number=number,
                origin="native_heading",
                source_observation_ids=[heading.native_ref],
                parent_section_id=None,
                parent_status="unresolved" if parent_unresolved else "root",
                parent_basis="unresolved" if parent_unresolved else "root",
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
                observed_parsed_section_path=(
                    list(block.section_path)
                    if block is not None and block.section_path
                    else None
                ),
                direct_block_ids=[],
                descendant_block_ids=[],
                direct_coverage_status="unavailable",
                descendant_coverage_status="unavailable",
                parser_path_conflict_block_ids=[],
                conflict_observation_ids=[],
            )
        )

    # Native ancestry may fill a relationship that stronger source evidence did
    # not establish. Missing or flat native ancestry is not affirmative evidence
    # against an authored or numbering-derived relationship.
    native_heading_by_ref = {item.native_ref: item for item in native_headings}
    section_id_by_observation = {
        item.observation_id: item.section_id for item in outline_obs
    }
    outline_observation_by_section = {item.section_id: item for item in outline_obs}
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
        if section is None:
            continue
        parent_ref = (
            heading.ancestor_heading_refs[-1] if heading.ancestor_heading_refs else None
        )
        parent_id = native_section_by_ref.get(parent_ref) if parent_ref else None
        parent_heading = native_heading_by_ref.get(parent_ref) if parent_ref else None
        outline_observation = outline_observation_by_section.get(section.section_id)
        authored_parent_id = (
            section_id_by_observation.get(outline_observation.parent_observation_id)
            if outline_observation is not None
            and outline_observation.parent_observation_id is not None
            else None
        )
        outline_root_observed = (
            outline_observation is not None
            and outline_observation.parent_observation_id is None
        )
        conflict_ids = list(section.conflict_observation_ids)
        stronger_parent_established = section.parent_status in {
            "root",
            "resolved",
        } and (section.parent_basis in {"authored_outline", "section_number", "root"})
        if parent_ref is None:
            native_root_resolves_parser_path = (
                heading.level == 1
                and section.origin == "parsed_heading"
                and section.parent_status == "unresolved"
                and section.parent_basis == "unresolved"
                and not _number_parent_candidates(section.section_number)
            )
            if stronger_parent_established or section.parent_status == "ambiguous":
                continue
            if (
                section.parent_status == "unresolved"
                and not native_root_resolves_parser_path
            ):
                continue
            parent_status = "root"
            parent_basis = "native_structure"
            parent_id = None
        elif parent_heading is None or parent_id is None:
            if stronger_parent_established:
                continue
            parent_status = "unresolved"
            parent_basis = "unresolved"
            parent_id = None
            conflict_ids.append(heading.native_ref)
        elif parent_id is not None:
            parent_section = next(
                item
                for item in [*sections, *native_sections]
                if item.section_id == parent_id
            )
            number_conflict = _numbering_conflicts(
                parent_section.section_number, section.section_number
            )
            accepted_parent_conflict = stronger_parent_established and (
                (section.parent_status == "root" and parent_id is not None)
                or (
                    section.parent_section_id is not None
                    and section.parent_section_id != parent_id
                )
            )
            outline_conflict = outline_observation is not None and (
                (outline_root_observed and parent_id is not None)
                or (authored_parent_id is not None and authored_parent_id != parent_id)
            )
            if accepted_parent_conflict or outline_conflict:
                conflict_ids.append(heading.native_ref)
                if outline_observation is not None:
                    conflict_ids.append(outline_observation.observation_id)
                conflicted = section.model_copy(
                    update={"conflict_observation_ids": conflict_ids}
                )
                if section in native_sections:
                    native_sections[native_sections.index(section)] = conflicted
                else:
                    sections[sections.index(section)] = conflicted
                if parent_id is not None and parent_id in {
                    item.section_id for item in [*sections, *native_sections]
                }:
                    possible_parent = next(
                        item
                        for item in [*sections, *native_sections]
                        if item.section_id == parent_id
                    )
                    possible_parent_with_conflict = possible_parent.model_copy(
                        update={
                            "conflict_observation_ids": [
                                *possible_parent.conflict_observation_ids,
                                heading.native_ref,
                            ]
                        }
                    )
                    if possible_parent in native_sections:
                        native_sections[native_sections.index(possible_parent)] = (
                            possible_parent_with_conflict
                        )
                    else:
                        sections[sections.index(possible_parent)] = (
                            possible_parent_with_conflict
                        )
                unresolved = True
                continue
            if stronger_parent_established and section.parent_section_id == parent_id:
                continue
            if number_conflict:
                parent_status = "unresolved"
                parent_basis = "unresolved"
                parent_id = None
                conflict_ids.append(heading.native_ref)
                if outline_observation is not None:
                    conflict_ids.append(outline_observation.observation_id)
            else:
                parent_status = "resolved"
                parent_basis = "native_structure"
        else:
            numbering_expects_parent = bool(
                _number_parent_candidates(section.section_number)
            )
            if (
                outline_observation is not None and authored_parent_id is not None
            ) or numbering_expects_parent:
                parent_status = "unresolved"
                parent_basis = "unresolved"
                conflict_ids.append(heading.native_ref)
                if outline_observation is not None:
                    conflict_ids.append(outline_observation.observation_id)
            else:
                parent_status = "root"
                parent_basis = "native_structure"
        updated = section.model_copy(
            update={
                "parent_section_id": parent_id,
                "parent_status": parent_status,
                "parent_basis": parent_basis,
                "conflict_observation_ids": conflict_ids,
            }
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
    sections = _reconcile_block_coverage(parsed, sections, outline_obs, native_headings)
    outline_unresolved = any(
        item.heading_binding_status != "unique_exact"
        or item.destination_status != "resolved"
        for item in outline_obs
    )
    any_navigable_location = any(
        section.physical_page_number is not None or section.heading_block_id is not None
        for section in sections
    )
    if not any_navigable_location:
        availability: Literal["available", "partial", "unavailable"] = "unavailable"
    elif omitted_ids or unresolved or outline_unresolved:
        availability = "partial"
    else:
        availability = "available"
    heading_observation_status: Literal["complete", "partial", "unavailable"] = (
        "unavailable" if not headings else "complete" if not omitted_ids else "partial"
    )
    hierarchy_status: Literal["resolved", "partial", "unavailable"] = (
        "unavailable"
        if not sections
        else "partial"
        if any(
            section.parent_status in {"ambiguous", "unresolved"}
            or section.conflict_observation_ids
            for section in sections
        )
        else "resolved"
    )
    if not sections or all(
        section.direct_coverage_status == "unavailable"
        and section.descendant_coverage_status == "unavailable"
        for section in sections
    ):
        block_coverage_status: Literal["established", "partial", "unavailable"] = (
            "unavailable"
        )
    elif all(
        section.direct_coverage_status == "reconciled"
        and section.descendant_coverage_status == "reconciled"
        for section in sections
    ):
        block_coverage_status = "established"
    else:
        block_coverage_status = "partial"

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
        "Navigation and block coverage describe bound source observations, not verified completeness of the original document structure.",
        "ParsedDocument section paths are preserved as observations and are not used to establish accepted hierarchy or block membership.",
    ]
    if outline_unresolved:
        limitations.append(
            "One or more authored outline observations are unmatched or unresolved."
        )
    if omitted_ids:
        limitations.append(
            "One or more parsed heading blocks are not represented in the projection."
        )
    if block_coverage_status != "established":
        limitations.append("Some section block coverage is ambiguous or unavailable.")
    projection = SourceNativeNavigationProjectionV2.model_construct(
        schema_version=SOURCE_NATIVE_NAVIGATION_CONTRACT,
        projection_id="navproj_" + "0" * 64,
        implementation=SOURCE_NATIVE_NAVIGATION_IMPLEMENTATION,
        source_binding=source_binding,
        page_count=page_count,
        outline_status="present" if entries else "absent",
        availability=availability,
        heading_observation_status=heading_observation_status,
        hierarchy_status=hierarchy_status,
        block_coverage_status=block_coverage_status,
        completeness_basis="bound_source_observations",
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
    return SourceNativeNavigationProjectionV2.model_validate(projection.model_dump())

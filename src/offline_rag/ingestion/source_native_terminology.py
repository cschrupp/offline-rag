"""Versioned read-only terminology projections from existing source evidence."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from typing import Literal

from pydantic import Field, StrictInt, StrictStr, model_validator

from offline_rag.domain.blocks import ParsedDocument
from offline_rag.ingestion.semantic_profile_discovery import (
    EvidenceLocatorV1,
    Sha256,
    StrictModel,
)
from offline_rag.ingestion.semantic_source_analysis import (
    MnemonicDictionaryCandidate,
    NativeCellEvidenceLocator,
    NativeDocumentAnalysis,
    extract_explicit_abbreviation_candidates,
    extract_mnemonic_dictionary_candidates,
)
from offline_rag.ingestion.source_native_navigation import (
    NavigationSourceBindingV1,
    SourceNativeNavigationProjectionV2,
)

SOURCE_NATIVE_TERMINOLOGY_V1_CONTRACT = "source-native-terminology-projection-v1"
SOURCE_NATIVE_TERMINOLOGY_CONTRACT = "source-native-terminology-projection-v2"


class NativeCellEvidenceLocatorV1(StrictModel):
    """Native grid coordinates bound to a sidecar, with parsed spans separate."""

    native_structure_sidecar_id: StrictStr = Field(pattern=r"^docstruct_[a-f0-9]{64}$")
    table_ref: StrictStr = Field(min_length=1)
    cell_ref: StrictStr = Field(min_length=1)
    row_start: StrictInt | None = Field(default=None, ge=0)
    row_end: StrictInt | None = Field(default=None, ge=1)
    column_start: StrictInt | None = Field(default=None, ge=0)
    column_end: StrictInt | None = Field(default=None, ge=1)
    row_span: StrictInt | None = Field(default=None, ge=1)
    column_span: StrictInt | None = Field(default=None, ge=1)
    native_text: StrictStr
    physical_pages: list[StrictInt]
    bbox: dict[str, object] | None
    source_block_id: StrictStr | None
    block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    literal_span_status: Literal["exact", "ambiguous", "unmapped"]
    literal_span_locators: list[EvidenceLocatorV1]
    cell_position_status: Literal["available", "unavailable", "invalid"]
    cell_position_issue: StrictStr | None

    @model_validator(mode="after")
    def validate_coordinates(self) -> NativeCellEvidenceLocatorV1:
        if (self.row_start is None) != (self.row_end is None):
            raise ValueError("native cell row coordinates must be paired")
        if (self.column_start is None) != (self.column_end is None):
            raise ValueError("native cell column coordinates must be paired")
        if self.row_start is not None and self.row_end is not None:
            if self.row_end <= self.row_start:
                raise ValueError("native cell row end must follow its start")
            if (
                self.row_span is not None
                and self.row_span != self.row_end - self.row_start
            ):
                raise ValueError("native cell row span must match its coordinates")
        if self.column_start is not None and self.column_end is not None:
            if self.column_end <= self.column_start:
                raise ValueError("native cell column end must follow its start")
            if (
                self.column_span is not None
                and self.column_span != self.column_end - self.column_start
            ):
                raise ValueError("native cell column span must match its coordinates")
        has_position = self.row_start is not None and self.column_start is not None
        if self.cell_position_status == "available" and not has_position:
            raise ValueError(
                "available native cell positions require row and column coordinates"
            )
        if self.cell_position_status == "invalid":
            if has_position or not self.cell_position_issue:
                raise ValueError(
                    "invalid cell positions require an issue and no usable coordinates"
                )
        elif self.cell_position_issue is not None:
            raise ValueError(
                "valid or unavailable positions cannot carry an invalidity issue"
            )
        return self


class SourceDictionaryRecordV1(StrictModel):
    """One native-grid dictionary candidate; not an independently reviewed fact."""

    record_id: StrictStr = Field(pattern=r"^termrec_[a-f0-9]{64}$")
    dictionary_kind: Literal[
        "acronym_dictionary",
        "mnemonic_dictionary",
        "curve_dictionary",
        "identifier_dictionary",
    ]
    navigation_projection_id: StrictStr | None
    section_scope_status: Literal["inherited", "ambiguous", "unavailable"]
    inherited_section_ids: list[StrictStr]
    table_ref: StrictStr = Field(min_length=1)
    native_structure_sidecar_id: StrictStr = Field(pattern=r"^docstruct_[a-f0-9]{64}$")
    row_index: StrictInt | None = Field(default=None, ge=0)
    physical_pages: list[StrictInt]
    parsed_section_path: list[StrictStr] | None
    section_heading_evidence: list[dict[str, object]]
    identifier_header: StrictStr | None
    description_header: StrictStr | None
    mode_header: StrictStr | None
    observed_identifier: StrictStr | None
    source_description: StrictStr | None
    explicit_row_mode: StrictStr | None
    applicability_status: Literal["explicit", "unknown", "ambiguous"]
    support_state: Literal["parser_observed_candidate", "unresolved"]
    table_block_binding_status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    cell_association_status: Literal["available", "unavailable", "ambiguous"]
    flattened_text_correspondence: Literal["exact", "ambiguous", "unmapped"]
    cell_locators: dict[str, NativeCellEvidenceLocatorV1]
    continuation_candidates: list[dict[str, object]]
    unresolved_reason: StrictStr | None

    @model_validator(mode="after")
    def validate_support_state(self) -> SourceDictionaryRecordV1:
        if (
            self.section_scope_status == "inherited"
            and len(self.inherited_section_ids) != 1
        ):
            raise ValueError("inherited section scope requires one reconciled section")
        if (
            self.section_scope_status == "ambiguous"
            and not self.inherited_section_ids
            and self.table_block_binding_status != "ambiguous"
        ):
            raise ValueError("ambiguous section scope requires candidate sections")
        if self.section_scope_status == "unavailable" and self.inherited_section_ids:
            raise ValueError("unavailable section scope cannot name sections")
        if (
            self.navigation_projection_id is None
            and self.section_scope_status != "unavailable"
        ):
            raise ValueError(
                "section scope requires its navigation projection identity"
            )
        if self.support_state == "parser_observed_candidate":
            if (
                self.row_index is None
                or not self.observed_identifier
                or not self.observed_identifier.strip()
                or not self.source_description
                or not self.source_description.strip()
                or not {"identifier", "description"}.issubset(self.cell_locators)
                or self.cell_association_status != "available"
                or self.unresolved_reason is not None
            ):
                raise ValueError(
                    "dictionary candidates require complete native row evidence"
                )
        elif self.unresolved_reason is None or not self.unresolved_reason.strip():
            raise ValueError("unresolved dictionary records require an explicit reason")
        if self.applicability_status == "explicit" and (
            not self.explicit_row_mode or not self.explicit_row_mode.strip()
        ):
            raise ValueError("explicit applicability requires a nonempty source mode")
        return self


class ReviewedTableContinuationV1(StrictModel):
    """Source-bound evidence that two native tables form one logical list."""

    review_record_sha256: Sha256
    source_sha256: Sha256
    native_structure_sidecar_id: StrictStr = Field(pattern=r"^docstruct_[a-f0-9]{64}$")
    earlier_table_ref: StrictStr = Field(min_length=1)
    later_table_ref: StrictStr = Field(min_length=1)
    earlier_physical_pages: list[StrictInt] = Field(min_length=1)
    later_physical_pages: list[StrictInt] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_reviewed_tables(self) -> ReviewedTableContinuationV1:
        if self.earlier_table_ref == self.later_table_ref:
            raise ValueError("a table cannot continue itself")
        for pages in (self.earlier_physical_pages, self.later_physical_pages):
            if any(page < 1 for page in pages) or pages != sorted(set(pages)):
                raise ValueError("reviewed table pages must be unique and ordered")
        return self


class LogicalDictionaryContinuationV2(StrictModel):
    """Reviewed relation between distinct, source-bound physical tables."""

    continuation_id: StrictStr = Field(pattern=r"^logicalcont_[a-f0-9]{64}$")
    review_record_sha256: Sha256
    source_sha256: Sha256
    native_structure_sidecar_id: StrictStr = Field(pattern=r"^docstruct_[a-f0-9]{64}$")
    earlier_table_ref: StrictStr = Field(min_length=1)
    later_table_ref: StrictStr = Field(min_length=1)
    earlier_physical_pages: list[StrictInt] = Field(min_length=1)
    later_physical_pages: list[StrictInt] = Field(min_length=1)
    status: Literal["source_confirmed"]

    @model_validator(mode="after")
    def validate_identity(self) -> LogicalDictionaryContinuationV2:
        if self.earlier_table_ref == self.later_table_ref:
            raise ValueError("a table cannot continue itself")
        for pages in (self.earlier_physical_pages, self.later_physical_pages):
            if any(page < 1 for page in pages) or pages != sorted(set(pages)):
                raise ValueError(
                    "logical continuation pages must be unique and ordered"
                )
        expected = "logicalcont_" + _canonical_sha256(
            self.model_dump(mode="json", exclude={"continuation_id"})
        )
        if self.continuation_id != expected:
            raise ValueError("logical continuation identity is invalid")
        return self


class ExplicitAbbreviationCandidateV1(StrictModel):
    """Occurrence-level abbreviation candidate derived from parsed source text."""

    occurrence_id: StrictStr = Field(pattern=r"^termocc_[a-f0-9]{64}$")
    observed_spelling: StrictStr = Field(min_length=1)
    normalized_lookup_label: StrictStr = Field(min_length=1)
    candidate_expansion: StrictStr = Field(min_length=1)
    occurrence_locator: EvidenceLocatorV1
    expansion_locator: EvidenceLocatorV1
    contextual_section_path: list[StrictStr]
    derivation: Literal["schwartz_hearst_candidate"]
    support_state: Literal["candidate_not_reviewed"]


class SourceNativeTerminologyProjectionV1(StrictModel):
    """Source-bound inspection output, not a persisted semantic profile."""

    schema_version: Literal[SOURCE_NATIVE_TERMINOLOGY_V1_CONTRACT]
    projection_id: StrictStr = Field(pattern=r"^termproj_[a-f0-9]{64}$")
    source_binding: NavigationSourceBindingV1
    native_structure_status: Literal["available", "unavailable", "invalid"]
    native_structure_sidecar_id: StrictStr | None
    native_structure_sidecar_sha256: Sha256 | None
    dictionary_detection_status: Literal[
        "candidate_header_scan_complete", "native_structure_unavailable"
    ]
    native_table_count_inspected: StrictInt = Field(ge=0)
    dictionary_candidate_count: StrictInt = Field(ge=0)
    dictionary_unresolved_count: StrictInt = Field(ge=0)
    dictionary_records: list[SourceDictionaryRecordV1]
    parsed_blocks_scanned_for_abbreviations: StrictInt = Field(ge=0)
    abbreviation_candidates: list[ExplicitAbbreviationCandidateV1]
    limitations: list[StrictStr]

    @model_validator(mode="after")
    def validate_native_bindings(self) -> SourceNativeTerminologyProjectionV1:
        if (self.native_structure_sidecar_id is None) != (
            self.native_structure_sidecar_sha256 is None
        ):
            raise ValueError("native sidecar identity and digest must be paired")
        if self.native_structure_status == "available" and (
            self.native_structure_sidecar_id is None
        ):
            raise ValueError("available native structure requires a sidecar binding")
        if self.native_structure_status == "unavailable" and (
            self.native_structure_sidecar_id is not None
        ):
            raise ValueError(
                "unavailable native structure cannot carry a sidecar binding"
            )
        record_ids = [record.record_id for record in self.dictionary_records]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("dictionary record identities must be unique")
        for record in self.dictionary_records:
            if record.native_structure_sidecar_id != self.native_structure_sidecar_id:
                raise ValueError(
                    "dictionary row uses a different native structure sidecar"
                )
            for locator in record.cell_locators.values():
                if (
                    locator.native_structure_sidecar_id
                    != record.native_structure_sidecar_id
                ):
                    raise ValueError(
                        "dictionary cell uses a different native structure sidecar"
                    )
        expected = source_native_terminology_identity(self)
        if self.projection_id != expected:
            raise ValueError("terminology projection identity is invalid")
        return self


class SourceNativeTerminologyProjectionV2(SourceNativeTerminologyProjectionV1):
    """Terminology projection with independently reviewed table relations."""

    schema_version: Literal[SOURCE_NATIVE_TERMINOLOGY_CONTRACT]
    logical_dictionary_continuations: list[LogicalDictionaryContinuationV2]

    @model_validator(mode="after")
    def validate_logical_continuations(self) -> SourceNativeTerminologyProjectionV2:
        continuation_ids = [
            item.continuation_id for item in self.logical_dictionary_continuations
        ]
        if len(continuation_ids) != len(set(continuation_ids)):
            raise ValueError("logical continuation identities must be unique")
        pairs = [
            frozenset((item.earlier_table_ref, item.later_table_ref))
            for item in self.logical_dictionary_continuations
        ]
        if len(pairs) != len(set(pairs)):
            raise ValueError("logical table pairs must be unique")
        for item in self.logical_dictionary_continuations:
            if item.source_sha256 != self.source_binding.source.source_sha256:
                raise ValueError("logical continuation belongs to another source")
            if item.native_structure_sidecar_id != self.native_structure_sidecar_id:
                raise ValueError("logical continuation uses another sidecar")
        return self


class SourceNativeInspectionV1(StrictModel):
    """Combined read-only navigation and terminology product for Sources."""

    schema_version: Literal["source-native-inspection-v1"]
    inspection_id: StrictStr = Field(pattern=r"^srcinspect_[a-f0-9]{64}$")
    navigation: SourceNativeNavigationProjectionV2
    terminology: SourceNativeTerminologyProjectionV1

    @model_validator(mode="after")
    def validate_inspection(self) -> SourceNativeInspectionV1:
        if self.navigation.source_binding != self.terminology.source_binding:
            raise ValueError("source inspection products must use one source binding")
        navigation_sections = {
            section.section_id for section in self.navigation.sections
        }
        for record in self.terminology.dictionary_records:
            if record.navigation_projection_id != self.navigation.projection_id:
                raise ValueError(
                    "dictionary scope must use the composed navigation projection"
                )
            if any(
                section_id not in navigation_sections
                for section_id in record.inherited_section_ids
            ):
                raise ValueError(
                    "dictionary scope references an unknown navigation section"
                )
        expected = source_native_inspection_identity(self)
        if self.inspection_id != expected:
            raise ValueError("source inspection identity is invalid")
        return self


class SourceNativeInspectionV2(SourceNativeInspectionV1):
    """Combined inspection response with the versioned terminology projection."""

    schema_version: Literal["source-native-inspection-v2"]
    terminology: SourceNativeTerminologyProjectionV2


class SourceNativeInspectionV3(SourceNativeInspectionV2):
    """Inspection response exposing the active supplementary companion."""

    schema_version: Literal["source-native-inspection-v3"]
    inspection_companion_id: StrictStr | None
    inspection_companion_status: Literal[
        "available", "unavailable", "invalid", "conflict"
    ]

    @model_validator(mode="after")
    def validate_companion_status(self) -> SourceNativeInspectionV3:
        if (
            self.inspection_companion_status == "available"
            and self.inspection_companion_id is None
        ):
            raise ValueError("available companion status requires an identity")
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


def source_native_terminology_identity(
    projection: SourceNativeTerminologyProjectionV1
    | SourceNativeTerminologyProjectionV2,
) -> str:
    """Return a deterministic identity for this source-bound projection."""
    payload = projection.model_dump(mode="json", exclude={"projection_id"})
    return f"termproj_{_canonical_sha256(payload)}"


def source_native_inspection_identity(
    inspection: SourceNativeInspectionV1
    | SourceNativeInspectionV2
    | SourceNativeInspectionV3,
) -> str:
    """Return the deterministic identity of the composed source inspection."""
    payload = inspection.model_dump(mode="json", exclude={"inspection_id"})
    return f"srcinspect_{_canonical_sha256(payload)}"


def build_source_native_inspection(
    navigation: SourceNativeNavigationProjectionV2,
    terminology: SourceNativeTerminologyProjectionV2,
) -> SourceNativeInspectionV2:
    """Compose independently versioned products under one source binding."""
    payload = SourceNativeInspectionV2.model_construct(
        schema_version="source-native-inspection-v2",
        inspection_id="srcinspect_" + "0" * 64,
        navigation=navigation,
        terminology=terminology,
    )
    payload = payload.model_copy(
        update={"inspection_id": source_native_inspection_identity(payload)}
    )
    return SourceNativeInspectionV2.model_validate(payload.model_dump())


def build_source_native_inspection_v3(
    navigation: SourceNativeNavigationProjectionV2,
    terminology: SourceNativeTerminologyProjectionV2,
    *,
    inspection_companion_id: str | None,
    inspection_companion_status: Literal[
        "available", "unavailable", "invalid", "conflict"
    ],
) -> SourceNativeInspectionV3:
    """Compose source inspection and explicit companion availability."""
    payload = SourceNativeInspectionV3.model_construct(
        schema_version="source-native-inspection-v3",
        inspection_id="srcinspect_" + "0" * 64,
        navigation=navigation,
        terminology=terminology,
        inspection_companion_id=inspection_companion_id,
        inspection_companion_status=inspection_companion_status,
    )
    payload = payload.model_copy(
        update={"inspection_id": source_native_inspection_identity(payload)}
    )
    return SourceNativeInspectionV3.model_validate(payload.model_dump())


def _logical_continuations(
    source_binding: NavigationSourceBindingV1,
    native_analysis: NativeDocumentAnalysis | None,
    reviewed: tuple[ReviewedTableContinuationV1, ...],
) -> list[LogicalDictionaryContinuationV2]:
    if not reviewed:
        return []
    if native_analysis is None:
        raise ValueError("reviewed table continuations require native structure")
    tables = {table.native_ref: table for table in native_analysis.tables}
    output: list[LogicalDictionaryContinuationV2] = []
    unordered_pairs: set[frozenset[str]] = set()
    for evidence in reviewed:
        if evidence.source_sha256 != source_binding.source.source_sha256:
            raise ValueError("table continuation evidence belongs to another source")
        if (
            evidence.native_structure_sidecar_id
            != source_binding.native_structure_sidecar_id
            or evidence.native_structure_sidecar_id
            != native_analysis.native_structure_sidecar_id
        ):
            raise ValueError("table continuation evidence uses another sidecar")
        earlier = tables.get(evidence.earlier_table_ref)
        later = tables.get(evidence.later_table_ref)
        if earlier is None or later is None:
            raise ValueError("reviewed table continuation references an unknown table")
        if list(earlier.physical_pages) != evidence.earlier_physical_pages:
            raise ValueError("earlier table pages disagree with native structure")
        if list(later.physical_pages) != evidence.later_physical_pages:
            raise ValueError("later table pages disagree with native structure")
        pair = frozenset((evidence.earlier_table_ref, evidence.later_table_ref))
        if pair in unordered_pairs:
            raise ValueError("physical table pair has duplicate continuation evidence")
        unordered_pairs.add(pair)
        identity = {
            "review_record_sha256": evidence.review_record_sha256,
            "source_sha256": evidence.source_sha256,
            "native_structure_sidecar_id": evidence.native_structure_sidecar_id,
            "earlier_table_ref": evidence.earlier_table_ref,
            "later_table_ref": evidence.later_table_ref,
            "earlier_physical_pages": evidence.earlier_physical_pages,
            "later_physical_pages": evidence.later_physical_pages,
            "status": "source_confirmed",
        }
        output.append(
            LogicalDictionaryContinuationV2(
                continuation_id=f"logicalcont_{_canonical_sha256(identity)}",
                **identity,
            )
        )
    return output


def _cell_locator_view(
    locator: NativeCellEvidenceLocator,
) -> NativeCellEvidenceLocatorV1:
    value = asdict(locator)
    value["literal_span_locators"] = [
        item.model_dump(mode="json") for item in locator.literal_span_locators
    ]
    value["physical_pages"] = list(locator.physical_pages)
    return NativeCellEvidenceLocatorV1.model_validate(value)


def _dictionary_kind(candidate: MnemonicDictionaryCandidate) -> str:
    header = (candidate.identifier_header or "").casefold()
    if "acronym" in header or "abbreviation" in header:
        return "acronym_dictionary"
    if "mnemonic" in header:
        return "mnemonic_dictionary"
    if "curve" in header:
        return "curve_dictionary"
    return "identifier_dictionary"


def _record_id(
    source_binding: NavigationSourceBindingV1,
    candidate: MnemonicDictionaryCandidate,
    *,
    navigation_projection_id: str | None,
    section_scope_status: str,
    inherited_section_ids: list[str],
) -> str:
    identity = {
        "source_binding": source_binding.model_dump(mode="json"),
        "native_structure_sidecar_id": candidate.native_structure_sidecar_id,
        "table_ref": candidate.table_ref,
        "row_index": candidate.row_index,
        "identifier_header": candidate.identifier_header,
        "description_header": candidate.description_header,
        "mode_header": candidate.mode_header,
        "navigation_projection_id": navigation_projection_id,
        "section_scope_status": section_scope_status,
        "inherited_section_ids": inherited_section_ids,
    }
    return f"termrec_{_canonical_sha256(identity)}"


def _section_scope(
    candidate: MnemonicDictionaryCandidate,
    navigation: SourceNativeNavigationProjectionV2 | None,
) -> tuple[str, list[str]]:
    """Resolve the narrowest reconciled source section containing the table."""
    if navigation is None:
        return "unavailable", []
    if candidate.source_block_id is None:
        if candidate.block_binding_status == "ambiguous":
            return "ambiguous", []
        return "unavailable", []

    sections_by_id = {section.section_id: section for section in navigation.sections}
    depths: dict[str, int] = {}
    for section in navigation.sections:
        depth = 0
        parent_id = section.parent_section_id
        while parent_id is not None:
            depth += 1
            parent_id = sections_by_id[parent_id].parent_section_id
        depths[section.section_id] = depth

    enclosing_sections = [
        section
        for section in navigation.sections
        if (
            section.direct_coverage_status == "reconciled"
            and candidate.source_block_id in section.direct_block_ids
        )
        or (
            section.descendant_coverage_status == "reconciled"
            and candidate.source_block_id in section.descendant_block_ids
        )
    ]
    if not enclosing_sections:
        return "unavailable", []

    deepest = max(depths[section.section_id] for section in enclosing_sections)
    nearest = sorted(
        section.section_id
        for section in enclosing_sections
        if depths[section.section_id] == deepest
    )
    if len(nearest) == 1:
        return "inherited", nearest
    return "ambiguous", nearest


def _dictionary_record(
    source_binding: NavigationSourceBindingV1,
    candidate: MnemonicDictionaryCandidate,
    *,
    navigation: SourceNativeNavigationProjectionV2 | None,
) -> SourceDictionaryRecordV1:
    section_scope_status, inherited_section_ids = _section_scope(candidate, navigation)
    locators = {
        field_name: _cell_locator_view(locator)
        for field_name, locator in candidate.cell_locators
    }
    return SourceDictionaryRecordV1(
        record_id=_record_id(
            source_binding,
            candidate,
            navigation_projection_id=navigation.projection_id if navigation else None,
            section_scope_status=section_scope_status,
            inherited_section_ids=inherited_section_ids,
        ),
        dictionary_kind=_dictionary_kind(candidate),
        navigation_projection_id=navigation.projection_id if navigation else None,
        section_scope_status=section_scope_status,
        inherited_section_ids=inherited_section_ids,
        table_ref=candidate.table_ref,
        native_structure_sidecar_id=candidate.native_structure_sidecar_id,
        row_index=candidate.row_index,
        physical_pages=list(candidate.physical_pages),
        parsed_section_path=(
            list(candidate.parsed_section_path)
            if candidate.parsed_section_path is not None
            else None
        ),
        section_heading_evidence=[
            asdict(item) for item in candidate.section_heading_evidence
        ],
        identifier_header=candidate.identifier_header,
        description_header=candidate.description_header,
        mode_header=candidate.mode_header,
        observed_identifier=candidate.identifier_candidate,
        source_description=candidate.description,
        explicit_row_mode=candidate.acquisition_mode,
        applicability_status=candidate.applicability_status,
        support_state=(
            "parser_observed_candidate"
            if candidate.status == "candidate"
            else "unresolved"
        ),
        table_block_binding_status=candidate.block_binding_status,
        cell_association_status=candidate.cell_association_status,
        flattened_text_correspondence=candidate.literal_span_status,
        cell_locators=locators,
        continuation_candidates=[
            asdict(item) for item in candidate.continuation_candidates
        ],
        unresolved_reason=candidate.unresolved_reason,
    )


def build_source_native_terminology_projection(
    *,
    source_binding: NavigationSourceBindingV1,
    parsed: ParsedDocument,
    native_analysis: NativeDocumentAnalysis | None,
    navigation: SourceNativeNavigationProjectionV2 | None = None,
    reviewed_continuations: tuple[ReviewedTableContinuationV1, ...] = (),
    native_structure_status: Literal[
        "available", "unavailable", "invalid"
    ] = "available",
) -> SourceNativeTerminologyProjectionV2:
    """Project existing deterministic observations without classifying meanings."""
    if parsed.document.document_id != source_binding.source.document_id:
        raise ValueError("parsed document does not match terminology source binding")
    if parsed.document.content_hash != source_binding.source.source_sha256:
        raise ValueError(
            "parsed source digest does not match terminology source binding"
        )
    if parsed.parsed_artifact_id != source_binding.source.parsed_artifact_id:
        raise ValueError("parsed artifact identity does not match terminology binding")
    if parsed.parse_config_hash != source_binding.source.parse_config_hash:
        raise ValueError("parse configuration does not match terminology binding")
    if native_analysis is not None and native_analysis.native_structure_sidecar_id != (
        source_binding.native_structure_sidecar_id
    ):
        raise ValueError("native terminology analysis does not match source binding")
    if navigation is not None and navigation.source_binding != source_binding:
        raise ValueError(
            "navigation projection does not match terminology source binding"
        )
    if (
        native_analysis is None
        and source_binding.native_structure_sidecar_id is not None
    ):
        raise ValueError(
            "bound native structure must be validated before terminology analysis"
        )

    candidates = (
        extract_mnemonic_dictionary_candidates(native_analysis)
        if native_analysis is not None
        else ()
    )
    records = [
        _dictionary_record(source_binding, item, navigation=navigation)
        for item in candidates
    ]
    abbreviations = extract_explicit_abbreviation_candidates(parsed)
    abbreviation_records = [
        ExplicitAbbreviationCandidateV1(
            occurrence_id=item.occurrence.occurrence_id,
            observed_spelling=item.occurrence.observed_spelling,
            normalized_lookup_label=item.occurrence.normalized_lookup_label,
            candidate_expansion=item.expansion,
            occurrence_locator=item.occurrence.locator,
            expansion_locator=item.expansion_locator,
            contextual_section_path=list(item.contextual_section_path),
            derivation=item.derivation,
            support_state="candidate_not_reviewed",
        )
        for item in abbreviations
    ]
    sidecar_id = source_binding.native_structure_sidecar_id
    sidecar_hash = source_binding.native_structure_sidecar_sha256
    logical_continuations = _logical_continuations(
        source_binding, native_analysis, reviewed_continuations
    )
    limitations = [
        "Native table labels and cell contents are parser observations, not independently reviewed source truth.",
        "Abbreviation expansions are deterministic candidates; distinct contextual senses remain separate and meanings are not validated.",
        "Parsed text spans are optional correspondences and do not replace native cell identity.",
        "Adjacent physical tables remain separate unless a continuation is independently source-supported.",
        "Confirmed logical continuations preserve the identities and row records of each physical table.",
        "A candidate-header scan does not establish that all document dictionaries or acronyms were found.",
    ]
    if native_analysis is None:
        limitations.append(
            "No source-bound native structure sidecar is available in the selected publication; table dictionary inspection is unavailable."
        )
    payload = SourceNativeTerminologyProjectionV2.model_construct(
        schema_version=SOURCE_NATIVE_TERMINOLOGY_CONTRACT,
        projection_id="termproj_" + "0" * 64,
        source_binding=source_binding,
        native_structure_status=native_structure_status,
        native_structure_sidecar_id=sidecar_id,
        native_structure_sidecar_sha256=sidecar_hash,
        dictionary_detection_status=(
            "candidate_header_scan_complete"
            if native_analysis is not None
            else "native_structure_unavailable"
        ),
        native_table_count_inspected=(
            len(native_analysis.tables) if native_analysis is not None else 0
        ),
        dictionary_candidate_count=sum(
            item.support_state == "parser_observed_candidate" for item in records
        ),
        dictionary_unresolved_count=sum(
            item.support_state == "unresolved" for item in records
        ),
        dictionary_records=records,
        parsed_blocks_scanned_for_abbreviations=len(parsed.blocks),
        abbreviation_candidates=abbreviation_records,
        logical_dictionary_continuations=logical_continuations,
        limitations=limitations,
    )
    payload = payload.model_copy(
        update={"projection_id": source_native_terminology_identity(payload)}
    )
    return SourceNativeTerminologyProjectionV2.model_validate(
        payload.model_dump(mode="json")
    )

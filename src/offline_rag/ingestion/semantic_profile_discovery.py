"""Strict discovery-first semantic profile contracts and deterministic seeds.

This contract is intentionally separate from the historical semantic-source
profile schemas. Deterministic identifier matches are candidates only; they do
not establish a technical term, definition, sense, or applicability.
"""

from __future__ import annotations

import hashlib
import json
import re
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    model_validator,
)

from offline_rag.domain.blocks import ContentType, ParsedDocument

DISCOVERY_PROFILE_CONTRACT = "semantic-source-profile-discovery-v1"
EXTRACTION_RESPONSE_CONTRACT = "semantic-source-extraction-response-v1"
DOCUMENT_AGGREGATION_RESPONSE_CONTRACT = (
    "semantic-source-document-discovery-response-v1"
)
DETERMINISTIC_SEED_CONTRACT = "semantic-source-deterministic-seed-v1"
DETERMINISTIC_SEED_IMPLEMENTATION = "semantic-source-deterministic-seed-1"

NonEmptyStrictStr = Annotated[StrictStr, Field(min_length=1)]
Sha256 = Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
PositiveStrictInt = Annotated[StrictInt, Field(ge=1)]
NonNegativeStrictInt = Annotated[StrictInt, Field(ge=0)]


class StrictModel(BaseModel):
    """Base for immutable, non-coercing SP01 records."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ValueStatus(StrEnum):
    EXPLICIT_SOURCE = "explicit_source"
    DERIVED_SUPPORTED = "derived_supported"
    UNKNOWN = "unknown"
    CONFLICTING = "conflicting"
    UNAVAILABLE = "unavailable"
    INSPECTED_NOT_FOUND = "inspected_not_found"
    OMITTED = "omitted"


class InventoryStatus(StrEnum):
    COMPLETE = "complete"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"
    INSPECTED_NOT_FOUND = "inspected_not_found"


class ReviewState(StrEnum):
    UNREVIEWED = "unreviewed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    CORRECTED = "corrected"


class DerivationMethod(StrEnum):
    SOURCE_QUOTE = "source_quote"
    SOURCE_STRUCTURE = "source_structure"
    DETERMINISTIC_PATTERN = "deterministic_pattern"
    MODEL_INTERPRETATION = "model_interpretation"
    HUMAN_REVIEW = "human_review"
    EXTERNAL_AUTHORITY = "external_authority"
    NONE = "none"


class IdentifierKind(StrEnum):
    ACRONYM = "acronym"
    CURVE_MNEMONIC = "curve_mnemonic"
    ACQUISITION_PARAMETER = "acquisition_parameter"
    SOFTWARE_PARAMETER = "software_parameter"
    DIAGNOSTIC_CODE = "diagnostic_code"
    PRODUCT_IDENTIFIER = "product_identifier"
    PART_NUMBER = "part_number"
    UNIT = "unit"
    CHEMICAL_FORMULA = "chemical_formula"
    MEASUREMENT_NAME = "measurement_name"
    OTHER = "other"
    UNCLASSIFIED_CANDIDATE = "unclassified_candidate"


class EvidenceLocatorV1(StrictModel):
    """A source block and optional exact character span within that block."""

    block_id: NonEmptyStrictStr
    page_number: PositiveStrictInt | None
    char_start: NonNegativeStrictInt | None
    char_end: PositiveStrictInt | None

    @model_validator(mode="after")
    def validate_span(self) -> EvidenceLocatorV1:
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("char_start and char_end must be supplied together")
        if (
            self.char_start is not None
            and self.char_end is not None
            and self.char_end <= self.char_start
        ):
            raise ValueError("character span must be non-empty")
        return self


class EvidenceValue[ValueT](StrictModel):
    """One source-grounded value with independent status and review state."""

    value: ValueT | None
    status: ValueStatus
    evidence: list[EvidenceLocatorV1]
    derivation_method: DerivationMethod
    review_state: ReviewState

    @model_validator(mode="after")
    def validate_status_and_evidence(self) -> EvidenceValue[ValueT]:
        if self.status in {
            ValueStatus.EXPLICIT_SOURCE,
            ValueStatus.DERIVED_SUPPORTED,
        } and (self.value is None or not self.evidence):
            raise ValueError("supported values require a value and source evidence")
        if (
            self.status
            in {
                ValueStatus.UNKNOWN,
                ValueStatus.UNAVAILABLE,
                ValueStatus.INSPECTED_NOT_FOUND,
                ValueStatus.OMITTED,
            }
            and self.value is not None
        ):
            raise ValueError(f"{self.status.value} values must be null")
        if self.status is ValueStatus.CONFLICTING and not self.evidence:
            raise ValueError("conflicting values require source evidence")
        return self


class InventoryOmissionV1(StrictModel):
    """An explicitly recorded gap in an inventory or processed source span."""

    reason: NonEmptyStrictStr
    evidence: list[EvidenceLocatorV1]


class EvidenceInventory[ItemT](StrictModel):
    """Untruncated inventory with explicit completeness and omitted spans."""

    status: InventoryStatus
    items: list[ItemT]
    inspected_source_block_ids: list[NonEmptyStrictStr]
    omissions: list[InventoryOmissionV1]

    @model_validator(mode="after")
    def validate_empty_inventory(self) -> EvidenceInventory[ItemT]:
        if not self.items and self.status is InventoryStatus.COMPLETE:
            raise ValueError(
                "an empty inventory must be partial, unavailable, or inspected_not_found"
            )
        if self.items and self.status in {
            InventoryStatus.UNAVAILABLE,
            InventoryStatus.INSPECTED_NOT_FOUND,
        }:
            raise ValueError("non-empty inventory cannot be unavailable or not found")
        if len(set(self.inspected_source_block_ids)) != len(
            self.inspected_source_block_ids
        ):
            raise ValueError("inspected source block ids must be unique")
        return self


class SourceIdentityV1(StrictModel):
    """Immutable source and parser identity shared by all profile products."""

    document_id: NonEmptyStrictStr
    source_sha256: Sha256
    parsed_artifact_id: NonEmptyStrictStr
    parsed_sha256: Sha256
    parse_config_hash: NonEmptyStrictStr
    parser_name: NonEmptyStrictStr
    parser_version: NonEmptyStrictStr


class ApplicabilityV1(StrictModel):
    """Context that prevents a term from being generalized across tools."""

    manufacturer: EvidenceValue[StrictStr]
    tool_or_instrument: EvidenceValue[StrictStr]
    revision: EvidenceValue[StrictStr]
    software_or_firmware: EvidenceValue[StrictStr]
    acquisition_mode: EvidenceValue[StrictStr]
    use_context: EvidenceValue[StrictStr]


class TopicDescriptionV1(StrictModel):
    topic: NonEmptyStrictStr
    description: NonEmptyStrictStr


class DiscoveryProductV1(StrictModel):
    """Document-level discovery fields; no field implies source authority."""

    original_title: EvidenceValue[StrictStr]
    descriptive_title: EvidenceValue[StrictStr]
    document_type: EvidenceValue[StrictStr]
    publisher_or_manufacturer: EvidenceValue[StrictStr]
    document_number: EvidenceValue[StrictStr]
    revision: EvidenceValue[StrictStr]
    language: EvidenceValue[StrictStr]
    primary_domain: EvidenceValue[StrictStr]
    secondary_domains: EvidenceInventory[EvidenceValue[StrictStr]]
    primary_subjects: EvidenceInventory[EvidenceValue[StrictStr]]
    secondary_subjects: EvidenceInventory[EvidenceValue[StrictStr]]
    abstract: EvidenceValue[StrictStr]
    major_topics: EvidenceInventory[EvidenceValue[TopicDescriptionV1]]
    applicability: EvidenceInventory[EvidenceValue[ApplicabilityV1]]
    information_types: EvidenceInventory[EvidenceValue[StrictStr]]
    limitations: EvidenceInventory[EvidenceValue[StrictStr]]
    navigation_ref: NonEmptyStrictStr
    terminology_ref: NonEmptyStrictStr
    quality_ref: NonEmptyStrictStr


class NavigationEntryV1(StrictModel):
    text: EvidenceValue[StrictStr]
    printed_page: EvidenceValue[StrictStr]
    destination: EvidenceLocatorV1


class SectionRecordV1(StrictModel):
    section_id: NonEmptyStrictStr
    heading_path: EvidenceValue[list[StrictStr]]
    description: EvidenceValue[StrictStr]
    page_start: EvidenceValue[StrictInt]
    page_end: EvidenceValue[StrictInt]
    source_block_ids: EvidenceValue[list[NonEmptyStrictStr]]


class GlossaryRecordV1(StrictModel):
    label: EvidenceValue[StrictStr]
    definition: EvidenceValue[StrictStr]


class IndexRecordV1(StrictModel):
    term: EvidenceValue[StrictStr]
    locations: EvidenceInventory[NavigationEntryV1]


class NavigationProductV1(StrictModel):
    navigation_id: NonEmptyStrictStr
    table_of_contents: EvidenceInventory[NavigationEntryV1]
    sections: EvidenceInventory[SectionRecordV1]
    source_glossary: EvidenceInventory[GlossaryRecordV1]
    source_index: EvidenceInventory[IndexRecordV1]


class ConceptRecordV1(StrictModel):
    concept_id: NonEmptyStrictStr
    preferred_label: EvidenceValue[StrictStr]
    concept_type: EvidenceValue[StrictStr]


class RelatedConceptV1(StrictModel):
    label: EvidenceValue[StrictStr]
    relationship: EvidenceValue[StrictStr]


class ExternalMappingV1(StrictModel):
    authority: EvidenceValue[StrictStr]
    version: EvidenceValue[StrictStr]
    external_identifier: EvidenceValue[StrictStr]


class IdentifierSenseV1(StrictModel):
    sense_id: NonEmptyStrictStr
    concept_id: NonEmptyStrictStr
    observed_label: EvidenceValue[StrictStr]
    normalized_lookup_label: EvidenceValue[StrictStr]
    identifier_kind: EvidenceValue[IdentifierKind]
    exact_source_expansion: EvidenceValue[StrictStr]
    preferred_concept_or_measurement: EvidenceValue[StrictStr]
    definition: EvidenceValue[StrictStr]
    quantity_or_property_kind: EvidenceValue[StrictStr]
    source_unit: EvidenceValue[StrictStr]
    applicability: ApplicabilityV1
    verified_aliases: EvidenceInventory[EvidenceValue[StrictStr]]
    related_concepts: EvidenceInventory[EvidenceValue[RelatedConceptV1]]
    external_mapping: ExternalMappingV1 | None
    occurrence_ids: Annotated[list[NonEmptyStrictStr], Field(min_length=1)]
    definition_evidence: list[EvidenceLocatorV1]


class TermOccurrenceV1(StrictModel):
    occurrence_id: NonEmptyStrictStr
    observed_spelling: NonEmptyStrictStr
    normalized_lookup_label: NonEmptyStrictStr
    concept_id: NonEmptyStrictStr | None
    sense_id: NonEmptyStrictStr | None
    identifier_kind: IdentifierKind
    locator: EvidenceLocatorV1


class ConflictRecordV1(StrictModel):
    conflict_id: NonEmptyStrictStr
    identifier_label: NonEmptyStrictStr
    competing_sense_ids: list[NonEmptyStrictStr]
    evidence: list[EvidenceLocatorV1]
    resolution_status: Literal["unresolved", "resolved"]
    resolution_evidence: list[EvidenceLocatorV1]

    @model_validator(mode="after")
    def validate_conflict(self) -> ConflictRecordV1:
        if len(set(self.competing_sense_ids)) < 2:
            raise ValueError("a conflict must retain at least two distinct senses")
        if not self.evidence:
            raise ValueError("conflicts require evidence")
        if self.resolution_status == "resolved" and not self.resolution_evidence:
            raise ValueError("resolved conflicts require resolution evidence")
        return self


class TerminologyProductV1(StrictModel):
    terminology_id: NonEmptyStrictStr
    concepts: EvidenceInventory[ConceptRecordV1]
    acronyms: EvidenceInventory[IdentifierSenseV1]
    mnemonics: EvidenceInventory[IdentifierSenseV1]
    other_identifiers: EvidenceInventory[IdentifierSenseV1]
    occurrences: EvidenceInventory[TermOccurrenceV1]
    conflicts: EvidenceInventory[ConflictRecordV1]


class ProductCoverageV1(StrictModel):
    product: Literal["discovery", "navigation", "terminology", "quality"]
    status: InventoryStatus
    expected_source_block_count: NonNegativeStrictInt
    processed_source_block_ids: list[NonEmptyStrictStr]
    omitted_source_block_ids: list[NonEmptyStrictStr]
    omissions: list[InventoryOmissionV1]

    @model_validator(mode="after")
    def validate_coverage_sets(self) -> ProductCoverageV1:
        processed = set(self.processed_source_block_ids)
        omitted = set(self.omitted_source_block_ids)
        if len(processed) != len(self.processed_source_block_ids):
            raise ValueError("processed source block ids must be unique")
        if len(omitted) != len(self.omitted_source_block_ids):
            raise ValueError("omitted source block ids must be unique")
        if processed & omitted:
            raise ValueError("processed and omitted source blocks must be disjoint")
        observed = len(processed) + len(omitted)
        if observed > self.expected_source_block_count:
            raise ValueError("coverage block counts exceed expected source count")
        if self.status is InventoryStatus.COMPLETE and (
            omitted or observed != self.expected_source_block_count
        ):
            raise ValueError("complete coverage must process every source block")
        return self


class FieldStatusV1(StrictModel):
    field_path: NonEmptyStrictStr
    status: ValueStatus
    evidence: list[EvidenceLocatorV1]


class QualityProductV1(StrictModel):
    quality_id: NonEmptyStrictStr
    coverage: list[ProductCoverageV1]
    field_status: list[FieldStatusV1]
    validation: Literal["unreviewed", "schema_validated", "source_bound", "failed"]
    source_support_review: Literal["unreviewed", "in_review", "reviewed"]


class ProfileExecutionProvenanceV1(StrictModel):
    extraction_contract: NonEmptyStrictStr
    prompt_contract: NonEmptyStrictStr | None
    prompt_sha256: Sha256 | None
    response_schema_sha256: Sha256
    deterministic_seed_contract: NonEmptyStrictStr
    provider_identity: NonEmptyStrictStr | None
    model_identity: NonEmptyStrictStr | None
    model_configuration_sha256: Sha256 | None
    normalization_contract: NonEmptyStrictStr | None


class SemanticDiscoveryProfileV1(StrictModel):
    """Canonical immutable envelope for discovery-first semantic profiles."""

    schema_version: Literal[DISCOVERY_PROFILE_CONTRACT]
    profile_id: Annotated[StrictStr, Field(pattern=r"^semprofdisc_[a-f0-9]{64}$")]
    source_identity: SourceIdentityV1
    discovery: DiscoveryProductV1
    navigation: NavigationProductV1
    terminology: TerminologyProductV1
    quality: QualityProductV1
    provenance: ProfileExecutionProvenanceV1

    @model_validator(mode="after")
    def validate_product_references(self) -> SemanticDiscoveryProfileV1:
        if self.discovery.navigation_ref != self.navigation.navigation_id:
            raise ValueError("discovery.navigation_ref must match navigation id")
        if self.discovery.terminology_ref != self.terminology.terminology_id:
            raise ValueError("discovery.terminology_ref must match terminology id")
        if self.discovery.quality_ref != self.quality.quality_id:
            raise ValueError("discovery.quality_ref must match quality id")
        concept_ids = {record.concept_id for record in self.terminology.concepts.items}
        sense_ids = {
            record.sense_id
            for inventory in (
                self.terminology.acronyms,
                self.terminology.mnemonics,
                self.terminology.other_identifiers,
            )
            for record in inventory.items
        }
        occurrence_ids = {
            occurrence.occurrence_id
            for occurrence in self.terminology.occurrences.items
        }
        if len(concept_ids) != len(self.terminology.concepts.items):
            raise ValueError("concept identities must be unique")
        sense_items = [
            record
            for inventory in (
                self.terminology.acronyms,
                self.terminology.mnemonics,
                self.terminology.other_identifiers,
            )
            for record in inventory.items
        ]
        if len(sense_ids) != len(sense_items):
            raise ValueError("sense identities must be unique")
        if len(occurrence_ids) != len(self.terminology.occurrences.items):
            raise ValueError("occurrence identities must be unique")
        if any(record.concept_id not in concept_ids for record in sense_items):
            raise ValueError("every sense must reference an existing concept")
        if any(
            record.sense_id not in sense_ids
            for record in self.terminology.occurrences.items
            if record.sense_id is not None
        ):
            raise ValueError("occurrence references an unknown sense")
        if any(
            record.concept_id not in concept_ids
            for record in self.terminology.occurrences.items
            if record.concept_id is not None
        ):
            raise ValueError("occurrence references an unknown concept")
        if any(
            sense_id not in sense_ids
            for conflict in self.terminology.conflicts.items
            for sense_id in conflict.competing_sense_ids
        ):
            raise ValueError("conflict references an unknown sense")
        if any(
            occurrence_id not in occurrence_ids
            for record in sense_items
            for occurrence_id in record.occurrence_ids
        ):
            raise ValueError("sense references an unknown occurrence")
        senses_by_id = {record.sense_id: record for record in sense_items}
        occurrences_by_id = {
            record.occurrence_id: record
            for record in self.terminology.occurrences.items
        }
        for sense in sense_items:
            for occurrence_id in sense.occurrence_ids:
                occurrence = occurrences_by_id[occurrence_id]
                if occurrence.sense_id != sense.sense_id:
                    raise ValueError("sense and occurrence associations disagree")
                if occurrence.concept_id != sense.concept_id:
                    raise ValueError(
                        "sense and occurrence concept associations disagree"
                    )
            if (
                sense.definition.status
                in {ValueStatus.EXPLICIT_SOURCE, ValueStatus.DERIVED_SUPPORTED}
                and not sense.definition_evidence
            ):
                raise ValueError("supported definitions require definition evidence")
        for occurrence in self.terminology.occurrences.items:
            if occurrence.sense_id is not None:
                sense = senses_by_id[occurrence.sense_id]
                if occurrence.occurrence_id not in sense.occurrence_ids:
                    raise ValueError("occurrence is missing from its sense inventory")
        return self


# The model-facing response contains no host-generated concept, sense,
# occurrence, product, profile, or execution identifiers.
class ExtractionClaimV1[ValueT](StrictModel):
    value: ValueT | None
    status: ValueStatus
    evidence: list[EvidenceLocatorV1]
    derivation_method: DerivationMethod

    @model_validator(mode="after")
    def validate_claim(self) -> ExtractionClaimV1[ValueT]:
        if self.status in {
            ValueStatus.EXPLICIT_SOURCE,
            ValueStatus.DERIVED_SUPPORTED,
        } and (self.value is None or not self.evidence):
            raise ValueError("supported extraction claims require source evidence")
        if (
            self.status
            in {
                ValueStatus.UNKNOWN,
                ValueStatus.UNAVAILABLE,
                ValueStatus.INSPECTED_NOT_FOUND,
                ValueStatus.OMITTED,
            }
            and self.value is not None
        ):
            raise ValueError(f"{self.status.value} claims must be null")
        if self.status is ValueStatus.CONFLICTING and not self.evidence:
            raise ValueError("conflicting extraction claims require evidence")
        return self


class ExtractionInventoryV1[ItemT](StrictModel):
    status: InventoryStatus
    items: list[ItemT]
    omissions: list[InventoryOmissionV1]

    @model_validator(mode="after")
    def validate_empty_items(self) -> ExtractionInventoryV1[ItemT]:
        if not self.items and self.status is InventoryStatus.COMPLETE:
            raise ValueError("empty inventories cannot claim complete coverage")
        if self.items and self.status in {
            InventoryStatus.UNAVAILABLE,
            InventoryStatus.INSPECTED_NOT_FOUND,
        }:
            raise ValueError("non-empty inventories cannot claim unavailable/not found")
        return self


class ExtractionApplicabilityV1(StrictModel):
    manufacturer: ExtractionClaimV1[StrictStr]
    tool_or_instrument: ExtractionClaimV1[StrictStr]
    revision: ExtractionClaimV1[StrictStr]
    software_or_firmware: ExtractionClaimV1[StrictStr]
    acquisition_mode: ExtractionClaimV1[StrictStr]
    use_context: ExtractionClaimV1[StrictStr]


class ExtractionTopicV1(StrictModel):
    topic: ExtractionClaimV1[StrictStr]
    description: ExtractionClaimV1[StrictStr]


class ExtractionDiscoveryV1(StrictModel):
    original_title: ExtractionClaimV1[StrictStr]
    descriptive_title: ExtractionClaimV1[StrictStr]
    document_type: ExtractionClaimV1[StrictStr]
    publisher_or_manufacturer: ExtractionClaimV1[StrictStr]
    document_number: ExtractionClaimV1[StrictStr]
    revision: ExtractionClaimV1[StrictStr]
    language: ExtractionClaimV1[StrictStr]
    primary_domain: ExtractionClaimV1[StrictStr]
    secondary_domains: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    primary_subjects: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    secondary_subjects: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    abstract: ExtractionClaimV1[StrictStr]
    major_topics: ExtractionInventoryV1[ExtractionTopicV1]
    applicability: ExtractionInventoryV1[ExtractionApplicabilityV1]
    information_types: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    limitations: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]


class ExtractionNavigationEntryV1(StrictModel):
    text: ExtractionClaimV1[StrictStr]
    printed_page: ExtractionClaimV1[StrictStr]
    destination: EvidenceLocatorV1


class ExtractionSectionV1(StrictModel):
    heading_path: ExtractionClaimV1[list[StrictStr]]
    description: ExtractionClaimV1[StrictStr]
    page_start: ExtractionClaimV1[StrictInt]
    page_end: ExtractionClaimV1[StrictInt]
    source_blocks: list[NonEmptyStrictStr]


class ExtractionGlossaryEntryV1(StrictModel):
    label: ExtractionClaimV1[StrictStr]
    definition: ExtractionClaimV1[StrictStr]


class ExtractionIndexEntryV1(StrictModel):
    term: ExtractionClaimV1[StrictStr]
    locations: ExtractionInventoryV1[ExtractionNavigationEntryV1]


class ExtractionNavigationV1(StrictModel):
    table_of_contents: ExtractionInventoryV1[ExtractionNavigationEntryV1]
    sections: ExtractionInventoryV1[ExtractionSectionV1]
    source_glossary: ExtractionInventoryV1[ExtractionGlossaryEntryV1]
    source_index: ExtractionInventoryV1[ExtractionIndexEntryV1]


class ExtractionOccurrenceV1(StrictModel):
    observed_spelling: NonEmptyStrictStr
    normalized_lookup_label: NonEmptyStrictStr
    locator: EvidenceLocatorV1


class ExtractionRelatedConceptV1(StrictModel):
    label: ExtractionClaimV1[StrictStr]
    relationship: ExtractionClaimV1[StrictStr]


class ExtractionExternalMappingV1(StrictModel):
    authority: ExtractionClaimV1[StrictStr]
    version: ExtractionClaimV1[StrictStr]
    external_identifier: ExtractionClaimV1[StrictStr]


class ExtractionIdentifierSenseV1(StrictModel):
    observed_label: ExtractionClaimV1[StrictStr]
    normalized_lookup_label: ExtractionClaimV1[StrictStr]
    identifier_kind: ExtractionClaimV1[IdentifierKind]
    exact_source_expansion: ExtractionClaimV1[StrictStr]
    preferred_concept_or_measurement: ExtractionClaimV1[StrictStr]
    definition: ExtractionClaimV1[StrictStr]
    quantity_or_property_kind: ExtractionClaimV1[StrictStr]
    source_unit: ExtractionClaimV1[StrictStr]
    applicability: ExtractionApplicabilityV1
    verified_aliases: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    related_concepts: ExtractionInventoryV1[ExtractionRelatedConceptV1]
    external_mapping: ExtractionExternalMappingV1 | None
    occurrences: ExtractionInventoryV1[ExtractionOccurrenceV1]
    definition_evidence: list[EvidenceLocatorV1]


class ExtractionConflictV1(StrictModel):
    identifier_label: NonEmptyStrictStr
    candidate_interpretations: list[ExtractionClaimV1[StrictStr]]
    evidence: list[EvidenceLocatorV1]

    @model_validator(mode="after")
    def validate_conflicting_candidates(self) -> ExtractionConflictV1:
        if len(self.candidate_interpretations) < 2:
            raise ValueError("a conflict needs at least two candidate interpretations")
        if not self.evidence:
            raise ValueError("conflicting candidates require evidence")
        return self


class ExtractionTerminologyV1(StrictModel):
    # These two inventories are mandatory, unbounded arrays by contract.
    acronyms: ExtractionInventoryV1[ExtractionIdentifierSenseV1]
    mnemonics: ExtractionInventoryV1[ExtractionIdentifierSenseV1]
    other_identifiers: ExtractionInventoryV1[ExtractionIdentifierSenseV1]
    concepts: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    conflicts: ExtractionInventoryV1[ExtractionConflictV1]


class SourceExtractionResponseV1(StrictModel):
    """Strict common model response for one source partition."""

    schema_version: Literal[EXTRACTION_RESPONSE_CONTRACT]
    discovery: ExtractionDiscoveryV1
    navigation: ExtractionNavigationV1
    terminology: ExtractionTerminologyV1


class DocumentDiscoveryAggregationResponseV1(StrictModel):
    """Document-level synthesis over partition summaries, never new terms."""

    schema_version: Literal[DOCUMENT_AGGREGATION_RESPONSE_CONTRACT]
    descriptive_title: ExtractionClaimV1[StrictStr]
    document_type: ExtractionClaimV1[StrictStr]
    publisher_or_manufacturer: ExtractionClaimV1[StrictStr]
    document_number: ExtractionClaimV1[StrictStr]
    revision: ExtractionClaimV1[StrictStr]
    language: ExtractionClaimV1[StrictStr]
    primary_domain: ExtractionClaimV1[StrictStr]
    secondary_domains: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    primary_subjects: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    secondary_subjects: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    abstract: ExtractionClaimV1[StrictStr]
    major_topics: ExtractionInventoryV1[ExtractionTopicV1]
    applicability: ExtractionInventoryV1[ExtractionApplicabilityV1]
    information_types: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]
    limitations: ExtractionInventoryV1[ExtractionClaimV1[StrictStr]]


class CandidateOccurrenceV1(StrictModel):
    """Literal deterministic match; classification is deliberately unverified."""

    occurrence_id: Annotated[StrictStr, Field(pattern=r"^spcand_[a-f0-9]{64}$")]
    observed_spelling: NonEmptyStrictStr
    normalized_lookup_label: NonEmptyStrictStr
    candidate_kind: Literal["unclassified_identifier_candidate"]
    recognition_rule: Literal[
        "uppercase_identifier",
        "uppercase_phrase",
        "parenthetical_label",
        "unit_after_measurement",
        "formula_shape",
    ]
    locator: EvidenceLocatorV1


class LiteralAssociationV1(StrictModel):
    """Parenthetical textual association, not an accepted term definition."""

    label_text: NonEmptyStrictStr
    associated_text: NonEmptyStrictStr
    locator: EvidenceLocatorV1
    association_kind: Literal["parenthetical_pattern_only"]


class StructuralSectionCandidateV1(StrictModel):
    heading_path: list[NonEmptyStrictStr]
    source_block_ids: list[NonEmptyStrictStr]
    page_start: PositiveStrictInt | None
    page_end: PositiveStrictInt | None
    heading_evidence: list[EvidenceLocatorV1]


class StructuralListCandidateV1(StrictModel):
    kind: Literal["table_of_contents", "back_of_book_index", "glossary"]
    heading_block_id: NonEmptyStrictStr
    content_block_ids: list[NonEmptyStrictStr]
    status: Literal["candidate", "heading_without_entries"]


class DeterministicDiscoverySeedV1(StrictModel):
    """Provider-free navigation and candidate extraction for one parsed source."""

    schema_version: Literal[DETERMINISTIC_SEED_CONTRACT]
    seed_id: Annotated[StrictStr, Field(pattern=r"^spseed_[a-f0-9]{64}$")]
    source_identity: SourceIdentityV1
    extractor_contract: Literal[DETERMINISTIC_SEED_IMPLEMENTATION]
    expected_source_block_count: NonNegativeStrictInt
    processed_source_block_ids: list[NonEmptyStrictStr]
    omitted_source_block_ids: list[NonEmptyStrictStr]
    sections: list[StructuralSectionCandidateV1]
    explicit_structure_candidates: list[StructuralListCandidateV1]
    candidate_occurrences: list[CandidateOccurrenceV1]
    parenthetical_associations: list[LiteralAssociationV1]
    candidate_scan_status: Literal["partial_semantic_classification"]

    @model_validator(mode="after")
    def validate_seed_collections(self) -> DeterministicDiscoverySeedV1:
        processed = self.processed_source_block_ids
        omitted = self.omitted_source_block_ids
        if len(set(processed)) != len(processed):
            raise ValueError("processed source block ids must be unique")
        if len(set(omitted)) != len(omitted):
            raise ValueError("omitted source block ids must be unique")
        if set(processed) & set(omitted):
            raise ValueError("processed and omitted source blocks must be disjoint")
        if len(processed) + len(omitted) != self.expected_source_block_count:
            raise ValueError("seed coverage must account for its expected block count")
        candidate_ids = [item.occurrence_id for item in self.candidate_occurrences]
        if len(set(candidate_ids)) != len(candidate_ids):
            raise ValueError("candidate occurrence identities must be unique")
        return self


_UPPER_IDENTIFIER = re.compile(
    r"(?<![A-Za-z0-9])(?:[A-Z][A-Z0-9]{1,}(?:[-/&][A-Z0-9]+)*)(?![A-Za-z0-9])"
)
_PARENTHETICAL = re.compile(r"\((?P<content>[^()]*)\)")
_MEASUREMENT_UNIT = re.compile(
    r"(?<!\w)[+-]?\d+(?:\.\d+)?\s+(?P<unit>(?:[A-Za-zµμΩ°%]+"
    r"(?:[-/·^][A-Za-z0-9µμΩ°%]+)*))\b"
)
_FORMULA_SHAPE = re.compile(r"\b(?:[A-Z][a-z]?\d*){2,8}\b")
_STRUCTURE_HEADINGS = {
    "table_of_contents": {"contents", "table of contents", "contents and index"},
    "back_of_book_index": {"index", "subject index", "back-of-book index"},
    "glossary": {"glossary", "definitions", "terms and definitions"},
}


def _canonical_sha256(value: object) -> str:
    payload = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def source_identity_for_parsed(
    parsed: ParsedDocument, *, parsed_sha256: str
) -> SourceIdentityV1:
    """Bind SP01 records to the exact parsed artifact bytes and source digest."""
    if not parsed.parsed_artifact_id or not parsed.parse_config_hash:
        raise ValueError(
            "parsed artifact identity and parse configuration are required"
        )
    return SourceIdentityV1(
        document_id=parsed.document.document_id,
        source_sha256=parsed.document.content_hash,
        parsed_artifact_id=parsed.parsed_artifact_id,
        parsed_sha256=parsed_sha256,
        parse_config_hash=parsed.parse_config_hash,
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
    )


def deterministic_seed_identity(seed: DeterministicDiscoverySeedV1) -> str:
    """Return a content identity that excludes the seed's own ID."""
    payload = seed.model_dump(mode="json", exclude={"seed_id"})
    return f"spseed_{_canonical_sha256(payload)}"


def profile_identity(profile: SemanticDiscoveryProfileV1) -> str:
    """Return the SP discovery identity without changing legacy hash rules."""
    payload = profile.model_dump(mode="json", exclude={"profile_id", "provenance"})
    payload["contract_identity"] = {
        "extraction_contract": profile.provenance.extraction_contract,
        "prompt_contract": profile.provenance.prompt_contract,
        "prompt_sha256": profile.provenance.prompt_sha256,
        "response_schema_sha256": profile.provenance.response_schema_sha256,
        "deterministic_seed_contract": profile.provenance.deterministic_seed_contract,
        "normalization_contract": profile.provenance.normalization_contract,
    }
    return f"semprofdisc_{_canonical_sha256(payload)}"


def seal_profile_identity(
    profile: SemanticDiscoveryProfileV1,
) -> SemanticDiscoveryProfileV1:
    """Return a validated copy with its host-derived profile identity."""
    profile_with_placeholder = profile.model_copy(
        update={"profile_id": "semprofdisc_" + ("0" * 64)}
    )
    return profile_with_placeholder.model_copy(
        update={"profile_id": profile_identity(profile_with_placeholder)}
    )


def validate_extraction_response_source_binding(
    response: SourceExtractionResponseV1,
    parsed: ParsedDocument,
    *,
    permitted_block_ids: set[str] | None = None,
) -> None:
    """Validate model-returned locators against the supplied source partition."""
    blocks = {block.id: block for block in parsed.blocks}
    permitted = set(blocks) if permitted_block_ids is None else permitted_block_ids
    if not permitted.issubset(blocks):
        raise ValueError("permitted block scope contains an unknown source block")

    for locator in iter_evidence_locators(response):
        block = blocks.get(locator.block_id)
        if block is None:
            raise ValueError("extraction evidence references an unknown source block")
        if locator.block_id not in permitted:
            raise ValueError("extraction evidence escapes its permitted partition")
        if locator.page_number != block.page_number:
            raise ValueError("extraction evidence page does not match source block")
        if locator.char_start is not None and locator.char_start < 0:
            raise ValueError("extraction evidence span starts before the source block")
        if locator.char_end is not None and locator.char_end > len(block.text):
            raise ValueError("extraction evidence span exceeds source block text")

    for section in response.navigation.sections.items:
        if not set(section.source_blocks).issubset(permitted):
            raise ValueError(
                "extraction section references a block outside its partition"
            )

    for sense_inventory in (
        response.terminology.acronyms,
        response.terminology.mnemonics,
        response.terminology.other_identifiers,
    ):
        for sense in sense_inventory.items:
            for occurrence in sense.occurrences.items:
                locator = occurrence.locator
                if locator.char_start is None or locator.char_end is None:
                    raise ValueError("extracted occurrences require an exact span")
                block = blocks[locator.block_id]
                if (
                    block.text[locator.char_start : locator.char_end]
                    != occurrence.observed_spelling
                ):
                    raise ValueError("extracted occurrence does not match source text")


def validate_profile_source_binding(
    profile: SemanticDiscoveryProfileV1,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
) -> None:
    """Reject profile claims that refer outside their immutable parsed source."""
    expected = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    if profile.source_identity != expected:
        raise ValueError("profile source identity does not match parsed source")
    if profile.profile_id != profile_identity(profile):
        raise ValueError("profile identity does not match its canonical content")
    blocks = {block.id: block for block in parsed.blocks}
    for locator in iter_evidence_locators(profile):
        block = blocks.get(locator.block_id)
        if block is None:
            raise ValueError(
                f"evidence references unknown source block: {locator.block_id}"
            )
        if locator.page_number is not None and locator.page_number != block.page_number:
            raise ValueError("evidence page does not match source block")
        if locator.char_start is not None and locator.char_start < 0:
            raise ValueError("evidence span starts before source block text")
        if locator.char_end is not None and locator.char_end > len(block.text):
            raise ValueError("evidence span exceeds source block text")
    for occurrence in profile.terminology.occurrences.items:
        locator = occurrence.locator
        if locator.char_start is None or locator.char_end is None:
            raise ValueError("term occurrences require exact source character spans")
        block = blocks[locator.block_id]
        if (
            block.text[locator.char_start : locator.char_end]
            != occurrence.observed_spelling
        ):
            raise ValueError("term occurrence spelling does not match its source span")
    for coverage in profile.quality.coverage:
        referenced = set(coverage.processed_source_block_ids)
        referenced.update(coverage.omitted_source_block_ids)
        if not referenced.issubset(blocks):
            raise ValueError("quality coverage references an unknown source block")
        if coverage.expected_source_block_count != len(blocks):
            raise ValueError(
                "quality coverage source count does not match parsed source"
            )
        if referenced != set(blocks):
            raise ValueError("quality coverage must account for every source block")


def validate_seed_source_binding(
    seed: DeterministicDiscoverySeedV1,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
) -> None:
    """Verify deterministic seed identity, coverage and source locators."""
    expected_identity = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    if seed.source_identity != expected_identity:
        raise ValueError("seed source identity does not match parsed source")
    if seed.seed_id != deterministic_seed_identity(seed):
        raise ValueError("seed identity does not match its canonical content")

    blocks = {block.id: block for block in parsed.blocks}
    for locator in iter_evidence_locators(seed):
        block = blocks.get(locator.block_id)
        if block is None:
            raise ValueError("seed evidence references an unknown source block")
        if locator.page_number != block.page_number:
            raise ValueError("seed evidence page does not match source block")
        if locator.char_start is not None and locator.char_start < 0:
            raise ValueError("seed evidence span starts before source block text")
        if locator.char_end is not None and locator.char_end > len(block.text):
            raise ValueError("seed evidence span exceeds source block text")
    processed = set(seed.processed_source_block_ids)
    omitted = set(seed.omitted_source_block_ids)
    expected = set(blocks)
    if processed & omitted or processed | omitted != expected:
        raise ValueError("seed coverage must partition the parsed source blocks")
    if seed.expected_source_block_count != len(blocks):
        raise ValueError("seed expected block count does not match parsed source")

    for section in seed.sections:
        if not set(section.source_block_ids).issubset(processed):
            raise ValueError("section references a block outside processed coverage")
        for locator in section.heading_evidence:
            block = blocks.get(locator.block_id)
            if block is None or locator.block_id not in processed:
                raise ValueError("section heading references an unavailable block")
            if block.content_type is not ContentType.HEADING:
                raise ValueError("section heading evidence is not a heading block")

    for structure in seed.explicit_structure_candidates:
        referenced = {structure.heading_block_id, *structure.content_block_ids}
        if not referenced.issubset(processed):
            raise ValueError("structure candidate references an unavailable block")
        heading = blocks[structure.heading_block_id]
        if heading.content_type is not ContentType.HEADING:
            raise ValueError("structure candidate origin is not a heading block")

    for candidate in seed.candidate_occurrences:
        locator = candidate.locator
        block = blocks.get(locator.block_id)
        if block is None or locator.block_id not in processed:
            raise ValueError("candidate occurrence references an unavailable block")
        if locator.page_number is not None and locator.page_number != block.page_number:
            raise ValueError("candidate page does not match source block")
        if locator.char_start is None or locator.char_end is None:
            raise ValueError("candidate occurrence needs an exact character span")
        if (
            block.text[locator.char_start : locator.char_end]
            != candidate.observed_spelling
        ):
            raise ValueError("candidate spelling does not match source span")

    for association in seed.parenthetical_associations:
        locator = association.locator
        block = blocks.get(locator.block_id)
        if block is None or locator.block_id not in processed:
            raise ValueError("association references an unavailable block")
        if locator.page_number is not None and locator.page_number != block.page_number:
            raise ValueError("association page does not match source block")
        if locator.char_start is None or locator.char_end is None:
            raise ValueError("association needs an exact character span")
        source_span = block.text[locator.char_start : locator.char_end]
        if (
            association.label_text not in source_span
            or association.associated_text not in source_span
        ):
            raise ValueError("association values do not match their source span")


def iter_evidence_locators(value: object) -> list[EvidenceLocatorV1]:
    """Collect typed evidence locators from nested immutable profile models."""
    found: list[EvidenceLocatorV1] = []

    def visit(item: object) -> None:
        if isinstance(item, EvidenceLocatorV1):
            found.append(item)
        elif isinstance(item, BaseModel):
            for nested in item.__dict__.values():
                visit(nested)
        elif isinstance(item, (list, tuple)):
            for nested in item:
                visit(nested)

    visit(value)
    return found


def extract_deterministic_discovery_seed(
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
    omitted_source_block_ids: list[str] | None = None,
) -> DeterministicDiscoverySeedV1:
    """Extract structure and unverified identifier candidates without inference.

    Every parsed block is scanned, including table text. The parser's table
    content remains a single block: no cell-grid reconstruction is claimed.
    """
    source_identity = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    omitted = set(omitted_source_block_ids or [])
    source_ids = {block.id for block in parsed.blocks}
    if not omitted.issubset(source_ids):
        raise ValueError("omitted block list contains an unknown source block")

    sections_by_path: dict[tuple[str, ...], dict[str, object]] = {}
    structures: list[StructuralListCandidateV1] = []
    candidates_by_identity: dict[tuple[str, int, int, str], CandidateOccurrenceV1] = {}
    associations: dict[tuple[str, str, str, int, int], LiteralAssociationV1] = {}

    def record_candidate(
        block_id: str,
        page_number: int | None,
        start: int,
        end: int,
        spelling: str,
        recognition_rule: str,
    ) -> None:
        if not spelling:
            return
        locator = EvidenceLocatorV1(
            block_id=block_id,
            page_number=page_number,
            char_start=start,
            char_end=end,
        )
        identity = (block_id, start, end, spelling)
        occurrence_id = f"spcand_{_canonical_sha256({'source': source_identity.model_dump(mode='json'), 'locator': locator.model_dump(mode='json'), 'spelling': spelling})}"
        candidates_by_identity[identity] = CandidateOccurrenceV1(
            occurrence_id=occurrence_id,
            observed_spelling=spelling,
            normalized_lookup_label=" ".join(spelling.casefold().split()),
            candidate_kind="unclassified_identifier_candidate",
            recognition_rule=recognition_rule,  # type: ignore[arg-type]
            locator=locator,
        )

    for block in parsed.blocks:
        if block.id in omitted:
            continue
        path = tuple(part.strip() for part in block.section_path if part.strip())
        if path:
            section = sections_by_path.setdefault(
                path,
                {
                    "source_block_ids": [],
                    "pages": [],
                    "heading_evidence": [],
                },
            )
            section["source_block_ids"].append(block.id)  # type: ignore[union-attr]
            if block.page_number is not None:
                section["pages"].append(block.page_number)  # type: ignore[union-attr]
            if block.content_type is ContentType.HEADING:
                section["heading_evidence"].append(  # type: ignore[union-attr]
                    EvidenceLocatorV1(
                        block_id=block.id,
                        page_number=block.page_number,
                        char_start=0,
                        char_end=len(block.text),
                    )
                )

        if block.content_type is ContentType.HEADING:
            heading = block.text.strip().casefold()
            for kind, names in _STRUCTURE_HEADINGS.items():
                if heading not in names:
                    continue
                following = [
                    candidate
                    for candidate in parsed.blocks
                    if candidate.order > block.order
                ]
                content_ids: list[str] = []
                for candidate in following:
                    if candidate.content_type is ContentType.HEADING:
                        break
                    if candidate.id not in omitted and candidate.text.strip():
                        content_ids.append(candidate.id)
                structures.append(
                    StructuralListCandidateV1(
                        kind=kind,  # type: ignore[arg-type]
                        heading_block_id=block.id,
                        content_block_ids=content_ids,
                        status="candidate"
                        if content_ids
                        else "heading_without_entries",
                    )
                )

        # Table blocks are intentionally scanned as text, without pretending
        # that the parsed artifact preserves cell coordinates. Uppercase
        # phrases are assembled from lexical tokens, avoiding a bounded
        # arbitrary term count or a backtracking expression over full lines.
        identifiers = list(_UPPER_IDENTIFIER.finditer(block.text))
        for token in identifiers:
            record_candidate(
                block.id,
                block.page_number,
                token.start(),
                token.end(),
                token.group(0),
                "uppercase_identifier",
            )

        run_start = 0
        while run_start < len(identifiers):
            run_end = run_start + 1
            while run_end < len(identifiers):
                gap = block.text[
                    identifiers[run_end - 1].end() : identifiers[run_end].start()
                ]
                if not gap or not gap.isspace() or "\n" in gap or "\r" in gap:
                    break
                run_end += 1
            if run_end - run_start > 1:
                phrase_start = identifiers[run_start].start()
                phrase_end = identifiers[run_end - 1].end()
                phrase = block.text[phrase_start:phrase_end]
                record_candidate(
                    block.id,
                    block.page_number,
                    phrase_start,
                    phrase_end,
                    phrase,
                    "uppercase_phrase",
                )
            run_start = run_end

        # Keep parenthetical associations as syntactic candidates only. The
        # bounded parser scans each parenthetical region and does not attempt
        # to infer definitions or cap their inventory.
        token_index = 0
        for parenthetical in _PARENTHETICAL.finditer(block.text):
            while (
                token_index < len(identifiers)
                and identifiers[token_index].end() <= parenthetical.start()
            ):
                token_index += 1
            content = parenthetical.group("content").strip()
            previous = identifiers[token_index - 1] if token_index else None
            if (
                previous is not None
                and block.text[previous.end() : parenthetical.start()].isspace()
                and content
            ):
                label = previous.group(0)
                label_start, label_end = previous.span()
                associated = content
            else:
                content_tokens = list(_UPPER_IDENTIFIER.finditer(content))
                trailing = content_tokens[-1] if content_tokens else None
                if trailing is None or content[trailing.end() :].strip():
                    continue
                label = trailing.group(0)
                label_start = parenthetical.start("content") + trailing.start()
                label_end = parenthetical.start("content") + trailing.end()
                associated = content[: trailing.start()].strip()
                if not associated:
                    continue
            locator = EvidenceLocatorV1(
                block_id=block.id,
                page_number=block.page_number,
                char_start=min(label_start, parenthetical.start()),
                char_end=parenthetical.end(),
            )
            associations[(label, associated, block.id, label_start, label_end)] = (
                LiteralAssociationV1(
                    label_text=label,
                    associated_text=associated,
                    locator=locator,
                    association_kind="parenthetical_pattern_only",
                )
            )
            record_candidate(
                block.id,
                block.page_number,
                label_start,
                label_end,
                label,
                "parenthetical_label",
            )

        for pattern, recognition_rule in (
            (_MEASUREMENT_UNIT, "unit_after_measurement"),
            (_FORMULA_SHAPE, "formula_shape"),
        ):
            for match in pattern.finditer(block.text):
                start, end = (
                    match.span("unit")
                    if recognition_rule == "unit_after_measurement"
                    else match.span()
                )
                record_candidate(
                    block.id,
                    block.page_number,
                    start,
                    end,
                    block.text[start:end],
                    recognition_rule,
                )

    section_records: list[StructuralSectionCandidateV1] = []
    for path, values in sections_by_path.items():
        pages = values["pages"]
        section_records.append(
            StructuralSectionCandidateV1(
                heading_path=list(path),
                source_block_ids=values["source_block_ids"],
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None,
                heading_evidence=values["heading_evidence"],
            )
        )

    processed_ids = [block.id for block in parsed.blocks if block.id not in omitted]
    seed = DeterministicDiscoverySeedV1(
        schema_version=DETERMINISTIC_SEED_CONTRACT,
        seed_id="spseed_" + ("0" * 64),
        source_identity=source_identity,
        extractor_contract=DETERMINISTIC_SEED_IMPLEMENTATION,
        expected_source_block_count=len(parsed.blocks),
        processed_source_block_ids=processed_ids,
        omitted_source_block_ids=[
            block.id for block in parsed.blocks if block.id in omitted
        ],
        sections=section_records,
        explicit_structure_candidates=structures,
        candidate_occurrences=list(candidates_by_identity.values()),
        parenthetical_associations=list(associations.values()),
        candidate_scan_status="partial_semantic_classification",
    )
    return seed.model_copy(update={"seed_id": deterministic_seed_identity(seed)})


def export_json_schemas() -> dict[str, dict[str, object]]:
    """Return canonical JSON Schemas for the profile and matched extraction."""
    schemas = {
        DISCOVERY_PROFILE_CONTRACT: SemanticDiscoveryProfileV1.model_json_schema(),
        EXTRACTION_RESPONSE_CONTRACT: SourceExtractionResponseV1.model_json_schema(),
        DOCUMENT_AGGREGATION_RESPONSE_CONTRACT: DocumentDiscoveryAggregationResponseV1.model_json_schema(),
        DETERMINISTIC_SEED_CONTRACT: DeterministicDiscoverySeedV1.model_json_schema(),
    }
    for contract, schema in schemas.items():
        schema["$id"] = f"urn:seneca:{contract}"
    return schemas

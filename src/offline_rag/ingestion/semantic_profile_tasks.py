"""Task-scoped contracts and deterministic preparation for semantic profiles.

This module defines a newer, task-separated SP02 preparation contract. It does
not replace or reinterpret the frozen SP01 profile schemas or their historical
preflight artifacts.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from offline_rag.domain.blocks import ContentType, ParsedDocument
from offline_rag.ingestion.semantic_profile_discovery import (
    DerivationMethod,
    DeterministicDiscoverySeedV1,
    EvidenceLocatorV1,
    IdentifierKind,
    InventoryStatus,
    StructuralListCandidateV1,
    ValueStatus,
)

DOCUMENT_TOPIC_PARTITION_CONTRACT = (
    "semantic-source-document-topic-partition-response-v2"
)
DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT = (
    "semantic-source-document-discovery-whole-task-input-v2"
)
DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT = (
    "semantic-source-document-discovery-whole-response-v2"
)
DOCUMENT_DISCOVERY_SYNTHESIS_CONTRACT = (
    "semantic-source-document-discovery-synthesis-response-v2"
)
DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT = (
    "semantic-source-document-discovery-synthesis-task-input-v2"
)
DOCUMENT_TOPIC_ROLLUP_CONTRACT = "semantic-source-document-topic-rollup-response-v2"
DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT = (
    "semantic-source-document-topic-rollup-task-input-v2"
)
NAVIGATION_TASK_CONTRACT = "semantic-source-navigation-task-response-v2"
TERMINOLOGY_TASK_CONTRACT = "semantic-source-terminology-task-response-v2"
STRUCTURAL_ROW_INVENTORY_CONTRACT = "semantic-source-structural-row-inventory-v1"
DOCUMENT_TOPIC_TASK_INPUT_CONTRACT = "semantic-source-document-topic-task-input-v2"
NAVIGATION_TASK_INPUT_CONTRACT = "semantic-source-navigation-task-input-v2"
TERMINOLOGY_TASK_INPUT_CONTRACT = "semantic-source-terminology-task-input-v2"

NonEmptyStrictStr = Annotated[StrictStr, Field(min_length=1)]
PositiveStrictInt = Annotated[StrictInt, Field(ge=1)]
NonNegativeStrictInt = Annotated[StrictInt, Field(ge=0)]
ContextId = Annotated[StrictStr, Field(pattern=r"^ctx_[0-9]+$")]
CandidateId = Annotated[StrictStr, Field(pattern=r"^cand_[0-9]+$")]
SectionCandidateId = Annotated[StrictStr, Field(pattern=r"^sec_[0-9]+$")]
RowCandidateId = Annotated[StrictStr, Field(pattern=r"^row_[0-9]+$")]
TopicObservationId = Annotated[StrictStr, Field(pattern=r"^obs_[0-9]+$")]
PartitionId = Annotated[StrictStr, Field(pattern=r"^part_[0-9]+$")]
RollupId = Annotated[StrictStr, Field(pattern=r"^rollup_[0-9]+$")]
RowId = Annotated[StrictStr, Field(pattern=r"^sprow_[a-f0-9]{64}$")]


class StrictTaskModel(BaseModel):
    """Immutable strict base for task inputs and model responses."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class ContextualClaimV2[ValueT](StrictTaskModel):
    """A model claim citing host-issued context IDs rather than locators."""

    value: ValueT | None
    status: ValueStatus
    evidence_context_ids: list[ContextId]
    derivation_method: DerivationMethod

    @model_validator(mode="after")
    def validate_claim(self) -> ContextualClaimV2[ValueT]:
        if self.status in {
            ValueStatus.EXPLICIT_SOURCE,
            ValueStatus.DERIVED_SUPPORTED,
        } and (self.value is None or not self.evidence_context_ids):
            raise ValueError("supported claims require a value and source context")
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
            raise ValueError(f"{self.status.value} claims must have a null value")
        if self.status is ValueStatus.CONFLICTING and not self.evidence_context_ids:
            raise ValueError("conflicting claims require source context")
        return self


class TaskOmissionV2(StrictTaskModel):
    """One explicitly retained task-scope omission."""

    reason: NonEmptyStrictStr
    source_context_ids: list[ContextId] = Field(min_length=1)


class TaskInventoryV2[ItemT](StrictTaskModel):
    """Unbounded task inventory with explicit coverage and omissions."""

    status: InventoryStatus
    items: list[ItemT]
    omissions: list[TaskOmissionV2]

    @model_validator(mode="after")
    def validate_empty_inventory(self) -> TaskInventoryV2[ItemT]:
        if not self.items and self.status is InventoryStatus.COMPLETE:
            raise ValueError("empty inventory cannot claim complete coverage")
        if self.items and self.status in {
            InventoryStatus.UNAVAILABLE,
            InventoryStatus.INSPECTED_NOT_FOUND,
        }:
            raise ValueError("nonempty inventory cannot be unavailable or not found")
        return self


class TaskSourceContextV2(StrictTaskModel):
    """Model-facing source block with a compact, host-issued context ID."""

    context_id: ContextId
    physical_page: PositiveStrictInt | None
    section_path: list[StrictStr]
    content_type: Literal["heading", "text", "list", "table", "code"]
    source_text: NonEmptyStrictStr


class PrivateContextBindingV2(StrictTaskModel):
    """Private host mapping kept outside model-visible task payloads."""

    context_id: ContextId
    source_block_id: NonEmptyStrictStr
    source_order: NonNegativeStrictInt
    physical_page: PositiveStrictInt | None
    source_text: NonEmptyStrictStr


class DocumentTopicObservationV2(StrictTaskModel):
    """One concise source-supported topic observation for later synthesis."""

    topic: ContextualClaimV2[StrictStr]
    description: ContextualClaimV2[StrictStr]


class DocumentTopicPartitionTaskInputV2(StrictTaskModel):
    schema_version: Literal[DOCUMENT_TOPIC_TASK_INPUT_CONTRACT]
    partition_id: PartitionId
    source_contexts: list[TaskSourceContextV2]


class DocumentDiscoveryWholeTaskInputV2(StrictTaskModel):
    """Complete parsed source for a single discovery task when it fits."""

    schema_version: Literal[DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT]
    coverage_scope: Literal["complete_parsed_document"]
    source_contexts: list[TaskSourceContextV2]


class DocumentTopicPartitionResponseV2(StrictTaskModel):
    schema_version: Literal[DOCUMENT_TOPIC_PARTITION_CONTRACT]
    partition_id: PartitionId
    observations: TaskInventoryV2[DocumentTopicObservationV2]


class TopicObservationCueV2(StrictTaskModel):
    """Compact host identity for one source-grounded topic observation."""

    observation_id: TopicObservationId
    topic: ContextualClaimV2[StrictStr]
    description: ContextualClaimV2[StrictStr]


class DocumentTopicRollupTaskInputV2(StrictTaskModel):
    schema_version: Literal[DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT]
    rollup_id: RollupId
    topic_observations: list[TopicObservationCueV2]


class TopicRollupObservationV2(StrictTaskModel):
    """One compact topic observation with explicit input lineage."""

    input_observation_ids: list[TopicObservationId]
    topic: ContextualClaimV2[StrictStr]
    description: ContextualClaimV2[StrictStr]

    @model_validator(mode="after")
    def validate_input_ids(self) -> TopicRollupObservationV2:
        if not self.input_observation_ids:
            raise ValueError(
                "rollup observations must identify their input observations"
            )
        if len(set(self.input_observation_ids)) != len(self.input_observation_ids):
            raise ValueError("rollup input observation IDs must be unique")
        return self


class DocumentTopicRollupResponseV2(StrictTaskModel):
    schema_version: Literal[DOCUMENT_TOPIC_ROLLUP_CONTRACT]
    rollup_id: RollupId
    observations: list[TopicRollupObservationV2]


class ApplicabilityClaimsV2(StrictTaskModel):
    manufacturer: ContextualClaimV2[StrictStr]
    tool_or_instrument: ContextualClaimV2[StrictStr]
    revision: ContextualClaimV2[StrictStr]
    software_or_firmware: ContextualClaimV2[StrictStr]
    acquisition_mode: ContextualClaimV2[StrictStr]
    use_context: ContextualClaimV2[StrictStr]


class SynthesisTopicV2(StrictTaskModel):
    topic: ContextualClaimV2[StrictStr]
    description: ContextualClaimV2[StrictStr]


class DocumentDiscoveryFieldsV2(StrictTaskModel):
    """Shared discovery fields returned by complete or synthesized input."""

    original_title: ContextualClaimV2[StrictStr]
    descriptive_title: ContextualClaimV2[StrictStr]
    document_type: ContextualClaimV2[StrictStr]
    publisher_or_manufacturer: ContextualClaimV2[StrictStr]
    document_number: ContextualClaimV2[StrictStr]
    revision: ContextualClaimV2[StrictStr]
    language: ContextualClaimV2[StrictStr]
    primary_domain: ContextualClaimV2[StrictStr]
    secondary_domains: TaskInventoryV2[ContextualClaimV2[StrictStr]]
    primary_subjects: TaskInventoryV2[ContextualClaimV2[StrictStr]]
    secondary_subjects: TaskInventoryV2[ContextualClaimV2[StrictStr]]
    abstract: ContextualClaimV2[StrictStr]
    major_topics: TaskInventoryV2[SynthesisTopicV2]
    applicability: TaskInventoryV2[ApplicabilityClaimsV2]
    information_types: TaskInventoryV2[ContextualClaimV2[StrictStr]]
    limitations: TaskInventoryV2[ContextualClaimV2[StrictStr]]


class DocumentDiscoveryWholeResponseV2(DocumentDiscoveryFieldsV2):
    schema_version: Literal[DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT]


class DocumentDiscoverySynthesisTaskInputV2(StrictTaskModel):
    schema_version: Literal[DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT]
    topic_observations: list[TopicObservationCueV2]
    source_identity_contexts: list[TaskSourceContextV2]
    omissions: list[TaskOmissionV2]


class DocumentDiscoverySynthesisResponseV2(DocumentDiscoveryFieldsV2):
    schema_version: Literal[DOCUMENT_DISCOVERY_SYNTHESIS_CONTRACT]


class SectionDescriptionRequestV2(StrictTaskModel):
    section_candidate_id: SectionCandidateId
    heading_path: list[NonEmptyStrictStr]
    source_context_ids: list[ContextId]
    topic_observation_ids: list[TopicObservationId]


class OmittedSectionDescriptionV2(StrictTaskModel):
    """A section retained in navigation without generated prose."""

    section_candidate_id: SectionCandidateId
    reason: Literal[
        "heading_sufficient",
        "duplicate_or_redundant",
        "insufficient_source_context",
        "outside_selective_navigation_scope",
    ]


class NavigationRowCueV2(StrictTaskModel):
    row_candidate_id: RowCandidateId
    context_id: ContextId
    row_index: NonNegativeStrictInt
    roles: list[Literal["table", "table_of_contents", "glossary", "source_index"]]
    raw_row: NonEmptyStrictStr


class NavigationTaskInputV2(StrictTaskModel):
    schema_version: Literal[NAVIGATION_TASK_INPUT_CONTRACT]
    topic_observations: list[TopicObservationCueV2]
    source_contexts: list[TaskSourceContextV2]
    section_candidates: list[SectionDescriptionRequestV2]
    source_rows: list[NavigationRowCueV2]

    @model_validator(mode="after")
    def validate_references(self) -> NavigationTaskInputV2:
        observation_ids = [item.observation_id for item in self.topic_observations]
        if len(observation_ids) != len(set(observation_ids)):
            raise ValueError("navigation topic observation IDs must be unique")
        context_ids = [item.context_id for item in self.source_contexts]
        if len(context_ids) != len(set(context_ids)):
            raise ValueError("navigation source context IDs must be unique")
        section_ids = [item.section_candidate_id for item in self.section_candidates]
        if len(section_ids) != len(set(section_ids)):
            raise ValueError("navigation section candidate IDs must be unique")
        row_ids = [item.row_candidate_id for item in self.source_rows]
        if len(row_ids) != len(set(row_ids)):
            raise ValueError("navigation source row candidate IDs must be unique")

        available_observation_ids = set(observation_ids)
        available_context_ids = set(context_ids)
        for section in self.section_candidates:
            if not set(section.topic_observation_ids).issubset(
                available_observation_ids
            ):
                raise ValueError("section references an unavailable topic observation")
            if not set(section.source_context_ids).issubset(available_context_ids):
                raise ValueError("section references an unavailable heading context")
        for row in self.source_rows:
            if not set(row.roles).intersection(
                {"table_of_contents", "glossary", "source_index"}
            ):
                raise ValueError("navigation task rows must have a navigation role")
        return self


class SectionDescriptionResponseV2(StrictTaskModel):
    section_candidate_id: SectionCandidateId
    description: ContextualClaimV2[StrictStr]


class SourceNavigationReferenceV2(StrictTaskModel):
    """Model-facing source-authored entry using a compact row candidate ID."""

    source_row_candidate_id: RowCandidateId
    label: NonEmptyStrictStr
    printed_page_label: StrictStr | None


class BoundSourceNavigationReferenceV2(StrictTaskModel):
    """Host-bound source-authored reference; not a resolved destination."""

    source_row_candidate_id: RowCandidateId
    source_row_id: RowId
    label: NonEmptyStrictStr
    printed_page_label: StrictStr | None


class NavigationTaskResponseV2(StrictTaskModel):
    schema_version: Literal[NAVIGATION_TASK_CONTRACT]
    section_descriptions: list[SectionDescriptionResponseV2]
    omitted_section_descriptions: list[OmittedSectionDescriptionV2]
    source_navigation_references: list[SourceNavigationReferenceV2]

    @model_validator(mode="after")
    def validate_section_decisions(self) -> NavigationTaskResponseV2:
        decided_ids = [
            item.section_candidate_id for item in self.section_descriptions
        ] + [item.section_candidate_id for item in self.omitted_section_descriptions]
        if len(decided_ids) != len(set(decided_ids)):
            raise ValueError("each section candidate must have one navigation decision")
        return self


class TermCandidateCueV2(StrictTaskModel):
    """Compact candidate handle; it intentionally contains no source offsets."""

    candidate_id: CandidateId
    context_id: ContextId
    observed_spelling: NonEmptyStrictStr
    recognition_rule: Literal[
        "uppercase_identifier",
        "uppercase_phrase",
        "parenthetical_label",
        "unit_after_measurement",
        "formula_shape",
    ]
    occurrence_ordinal_in_context: PositiveStrictInt


class TerminologyTaskInputV2(StrictTaskModel):
    schema_version: Literal[TERMINOLOGY_TASK_INPUT_CONTRACT]
    partition_id: PartitionId
    source_contexts: list[TaskSourceContextV2]
    candidates: list[TermCandidateCueV2]


class TermApplicabilityV2(StrictTaskModel):
    manufacturer: ContextualClaimV2[StrictStr]
    tool_or_instrument: ContextualClaimV2[StrictStr]
    revision: ContextualClaimV2[StrictStr]
    software_or_firmware: ContextualClaimV2[StrictStr]
    acquisition_mode: ContextualClaimV2[StrictStr]
    use_context: ContextualClaimV2[StrictStr]


class TermRelatedConceptV2(StrictTaskModel):
    label: ContextualClaimV2[StrictStr]
    relationship: ContextualClaimV2[StrictStr]


class TermSenseObservationV2(StrictTaskModel):
    observed_label: NonEmptyStrictStr
    candidate_ids: list[CandidateId]
    identifier_kind: ContextualClaimV2[IdentifierKind]
    exact_source_expansion: ContextualClaimV2[StrictStr]
    preferred_concept_or_measurement: ContextualClaimV2[StrictStr]
    definition: ContextualClaimV2[StrictStr]
    quantity_or_property_kind: ContextualClaimV2[StrictStr]
    source_unit: ContextualClaimV2[StrictStr]
    applicability: TermApplicabilityV2
    verified_aliases: list[ContextualClaimV2[StrictStr]]
    related_concepts: list[TermRelatedConceptV2]

    @model_validator(mode="after")
    def validate_candidate_binding(self) -> TermSenseObservationV2:
        if not self.candidate_ids:
            raise ValueError("a classified source sense must reference a candidate")
        if len(set(self.candidate_ids)) != len(self.candidate_ids):
            raise ValueError("candidate references must be unique within a sense")
        return self


class NewLiteralOccurrenceV2(StrictTaskModel):
    """New discovery anchored by a literal quote, never a generated offset."""

    context_id: ContextId
    observed_spelling: NonEmptyStrictStr
    exact_source_quote: NonEmptyStrictStr


class NewTermObservationV2(StrictTaskModel):
    observed_label: NonEmptyStrictStr
    identifier_kind: ContextualClaimV2[IdentifierKind]
    exact_source_expansion: ContextualClaimV2[StrictStr]
    preferred_concept_or_measurement: ContextualClaimV2[StrictStr]
    definition: ContextualClaimV2[StrictStr]
    quantity_or_property_kind: ContextualClaimV2[StrictStr]
    source_unit: ContextualClaimV2[StrictStr]
    applicability: TermApplicabilityV2
    occurrences: list[NewLiteralOccurrenceV2]

    @model_validator(mode="after")
    def validate_new_occurrences(self) -> NewTermObservationV2:
        if not self.occurrences:
            raise ValueError("new term observations require literal source occurrences")
        if any(
            item.observed_spelling != self.observed_label for item in self.occurrences
        ):
            raise ValueError("new term occurrence spelling must match its label")
        return self


class TermConflictObservationV2(StrictTaskModel):
    candidate_ids: list[CandidateId]
    interpretations: list[TermSenseObservationV2]
    evidence_context_ids: list[ContextId]

    @model_validator(mode="after")
    def validate_conflict(self) -> TermConflictObservationV2:
        if not self.candidate_ids:
            raise ValueError("conflicts must reference a source candidate")
        if len(self.interpretations) < 2:
            raise ValueError("conflicts must preserve at least two interpretations")
        if not self.evidence_context_ids:
            raise ValueError("conflicts require source context")
        interpreted_candidate_ids = {
            candidate_id
            for interpretation in self.interpretations
            for candidate_id in interpretation.candidate_ids
        }
        if interpreted_candidate_ids != set(self.candidate_ids):
            raise ValueError("conflict interpretations must bind its exact candidates")
        return self


class TerminologyTaskResponseV2(StrictTaskModel):
    schema_version: Literal[TERMINOLOGY_TASK_CONTRACT]
    partition_id: PartitionId
    senses: list[TermSenseObservationV2]
    non_identifier_candidate_ids: list[CandidateId]
    unresolved_candidate_ids: list[CandidateId]
    newly_discovered_terms: TaskInventoryV2[NewTermObservationV2]
    conflicts: list[TermConflictObservationV2]

    @model_validator(mode="after")
    def validate_candidate_dispositions(self) -> TerminologyTaskResponseV2:
        sense_counts = Counter(
            candidate for sense in self.senses for candidate in sense.candidate_ids
        )
        classified = set(sense_counts)
        non_identifier = set(self.non_identifier_candidate_ids)
        unresolved = set(self.unresolved_candidate_ids)
        conflict_candidates = {
            candidate
            for conflict in self.conflicts
            for candidate in conflict.candidate_ids
        }
        conflict_candidate_occurrences = [
            candidate
            for conflict in self.conflicts
            for candidate in conflict.candidate_ids
        ]
        if len(non_identifier) != len(self.non_identifier_candidate_ids):
            raise ValueError("non-identifier candidate IDs must be unique")
        if len(unresolved) != len(self.unresolved_candidate_ids):
            raise ValueError("unresolved candidate IDs must be unique")
        if len(conflict_candidates) != len(conflict_candidate_occurrences):
            raise ValueError("a candidate may appear in only one conflict record")
        if (
            non_identifier & unresolved
            or non_identifier & classified
            or unresolved & classified
            or non_identifier & conflict_candidates
            or unresolved & conflict_candidates
        ):
            raise ValueError("candidate dispositions must not contradict one another")
        if any(
            count > 1 and candidate_id not in conflict_candidates
            for candidate_id, count in sense_counts.items()
        ):
            raise ValueError("multiple candidate senses require an explicit conflict")
        return self


class StructuralRowV1(StrictTaskModel):
    """Literal newline-delimited row with block provenance, not inferred cells."""

    row_id: RowId
    source_block_id: NonEmptyStrictStr
    physical_page: PositiveStrictInt | None
    section_path: list[StrictStr]
    row_index: NonNegativeStrictInt
    char_start: NonNegativeStrictInt
    char_end: PositiveStrictInt
    row_text: NonEmptyStrictStr
    roles: list[Literal["table", "table_of_contents", "glossary", "source_index"]]
    cell_boundaries_available: Literal[False]

    @model_validator(mode="after")
    def validate_row_span(self) -> StructuralRowV1:
        if self.char_end <= self.char_start:
            raise ValueError("structural row span must be nonempty")
        return self


class StructuralRowInventoryV1(StrictTaskModel):
    schema_version: Literal[STRUCTURAL_ROW_INVENTORY_CONTRACT]
    parsed_artifact_id: NonEmptyStrictStr
    rows: list[StructuralRowV1]
    table_block_count: NonNegativeStrictInt
    row_level_only: Literal[True]


class NavigationResolutionV2(StrictTaskModel):
    """Host-resolved physical target, separate from source-authored TOC data."""

    source_row_id: RowId
    source_evidence: EvidenceLocatorV1
    label: NonEmptyStrictStr
    printed_page_label: StrictStr | None
    status: Literal["resolved", "ambiguous", "unresolved"]
    resolution_basis: Literal[
        "printed_page_mapping_and_heading",
        "unique_heading_text",
        "ambiguous_heading_text",
        "no_matching_heading",
    ]
    physical_destinations: list[EvidenceLocatorV1]

    @model_validator(mode="after")
    def validate_resolution(self) -> NavigationResolutionV2:
        if self.status == "resolved" and len(self.physical_destinations) != 1:
            raise ValueError("resolved navigation requires exactly one destination")
        if self.status == "ambiguous" and len(self.physical_destinations) < 2:
            raise ValueError("ambiguous navigation requires multiple candidates")
        if self.status == "unresolved" and self.physical_destinations:
            raise ValueError("unresolved navigation cannot contain destinations")
        return self


class StageTokenBudgetV2(StrictTaskModel):
    """Context accounting used by task-specific preflight, not a call count."""

    effective_context_tokens: PositiveStrictInt
    output_reservation_tokens: NonNegativeStrictInt
    schema_overhead_tokens: NonNegativeStrictInt
    safety_margin_tokens: NonNegativeStrictInt

    @property
    def input_budget_tokens(self) -> int:
        remainder = (
            self.effective_context_tokens
            - self.output_reservation_tokens
            - self.schema_overhead_tokens
            - self.safety_margin_tokens
        )
        if remainder <= 0:
            raise ValueError("stage reservations leave no input budget")
        return remainder


@dataclass(frozen=True)
class StructuralUnitV2:
    """Contiguous source blocks sharing a structural path prefix."""

    section_prefix: tuple[str, ...]
    block_ids: tuple[str, ...]


@dataclass(frozen=True)
class StructuralPartitionPlanV2:
    """Deterministic complete-document or section-aware partition proposal."""

    strategy: Literal["complete_document", "structural_partitions"]
    partitions: tuple[tuple[str, ...], ...]
    unfit_block_ids: tuple[str, ...]
    measured_input_tokens: tuple[int, ...]


@dataclass(frozen=True)
class DiscoveryAggregationPlanV2:
    """Exact-input preflight for direct or hierarchical topic synthesis."""

    strategy: Literal["direct_synthesis", "hierarchical_rollup", "blocked"]
    synthesis_input_tokens: int
    rollup_batches: tuple[tuple[str, ...], ...]
    rollup_batch_input_tokens: tuple[int, ...]
    passthrough_observation_ids: tuple[str, ...]
    unfit_observation_ids: tuple[str, ...]
    maximum_rollup_calls: int


@dataclass(frozen=True)
class MatchedSourcePartitionPlanV2:
    """Common source partitions measured independently for every model arm."""

    strategy: Literal["complete_document", "structural_partitions"]
    arm_names: tuple[str, ...]
    partitions: tuple[tuple[str, ...], ...]
    unfit_block_ids: tuple[str, ...]
    measured_input_tokens_by_arm: tuple[tuple[str, tuple[int, ...]], ...]


@dataclass(frozen=True)
class NavigationTaskBatchV2:
    """One shared navigation batch with exact per-arm input measurements."""

    task_kind: Literal["section_descriptions", "source_navigation_rows"]
    candidate_ids: tuple[str, ...]
    measured_input_tokens_by_arm: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class NavigationBatchPlanV2:
    """Common exact-count navigation batches and explicitly unfit candidates."""

    batches: tuple[NavigationTaskBatchV2, ...]
    unfit_section_candidate_ids: tuple[str, ...]
    unfit_row_candidate_ids: tuple[str, ...]


@dataclass(frozen=True)
class TopicConsolidationResultV2:
    """Exact-duplicate host consolidation with merged source references."""

    observations: tuple[DocumentTopicObservationV2, ...]
    exact_duplicate_count: int


def _canonical_hash(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def create_task_contexts(
    parsed: ParsedDocument,
) -> tuple[list[TaskSourceContextV2], list[PrivateContextBindingV2]]:
    """Create compact model context IDs and a separate exact host binding."""
    model_contexts: list[TaskSourceContextV2] = []
    private_bindings: list[PrivateContextBindingV2] = []
    for block in parsed.blocks:
        context_id = f"ctx_{block.order + 1}"
        model_contexts.append(
            TaskSourceContextV2(
                context_id=context_id,
                physical_page=block.page_number,
                section_path=block.section_path,
                content_type=block.content_type.value,
                source_text=block.text,
            )
        )
        private_bindings.append(
            PrivateContextBindingV2(
                context_id=context_id,
                source_block_id=block.id,
                source_order=block.order,
                physical_page=block.page_number,
                source_text=block.text,
            )
        )
    return model_contexts, private_bindings


def build_compact_term_candidate_cues(
    parsed: ParsedDocument,
    seed: DeterministicDiscoverySeedV1,
    *,
    parsed_sha256: str,
) -> tuple[
    list[TermCandidateCueV2],
    list[TaskSourceContextV2],
    list[PrivateContextBindingV2],
    dict[str, str],
]:
    """Reference every seed occurrence without sending its host locator fields."""
    from offline_rag.ingestion.semantic_profile_discovery import (
        validate_seed_source_binding,
    )

    validate_seed_source_binding(seed, parsed, parsed_sha256=parsed_sha256)
    model_contexts, bindings = create_task_contexts(parsed)
    context_id_by_block = {
        binding.source_block_id: binding.context_id for binding in bindings
    }
    blocks_by_id = {block.id: block for block in parsed.blocks}
    candidates = sorted(
        seed.candidate_occurrences,
        key=lambda item: (
            blocks_by_id[item.locator.block_id].order,
            item.locator.char_start or 0,
            item.locator.char_end or 0,
            item.occurrence_id,
        ),
    )
    ordinals: defaultdict[tuple[str, str], int] = defaultdict(int)
    cues: list[TermCandidateCueV2] = []
    candidate_id_to_occurrence_id: dict[str, str] = {}
    for index, candidate in enumerate(candidates, start=1):
        block_id = candidate.locator.block_id
        ordinal_key = (block_id, candidate.observed_spelling)
        ordinals[ordinal_key] += 1
        candidate_id = f"cand_{index}"
        cues.append(
            TermCandidateCueV2(
                candidate_id=candidate_id,
                context_id=context_id_by_block[block_id],
                observed_spelling=candidate.observed_spelling,
                recognition_rule=candidate.recognition_rule,
                occurrence_ordinal_in_context=ordinals[ordinal_key],
            )
        )
        candidate_id_to_occurrence_id[candidate_id] = candidate.occurrence_id
    return cues, model_contexts, bindings, candidate_id_to_occurrence_id


def build_terminology_task_input(
    partition_id: str,
    *,
    source_contexts: list[TaskSourceContextV2],
    candidates: list[TermCandidateCueV2],
) -> TerminologyTaskInputV2:
    """Bind partition candidates and retain candidate-free source contexts.

    Candidate-free contexts are deliberate: the model may discover identifiers
    that deterministic extraction did not recognize.
    """
    context_ids = [context.context_id for context in source_contexts]
    if len(context_ids) != len(set(context_ids)):
        raise ValueError("terminology task context IDs must be unique")
    allowed_context_ids = set(context_ids)
    if any(candidate.context_id not in allowed_context_ids for candidate in candidates):
        raise ValueError("terminology candidate is outside its source partition")
    candidate_ids = [candidate.candidate_id for candidate in candidates]
    if len(candidate_ids) != len(set(candidate_ids)):
        raise ValueError("terminology task candidate IDs must be unique")
    return TerminologyTaskInputV2(
        schema_version=TERMINOLOGY_TASK_INPUT_CONTRACT,
        partition_id=partition_id,
        source_contexts=source_contexts,
        candidates=candidates,
    )


def build_navigation_row_cues(
    source_rows: list[StructuralRowV1],
    *,
    context_id_by_block: dict[str, str],
) -> tuple[list[NavigationRowCueV2], dict[str, str]]:
    """Build short model IDs and a separate durable row-identity binding."""
    cues: list[NavigationRowCueV2] = []
    candidate_to_row_id: dict[str, str] = {}
    seen_row_ids: set[str] = set()
    for index, row in enumerate(source_rows, start=1):
        if row.row_id in seen_row_ids:
            raise ValueError("structural row identities must be unique")
        seen_row_ids.add(row.row_id)
        context_id = context_id_by_block.get(row.source_block_id)
        if context_id is None:
            raise ValueError("navigation source row has no task context binding")
        candidate_id = f"row_{index}"
        cues.append(
            NavigationRowCueV2(
                row_candidate_id=candidate_id,
                context_id=context_id,
                row_index=row.row_index,
                roles=row.roles,
                raw_row=row.row_text,
            )
        )
        candidate_to_row_id[candidate_id] = row.row_id
    return cues, candidate_to_row_id


def build_topic_observation_cues(
    observations: list[DocumentTopicObservationV2],
) -> tuple[list[TopicObservationCueV2], dict[str, DocumentTopicObservationV2]]:
    """Assign compact task-local IDs while retaining host-side source records."""
    cues: list[TopicObservationCueV2] = []
    binding: dict[str, DocumentTopicObservationV2] = {}
    for index, observation in enumerate(observations, start=1):
        observation_id = f"obs_{index}"
        cues.append(
            TopicObservationCueV2(
                observation_id=observation_id,
                topic=observation.topic,
                description=observation.description,
            )
        )
        binding[observation_id] = observation
    return cues, binding


def build_section_description_requests(
    seed: DeterministicDiscoverySeedV1,
    topic_observations: list[TopicObservationCueV2],
    *,
    context_id_by_block: dict[str, str],
) -> tuple[list[SectionDescriptionRequestV2], dict[str, int]]:
    """Bind compact discovery observations to deterministic source sections."""
    context_to_block = {
        context_id: block_id for block_id, context_id in context_id_by_block.items()
    }
    if len(context_to_block) != len(context_id_by_block):
        raise ValueError("source block context IDs must be unique")
    observation_ids = [item.observation_id for item in topic_observations]
    if len(observation_ids) != len(set(observation_ids)):
        raise ValueError("topic observation IDs must be unique")
    for observation in topic_observations:
        evidence_context_ids = set(observation.topic.evidence_context_ids)
        evidence_context_ids.update(observation.description.evidence_context_ids)
        if not evidence_context_ids.issubset(context_to_block):
            raise ValueError("topic observation cites an unknown source context")
    requests: list[SectionDescriptionRequestV2] = []
    section_candidate_indices: dict[str, int] = {}
    for index, section in enumerate(seed.sections, start=1):
        candidate_id = f"sec_{index}"
        section_blocks = set(section.source_block_ids)
        if not section_blocks.issubset(context_id_by_block):
            raise ValueError("section references a block without a context binding")
        if any(
            locator.block_id not in context_id_by_block
            for locator in section.heading_evidence
        ):
            raise ValueError("section heading evidence lacks a context binding")
        heading_context_ids = list(
            dict.fromkeys(
                context_id_by_block[locator.block_id]
                for locator in section.heading_evidence
                if locator.block_id in context_id_by_block
            )
        )
        section_contexts = {
            context_id_by_block[block_id]
            for block_id in section_blocks
            if block_id in context_id_by_block
        }
        observation_ids = [
            observation.observation_id
            for observation in topic_observations
            if (
                set(observation.topic.evidence_context_ids)
                | set(observation.description.evidence_context_ids)
            )
            & section_contexts
        ]
        requests.append(
            SectionDescriptionRequestV2(
                section_candidate_id=candidate_id,
                heading_path=section.heading_path,
                source_context_ids=heading_context_ids,
                topic_observation_ids=observation_ids,
            )
        )
        section_candidate_indices[candidate_id] = index - 1

    referenced_contexts = {
        context_id for request in requests for context_id in request.source_context_ids
    }
    if not referenced_contexts.issubset(context_to_block):
        raise ValueError("section request references an unknown source context")
    return requests, section_candidate_indices


def build_navigation_task_input(
    *,
    section_requests: list[SectionDescriptionRequestV2],
    topic_observations: list[TopicObservationCueV2],
    source_contexts: list[TaskSourceContextV2],
    source_rows: list[NavigationRowCueV2],
) -> NavigationTaskInputV2:
    """Build a compact navigation payload from headings, observations and rows.

    Source text is limited to heading contexts referenced by the section
    requests. Navigation rows carry their literal row text. Topic observations
    are included only when a requested section references them; their source
    context IDs retain the earlier task's host-bound evidence provenance.
    """
    section_ids = [item.section_candidate_id for item in section_requests]
    if len(section_ids) != len(set(section_ids)):
        raise ValueError("navigation section candidate IDs must be unique")
    observation_by_id = {item.observation_id: item for item in topic_observations}
    if len(observation_by_id) != len(topic_observations):
        raise ValueError("navigation topic observation IDs must be unique")
    context_by_id = {item.context_id: item for item in source_contexts}
    if len(context_by_id) != len(source_contexts):
        raise ValueError("navigation source context IDs must be unique")
    row_ids = [item.row_candidate_id for item in source_rows]
    if len(row_ids) != len(set(row_ids)):
        raise ValueError("navigation source row candidate IDs must be unique")

    required_context_ids: set[str] = set()
    required_observation_ids: set[str] = set()
    for request in section_requests:
        required_context_ids.update(request.source_context_ids)
        required_observation_ids.update(request.topic_observation_ids)
    for cue in source_rows:
        if not set(cue.roles).intersection(
            {"table_of_contents", "glossary", "source_index"}
        ):
            raise ValueError("navigation task rows must have a navigation role")

    missing_contexts = required_context_ids - context_by_id.keys()
    if missing_contexts:
        raise ValueError("navigation section references an unavailable heading context")
    missing_observations = required_observation_ids - observation_by_id.keys()
    if missing_observations:
        raise ValueError(
            "navigation section references an unavailable topic observation"
        )

    compact_contexts = [
        context_by_id[context_id]
        for context_id in context_by_id
        if context_id in required_context_ids
    ]
    compact_observations = [
        observation_by_id[observation_id]
        for observation_id in observation_by_id
        if observation_id in required_observation_ids
    ]
    return NavigationTaskInputV2(
        schema_version=NAVIGATION_TASK_INPUT_CONTRACT,
        topic_observations=compact_observations,
        source_contexts=compact_contexts,
        section_candidates=section_requests,
        source_rows=source_rows,
    )


def navigation_allowed_context_ids(task_input: NavigationTaskInputV2) -> set[str]:
    """Return host-bound evidence-context IDs available to navigation output."""
    context_ids = {item.context_id for item in task_input.source_contexts}
    for observation in task_input.topic_observations:
        context_ids.update(observation.topic.evidence_context_ids)
        context_ids.update(observation.description.evidence_context_ids)
    context_ids.update(item.context_id for item in task_input.source_rows)
    return context_ids


def consolidate_exact_topic_observations(
    observations: list[DocumentTopicObservationV2],
    *,
    allowed_context_ids: set[str],
) -> TopicConsolidationResultV2:
    """Deduplicate only byte-equivalent semantic claims and retain provenance.

    No paraphrase or meaning-based merge is performed. Duplicate claims union
    their supporting context IDs in first-seen order.
    """
    consolidated: list[DocumentTopicObservationV2] = []
    index_by_key: dict[str, int] = {}
    duplicate_count = 0
    for observation in observations:
        used_context_ids = set(observation.topic.evidence_context_ids)
        used_context_ids.update(observation.description.evidence_context_ids)
        if not used_context_ids.issubset(allowed_context_ids):
            raise ValueError("topic observation cites context outside the source")
        key = _canonical_hash(
            {
                "topic": {
                    "value": observation.topic.value,
                    "status": observation.topic.status.value,
                    "derivation_method": observation.topic.derivation_method.value,
                },
                "description": {
                    "value": observation.description.value,
                    "status": observation.description.status.value,
                    "derivation_method": observation.description.derivation_method.value,
                },
            }
        )
        existing_index = index_by_key.get(key)
        if existing_index is None:
            index_by_key[key] = len(consolidated)
            consolidated.append(observation)
            continue

        duplicate_count += 1
        existing = consolidated[existing_index]
        topic_context_ids = list(
            dict.fromkeys(
                [
                    *existing.topic.evidence_context_ids,
                    *observation.topic.evidence_context_ids,
                ]
            )
        )
        description_context_ids = list(
            dict.fromkeys(
                [
                    *existing.description.evidence_context_ids,
                    *observation.description.evidence_context_ids,
                ]
            )
        )
        consolidated[existing_index] = DocumentTopicObservationV2(
            topic=existing.topic.model_copy(
                update={"evidence_context_ids": topic_context_ids}
            ),
            description=existing.description.model_copy(
                update={"evidence_context_ids": description_context_ids}
            ),
        )
    return TopicConsolidationResultV2(
        observations=tuple(consolidated),
        exact_duplicate_count=duplicate_count,
    )


def validate_topic_rollup_bindings(
    response: DocumentTopicRollupResponseV2,
    *,
    expected_rollup_id: str,
    input_observations: list[TopicObservationCueV2],
    allowed_context_ids: set[str],
) -> None:
    """Require complete, nonduplicated and actually reducing rollup lineage."""
    if response.rollup_id != expected_rollup_id:
        raise ValueError("rollup response identity does not match its task")
    input_by_id = {item.observation_id: item for item in input_observations}
    output_ids = [
        observation_id
        for observation in response.observations
        for observation_id in observation.input_observation_ids
    ]
    if len(output_ids) != len(set(output_ids)):
        raise ValueError("rollup input observations must appear exactly once")
    if set(output_ids) != set(input_by_id):
        raise ValueError("rollup response must account for every input observation")
    if len(response.observations) >= len(input_observations):
        raise ValueError("rollup response must reduce the observation count")

    for observation in response.observations:
        source_contexts: set[str] = set()
        for observation_id in observation.input_observation_ids:
            cue = input_by_id[observation_id]
            source_contexts.update(cue.topic.evidence_context_ids)
            source_contexts.update(cue.description.evidence_context_ids)
        used_contexts = set(observation.topic.evidence_context_ids)
        used_contexts.update(observation.description.evidence_context_ids)
        if not used_contexts.issubset(allowed_context_ids):
            raise ValueError("rollup cites context outside the document task")
        if not used_contexts.issubset(source_contexts):
            raise ValueError("rollup claim cites evidence outside its input lineage")


def bind_topic_rollup_output_cues(
    response: DocumentTopicRollupResponseV2,
    *,
    first_observation_ordinal: int = 1,
    input_lineage_by_id: dict[str, tuple[str, ...]] | None = None,
) -> tuple[list[TopicObservationCueV2], dict[str, tuple[str, ...]]]:
    """Prepare a validated rollup output for a later bounded level.

    The returned map is host-side lineage from compact new IDs to the immediate
    input observation IDs. Callers can recursively expand it without exposing
    durable artifact hashes to the model.
    """
    if first_observation_ordinal < 1:
        raise ValueError("observation ordinals must be positive")
    cues: list[TopicObservationCueV2] = []
    lineage: dict[str, tuple[str, ...]] = {}
    input_lineage = input_lineage_by_id or {}
    for offset, observation in enumerate(response.observations):
        observation_id = f"obs_{first_observation_ordinal + offset}"
        cues.append(
            TopicObservationCueV2(
                observation_id=observation_id,
                topic=observation.topic,
                description=observation.description,
            )
        )
        source_ids: list[str] = []
        for input_id in observation.input_observation_ids:
            source_ids.extend(input_lineage.get(input_id, (input_id,)))
        lineage[observation_id] = tuple(dict.fromkeys(source_ids))
    return cues, lineage


def plan_discovery_aggregation(
    topic_observations: list[TopicObservationCueV2],
    *,
    input_budget_tokens: int,
    measure_final_input_tokens: Callable[[list[TopicObservationCueV2]], int],
    measure_rollup_input_tokens: Callable[[list[TopicObservationCueV2]], int],
) -> DiscoveryAggregationPlanV2:
    """Preflight exact final synthesis, then pack ordered rollup batches.

    The measurement callbacks must count the complete stage-specific rendered
    request and schema framing. A successful rollup is separately validated to
    reduce its input-observation count, so subsequent hierarchy is finite. Its
    exact next-level request must still be recounted after each model response.
    """
    if input_budget_tokens <= 0:
        raise ValueError("aggregation input budget must be positive")
    observation_ids = [item.observation_id for item in topic_observations]
    if len(observation_ids) != len(set(observation_ids)):
        raise ValueError("topic observation IDs must be unique")

    def final_size(items: list[TopicObservationCueV2]) -> int:
        measured = measure_final_input_tokens(items)
        if measured < 0:
            raise ValueError("input token measurement cannot be negative")
        return measured

    def rollup_size(items: list[TopicObservationCueV2]) -> int:
        measured = measure_rollup_input_tokens(items)
        if measured < 0:
            raise ValueError("input token measurement cannot be negative")
        return measured

    final_tokens = final_size(topic_observations)
    if final_tokens <= input_budget_tokens:
        return DiscoveryAggregationPlanV2(
            strategy="direct_synthesis",
            synthesis_input_tokens=final_tokens,
            rollup_batches=(),
            rollup_batch_input_tokens=(),
            passthrough_observation_ids=(),
            unfit_observation_ids=(),
            maximum_rollup_calls=0,
        )

    if final_size([]) > input_budget_tokens:
        return DiscoveryAggregationPlanV2(
            strategy="blocked",
            synthesis_input_tokens=final_tokens,
            rollup_batches=(),
            rollup_batch_input_tokens=(),
            passthrough_observation_ids=(),
            unfit_observation_ids=tuple(
                cue.observation_id for cue in topic_observations
            ),
            maximum_rollup_calls=max(0, len(topic_observations) - 1),
        )

    batches: list[list[TopicObservationCueV2]] = []
    batch_tokens: list[int] = []
    passthrough: list[str] = []
    unfit: list[str] = []
    current: list[TopicObservationCueV2] = []
    for cue in topic_observations:
        candidate = [*current, cue]
        measured = rollup_size(candidate)
        if measured <= input_budget_tokens:
            current = candidate
            continue
        if len(current) >= 2:
            batches.append(current)
            batch_tokens.append(rollup_size(current))
            current = []
        elif current:
            passthrough.append(current[0].observation_id)
            current = []
        if rollup_size([cue]) > input_budget_tokens:
            unfit.append(cue.observation_id)
        else:
            current = [cue]

    if len(current) >= 2:
        batches.append(current)
        batch_tokens.append(rollup_size(current))
    elif current:
        # A lone tail remains available for the next dynamically measured
        # hierarchy level after this level's rollup outputs are known.
        passthrough.append(current[0].observation_id)

    if not batches:
        strategy: Literal["direct_synthesis", "hierarchical_rollup", "blocked"] = (
            "blocked"
        )
    else:
        strategy = "hierarchical_rollup"
    accounted = {
        observation_id
        for batch in batches
        for observation_id in (cue.observation_id for cue in batch)
    }
    accounted.update(passthrough)
    accounted.update(unfit)
    expected = {cue.observation_id for cue in topic_observations}
    if accounted != expected:
        raise ValueError("aggregation plan does not account for every observation")

    return DiscoveryAggregationPlanV2(
        strategy=strategy,
        synthesis_input_tokens=final_tokens,
        rollup_batches=tuple(
            tuple(cue.observation_id for cue in batch) for batch in batches
        ),
        rollup_batch_input_tokens=tuple(batch_tokens),
        passthrough_observation_ids=tuple(passthrough),
        unfit_observation_ids=tuple(unfit),
        maximum_rollup_calls=max(0, len(topic_observations) - 1),
    )


def validate_task_context_references(
    response: BaseModel,
    *,
    allowed_context_ids: set[str],
    allowed_candidate_ids: set[str] | None = None,
) -> None:
    """Reject response references outside the exact task payload."""
    payload = response.model_dump(mode="python")
    context_keys = {
        "evidence_context_ids",
        "source_context_ids",
        "context_ids",
        "context_id",
    }
    candidate_keys = {
        "candidate_ids",
        "candidate_id",
        "input_observation_ids",
        "non_identifier_candidate_ids",
        "unresolved_candidate_ids",
    }
    observed_contexts: set[str] = set()
    observed_candidates: set[str] = set()

    def visit(value: object, parent_key: str | None = None) -> None:
        if isinstance(value, dict):
            for key, nested in value.items():
                if key in context_keys:
                    if isinstance(nested, str):
                        observed_contexts.add(nested)
                    elif isinstance(nested, list):
                        observed_contexts.update(
                            item for item in nested if isinstance(item, str)
                        )
                elif key in candidate_keys:
                    if isinstance(nested, str):
                        observed_candidates.add(nested)
                    elif isinstance(nested, list):
                        observed_candidates.update(
                            item for item in nested if isinstance(item, str)
                        )
                else:
                    visit(nested, key)
        elif isinstance(value, list):
            for nested in value:
                visit(nested, parent_key)

    visit(payload)
    if not observed_contexts.issubset(allowed_context_ids):
        raise ValueError("response references a context outside its task input")
    if allowed_candidate_ids is not None and not observed_candidates.issubset(
        allowed_candidate_ids
    ):
        raise ValueError("response references a candidate outside its task input")


def resolve_new_literal_occurrence(
    parsed: ParsedDocument,
    bindings: list[PrivateContextBindingV2],
    occurrence: NewLiteralOccurrenceV2,
) -> tuple[Literal["resolved", "ambiguous", "unresolved"], EvidenceLocatorV1 | None]:
    """Resolve an exact quote mechanically; preserve repeated/unknown matches."""
    binding = next(
        (item for item in bindings if item.context_id == occurrence.context_id), None
    )
    if binding is None:
        return "unresolved", None
    if occurrence.exact_source_quote.count(occurrence.observed_spelling) != 1:
        return "ambiguous", None
    quote_positions = [
        match.start()
        for match in re.finditer(
            re.escape(occurrence.exact_source_quote), binding.source_text
        )
    ]
    if not quote_positions:
        return "unresolved", None
    if len(quote_positions) > 1:
        return "ambiguous", None
    quote_start = quote_positions[0]
    spelling_offset = occurrence.exact_source_quote.index(occurrence.observed_spelling)
    start = quote_start + spelling_offset
    block = next(
        (item for item in parsed.blocks if item.id == binding.source_block_id), None
    )
    if block is None:
        return "unresolved", None
    return (
        "resolved",
        EvidenceLocatorV1(
            block_id=block.id,
            page_number=block.page_number,
            char_start=start,
            char_end=start + len(occurrence.observed_spelling),
        ),
    )


def check_new_occurrence_against_seed(
    locator: EvidenceLocatorV1,
    *,
    observed_spelling: str,
    seed: DeterministicDiscoverySeedV1,
) -> Literal["not_in_seed", "already_seeded", "ambiguous"]:
    """Prevent model-discovered terms from duplicating a known seed occurrence.

    A nullable deterministic span cannot prove nonmembership when the same
    spelling occurs in that block, so the host retains an ambiguous result.
    """
    matching = [
        candidate
        for candidate in seed.candidate_occurrences
        if candidate.locator.block_id == locator.block_id
        and candidate.observed_spelling == observed_spelling
    ]
    for candidate in matching:
        if (
            candidate.locator.char_start == locator.char_start
            and candidate.locator.char_end == locator.char_end
        ):
            return "already_seeded"
    if any(candidate.locator.char_start is None for candidate in matching):
        return "ambiguous"
    return "not_in_seed"


def _row_identity(
    parsed_artifact_id: str,
    block_id: str,
    row_index: int,
    char_start: int,
    char_end: int,
    row_text: str,
) -> str:
    return "sprow_" + _canonical_hash(
        {
            "parsed_artifact_id": parsed_artifact_id,
            "block_id": block_id,
            "row_index": row_index,
            "char_start": char_start,
            "char_end": char_end,
            "row_text": row_text,
        }
    )


def extract_structural_rows(
    parsed: ParsedDocument,
    structure_candidates: list[StructuralListCandidateV1] | None = None,
) -> StructuralRowInventoryV1:
    """Extract literal table/list rows without inferring table cell boundaries."""
    parsed_artifact_id = parsed.parsed_artifact_id
    if not parsed_artifact_id:
        raise ValueError(
            "structural row extraction requires a parsed artifact identity"
        )
    available_block_ids = {block.id for block in parsed.blocks}
    roles_by_block: defaultdict[str, set[str]] = defaultdict(set)
    for block in parsed.blocks:
        if block.content_type is ContentType.TABLE:
            roles_by_block[block.id].add("table")

    for candidate in structure_candidates or []:
        role = {
            "table_of_contents": "table_of_contents",
            "glossary": "glossary",
            "back_of_book_index": "source_index",
        }[candidate.kind]
        for block_id in candidate.content_block_ids:
            if block_id not in available_block_ids:
                raise ValueError(
                    "structural candidate references an unknown source block"
                )
            roles_by_block[block_id].add(role)

    rows: list[StructuralRowV1] = []
    table_block_count = 0
    for block in parsed.blocks:
        roles = roles_by_block.get(block.id, set())
        if not roles:
            continue
        if block.content_type is ContentType.TABLE:
            table_block_count += 1
        offset = 0
        row_index = 0
        for line in block.text.splitlines(keepends=True):
            row_text = line.rstrip("\r\n")
            next_offset = offset + len(line)
            if row_text.strip():
                row_index += 1
                row_start = offset
                row_end = row_start + len(row_text)
                rows.append(
                    StructuralRowV1(
                        row_id=_row_identity(
                            parsed_artifact_id,
                            block.id,
                            row_index,
                            row_start,
                            row_end,
                            row_text,
                        ),
                        source_block_id=block.id,
                        physical_page=block.page_number,
                        section_path=block.section_path,
                        row_index=row_index,
                        char_start=row_start,
                        char_end=row_end,
                        row_text=row_text,
                        roles=sorted(roles),
                        cell_boundaries_available=False,
                    )
                )
            offset = next_offset
        if not block.text.splitlines(keepends=True) and block.text.strip():
            # Python yields no lines only for an empty string; retain a defensive
            # single-row path for unusual source block implementations.
            row_text = block.text
            rows.append(
                StructuralRowV1(
                    row_id=_row_identity(
                        parsed_artifact_id, block.id, 1, 0, len(row_text), row_text
                    ),
                    source_block_id=block.id,
                    physical_page=block.page_number,
                    section_path=block.section_path,
                    row_index=1,
                    char_start=0,
                    char_end=len(row_text),
                    row_text=row_text,
                    roles=sorted(roles),
                    cell_boundaries_available=False,
                )
            )

    return StructuralRowInventoryV1(
        schema_version=STRUCTURAL_ROW_INVENTORY_CONTRACT,
        parsed_artifact_id=parsed_artifact_id,
        rows=rows,
        table_block_count=table_block_count,
        row_level_only=True,
    )


def validate_navigation_response_bindings(
    response: NavigationTaskResponseV2,
    *,
    expected_section_candidate_ids: set[str],
    source_rows: list[StructuralRowV1],
    row_candidate_id_to_row_id: dict[str, str],
) -> None:
    """Bind model navigation labels to literal source rows and section inputs."""
    for section in response.section_descriptions:
        if section.section_candidate_id not in expected_section_candidate_ids:
            raise ValueError("navigation response cites an unknown section candidate")
    for section in response.omitted_section_descriptions:
        if section.section_candidate_id not in expected_section_candidate_ids:
            raise ValueError("navigation response cites an unknown section candidate")
    decided_section_ids = {
        item.section_candidate_id for item in response.section_descriptions
    } | {item.section_candidate_id for item in response.omitted_section_descriptions}
    if decided_section_ids != expected_section_candidate_ids:
        raise ValueError("navigation response must account for every section candidate")
    rows_by_id = {row.row_id: row for row in source_rows}
    for reference in response.source_navigation_references:
        row_id = row_candidate_id_to_row_id.get(reference.source_row_candidate_id)
        row = rows_by_id.get(row_id or "")
        if row is None:
            raise ValueError("navigation response cites an unknown row candidate")
        if reference.label not in row.row_text:
            raise ValueError("navigation label is not present in its source row")
        if (
            reference.printed_page_label is not None
            and reference.printed_page_label not in row.row_text
        ):
            raise ValueError("printed page label is not present in its source row")


def bind_navigation_references(
    response: NavigationTaskResponseV2,
    *,
    expected_section_candidate_ids: set[str],
    source_rows: list[StructuralRowV1],
    row_candidate_id_to_row_id: dict[str, str],
) -> list[BoundSourceNavigationReferenceV2]:
    """Resolve model row handles to source-authored host identities only."""
    validate_navigation_response_bindings(
        response,
        expected_section_candidate_ids=expected_section_candidate_ids,
        source_rows=source_rows,
        row_candidate_id_to_row_id=row_candidate_id_to_row_id,
    )
    return [
        BoundSourceNavigationReferenceV2(
            source_row_candidate_id=reference.source_row_candidate_id,
            source_row_id=row_candidate_id_to_row_id[reference.source_row_candidate_id],
            label=reference.label,
            printed_page_label=reference.printed_page_label,
        )
        for reference in response.source_navigation_references
    ]


def unaccounted_term_candidate_ids(
    response: TerminologyTaskResponseV2,
    *,
    expected_candidate_ids: set[str],
) -> list[str]:
    """Return candidates the model did not classify or explicitly preserve.

    The caller must retain these IDs as unclassified/omitted coverage; a
    nonempty response never implies complete candidate accounting.
    """
    cited = {
        candidate_id
        for sense in response.senses
        for candidate_id in sense.candidate_ids
    }
    cited.update(response.non_identifier_candidate_ids)
    cited.update(response.unresolved_candidate_ids)
    cited.update(
        candidate_id
        for conflict in response.conflicts
        for candidate_id in conflict.candidate_ids
    )
    if not cited.issubset(expected_candidate_ids):
        raise ValueError("terminology response references an unknown candidate")
    return sorted(expected_candidate_ids - cited)


def _normalized_heading(value: str) -> str:
    return " ".join(value.split()).casefold()


def resolve_navigation_destination(
    reference: BoundSourceNavigationReferenceV2,
    *,
    source_rows: list[StructuralRowV1],
    parsed: ParsedDocument,
    printed_to_physical_pages: dict[str, list[int]] | None = None,
) -> NavigationResolutionV2:
    """Resolve an authored page label separately from physical target pages."""
    rows_by_id = {row.row_id: row for row in source_rows}
    row = rows_by_id.get(reference.source_row_id)
    if row is None:
        raise ValueError("navigation reference is not bound to an available source row")
    if reference.label not in row.row_text:
        raise ValueError("navigation label is not present in its source row")
    if (
        reference.printed_page_label is not None
        and reference.printed_page_label not in row.row_text
    ):
        raise ValueError("printed page label is not present in its source row")

    expected_heading = _normalized_heading(reference.label)
    headings = [
        block
        for block in parsed.blocks
        if block.content_type is ContentType.HEADING
        and _normalized_heading(block.text) == expected_heading
    ]
    page_map = printed_to_physical_pages or {}
    mapped_pages = page_map.get(reference.printed_page_label or "")
    if reference.printed_page_label in page_map:
        if not mapped_pages:
            headings = []
        page_set = set(mapped_pages or [])
        headings = [block for block in headings if block.page_number in page_set]
        basis: Literal[
            "printed_page_mapping_and_heading",
            "unique_heading_text",
            "ambiguous_heading_text",
            "no_matching_heading",
        ] = "printed_page_mapping_and_heading"
    else:
        # A printed label such as "iv" or "12" is never treated as a physical
        # parser page. A unique heading can resolve independently of that label.
        basis = "unique_heading_text"

    row_locator = EvidenceLocatorV1(
        block_id=row.source_block_id,
        page_number=row.physical_page,
        char_start=row.char_start,
        char_end=row.char_end,
    )
    if not headings:
        return NavigationResolutionV2(
            source_row_id=row.row_id,
            source_evidence=row_locator,
            label=reference.label,
            printed_page_label=reference.printed_page_label,
            status="unresolved",
            resolution_basis="no_matching_heading",
            physical_destinations=[],
        )
    destinations = [
        EvidenceLocatorV1(
            block_id=block.id,
            page_number=block.page_number,
            char_start=0,
            char_end=len(block.text),
        )
        for block in headings
    ]
    if len(destinations) > 1:
        return NavigationResolutionV2(
            source_row_id=row.row_id,
            source_evidence=row_locator,
            label=reference.label,
            printed_page_label=reference.printed_page_label,
            status="ambiguous",
            resolution_basis="ambiguous_heading_text",
            physical_destinations=destinations,
        )
    return NavigationResolutionV2(
        source_row_id=row.row_id,
        source_evidence=row_locator,
        label=reference.label,
        printed_page_label=reference.printed_page_label,
        status="resolved",
        resolution_basis=basis,
        physical_destinations=destinations,
    )


def _contiguous_structural_units(
    parsed: ParsedDocument,
) -> list[StructuralUnitV2]:
    units: list[StructuralUnitV2] = []
    current_prefix: tuple[str, ...] | None = None
    current_ids: list[str] = []
    for block in parsed.blocks:
        path = tuple(block.section_path)
        prefix = path[:2] if len(path) >= 2 else path
        if current_prefix is not None and prefix != current_prefix:
            units.append(StructuralUnitV2(current_prefix, tuple(current_ids)))
            current_ids = []
        current_prefix = prefix
        current_ids.append(block.id)
    if current_prefix is not None:
        units.append(StructuralUnitV2(current_prefix, tuple(current_ids)))
    return units


def plan_source_partitions(
    parsed: ParsedDocument,
    *,
    input_budget_tokens: int,
    measure_input_tokens: Callable[[list[str]], int],
) -> StructuralPartitionPlanV2:
    """Prefer one complete-source request, then pack structural units exactly.

    ``measure_input_tokens`` must count the full rendered model input for the
    selected task, including its messages/template but excluding the separately
    reserved output, schema and safety tokens. No source text is clipped.
    """
    if input_budget_tokens <= 0:
        raise ValueError("input budget must be positive")
    if not parsed.blocks:
        return StructuralPartitionPlanV2(
            strategy="complete_document",
            partitions=(),
            unfit_block_ids=(),
            measured_input_tokens=(),
        )
    by_id = {block.id: block for block in parsed.blocks}
    all_ids = [block.id for block in parsed.blocks]
    if len(by_id) != len(all_ids):
        raise ValueError("parsed source block identities must be unique")
    whole_measure = measure_input_tokens(all_ids)
    if whole_measure < 0:
        raise ValueError("input token measurement cannot be negative")
    if whole_measure <= input_budget_tokens:
        return StructuralPartitionPlanV2(
            strategy="complete_document",
            partitions=(tuple(all_ids),),
            unfit_block_ids=(),
            measured_input_tokens=(whole_measure,),
        )

    # Split oversized chapter-level units at successively deeper structural
    # boundaries, then at whole block boundaries. Never split block text.
    pending = _contiguous_structural_units(parsed)
    fit_units: list[tuple[str, ...]] = []
    unfit: list[str] = []
    while pending:
        unit = pending.pop(0)
        block_ids = list(unit.block_ids)
        measure = measure_input_tokens(block_ids)
        if measure < 0:
            raise ValueError("input token measurement cannot be negative")
        if measure <= input_budget_tokens:
            fit_units.append(tuple(block_ids))
            continue
        blocks = [by_id[block_id] for block_id in block_ids]
        paths = [tuple(block.section_path) for block in blocks]
        max_depth = max((len(path) for path in paths), default=0)
        split_depth = max_depth
        child_groups: list[list[str]] = []
        if max_depth > 2:
            for block in blocks:
                path = tuple(block.section_path)
                child_key = path[:split_depth]
                if not child_groups:
                    child_groups.append([block.id])
                else:
                    previous = by_id[child_groups[-1][-1]]
                    previous_key = tuple(previous.section_path)[:split_depth]
                    if child_key == previous_key:
                        child_groups[-1].append(block.id)
                    else:
                        child_groups.append([block.id])
        if len(child_groups) <= 1:
            child_groups = [[block.id] for block in blocks]
        if len(child_groups) == 1 and child_groups[0] == block_ids:
            child_groups = [[block_id] for block_id in block_ids]
        for child in reversed(child_groups):
            child_measure = measure_input_tokens(child)
            if child_measure < 0:
                raise ValueError("input token measurement cannot be negative")
            if child_measure > input_budget_tokens and len(child) == 1:
                unfit.append(child[0])
            else:
                pending.insert(
                    0,
                    StructuralUnitV2(tuple(by_id[child[0]].section_path), tuple(child)),
                )

    # Greedily combine adjacent structural units while the actual task-specific
    # token counter confirms that their complete rendered input remains bounded.
    partitions: list[tuple[str, ...]] = []
    measured: list[int] = []
    current: list[str] = []
    for unit in fit_units:
        candidate = current + list(unit)
        candidate_measure = measure_input_tokens(candidate)
        if candidate_measure < 0:
            raise ValueError("input token measurement cannot be negative")
        if candidate_measure <= input_budget_tokens:
            current = candidate
            continue
        if current:
            partitions.append(tuple(current))
            measured.append(measure_input_tokens(current))
        current = list(unit)
        current_measure = measure_input_tokens(current)
        if current_measure < 0:
            raise ValueError("input token measurement cannot be negative")
        if current_measure <= input_budget_tokens:
            continue
        # A section-level unit that only becomes oversized after recursion is
        # represented as unfit rather than silently discarded or truncated.
        unfit.extend(current)
        current = []
    if current:
        partitions.append(tuple(current))
        measured.append(measure_input_tokens(current))

    observed_ids = [block_id for part in partitions for block_id in part] + unfit
    if sorted(observed_ids) != sorted(all_ids):
        raise ValueError("partition plan does not account for every source block")
    unfit.sort(key=lambda block_id: by_id[block_id].order)
    return StructuralPartitionPlanV2(
        strategy="structural_partitions",
        partitions=tuple(partitions),
        unfit_block_ids=tuple(unfit),
        measured_input_tokens=tuple(measured),
    )


def plan_matched_source_partitions(
    parsed: ParsedDocument,
    *,
    arm_input_budgets: dict[str, int],
    measure_input_tokens: Callable[[str, list[str]], int],
) -> MatchedSourcePartitionPlanV2:
    """Plan identical structural partitions that fit every model arm.

    The measurement callback counts one task's fully rendered input, schema
    framing and model-specific chat template for the named arm. Budgets are
    each arm's usable input ceiling after context, output, schema and safety
    reservations. The same block partitions are returned for all arms.
    """
    if not arm_input_budgets:
        raise ValueError("matched partition planning requires model arms")
    if any(not arm_name for arm_name in arm_input_budgets):
        raise ValueError("model arm names must be nonempty")
    if any(budget <= 0 for budget in arm_input_budgets.values()):
        raise ValueError("every model arm requires a positive input budget")
    arm_names = tuple(arm_input_budgets)

    def measured(block_ids: list[str]) -> dict[str, int]:
        result = {
            arm_name: measure_input_tokens(arm_name, block_ids)
            for arm_name in arm_names
        }
        if any(value < 0 for value in result.values()):
            raise ValueError("input token measurement cannot be negative")
        return result

    def fits(block_ids: list[str]) -> bool:
        return all(
            value <= arm_input_budgets[arm_name]
            for arm_name, value in measured(block_ids).items()
        )

    if not parsed.blocks:
        return MatchedSourcePartitionPlanV2(
            strategy="complete_document",
            arm_names=arm_names,
            partitions=(),
            unfit_block_ids=(),
            measured_input_tokens_by_arm=tuple((name, ()) for name in arm_names),
        )
    by_id = {block.id: block for block in parsed.blocks}
    all_ids = [block.id for block in parsed.blocks]
    if len(by_id) != len(all_ids):
        raise ValueError("parsed source block identities must be unique")

    whole_measurements = measured(all_ids)
    if all(
        value <= arm_input_budgets[arm_name]
        for arm_name, value in whole_measurements.items()
    ):
        return MatchedSourcePartitionPlanV2(
            strategy="complete_document",
            arm_names=arm_names,
            partitions=(tuple(all_ids),),
            unfit_block_ids=(),
            measured_input_tokens_by_arm=tuple(
                (arm_name, (whole_measurements[arm_name],)) for arm_name in arm_names
            ),
        )

    pending = _contiguous_structural_units(parsed)
    fit_units: list[tuple[str, ...]] = []
    unfit: list[str] = []
    while pending:
        unit = pending.pop(0)
        block_ids = list(unit.block_ids)
        if fits(block_ids):
            fit_units.append(tuple(block_ids))
            continue

        blocks = [by_id[block_id] for block_id in block_ids]
        max_depth = max((len(block.section_path) for block in blocks), default=0)
        child_groups: list[list[str]] = []
        if max_depth > 2:
            for block in blocks:
                child_key = tuple(block.section_path)[:max_depth]
                if not child_groups:
                    child_groups.append([block.id])
                    continue
                previous = by_id[child_groups[-1][-1]]
                previous_key = tuple(previous.section_path)[:max_depth]
                if child_key == previous_key:
                    child_groups[-1].append(block.id)
                else:
                    child_groups.append([block.id])
        if len(child_groups) <= 1 or (
            len(child_groups) == 1 and child_groups[0] == block_ids
        ):
            child_groups = [[block_id] for block_id in block_ids]

        for child in reversed(child_groups):
            if len(child) == 1 and not fits(child):
                unfit.append(child[0])
            else:
                pending.insert(
                    0,
                    StructuralUnitV2(tuple(by_id[child[0]].section_path), tuple(child)),
                )

    partitions: list[tuple[str, ...]] = []
    current: list[str] = []
    for unit in fit_units:
        candidate = current + list(unit)
        if fits(candidate):
            current = candidate
            continue
        if current:
            partitions.append(tuple(current))
        current = list(unit)
    if current:
        partitions.append(tuple(current))

    observed_ids = [block_id for part in partitions for block_id in part] + unfit
    if sorted(observed_ids) != sorted(all_ids):
        raise ValueError("matched partition plan does not cover every source block")
    order_by_id = {block.id: block.order for block in parsed.blocks}
    unfit.sort(key=order_by_id.__getitem__)
    measurements_by_arm = tuple(
        (
            arm_name,
            tuple(measured(list(partition))[arm_name] for partition in partitions),
        )
        for arm_name in arm_names
    )
    return MatchedSourcePartitionPlanV2(
        strategy="structural_partitions",
        arm_names=arm_names,
        partitions=tuple(partitions),
        unfit_block_ids=tuple(unfit),
        measured_input_tokens_by_arm=measurements_by_arm,
    )


def plan_navigation_batches(
    *,
    section_requests: list[SectionDescriptionRequestV2],
    topic_observations: list[TopicObservationCueV2],
    source_contexts: list[TaskSourceContextV2],
    source_rows: list[NavigationRowCueV2],
    arm_input_budgets: dict[str, int],
    measure_input_tokens: Callable[[str, NavigationTaskInputV2], int],
) -> NavigationBatchPlanV2:
    """Pack section decisions and authored navigation rows for every model.

    Sections and rows are batched independently. That keeps a large structural
    row inventory from multiplying heading/context payloads, while each section
    response still explicitly decides every candidate in its batch. The host
    resolves references after all row batches complete.
    """
    if not arm_input_budgets or any(
        not name or value <= 0 for name, value in arm_input_budgets.items()
    ):
        raise ValueError("navigation batching requires positive per-arm budgets")
    arm_names = tuple(arm_input_budgets)

    def measure(task_input: NavigationTaskInputV2) -> dict[str, int]:
        result = {
            arm_name: measure_input_tokens(arm_name, task_input)
            for arm_name in arm_names
        }
        if any(value < 0 for value in result.values()):
            raise ValueError("input token measurement cannot be negative")
        return result

    def fits(task_input: NavigationTaskInputV2) -> tuple[bool, dict[str, int]]:
        measured = measure(task_input)
        return (
            all(
                measured[arm_name] <= arm_input_budgets[arm_name]
                for arm_name in arm_names
            ),
            measured,
        )

    batches: list[NavigationTaskBatchV2] = []
    unfit_sections: list[str] = []
    unfit_rows: list[str] = []

    current_sections: list[SectionDescriptionRequestV2] = []
    for request in section_requests:
        candidate_sections = [*current_sections, request]
        task_input = build_navigation_task_input(
            section_requests=candidate_sections,
            topic_observations=topic_observations,
            source_contexts=source_contexts,
            source_rows=[],
        )
        is_fit, _ = fits(task_input)
        if is_fit:
            current_sections = candidate_sections
            continue
        if current_sections:
            prior_input = build_navigation_task_input(
                section_requests=current_sections,
                topic_observations=topic_observations,
                source_contexts=source_contexts,
                source_rows=[],
            )
            _, prior_measurements = fits(prior_input)
            batches.append(
                NavigationTaskBatchV2(
                    task_kind="section_descriptions",
                    candidate_ids=tuple(
                        item.section_candidate_id for item in current_sections
                    ),
                    measured_input_tokens_by_arm=tuple(
                        (name, prior_measurements[name]) for name in arm_names
                    ),
                )
            )
            current_sections = []
        single_input = build_navigation_task_input(
            section_requests=[request],
            topic_observations=topic_observations,
            source_contexts=source_contexts,
            source_rows=[],
        )
        is_single_fit, _ = fits(single_input)
        if is_single_fit:
            current_sections = [request]
        else:
            unfit_sections.append(request.section_candidate_id)

    if current_sections:
        final_input = build_navigation_task_input(
            section_requests=current_sections,
            topic_observations=topic_observations,
            source_contexts=source_contexts,
            source_rows=[],
        )
        _, final_measurements = fits(final_input)
        batches.append(
            NavigationTaskBatchV2(
                task_kind="section_descriptions",
                candidate_ids=tuple(
                    item.section_candidate_id for item in current_sections
                ),
                measured_input_tokens_by_arm=tuple(
                    (name, final_measurements[name]) for name in arm_names
                ),
            )
        )

    current_rows: list[NavigationRowCueV2] = []
    for row in source_rows:
        candidate_rows = [*current_rows, row]
        task_input = build_navigation_task_input(
            section_requests=[],
            topic_observations=[],
            source_contexts=[],
            source_rows=candidate_rows,
        )
        is_fit, _ = fits(task_input)
        if is_fit:
            current_rows = candidate_rows
            continue
        if current_rows:
            prior_input = build_navigation_task_input(
                section_requests=[],
                topic_observations=[],
                source_contexts=[],
                source_rows=current_rows,
            )
            _, prior_measurements = fits(prior_input)
            batches.append(
                NavigationTaskBatchV2(
                    task_kind="source_navigation_rows",
                    candidate_ids=tuple(item.row_candidate_id for item in current_rows),
                    measured_input_tokens_by_arm=tuple(
                        (name, prior_measurements[name]) for name in arm_names
                    ),
                )
            )
            current_rows = []
        single_input = build_navigation_task_input(
            section_requests=[],
            topic_observations=[],
            source_contexts=[],
            source_rows=[row],
        )
        is_single_fit, _ = fits(single_input)
        if is_single_fit:
            current_rows = [row]
        else:
            unfit_rows.append(row.row_candidate_id)

    if current_rows:
        final_input = build_navigation_task_input(
            section_requests=[],
            topic_observations=[],
            source_contexts=[],
            source_rows=current_rows,
        )
        _, final_measurements = fits(final_input)
        batches.append(
            NavigationTaskBatchV2(
                task_kind="source_navigation_rows",
                candidate_ids=tuple(item.row_candidate_id for item in current_rows),
                measured_input_tokens_by_arm=tuple(
                    (name, final_measurements[name]) for name in arm_names
                ),
            )
        )

    return NavigationBatchPlanV2(
        batches=tuple(batches),
        unfit_section_candidate_ids=tuple(unfit_sections),
        unfit_row_candidate_ids=tuple(unfit_rows),
    )


def export_task_json_schemas() -> dict[str, dict[str, object]]:
    """Export new task contracts without modifying historical SP01 schemas."""
    models: tuple[type[BaseModel], ...] = (
        DocumentDiscoveryWholeTaskInputV2,
        DocumentDiscoveryWholeResponseV2,
        DocumentTopicPartitionTaskInputV2,
        DocumentTopicPartitionResponseV2,
        DocumentDiscoverySynthesisTaskInputV2,
        DocumentDiscoverySynthesisResponseV2,
        DocumentTopicRollupTaskInputV2,
        DocumentTopicRollupResponseV2,
        NavigationTaskInputV2,
        NavigationTaskResponseV2,
        TerminologyTaskInputV2,
        TerminologyTaskResponseV2,
        StructuralRowInventoryV1,
    )
    schemas: dict[str, dict[str, object]] = {}
    for model in models:
        contract = model.model_fields.get("schema_version")
        if contract is None:
            raise ValueError(f"{model.__name__} is missing a schema identity")
        values = get_args(contract.annotation)
        if len(values) != 1 or not isinstance(values[0], str):
            raise ValueError(f"{model.__name__} has an invalid schema identity")
        contract_id = values[0]
        schema = model.model_json_schema()
        schema["$id"] = f"urn:seneca:{contract_id}"
        schemas[contract_id] = schema
    return schemas


__all__ = [
    "DOCUMENT_DISCOVERY_SYNTHESIS_CONTRACT",
    "DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT",
    "DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT",
    "DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT",
    "DOCUMENT_TOPIC_PARTITION_CONTRACT",
    "DOCUMENT_TOPIC_ROLLUP_CONTRACT",
    "DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT",
    "NAVIGATION_TASK_CONTRACT",
    "STRUCTURAL_ROW_INVENTORY_CONTRACT",
    "TERMINOLOGY_TASK_CONTRACT",
    "BoundSourceNavigationReferenceV2",
    "ContextualClaimV2",
    "DiscoveryAggregationPlanV2",
    "DocumentDiscoverySynthesisResponseV2",
    "DocumentDiscoverySynthesisTaskInputV2",
    "DocumentDiscoveryWholeResponseV2",
    "DocumentDiscoveryWholeTaskInputV2",
    "DocumentTopicObservationV2",
    "DocumentTopicPartitionResponseV2",
    "DocumentTopicPartitionTaskInputV2",
    "DocumentTopicRollupResponseV2",
    "DocumentTopicRollupTaskInputV2",
    "MatchedSourcePartitionPlanV2",
    "NavigationBatchPlanV2",
    "NavigationResolutionV2",
    "NavigationRowCueV2",
    "NavigationTaskBatchV2",
    "NavigationTaskInputV2",
    "NavigationTaskResponseV2",
    "OmittedSectionDescriptionV2",
    "PrivateContextBindingV2",
    "SectionDescriptionRequestV2",
    "SectionDescriptionResponseV2",
    "SourceNavigationReferenceV2",
    "StageTokenBudgetV2",
    "StructuralPartitionPlanV2",
    "StructuralRowInventoryV1",
    "StructuralRowV1",
    "TaskSourceContextV2",
    "TermCandidateCueV2",
    "TerminologyTaskInputV2",
    "TerminologyTaskResponseV2",
    "TopicConsolidationResultV2",
    "TopicObservationCueV2",
    "TopicRollupObservationV2",
    "bind_navigation_references",
    "bind_topic_rollup_output_cues",
    "build_compact_term_candidate_cues",
    "build_navigation_row_cues",
    "build_navigation_task_input",
    "build_section_description_requests",
    "build_terminology_task_input",
    "build_topic_observation_cues",
    "check_new_occurrence_against_seed",
    "consolidate_exact_topic_observations",
    "create_task_contexts",
    "export_task_json_schemas",
    "extract_structural_rows",
    "navigation_allowed_context_ids",
    "plan_discovery_aggregation",
    "plan_matched_source_partitions",
    "plan_navigation_batches",
    "plan_source_partitions",
    "resolve_navigation_destination",
    "resolve_new_literal_occurrence",
    "unaccounted_term_candidate_ids",
    "validate_navigation_response_bindings",
    "validate_task_context_references",
    "validate_topic_rollup_bindings",
]

"""Materialize validated SP02 task output into the unchanged SP01 profile.

This module is the only SP02-to-SP01 projection path. It resolves compact task
handles through host-owned bindings, retains uncertainty and omissions, and
seals the existing ``SemanticDiscoveryProfileV1`` identity.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from offline_rag.domain.blocks import ParsedDocument
from offline_rag.ingestion import semantic_profile_tasks as tasks
from offline_rag.ingestion.semantic_profile_discovery import (
    ApplicabilityV1,
    ConceptRecordV1,
    ConflictRecordV1,
    DerivationMethod,
    DeterministicDiscoverySeedV1,
    DiscoveryProductV1,
    EvidenceInventory,
    EvidenceLocatorV1,
    EvidenceValue,
    FieldStatusV1,
    GlossaryRecordV1,
    IdentifierKind,
    IdentifierSenseV1,
    IndexRecordV1,
    InventoryOmissionV1,
    InventoryStatus,
    NavigationEntryV1,
    NavigationProductV1,
    ProductCoverageV1,
    ProfileExecutionProvenanceV1,
    QualityProductV1,
    RelatedConceptV1,
    ReviewState,
    SectionRecordV1,
    SemanticDiscoveryProfileV1,
    TerminologyProductV1,
    TermOccurrenceV1,
    ValueStatus,
    seal_profile_identity,
    source_identity_for_parsed,
    validate_profile_source_binding,
    validate_seed_source_binding,
)
from offline_rag.ingestion.semantic_profile_execution import SemanticProfileTaskResult
from offline_rag.ingestion.semantic_profile_tasks import (
    ContextualClaimV2,
    DocumentDiscoveryFieldsV2,
    DocumentTopicObservationV2,
    NavigationTaskInputV2,
    NavigationTaskResponseV2,
    NewTermObservationV2,
    PrivateContextBindingV2,
    SectionDescriptionResponseV2,
    StructuralRowV1,
    TaskSourceContextV2,
    TerminologyTaskInputV2,
    TerminologyTaskResponseV2,
    TermSenseObservationV2,
    bind_navigation_references,
    check_new_occurrence_against_seed,
    extract_structural_rows,
    resolve_navigation_destination,
    resolve_new_literal_occurrence,
    unaccounted_term_candidate_ids,
    validate_task_context_references,
)

MATERIALIZATION_CONTRACT = "semantic-profile-sp02-materialization-v1"


@dataclass(frozen=True)
class DiscoveryTaskBinding:
    """Validated discovery output and exact host context binding."""

    response: DocumentDiscoveryFieldsV2
    source_contexts: tuple[TaskSourceContextV2, ...]
    context_bindings: tuple[PrivateContextBindingV2, ...]


@dataclass(frozen=True)
class NavigationTaskBinding:
    """One navigation response with row and section identities kept by host."""

    task_input: NavigationTaskInputV2
    response: NavigationTaskResponseV2
    context_bindings: tuple[PrivateContextBindingV2, ...]
    source_rows: tuple[StructuralRowV1, ...]


@dataclass(frozen=True)
class TerminologyTaskBinding:
    """One terminology response with host-owned occurrence identities."""

    task_input: TerminologyTaskInputV2
    response: TerminologyTaskResponseV2
    context_bindings: tuple[PrivateContextBindingV2, ...]
    candidate_id_to_occurrence_id: dict[str, str]


def _canonical(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _identity(prefix: str, value: object) -> str:
    return f"{prefix}_{hashlib.sha256(_canonical(value)).hexdigest()}"


def _context_locators(
    context_ids: list[str] | tuple[str, ...],
    bindings: dict[str, PrivateContextBindingV2],
) -> list[EvidenceLocatorV1]:
    locators: list[EvidenceLocatorV1] = []
    seen: set[tuple[str, int | None]] = set()
    for context_id in context_ids:
        binding = bindings.get(context_id)
        if binding is None:
            raise ValueError("task response cites an unknown source context")
        key = (binding.source_block_id, binding.physical_page)
        if key in seen:
            continue
        seen.add(key)
        locators.append(
            EvidenceLocatorV1(
                block_id=binding.source_block_id,
                page_number=binding.physical_page,
                char_start=None,
                char_end=None,
            )
        )
    return locators


def _validate_context_bindings(
    parsed: ParsedDocument,
    private_bindings: tuple[PrivateContextBindingV2, ...],
    model_contexts: tuple[TaskSourceContextV2, ...] = (),
) -> dict[str, PrivateContextBindingV2]:
    """Bind task context handles to the exact parsed blocks they represent."""
    blocks_by_id = {block.id: block for block in parsed.blocks}
    bindings_by_id: dict[str, PrivateContextBindingV2] = {}
    bound_source_blocks: set[str] = set()
    for binding in private_bindings:
        if binding.context_id in bindings_by_id:
            raise ValueError("private context IDs must be unique within a task")
        block = blocks_by_id.get(binding.source_block_id)
        if block is None:
            raise ValueError("private context references an unknown parsed block")
        if (
            binding.source_order != block.order
            or binding.physical_page != block.page_number
            or binding.source_text != block.text
        ):
            raise ValueError("private context does not match its parsed source block")
        if binding.source_block_id in bound_source_blocks:
            raise ValueError("a parsed source block has multiple context handles")
        bound_source_blocks.add(binding.source_block_id)
        bindings_by_id[binding.context_id] = binding

    model_contexts_by_id: dict[str, TaskSourceContextV2] = {}
    for context in model_contexts:
        if context.context_id in model_contexts_by_id:
            raise ValueError("model source context IDs must be unique within a task")
        binding = bindings_by_id.get(context.context_id)
        if binding is None:
            raise ValueError("model source context has no private source binding")
        block = blocks_by_id[binding.source_block_id]
        if (
            context.physical_page != block.page_number
            or context.section_path != block.section_path
            or context.content_type != block.content_type.value
            or context.source_text != block.text
        ):
            raise ValueError(
                "model source context differs from its parsed source block"
            )
        model_contexts_by_id[context.context_id] = context
    return bindings_by_id


def _context_binding_identity(
    bindings: tuple[PrivateContextBindingV2, ...],
) -> list[dict[str, Any]]:
    """Return ordered private source bindings for stable product identity."""
    return [item.model_dump(mode="json") for item in bindings]


def _value_from_claim(
    claim: ContextualClaimV2[Any],
    bindings: dict[str, PrivateContextBindingV2],
) -> EvidenceValue[Any]:
    return EvidenceValue(
        value=claim.value,
        status=claim.status,
        evidence=_context_locators(claim.evidence_context_ids, bindings),
        derivation_method=claim.derivation_method,
        review_state=ReviewState.UNREVIEWED,
    )


def _value_from_source(
    value: Any,
    locators: list[EvidenceLocatorV1],
    *,
    derivation: DerivationMethod = DerivationMethod.SOURCE_STRUCTURE,
) -> EvidenceValue[Any]:
    return EvidenceValue(
        value=value,
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence=locators,
        derivation_method=derivation,
        review_state=ReviewState.UNREVIEWED,
    )


def _inventory_status(
    status: InventoryStatus,
    *,
    item_count: int,
    omission_count: int,
    source_coverage_complete: bool,
) -> InventoryStatus:
    if status is InventoryStatus.COMPLETE and (
        item_count == 0 or omission_count > 0 or not source_coverage_complete
    ):
        return (
            InventoryStatus.INSPECTED_NOT_FOUND
            if item_count == 0 and omission_count == 0 and source_coverage_complete
            else InventoryStatus.PARTIAL
        )
    if omission_count and status is not InventoryStatus.UNAVAILABLE:
        return InventoryStatus.PARTIAL
    if not source_coverage_complete and status is InventoryStatus.COMPLETE:
        return InventoryStatus.PARTIAL
    return status


def _inventory_from_task[TaskItemT, ProfileItemT](
    inventory: Any,
    *,
    bindings: dict[str, PrivateContextBindingV2],
    item_builder: Any,
    inspected_block_ids: list[str],
    source_coverage_complete: bool,
    omission_builder: Any | None = None,
) -> EvidenceInventory[ProfileItemT]:
    items: list[ProfileItemT] = []
    omissions: list[InventoryOmissionV1] = []
    for item in inventory.items:
        converted = item_builder(item)
        if converted is None:
            if omission_builder is not None:
                omissions.append(omission_builder(item))
            continue
        items.append(converted)
    for omission in inventory.omissions:
        omissions.append(
            InventoryOmissionV1(
                reason=omission.reason,
                evidence=_context_locators(omission.source_context_ids, bindings),
            )
        )
    status = _inventory_status(
        inventory.status,
        item_count=len(items),
        omission_count=len(omissions),
        source_coverage_complete=source_coverage_complete,
    )
    if not items and status is InventoryStatus.COMPLETE:
        status = InventoryStatus.INSPECTED_NOT_FOUND
    return EvidenceInventory[ProfileItemT](
        status=status,
        items=items,
        inspected_source_block_ids=list(dict.fromkeys(inspected_block_ids)),
        omissions=omissions,
    )


def _coverage(
    product: str,
    parsed: ParsedDocument,
    processed_ids: set[str],
    explicit_omissions: list[InventoryOmissionV1] | None = None,
) -> ProductCoverageV1:
    all_ids = {block.id for block in parsed.blocks}
    processed = processed_ids & all_ids
    omitted = all_ids - processed
    omissions = list(explicit_omissions or [])
    omissions.extend(
        InventoryOmissionV1(
            reason="source block was not included in the validated product tasks",
            evidence=[
                EvidenceLocatorV1(
                    block_id=block.id,
                    page_number=block.page_number,
                    char_start=None,
                    char_end=None,
                )
            ],
        )
        for block in parsed.blocks
        if block.id in omitted
    )
    status = InventoryStatus.COMPLETE if not omitted else InventoryStatus.PARTIAL
    return ProductCoverageV1(
        product=product,  # type: ignore[arg-type]
        status=status,
        expected_source_block_count=len(all_ids),
        processed_source_block_ids=[
            block.id for block in parsed.blocks if block.id in processed
        ],
        omitted_source_block_ids=[
            block.id for block in parsed.blocks if block.id in omitted
        ],
        omissions=omissions,
    )


def _field_statuses(value: BaseModel, prefix: str) -> list[FieldStatusV1]:
    fields: list[FieldStatusV1] = []

    def visit(item: Any, path: str) -> None:
        if isinstance(item, EvidenceValue):
            fields.append(
                FieldStatusV1(
                    field_path=path,
                    status=item.status,
                    evidence=item.evidence,
                )
            )
        elif isinstance(item, BaseModel):
            for name in type(item).model_fields:
                visit(getattr(item, name), f"{path}.{name}")
        elif isinstance(item, list):
            for index, nested in enumerate(item):
                visit(nested, f"{path}[{index}]")

    visit(value, prefix)
    return fields


def _discovery_product(
    response: DocumentDiscoveryFieldsV2,
    bindings: dict[str, PrivateContextBindingV2],
    inspected_blocks: list[str],
    *,
    coverage_complete: bool,
    navigation_id: str,
    terminology_id: str,
    quality_id: str,
) -> DiscoveryProductV1:
    def topic_item(item: DocumentTopicObservationV2) -> EvidenceValue[Any] | None:
        if item.topic.value is None or item.description.value is None:
            return None
        topic = item.topic.value
        description = item.description.value
        locators = _context_locators(
            list(
                dict.fromkeys(
                    [
                        *item.topic.evidence_context_ids,
                        *item.description.evidence_context_ids,
                    ]
                )
            ),
            bindings,
        )
        status = (
            ValueStatus.DERIVED_SUPPORTED
            if ValueStatus.DERIVED_SUPPORTED
            in {item.topic.status, item.description.status}
            else ValueStatus.EXPLICIT_SOURCE
        )
        derivation = (
            DerivationMethod.MODEL_INTERPRETATION
            if DerivationMethod.MODEL_INTERPRETATION
            in {item.topic.derivation_method, item.description.derivation_method}
            else DerivationMethod.SOURCE_QUOTE
        )
        return EvidenceValue(
            value={"topic": topic, "description": description},
            status=status,
            evidence=locators,
            derivation_method=derivation,
            review_state=ReviewState.UNREVIEWED,
        )

    def applicability_item(item: Any) -> EvidenceValue[Any] | None:
        claims = (
            item.manufacturer,
            item.tool_or_instrument,
            item.revision,
            item.software_or_firmware,
            item.acquisition_mode,
            item.use_context,
        )
        evidence_context_ids = list(
            dict.fromkeys(
                context_id
                for claim in claims
                for context_id in claim.evidence_context_ids
            )
        )
        # An applicability record with no supported claim would create an
        # unsupported outer value. Keep it as an explicit omission instead.
        if not evidence_context_ids:
            return None
        status = (
            ValueStatus.DERIVED_SUPPORTED
            if any(claim.status is ValueStatus.DERIVED_SUPPORTED for claim in claims)
            else ValueStatus.EXPLICIT_SOURCE
        )
        return EvidenceValue(
            value=ApplicabilityV1(
                manufacturer=_value_from_claim(item.manufacturer, bindings),
                tool_or_instrument=_value_from_claim(item.tool_or_instrument, bindings),
                revision=_value_from_claim(item.revision, bindings),
                software_or_firmware=_value_from_claim(
                    item.software_or_firmware, bindings
                ),
                acquisition_mode=_value_from_claim(item.acquisition_mode, bindings),
                use_context=_value_from_claim(item.use_context, bindings),
            ),
            status=status,
            evidence=_context_locators(evidence_context_ids, bindings),
            derivation_method=DerivationMethod.MODEL_INTERPRETATION,
            review_state=ReviewState.UNREVIEWED,
        )

    topics = _inventory_from_task(
        response.major_topics,
        bindings=bindings,
        item_builder=topic_item,
        inspected_block_ids=inspected_blocks,
        source_coverage_complete=coverage_complete,
    )
    applicability = _inventory_from_task(
        response.applicability,
        bindings=bindings,
        item_builder=applicability_item,
        inspected_block_ids=inspected_blocks,
        source_coverage_complete=coverage_complete,
        omission_builder=lambda _item: InventoryOmissionV1(
            reason="applicability was assessed but no source-supported value was available",
            evidence=[],
        ),
    )

    def scalar_claim_inventory(inventory: Any) -> EvidenceInventory[Any]:
        return _inventory_from_task(
            inventory,
            bindings=bindings,
            item_builder=lambda claim: _value_from_claim(claim, bindings),
            inspected_block_ids=inspected_blocks,
            source_coverage_complete=coverage_complete,
        )

    return DiscoveryProductV1(
        original_title=_value_from_claim(response.original_title, bindings),
        descriptive_title=_value_from_claim(response.descriptive_title, bindings),
        document_type=_value_from_claim(response.document_type, bindings),
        publisher_or_manufacturer=_value_from_claim(
            response.publisher_or_manufacturer, bindings
        ),
        document_number=_value_from_claim(response.document_number, bindings),
        revision=_value_from_claim(response.revision, bindings),
        language=_value_from_claim(response.language, bindings),
        primary_domain=_value_from_claim(response.primary_domain, bindings),
        secondary_domains=scalar_claim_inventory(response.secondary_domains),
        primary_subjects=scalar_claim_inventory(response.primary_subjects),
        secondary_subjects=scalar_claim_inventory(response.secondary_subjects),
        abstract=_value_from_claim(response.abstract, bindings),
        major_topics=topics,
        applicability=applicability,
        information_types=scalar_claim_inventory(response.information_types),
        limitations=scalar_claim_inventory(response.limitations),
        navigation_ref=navigation_id,
        terminology_ref=terminology_id,
        quality_ref=quality_id,
    )


def _row_bindings(
    task: NavigationTaskBinding,
) -> tuple[dict[str, PrivateContextBindingV2], dict[str, str]]:
    contexts = {item.context_id: item for item in task.context_bindings}
    rows_by_candidate: dict[str, str] = {}
    rows_by_source: dict[tuple[str, int, str], list[StructuralRowV1]] = defaultdict(
        list
    )
    for row in task.source_rows:
        rows_by_source[(row.source_block_id, row.row_index, row.row_text)].append(row)
    for cue in task.task_input.source_rows:
        context = contexts.get(cue.context_id)
        if context is None:
            raise ValueError("navigation row has no private source binding")
        matches = rows_by_source.get(
            (context.source_block_id, cue.row_index, cue.raw_row), []
        )
        if len(matches) != 1:
            raise ValueError("navigation row identity is missing or ambiguous")
        if cue.roles != matches[0].roles:
            raise ValueError("navigation row roles do not match the source row")
        rows_by_candidate[cue.row_candidate_id] = matches[0].row_id
    return contexts, rows_by_candidate


def _validate_navigation_binding(
    parsed: ParsedDocument,
    seed: DeterministicDiscoverySeedV1,
    task: NavigationTaskBinding,
    canonical_rows: tuple[StructuralRowV1, ...],
) -> tuple[dict[str, PrivateContextBindingV2], dict[str, str]]:
    """Verify navigation inputs, rows, sections, and private source bindings."""
    contexts = _validate_context_bindings(
        parsed,
        task.context_bindings,
        tuple(task.task_input.source_contexts),
    )
    referenced_contexts = {item.context_id for item in task.task_input.source_contexts}
    for observation in task.task_input.topic_observations:
        referenced_contexts.update(observation.topic.evidence_context_ids)
        referenced_contexts.update(observation.description.evidence_context_ids)
    referenced_contexts.update(item.context_id for item in task.task_input.source_rows)
    if not referenced_contexts.issubset(contexts):
        raise ValueError("navigation input references an unbound source context")

    canonical_by_id = {row.row_id: row for row in canonical_rows}
    for row in task.source_rows:
        if canonical_by_id.get(row.row_id) != row:
            raise ValueError("navigation row differs from the deterministic source row")
    _, row_map = _row_bindings(task)

    context_by_block = {
        binding.source_block_id: binding.context_id for binding in task.context_bindings
    }
    for request in task.task_input.section_candidates:
        try:
            section_index = int(request.section_candidate_id.removeprefix("sec_")) - 1
        except ValueError as exc:
            raise ValueError("navigation section candidate ID is malformed") from exc
        if not 0 <= section_index < len(seed.sections):
            raise ValueError("navigation section candidate is outside the seed")
        if request.section_candidate_id != f"sec_{section_index + 1}":
            raise ValueError("navigation section candidate ID is noncanonical")
        section = seed.sections[section_index]
        if request.heading_path != section.heading_path:
            raise ValueError("navigation section heading differs from the seed")
        expected_heading_contexts = list(
            dict.fromkeys(
                context_by_block[locator.block_id]
                for locator in section.heading_evidence
                if locator.block_id in context_by_block
            )
        )
        if request.source_context_ids != expected_heading_contexts:
            raise ValueError("navigation heading contexts differ from the seed")
        if not {locator.block_id for locator in section.heading_evidence}.issubset(
            context_by_block
        ):
            raise ValueError("navigation heading source coverage is incomplete")

    request_by_candidate = {
        item.section_candidate_id: item for item in task.task_input.section_candidates
    }
    observations_by_id = {
        item.observation_id: item for item in task.task_input.topic_observations
    }
    for item in task.response.section_descriptions:
        request = request_by_candidate.get(item.section_candidate_id)
        if request is None:
            raise ValueError("navigation response references an unknown section")
        permitted_contexts = set(request.source_context_ids)
        for observation_id in request.topic_observation_ids:
            observation = observations_by_id.get(observation_id)
            if observation is None:
                raise ValueError("navigation section references an unknown observation")
            permitted_contexts.update(observation.topic.evidence_context_ids)
            permitted_contexts.update(observation.description.evidence_context_ids)
        if not set(item.description.evidence_context_ids).issubset(permitted_contexts):
            raise ValueError(
                "section description cites evidence outside its section context"
            )
    return contexts, row_map


def _validate_terminology_binding(
    parsed: ParsedDocument,
    seed: DeterministicDiscoverySeedV1,
    task: TerminologyTaskBinding,
    expected_cues: dict[str, tasks.TermCandidateCueV2],
    expected_occurrences: dict[str, str],
) -> dict[str, PrivateContextBindingV2]:
    """Verify every terminology handle maps to its exact source occurrence."""
    contexts = _validate_context_bindings(
        parsed,
        task.context_bindings,
        tuple(task.task_input.source_contexts),
    )
    if {item.context_id for item in task.task_input.source_contexts} != set(contexts):
        raise ValueError("terminology source contexts do not match host bindings")
    seed_by_id = {item.occurrence_id: item for item in seed.candidate_occurrences}
    candidate_ids = {item.candidate_id for item in task.task_input.candidates}
    if len(candidate_ids) != len(task.task_input.candidates):
        raise ValueError("terminology candidate IDs must be unique")
    if set(task.candidate_id_to_occurrence_id) != candidate_ids:
        raise ValueError("terminology candidate binding is incomplete")
    for cue in task.task_input.candidates:
        occurrence_id = task.candidate_id_to_occurrence_id[cue.candidate_id]
        candidate = seed_by_id.get(occurrence_id)
        if expected_occurrences.get(cue.candidate_id) != occurrence_id:
            raise ValueError("terminology candidate ID does not match the seed")
        if candidate is None:
            raise ValueError("terminology candidate maps outside the seed")
        binding = contexts.get(cue.context_id)
        if binding is None or binding.source_block_id != candidate.locator.block_id:
            raise ValueError("terminology candidate context does not match its source")
        if cue != expected_cues[cue.candidate_id]:
            raise ValueError("terminology candidate cue differs from the seed")
    validate_task_context_references(
        task.task_input,
        allowed_context_ids=set(contexts),
        allowed_candidate_ids=candidate_ids,
    )
    validate_task_context_references(
        task.response,
        allowed_context_ids=set(contexts),
        allowed_candidate_ids=candidate_ids,
    )
    return contexts


def _navigation_product(
    parsed: ParsedDocument,
    seed: DeterministicDiscoverySeedV1,
    batches: tuple[NavigationTaskBinding, ...],
    row_maps: list[dict[str, str]],
    seed_rows: tuple[StructuralRowV1, ...],
    inspected_blocks: set[str],
    *,
    coverage_complete: bool,
    navigation_id: str,
) -> NavigationProductV1:
    row_by_id = {row.row_id: row for row in seed_rows}
    responses_by_section: dict[str, SectionDescriptionResponseV2] = {}
    omitted_sections: dict[str, str] = {}
    resolved_entries: list[NavigationEntryV1] = []
    navigation_omissions: list[InventoryOmissionV1] = []
    accounted_row_ids: set[str] = set()

    for batch, row_map in zip(batches, row_maps, strict=True):
        expected_sections = {
            item.section_candidate_id for item in batch.task_input.section_candidates
        }
        for item in batch.response.section_descriptions:
            previous = responses_by_section.get(item.section_candidate_id)
            if previous is not None and previous != item:
                raise ValueError("section description has conflicting task responses")
            responses_by_section[item.section_candidate_id] = item
        for item in batch.response.omitted_section_descriptions:
            prior_reason = omitted_sections.get(item.section_candidate_id)
            if prior_reason is not None and prior_reason != item.reason:
                raise ValueError("section omission has conflicting task responses")
            omitted_sections[item.section_candidate_id] = item.reason

        bound = bind_navigation_references(
            batch.response,
            expected_section_candidate_ids=expected_sections,
            source_rows=list(seed_rows),
            row_candidate_id_to_row_id=row_map,
        )
        for reference in bound:
            row = row_by_id[reference.source_row_id]
            accounted_row_ids.add(row.row_id)
            if "table_of_contents" not in row.roles:
                navigation_omissions.append(
                    InventoryOmissionV1(
                        reason="source row role is preserved but not a table-of-contents entry",
                        evidence=[
                            EvidenceLocatorV1(
                                block_id=row.source_block_id,
                                page_number=row.physical_page,
                                char_start=row.char_start,
                                char_end=row.char_end,
                            )
                        ],
                    )
                )
                continue
            resolution = resolve_navigation_destination(
                reference,
                source_rows=list(seed_rows),
                parsed=parsed,
            )
            if resolution.status != "resolved":
                navigation_omissions.append(
                    InventoryOmissionV1(
                        reason=f"source navigation destination is {resolution.status}",
                        evidence=[resolution.source_evidence],
                    )
                )
                continue
            row_locator = resolution.source_evidence
            printed = (
                _value_from_source(
                    reference.printed_page_label,
                    [row_locator],
                    derivation=DerivationMethod.SOURCE_QUOTE,
                )
                if reference.printed_page_label is not None
                else EvidenceValue(
                    value=None,
                    status=ValueStatus.INSPECTED_NOT_FOUND,
                    evidence=[row_locator],
                    derivation_method=DerivationMethod.NONE,
                    review_state=ReviewState.UNREVIEWED,
                )
            )
            resolved_entries.append(
                NavigationEntryV1(
                    text=_value_from_source(
                        reference.label,
                        [row_locator],
                        derivation=DerivationMethod.SOURCE_QUOTE,
                    ),
                    printed_page=printed,
                    destination=resolution.physical_destinations[0],
                )
            )

    sections: list[SectionRecordV1] = []
    section_omissions: list[InventoryOmissionV1] = []
    all_context_bindings = {
        item.context_id: item for batch in batches for item in batch.context_bindings
    }
    for index, section in enumerate(seed.sections, start=1):
        candidate_id = f"sec_{index}"
        heading_evidence = section.heading_evidence
        response = responses_by_section.get(candidate_id)
        omitted_reason = omitted_sections.get(candidate_id)
        if response is not None:
            description = _value_from_claim(response.description, all_context_bindings)
        else:
            reason = omitted_reason or "section was not supplied to a navigation task"
            description = EvidenceValue(
                value=None,
                status=ValueStatus.OMITTED,
                evidence=heading_evidence,
                derivation_method=DerivationMethod.NONE,
                review_state=ReviewState.UNREVIEWED,
            )
            section_omissions.append(
                InventoryOmissionV1(reason=reason, evidence=heading_evidence)
            )
        source_blocks = list(section.source_block_ids)
        locators = list(heading_evidence)
        if not locators:
            locators = [
                EvidenceLocatorV1(
                    block_id=block_id,
                    page_number=next(
                        block.page_number
                        for block in parsed.blocks
                        if block.id == block_id
                    ),
                    char_start=None,
                    char_end=None,
                )
                for block_id in source_blocks
            ]
        pages = [
            block.page_number
            for block in parsed.blocks
            if block.id in set(source_blocks) and block.page_number is not None
        ]
        path_value = (
            _value_from_source(
                list(section.heading_path),
                locators,
                derivation=DerivationMethod.SOURCE_STRUCTURE,
            )
            if locators
            else EvidenceValue(
                value=list(section.heading_path),
                status=ValueStatus.DERIVED_SUPPORTED,
                evidence=[],
                derivation_method=DerivationMethod.SOURCE_STRUCTURE,
                review_state=ReviewState.UNREVIEWED,
            )
        )
        page_start = (
            _value_from_source(min(pages), locators)
            if pages and locators
            else EvidenceValue(
                value=None,
                status=ValueStatus.UNKNOWN,
                evidence=locators,
                derivation_method=DerivationMethod.NONE,
                review_state=ReviewState.UNREVIEWED,
            )
        )
        page_end = (
            _value_from_source(max(pages), locators)
            if pages and locators
            else EvidenceValue(
                value=None,
                status=ValueStatus.UNKNOWN,
                evidence=locators,
                derivation_method=DerivationMethod.NONE,
                review_state=ReviewState.UNREVIEWED,
            )
        )
        source_block_value = (
            _value_from_source(
                source_blocks, locators, derivation=DerivationMethod.SOURCE_STRUCTURE
            )
            if locators
            else EvidenceValue(
                value=source_blocks,
                status=ValueStatus.DERIVED_SUPPORTED,
                evidence=[],
                derivation_method=DerivationMethod.SOURCE_STRUCTURE,
                review_state=ReviewState.UNREVIEWED,
            )
        )
        sections.append(
            SectionRecordV1(
                section_id=_identity(
                    "spsection",
                    {
                        "source": seed.source_identity.model_dump(mode="json"),
                        "heading_path": section.heading_path,
                        "source_block_ids": source_blocks,
                    },
                ),
                heading_path=path_value,
                description=description,
                page_start=page_start,
                page_end=page_end,
                source_block_ids=source_block_value,
            )
        )

    toc_rows = [row for row in seed_rows if "table_of_contents" in row.roles]
    for row in toc_rows:
        if row.row_id not in accounted_row_ids:
            navigation_omissions.append(
                InventoryOmissionV1(
                    reason="source table-of-contents row was not resolved by the task response",
                    evidence=[
                        EvidenceLocatorV1(
                            block_id=row.source_block_id,
                            page_number=row.physical_page,
                            char_start=row.char_start,
                            char_end=row.char_end,
                        )
                    ],
                )
            )

    glossary_omissions = [
        InventoryOmissionV1(
            reason="literal glossary row retained; semantic label/definition extraction is not represented by this task response",
            evidence=[
                EvidenceLocatorV1(
                    block_id=row.source_block_id,
                    page_number=row.physical_page,
                    char_start=row.char_start,
                    char_end=row.char_end,
                )
            ],
        )
        for row in seed_rows
        if "glossary" in row.roles
    ]
    index_omissions = [
        InventoryOmissionV1(
            reason="literal source-index row retained; semantic index extraction is not represented by this task response",
            evidence=[
                EvidenceLocatorV1(
                    block_id=row.source_block_id,
                    page_number=row.physical_page,
                    char_start=row.char_start,
                    char_end=row.char_end,
                )
            ],
        )
        for row in seed_rows
        if "source_index" in row.roles
    ]

    def inventory_status(items: int, omissions: int) -> InventoryStatus:
        if items and not omissions and coverage_complete:
            return InventoryStatus.COMPLETE
        if items or omissions:
            return InventoryStatus.PARTIAL
        return (
            InventoryStatus.INSPECTED_NOT_FOUND
            if coverage_complete
            else InventoryStatus.PARTIAL
        )

    inspected_blocks = [
        block.id for block in parsed.blocks if block.id in inspected_blocks
    ]
    return NavigationProductV1(
        navigation_id=navigation_id,
        table_of_contents=EvidenceInventory[NavigationEntryV1](
            status=inventory_status(len(resolved_entries), len(navigation_omissions)),
            items=resolved_entries,
            inspected_source_block_ids=inspected_blocks,
            omissions=navigation_omissions,
        ),
        sections=EvidenceInventory[SectionRecordV1](
            status=inventory_status(len(sections), len(section_omissions)),
            items=sections,
            inspected_source_block_ids=inspected_blocks,
            omissions=section_omissions,
        ),
        source_glossary=EvidenceInventory[GlossaryRecordV1](
            status=(
                InventoryStatus.PARTIAL
                if glossary_omissions or not coverage_complete
                else InventoryStatus.INSPECTED_NOT_FOUND
            ),
            items=[],
            inspected_source_block_ids=inspected_blocks,
            omissions=glossary_omissions,
        ),
        source_index=EvidenceInventory[IndexRecordV1](
            status=(
                InventoryStatus.PARTIAL
                if index_omissions or not coverage_complete
                else InventoryStatus.INSPECTED_NOT_FOUND
            ),
            items=[],
            inspected_source_block_ids=inspected_blocks,
            omissions=index_omissions,
        ),
    )


def _term_sense(
    item: TermSenseObservationV2 | NewTermObservationV2,
    *,
    sense_id: str,
    concept_id: str,
    occurrence_ids: list[str],
    bindings: dict[str, PrivateContextBindingV2],
    observed_label: str,
    occurrence_locators: list[EvidenceLocatorV1],
) -> tuple[ConceptRecordV1, IdentifierSenseV1, IdentifierKind]:
    kind_claim = item.identifier_kind
    kind_value = kind_claim.value or IdentifierKind.UNCLASSIFIED_CANDIDATE
    kind_evidence = _value_from_claim(kind_claim, bindings)
    preferred = _value_from_claim(item.preferred_concept_or_measurement, bindings)
    label_value = (
        _value_from_claim(item.preferred_concept_or_measurement, bindings)
        if item.preferred_concept_or_measurement.value is not None
        else _value_from_source(
            observed_label,
            occurrence_locators,
            derivation=DerivationMethod.SOURCE_QUOTE,
        )
    )
    concept = ConceptRecordV1(
        concept_id=concept_id,
        preferred_label=label_value,
        concept_type=(
            EvidenceValue(
                value=kind_value.value,
                status=kind_evidence.status,
                evidence=kind_evidence.evidence,
                derivation_method=kind_evidence.derivation_method,
                review_state=kind_evidence.review_state,
            )
            if kind_evidence.status
            in {ValueStatus.EXPLICIT_SOURCE, ValueStatus.DERIVED_SUPPORTED}
            else EvidenceValue(
                value=None,
                status=kind_evidence.status,
                evidence=kind_evidence.evidence,
                derivation_method=kind_evidence.derivation_method,
                review_state=kind_evidence.review_state,
            )
        ),
    )

    def claim(name: str) -> EvidenceValue[Any]:
        return _value_from_claim(getattr(item, name), bindings)

    def claim_inventory(values: list[ContextualClaimV2[Any]]) -> EvidenceInventory[Any]:
        records = [_value_from_claim(value, bindings) for value in values]
        records = [record for record in records if record.value is not None]
        status = (
            InventoryStatus.COMPLETE if records else InventoryStatus.INSPECTED_NOT_FOUND
        )
        return EvidenceInventory(
            status=status,
            items=records,
            inspected_source_block_ids=list(
                dict.fromkeys(
                    locator.block_id
                    for record in records
                    for locator in record.evidence
                )
            ),
            omissions=[],
        )

    applicability = item.applicability
    sense = IdentifierSenseV1(
        sense_id=sense_id,
        concept_id=concept_id,
        observed_label=_value_from_source(
            observed_label,
            occurrence_locators,
            derivation=DerivationMethod.SOURCE_QUOTE,
        ),
        normalized_lookup_label=_value_from_source(
            " ".join(observed_label.casefold().split()),
            occurrence_locators,
            derivation=DerivationMethod.DETERMINISTIC_PATTERN,
        ),
        identifier_kind=kind_evidence,
        exact_source_expansion=claim("exact_source_expansion"),
        preferred_concept_or_measurement=preferred,
        definition=claim("definition"),
        quantity_or_property_kind=claim("quantity_or_property_kind"),
        source_unit=claim("source_unit"),
        applicability=ApplicabilityV1(
            manufacturer=_value_from_claim(applicability.manufacturer, bindings),
            tool_or_instrument=_value_from_claim(
                applicability.tool_or_instrument, bindings
            ),
            revision=_value_from_claim(applicability.revision, bindings),
            software_or_firmware=_value_from_claim(
                applicability.software_or_firmware, bindings
            ),
            acquisition_mode=_value_from_claim(
                applicability.acquisition_mode, bindings
            ),
            use_context=_value_from_claim(applicability.use_context, bindings),
        ),
        verified_aliases=claim_inventory(item.verified_aliases),
        related_concepts=_related_concepts(item, bindings),
        external_mapping=None,
        occurrence_ids=occurrence_ids,
        definition_evidence=_context_locators(
            item.definition.evidence_context_ids, bindings
        ),
    )
    return concept, sense, kind_value


def _related_concepts(
    item: TermSenseObservationV2 | NewTermObservationV2,
    bindings: dict[str, PrivateContextBindingV2],
) -> EvidenceInventory[RelatedConceptV1]:
    converted: list[RelatedConceptV1] = []
    for related in (
        item.related_concepts if isinstance(item, TermSenseObservationV2) else []
    ):
        if related.label.value is None or related.relationship.value is None:
            continue
        converted.append(
            RelatedConceptV1(
                label=_value_from_claim(related.label, bindings),
                relationship=_value_from_claim(related.relationship, bindings),
            )
        )
    return EvidenceInventory(
        status=(
            InventoryStatus.COMPLETE
            if converted
            else InventoryStatus.INSPECTED_NOT_FOUND
        ),
        items=converted,
        inspected_source_block_ids=list(
            dict.fromkeys(
                locator.block_id
                for record in converted
                for claim in (record.label, record.relationship)
                for locator in claim.evidence
            )
        ),
        omissions=[],
    )


def _terminology_product(
    parsed: ParsedDocument,
    seed: DeterministicDiscoverySeedV1,
    batches: tuple[TerminologyTaskBinding, ...],
    inspected_blocks: set[str],
    *,
    coverage_complete: bool,
    terminology_id: str,
) -> TerminologyProductV1:
    seed_by_id = {item.occurrence_id: item for item in seed.candidate_occurrences}
    concepts: list[ConceptRecordV1] = []
    senses: dict[IdentifierKind, list[IdentifierSenseV1]] = defaultdict(list)
    occurrences: list[TermOccurrenceV1] = []
    conflicts: list[ConflictRecordV1] = []
    omissions: list[InventoryOmissionV1] = []
    taxonomy_uncertainties: list[InventoryOmissionV1] = []
    discovery_incomplete = False

    for batch_index, batch in enumerate(batches, start=1):
        if batch.response.partition_id != batch.task_input.partition_id:
            raise ValueError("terminology response partition identity mismatch")
        contexts = {item.context_id: item for item in batch.context_bindings}
        candidate_ids = {item.candidate_id for item in batch.task_input.candidates}
        if set(batch.candidate_id_to_occurrence_id) != candidate_ids:
            raise ValueError("terminology candidate binding is incomplete")
        if any(
            occurrence_id not in seed_by_id
            for occurrence_id in batch.candidate_id_to_occurrence_id.values()
        ):
            raise ValueError(
                "terminology candidate maps outside the deterministic seed"
            )
        validate_task_context_references(
            batch.response,
            allowed_context_ids=set(contexts),
            allowed_candidate_ids=candidate_ids,
        )
        sense_specs: list[tuple[TermSenseObservationV2, str]] = [
            (item, "sense") for item in batch.response.senses
        ]
        for conflict_index, conflict in enumerate(batch.response.conflicts):
            for interpretation_index, item in enumerate(conflict.interpretations):
                sense_specs.append(
                    (
                        item,
                        f"conflict-{conflict_index + 1}-{interpretation_index + 1}",
                    )
                )
        sense_by_candidate: dict[str, list[str]] = defaultdict(list)
        for sense_index, (item, origin) in enumerate(sense_specs, start=1):
            if any(
                candidate_id not in candidate_ids for candidate_id in item.candidate_ids
            ):
                raise ValueError("terminology sense references an unassigned candidate")
            bound_candidates = [
                batch.candidate_id_to_occurrence_id[item_id]
                for item_id in item.candidate_ids
            ]
            seed_candidates = [seed_by_id[item_id] for item_id in bound_candidates]
            if any(
                candidate.observed_spelling != item.observed_label
                for candidate in seed_candidates
            ):
                raise ValueError(
                    "terminology label does not match its bound source candidate"
                )
            label = item.observed_label
            locators = [candidate.locator for candidate in seed_candidates]
            identity_payload = {
                "source": seed.source_identity.model_dump(mode="json"),
                "batch": batch_index,
                "origin": origin,
                "index": sense_index,
                "candidate_ids": item.candidate_ids,
                "observation": item.model_dump(mode="json"),
            }
            sense_id = _identity("spsense", identity_payload)
            concept_id = _identity(
                "spconcept",
                {
                    "source": seed.source_identity.model_dump(mode="json"),
                    "sense_id": sense_id,
                },
            )
            output_occurrence_ids = [
                _identity(
                    "spocc",
                    {
                        "source_occurrence_id": candidate.occurrence_id,
                        "sense_id": sense_id,
                        "origin": origin,
                    },
                )
                for candidate in seed_candidates
            ]
            concept, sense, kind = _term_sense(
                item,
                sense_id=sense_id,
                concept_id=concept_id,
                occurrence_ids=output_occurrence_ids,
                bindings=contexts,
                observed_label=label,
                occurrence_locators=locators,
            )
            concepts.append(concept)
            senses[kind].append(sense)
            if item.identifier_kind.value is None:
                taxonomy_uncertainties.append(
                    InventoryOmissionV1(
                        reason="identifier kind remains unresolved for a contextual sense",
                        evidence=locators,
                    )
                )
            for candidate, occurrence_id in zip(
                seed_candidates, output_occurrence_ids, strict=True
            ):
                occurrence_kind = (
                    kind
                    if item.identifier_kind.value is not None
                    else IdentifierKind.UNCLASSIFIED_CANDIDATE
                )
                occurrences.append(
                    TermOccurrenceV1(
                        occurrence_id=occurrence_id,
                        observed_spelling=candidate.observed_spelling,
                        normalized_lookup_label=candidate.normalized_lookup_label,
                        concept_id=concept_id,
                        sense_id=sense_id,
                        identifier_kind=occurrence_kind,
                        locator=candidate.locator,
                    )
                )
            for candidate_id in item.candidate_ids:
                sense_by_candidate[candidate_id].append(sense_id)

        for conflict in batch.response.conflicts:
            ids = [
                sense_id
                for candidate_id in conflict.candidate_ids
                for sense_id in sense_by_candidate.get(candidate_id, [])
            ]
            unique_sense_ids = list(dict.fromkeys(ids))
            if len(unique_sense_ids) < 2:
                raise ValueError("terminology conflict lost a competing interpretation")
            conflicting_kinds = {
                item.identifier_kind.value
                for item in conflict.interpretations
                if item.identifier_kind.value is not None
            }
            if len(conflicting_kinds) > 1:
                taxonomy_uncertainties.append(
                    InventoryOmissionV1(
                        reason="conflicting interpretations assign different identifier kinds",
                        evidence=_context_locators(
                            conflict.evidence_context_ids, contexts
                        ),
                    )
                )
            conflict_evidence = _context_locators(
                conflict.evidence_context_ids, contexts
            )
            conflicts.append(
                ConflictRecordV1(
                    conflict_id=_identity(
                        "spconf",
                        {
                            "source": seed.source_identity.model_dump(mode="json"),
                            "partition": batch.task_input.partition_id,
                            "candidate_ids": conflict.candidate_ids,
                            "sense_ids": unique_sense_ids,
                        },
                    ),
                    identifier_label=seed_by_id[
                        batch.candidate_id_to_occurrence_id[conflict.candidate_ids[0]]
                    ].observed_spelling,
                    competing_sense_ids=unique_sense_ids,
                    evidence=conflict_evidence,
                    resolution_status="unresolved",
                    resolution_evidence=[],
                )
            )

        accounted = set(candidate_ids) - set(
            unaccounted_term_candidate_ids(
                batch.response, expected_candidate_ids=candidate_ids
            )
        )
        non_identifier = set(batch.response.non_identifier_candidate_ids)
        unresolved = set(batch.response.unresolved_candidate_ids)
        for candidate_id in sorted(non_identifier):
            candidate = seed_by_id[batch.candidate_id_to_occurrence_id[candidate_id]]
            omissions.append(
                InventoryOmissionV1(
                    reason="deterministic candidate was reviewed as a non-identifier",
                    evidence=[candidate.locator],
                )
            )
        for candidate_id in sorted(unresolved):
            candidate = seed_by_id[batch.candidate_id_to_occurrence_id[candidate_id]]
            occurrence_id = _identity(
                "spocc",
                {"source_occurrence_id": candidate.occurrence_id, "unresolved": True},
            )
            occurrences.append(
                TermOccurrenceV1(
                    occurrence_id=occurrence_id,
                    observed_spelling=candidate.observed_spelling,
                    normalized_lookup_label=candidate.normalized_lookup_label,
                    concept_id=None,
                    sense_id=None,
                    identifier_kind=IdentifierKind.UNCLASSIFIED_CANDIDATE,
                    locator=candidate.locator,
                )
            )
            uncertainty = InventoryOmissionV1(
                reason="identifier occurrence was retained without a resolved meaning or kind",
                evidence=[candidate.locator],
            )
            omissions.append(uncertainty)
            taxonomy_uncertainties.append(uncertainty)
        missing = set(candidate_ids) - accounted
        for candidate_id in sorted(missing):
            candidate = seed_by_id[batch.candidate_id_to_occurrence_id[candidate_id]]
            occurrence_id = _identity(
                "spocc",
                {"source_occurrence_id": candidate.occurrence_id, "unaccounted": True},
            )
            occurrences.append(
                TermOccurrenceV1(
                    occurrence_id=occurrence_id,
                    observed_spelling=candidate.observed_spelling,
                    normalized_lookup_label=candidate.normalized_lookup_label,
                    concept_id=None,
                    sense_id=None,
                    identifier_kind=IdentifierKind.UNCLASSIFIED_CANDIDATE,
                    locator=candidate.locator,
                )
            )
            uncertainty = InventoryOmissionV1(
                reason="task response did not account for this deterministic candidate",
                evidence=[candidate.locator],
            )
            omissions.append(uncertainty)
            taxonomy_uncertainties.append(uncertainty)

        discovery = batch.response.newly_discovered_terms
        discovery_incomplete |= bool(discovery.omissions) or discovery.status not in {
            InventoryStatus.COMPLETE,
            InventoryStatus.INSPECTED_NOT_FOUND,
        }
        for omission in discovery.omissions:
            item = InventoryOmissionV1(
                reason=omission.reason,
                evidence=_context_locators(omission.source_context_ids, contexts),
            )
            omissions.append(item)
            taxonomy_uncertainties.append(item)
        for new_index, item in enumerate(
            batch.response.newly_discovered_terms.items, start=1
        ):
            resolved: list[tuple[EvidenceLocatorV1, str]] = []
            for occurrence in item.occurrences:
                resolution, locator = resolve_new_literal_occurrence(
                    parsed, list(batch.context_bindings), occurrence
                )
                if resolution != "resolved" or locator is None:
                    context = contexts[occurrence.context_id]
                    uncertainty = InventoryOmissionV1(
                        reason=f"new term literal occurrence is {resolution}",
                        evidence=[
                            EvidenceLocatorV1(
                                block_id=context.source_block_id,
                                page_number=context.physical_page,
                                char_start=None,
                                char_end=None,
                            )
                        ],
                    )
                    omissions.append(uncertainty)
                    taxonomy_uncertainties.append(uncertainty)
                    continue
                seed_match = check_new_occurrence_against_seed(
                    locator,
                    observed_spelling=occurrence.observed_spelling,
                    seed=seed,
                )
                if seed_match == "ambiguous":
                    omissions.append(
                        InventoryOmissionV1(
                            reason="new term occurrence overlaps an ambiguously seeded candidate",
                            evidence=[locator],
                        )
                    )
                    continue
                if seed_match == "already_seeded":
                    matching = [
                        candidate
                        for candidate in seed.candidate_occurrences
                        if candidate.locator == locator
                        and candidate.observed_spelling == occurrence.observed_spelling
                    ]
                    if len(matching) != 1:
                        omissions.append(
                            InventoryOmissionV1(
                                reason="new term occurrence has multiple deterministic seed bindings",
                                evidence=[locator],
                            )
                        )
                        continue
                    omissions.append(
                        InventoryOmissionV1(
                            reason="new term occurrence is already represented by the deterministic seed",
                            evidence=[locator],
                        )
                    )
                    continue
                resolved.append((locator, occurrence.observed_spelling))
            if not resolved:
                continue
            label = item.observed_label
            sense_id = _identity(
                "spsense",
                {
                    "source": seed.source_identity.model_dump(mode="json"),
                    "partition": batch.task_input.partition_id,
                    "new_term_index": new_index,
                    "observation": item.model_dump(mode="json"),
                    "locators": [loc.model_dump(mode="json") for loc, _ in resolved],
                },
            )
            concept_id = _identity("spconcept", {"sense_id": sense_id})
            new_occurrence_ids = [
                _identity(
                    "spocc",
                    {
                        "sense_id": sense_id,
                        "locator": locator.model_dump(mode="json"),
                        "spelling": spelling,
                    },
                )
                for locator, spelling in resolved
            ]
            concept, sense, kind = _term_sense(
                item,
                sense_id=sense_id,
                concept_id=concept_id,
                occurrence_ids=new_occurrence_ids,
                bindings=contexts,
                observed_label=label,
                occurrence_locators=[locator for locator, _ in resolved],
            )
            concepts.append(concept)
            senses[kind].append(sense)
            for (locator, spelling), occurrence_id in zip(
                resolved, new_occurrence_ids, strict=True
            ):
                occurrences.append(
                    TermOccurrenceV1(
                        occurrence_id=occurrence_id,
                        observed_spelling=spelling,
                        normalized_lookup_label=" ".join(spelling.casefold().split()),
                        concept_id=concept_id,
                        sense_id=sense_id,
                        identifier_kind=(
                            kind
                            if item.identifier_kind.value is not None
                            else IdentifierKind.UNCLASSIFIED_CANDIDATE
                        ),
                        locator=locator,
                    )
                )

    assigned_seed_ids = {
        occurrence_id
        for binding in batches
        for occurrence_id in binding.candidate_id_to_occurrence_id.values()
    }
    for candidate in seed.candidate_occurrences:
        if candidate.occurrence_id in assigned_seed_ids:
            continue
        occurrence_id = _identity(
            "spocc",
            {"source_occurrence_id": candidate.occurrence_id, "unprocessed": True},
        )
        occurrences.append(
            TermOccurrenceV1(
                occurrence_id=occurrence_id,
                observed_spelling=candidate.observed_spelling,
                normalized_lookup_label=candidate.normalized_lookup_label,
                concept_id=None,
                sense_id=None,
                identifier_kind=IdentifierKind.UNCLASSIFIED_CANDIDATE,
                locator=candidate.locator,
            )
        )
        omissions.append(
            InventoryOmissionV1(
                reason="deterministic candidate was not included in a terminology task",
                evidence=[candidate.locator],
            )
        )
        taxonomy_uncertainties.append(omissions[-1])

    terminology_inspected = [
        block.id for block in parsed.blocks if block.id in inspected_blocks
    ]

    semantic_complete = coverage_complete and not discovery_incomplete

    def term_inventory(
        items: list[Any], extra_omissions: list[InventoryOmissionV1] | None = None
    ):
        combined_omissions = list(extra_omissions or [])
        status = (
            InventoryStatus.COMPLETE
            if items and not combined_omissions and semantic_complete
            else InventoryStatus.PARTIAL
            if items or combined_omissions
            else InventoryStatus.INSPECTED_NOT_FOUND
            if semantic_complete
            else InventoryStatus.PARTIAL
        )
        return EvidenceInventory(
            status=status,
            items=items,
            inspected_source_block_ids=terminology_inspected,
            omissions=combined_omissions,
        )

    return TerminologyProductV1(
        terminology_id=terminology_id,
        concepts=term_inventory(concepts, omissions),
        acronyms=term_inventory(senses[IdentifierKind.ACRONYM], taxonomy_uncertainties),
        mnemonics=term_inventory(
            senses[IdentifierKind.CURVE_MNEMONIC], taxonomy_uncertainties
        ),
        other_identifiers=term_inventory(
            [
                item
                for kind, items in senses.items()
                if kind not in {IdentifierKind.ACRONYM, IdentifierKind.CURVE_MNEMONIC}
                for item in items
            ],
            taxonomy_uncertainties,
        ),
        occurrences=term_inventory(occurrences, omissions),
        conflicts=term_inventory(conflicts),
    )


def _project_profile(
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
    seed: DeterministicDiscoverySeedV1,
    discovery: DiscoveryTaskBinding,
    navigation_batches: tuple[NavigationTaskBinding, ...],
    terminology_batches: tuple[TerminologyTaskBinding, ...],
    provenance: ProfileExecutionProvenanceV1,
    discovery_processed: set[str] | None = None,
    execution_keys: tuple[str, ...] = (),
    discovery_omissions: list[InventoryOmissionV1] | None = None,
) -> SemanticDiscoveryProfileV1:
    """Project source-bound SP02 outputs into a sealed and validated SP01 profile."""
    validate_seed_source_binding(seed, parsed, parsed_sha256=parsed_sha256)
    expected_source = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    if seed.source_identity != expected_source:
        raise ValueError("profile materialization seed source does not match")

    discovery_bindings = {item.context_id: item for item in discovery.context_bindings}
    if len(discovery_bindings) != len(discovery.context_bindings):
        raise ValueError("discovery context IDs must be unique")
    _validate_context_bindings(
        parsed,
        discovery.context_bindings,
        discovery.source_contexts,
    )
    validate_task_context_references(
        discovery.response,
        allowed_context_ids=set(discovery_bindings),
    )
    all_block_ids = {block.id for block in parsed.blocks}
    if discovery_processed is None:
        discovery_processed = {
            binding.source_block_id for binding in discovery.context_bindings
        }
    if not discovery_processed.issubset(all_block_ids):
        raise ValueError("discovery coverage references an unknown source block")
    if {context.context_id for context in discovery.source_contexts} != set(
        discovery_bindings
    ):
        raise ValueError("discovery model contexts do not match host bindings")
    discovery_coverage_complete = (
        discovery_processed == all_block_ids and not seed.omitted_source_block_ids
    )

    navigation_processed: set[str] = set()
    canonical_rows = tuple(
        extract_structural_rows(parsed, seed.explicit_structure_candidates).rows
    )
    navigation_task_inputs: list[dict[str, Any]] = []
    navigation_row_maps: list[dict[str, str]] = []
    for batch in navigation_batches:
        contexts, row_map = _validate_navigation_binding(
            parsed, seed, batch, canonical_rows
        )
        navigation_row_maps.append(row_map)
        navigation_processed.update(
            contexts[item.context_id].source_block_id
            for item in batch.task_input.source_contexts
        )
        navigation_task_inputs.append(
            {
                "input": batch.task_input.model_dump(mode="json"),
                "response": batch.response.model_dump(mode="json"),
                "context_bindings": _context_binding_identity(batch.context_bindings),
                "source_rows": [
                    row.model_dump(mode="json") for row in batch.source_rows
                ],
            }
        )
    navigation_coverage_complete = navigation_processed == all_block_ids

    terminology_processed: set[str] = set()
    assigned_occurrences: set[str] = set()
    terminology_task_inputs: list[dict[str, Any]] = []
    cues, _, _, expected_occurrences = tasks.build_compact_term_candidate_cues(
        parsed,
        seed,
        parsed_sha256=parsed_sha256,
    )
    expected_cues = {cue.candidate_id: cue for cue in cues}
    for batch in terminology_batches:
        contexts = _validate_terminology_binding(
            parsed,
            seed,
            batch,
            expected_cues,
            expected_occurrences,
        )
        occurrence_ids = set(batch.candidate_id_to_occurrence_id.values())
        if assigned_occurrences & occurrence_ids:
            raise ValueError(
                "a deterministic occurrence was assigned to multiple tasks"
            )
        assigned_occurrences.update(occurrence_ids)
        terminology_processed.update(
            binding.source_block_id for binding in contexts.values()
        )
        terminology_task_inputs.append(
            {
                "input": batch.task_input.model_dump(mode="json"),
                "response": batch.response.model_dump(mode="json"),
                "context_bindings": _context_binding_identity(batch.context_bindings),
                "candidate_id_to_occurrence_id": dict(
                    sorted(batch.candidate_id_to_occurrence_id.items())
                ),
            }
        )
    terminology_coverage_complete = terminology_processed == all_block_ids

    navigation_id = _identity(
        "spnav",
        {
            "source": expected_source.model_dump(mode="json"),
            "seed_id": seed.seed_id,
            "contract": MATERIALIZATION_CONTRACT,
            "batches": navigation_task_inputs,
        },
    )
    terminology_id = _identity(
        "sptax",
        {
            "source": expected_source.model_dump(mode="json"),
            "seed_id": seed.seed_id,
            "contract": MATERIALIZATION_CONTRACT,
            "batches": terminology_task_inputs,
        },
    )
    quality_id = _identity(
        "spquality",
        {
            "source": expected_source.model_dump(mode="json"),
            "provenance": provenance.model_dump(mode="json"),
            "execution_keys": execution_keys,
        },
    )
    discovery_product = _discovery_product(
        discovery.response,
        discovery_bindings,
        [block.id for block in parsed.blocks if block.id in discovery_processed],
        coverage_complete=discovery_coverage_complete,
        navigation_id=navigation_id,
        terminology_id=terminology_id,
        quality_id=quality_id,
    )
    navigation_product = _navigation_product(
        parsed,
        seed,
        navigation_batches,
        navigation_row_maps,
        canonical_rows,
        navigation_processed,
        coverage_complete=navigation_coverage_complete,
        navigation_id=navigation_id,
    )
    terminology_product = _terminology_product(
        parsed,
        seed,
        terminology_batches,
        terminology_processed,
        coverage_complete=terminology_coverage_complete,
        terminology_id=terminology_id,
    )

    coverage = [
        _coverage("discovery", parsed, discovery_processed, discovery_omissions),
        _coverage("navigation", parsed, navigation_processed),
        _coverage("terminology", parsed, terminology_processed),
        _coverage("quality", parsed, all_block_ids),
    ]
    field_status = (
        _field_statuses(discovery_product, "discovery")
        + _field_statuses(navigation_product, "navigation")
        + _field_statuses(terminology_product, "terminology")
    )
    profile = SemanticDiscoveryProfileV1(
        schema_version="semantic-source-profile-discovery-v1",
        profile_id="semprofdisc_" + "0" * 64,
        source_identity=expected_source,
        discovery=discovery_product,
        navigation=navigation_product,
        terminology=terminology_product,
        quality=QualityProductV1(
            quality_id=quality_id,
            coverage=coverage,
            field_status=field_status,
            validation="source_bound",
            source_support_review="unreviewed",
        ),
        provenance=provenance.model_copy(
            update={"deterministic_seed_contract": seed.extractor_contract}
        ),
    )
    profile = seal_profile_identity(profile)
    validate_profile_source_binding(profile, parsed, parsed_sha256=parsed_sha256)
    return profile


def materialize_semantic_discovery_profile(
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
    seed: DeterministicDiscoverySeedV1,
    results: tuple[SemanticProfileTaskResult, ...],
    provenance: ProfileExecutionProvenanceV1,
    experimental_arm: str,
) -> SemanticDiscoveryProfileV1:
    """Project completed stage results and verify discovery lineage in task order."""
    if not experimental_arm:
        raise ValueError("materialization requires a selected experimental arm")
    for result in results:
        identity = dict(result.execution_identity)
        if (
            identity.get("arm") != experimental_arm
            or identity.get("provider") != provenance.provider_identity
            or f"{result.model}@{identity.get('model_digest')}"
            != provenance.model_identity
            or identity.get("configuration_sha256")
            != provenance.model_configuration_sha256
            or result.execution_identity != results[0].execution_identity
        ):
            raise ValueError(
                "SP02 execution identity differs from profile provenance or arm"
            )
    source_contexts, private = tasks.create_task_contexts(parsed)
    canonical = {item.context_id: item for item in source_contexts}
    bindings = {item.context_id: item for item in private}

    def verified(contexts: list[TaskSourceContextV2]) -> set[str]:
        ids = {item.context_id for item in contexts}
        if len(ids) != len(contexts) or any(
            canonical.get(item.context_id) != item for item in contexts
        ):
            raise ValueError("executed task context differs from host-issued source")
        return ids

    rows = tasks.extract_structural_rows(
        parsed, seed.explicit_structure_candidates
    ).rows
    _, _, _, occurrence_ids = tasks.build_compact_term_candidate_cues(
        parsed,
        seed,
        parsed_sha256=parsed_sha256,
    )
    inspected: set[str] = set()
    completed: set[str] = set()
    omitted: set[str] = set()
    discovery_omissions: list[InventoryOmissionV1] = []
    discovery_omission_keys: set[bytes] = set()

    def retain_discovery_omission(omission: InventoryOmissionV1) -> None:
        key = _canonical(omission.model_dump(mode="json"))
        if key not in discovery_omission_keys:
            discovery_omission_keys.add(key)
            discovery_omissions.append(omission)

    validated_topics: set[bytes] = set()
    topics: list[DocumentTopicObservationV2] = []
    partition_ids: set[str] = set()
    navigation: list[NavigationTaskBinding] = []
    terminology: list[TerminologyTaskBinding] = []
    discovery: DiscoveryTaskBinding | None = None
    for result in results:
        task = result.task_input
        response = result.response
        if isinstance(task, tasks.DocumentTopicPartitionTaskInputV2):
            if discovery is not None or task.partition_id in partition_ids:
                raise ValueError("invalid discovery partition order or identity")
            partition_ids.add(task.partition_id)
            presented = verified(task.source_contexts)
            inspected.update(presented)
            if response.observations.status in {
                InventoryStatus.COMPLETE,
                InventoryStatus.INSPECTED_NOT_FOUND,
            }:
                completed.update(presented)
            omitted.update(
                context_id
                for omission in response.observations.omissions
                for context_id in omission.source_context_ids
            )
            for omission in response.observations.omissions:
                retain_discovery_omission(
                    InventoryOmissionV1(
                        reason=omission.reason,
                        evidence=_context_locators(
                            omission.source_context_ids, bindings
                        ),
                    )
                )
            topics.extend(response.observations.items)
            validated_topics.update(
                _canonical(item.model_dump(mode="json"))
                for item in response.observations.items
            )
        elif isinstance(task, tasks.DocumentTopicRollupTaskInputV2):
            if discovery is not None:
                raise ValueError("rollup follows final discovery")
            cues, _ = tasks.build_topic_observation_cues(topics)
            current = {cue.observation_id: cue for cue in cues}
            if any(
                current.get(cue.observation_id) != cue
                for cue in task.topic_observations
            ):
                raise ValueError("rollup input is outside completed discovery lineage")
            consumed = {cue.observation_id for cue in task.topic_observations}
            topics = [
                item
                for cue, item in zip(cues, topics, strict=True)
                if cue.observation_id not in consumed
            ]
            rolled = [
                DocumentTopicObservationV2(
                    topic=item.topic, description=item.description
                )
                for item in response.observations
            ]
            topics.extend(rolled)
            validated_topics.update(
                _canonical(item.model_dump(mode="json")) for item in rolled
            )
        elif isinstance(
            task,
            (
                tasks.DocumentDiscoveryWholeTaskInputV2,
                tasks.DocumentDiscoverySynthesisTaskInputV2,
            ),
        ):
            if discovery is not None:
                raise ValueError("only one final discovery result can be materialized")
            if isinstance(task, tasks.DocumentDiscoveryWholeTaskInputV2):
                if partition_ids:
                    raise ValueError(
                        "whole and partitioned discovery cannot be combined"
                    )
                available = verified(task.source_contexts)
                inspected.update(available)
                completed.update(available)
            else:
                cues, _ = tasks.build_topic_observation_cues(topics)
                if task.topic_observations != cues:
                    raise ValueError(
                        "synthesis input differs from completed discovery lineage"
                    )
                direct = verified(task.source_identity_contexts)
                topic_context_ids = {
                    context_id
                    for cue in task.topic_observations
                    for context_id in (
                        *cue.topic.evidence_context_ids,
                        *cue.description.evidence_context_ids,
                    )
                }
                available = direct | topic_context_ids
                if not topic_context_ids.issubset(inspected | direct):
                    raise ValueError("synthesis evidence is outside inspected source")
                for omission in task.omissions:
                    retain_discovery_omission(
                        InventoryOmissionV1(
                            reason=omission.reason,
                            evidence=_context_locators(
                                omission.source_context_ids, bindings
                            ),
                        )
                    )
            validate_task_context_references(response, allowed_context_ids=available)
            validated_topics.update(
                _canonical(item.model_dump(mode="json"))
                for item in response.major_topics.items
            )
            discovery = DiscoveryTaskBinding(
                response,
                tuple(canonical[key] for key in canonical if key in available),
                tuple(bindings[key] for key in bindings if key in available),
            )
        elif isinstance(task, tasks.NavigationTaskInputV2):
            for cue in task.topic_observations:
                content = cue.model_dump(mode="json", exclude={"observation_id"})
                if _canonical(content) not in validated_topics:
                    raise ValueError(
                        "navigation topic lacks validated discovery lineage"
                    )
            verified(task.source_contexts)
            contexts = tasks.navigation_allowed_context_ids(task)
            navigation.append(
                NavigationTaskBinding(
                    task,
                    response,
                    tuple(bindings[key] for key in bindings if key in contexts),
                    tuple(rows),
                )
            )
        elif isinstance(task, tasks.TerminologyTaskInputV2):
            contexts = verified(task.source_contexts)
            terminology.append(
                TerminologyTaskBinding(
                    task,
                    response,
                    tuple(bindings[key] for key in bindings if key in contexts),
                    {
                        cue.candidate_id: occurrence_ids[cue.candidate_id]
                        for cue in task.candidates
                    },
                )
            )
        else:
            raise TypeError("unknown completed SP02 task")
    if discovery is None:
        raise ValueError("materialization requires completed document discovery")
    return _project_profile(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        discovery=discovery,
        navigation_batches=tuple(navigation),
        terminology_batches=tuple(terminology),
        provenance=provenance,
        discovery_processed={
            bindings[key].source_block_id for key in completed - omitted
        },
        discovery_omissions=discovery_omissions,
        execution_keys=tuple(
            _identity(
                "spexec",
                [result.observation.call_key, result.response.model_dump(mode="json")],
            )
            for result in results
        ),
    )

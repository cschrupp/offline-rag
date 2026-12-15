from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.ingestion.semantic_profile_discovery import (
    DerivationMethod,
    DeterministicDiscoverySeedV1,
    IdentifierKind,
    InventoryStatus,
    StructuralListCandidateV1,
    ValueStatus,
    deterministic_seed_identity,
    extract_deterministic_discovery_seed,
)
from offline_rag.ingestion.semantic_profile_tasks import (
    DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT,
    DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT,
    DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT,
    DOCUMENT_TOPIC_PARTITION_CONTRACT,
    DOCUMENT_TOPIC_ROLLUP_CONTRACT,
    BoundSourceNavigationReferenceV2,
    ContextualClaimV2,
    DocumentDiscoveryWholeResponseV2,
    DocumentDiscoveryWholeTaskInputV2,
    DocumentTopicObservationV2,
    DocumentTopicPartitionResponseV2,
    DocumentTopicPartitionTaskInputV2,
    DocumentTopicRollupResponseV2,
    DocumentTopicRollupTaskInputV2,
    NavigationRowCueV2,
    NavigationTaskInputV2,
    NavigationTaskResponseV2,
    NewLiteralOccurrenceV2,
    OmittedSectionDescriptionV2,
    SectionDescriptionRequestV2,
    SectionDescriptionResponseV2,
    SourceNavigationReferenceV2,
    StageTokenBudgetV2,
    TaskSourceContextV2,
    TermApplicabilityV2,
    TermConflictObservationV2,
    TerminologyTaskResponseV2,
    TermSenseObservationV2,
    TopicObservationCueV2,
    TopicRollupObservationV2,
    bind_navigation_references,
    bind_topic_rollup_output_cues,
    build_compact_term_candidate_cues,
    build_navigation_row_cues,
    build_navigation_task_input,
    build_section_description_requests,
    build_terminology_task_input,
    build_topic_observation_cues,
    check_new_occurrence_against_seed,
    consolidate_exact_topic_observations,
    create_task_contexts,
    export_task_json_schemas,
    extract_structural_rows,
    navigation_allowed_context_ids,
    plan_discovery_aggregation,
    plan_navigation_batches,
    plan_source_partitions,
    resolve_navigation_destination,
    resolve_new_literal_occurrence,
    unaccounted_term_candidate_ids,
    validate_navigation_response_bindings,
    validate_task_context_references,
    validate_topic_rollup_bindings,
)

PARSED_SHA256 = "a" * 64


def _parsed(
    block_specs: list[tuple[ContentType, str, list[str], int]],
) -> ParsedDocument:
    document_id = "doc_" + "b" * 64
    blocks = [
        ContentBlock(
            id=f"block_{index}",
            document_id=document_id,
            order=index,
            content_type=kind,
            text=text,
            section_path=section_path,
            page_number=page,
            metadata={},
        )
        for index, (kind, text, section_path, page) in enumerate(block_specs)
    ]
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="synthetic://semantic-profile",
            title="Synthetic technical source",
            content_hash="c" * 64,
            ingested_at=datetime(2026, 12, 13, tzinfo=UTC),
            parser_version="synthetic-v1",
        ),
        blocks=blocks,
        parser_name="synthetic",
        parser_version="1",
        parsed_artifact_id="parsed_" + "d" * 64,
        parse_config_hash="cfg_" + "e" * 64,
    )


def _seed(parsed: ParsedDocument) -> DeterministicDiscoverySeedV1:
    candidate = extract_deterministic_discovery_seed(
        parsed, parsed_sha256=PARSED_SHA256
    )
    return candidate.model_copy(
        update={"seed_id": deterministic_seed_identity(candidate)}
    )


def _navigation_row_bindings(rows):
    context_id_by_block = {}
    for row in rows:
        context_id_by_block.setdefault(
            row.source_block_id, f"ctx_{len(context_id_by_block) + 1}"
        )
    return build_navigation_row_cues(rows, context_id_by_block=context_id_by_block)


def _claim(value: str, context_id: str) -> ContextualClaimV2[str]:
    return ContextualClaimV2[str](
        value=value,
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence_context_ids=[context_id],
        derivation_method=DerivationMethod.SOURCE_QUOTE,
    )


def _term_sense(candidate_id: str, definition: str) -> TermSenseObservationV2:
    unknown = ContextualClaimV2[str](
        value=None,
        status=ValueStatus.UNKNOWN,
        evidence_context_ids=[],
        derivation_method=DerivationMethod.NONE,
    )
    return TermSenseObservationV2(
        observed_label="ABC",
        candidate_ids=[candidate_id],
        identifier_kind=ContextualClaimV2[IdentifierKind](
            value=IdentifierKind.ACRONYM,
            status=ValueStatus.DERIVED_SUPPORTED,
            evidence_context_ids=["ctx_1"],
            derivation_method=DerivationMethod.MODEL_INTERPRETATION,
        ),
        exact_source_expansion=unknown,
        preferred_concept_or_measurement=unknown,
        definition=_claim(definition, "ctx_1"),
        quantity_or_property_kind=unknown,
        source_unit=unknown,
        applicability=TermApplicabilityV2(
            manufacturer=unknown,
            tool_or_instrument=unknown,
            revision=unknown,
            software_or_firmware=unknown,
            acquisition_mode=unknown,
            use_context=unknown,
        ),
        verified_aliases=[],
        related_concepts=[],
    )


def test_compact_candidate_cues_keep_all_occurrences_without_model_locators() -> None:
    parsed = _parsed(
        [
            (ContentType.HEADING, "Manual", ["Manual"], 1),
            (
                ContentType.TEXT,
                "ABC (Alpha Beta Code); ABC is repeated.",
                ["Manual"],
                2,
            ),
            (ContentType.TEXT, "ABC appears in a different context.", ["Other"], 3),
        ]
    )
    seed = _seed(parsed)
    cues, contexts, bindings, candidate_bindings = build_compact_term_candidate_cues(
        parsed, seed, parsed_sha256=PARSED_SHA256
    )

    assert len(cues) == len(seed.candidate_occurrences)
    assert len({cue.candidate_id for cue in cues}) == len(cues)
    assert len({binding.context_id for binding in bindings}) == len(parsed.blocks)
    assert {context.context_id for context in contexts} == {
        binding.context_id for binding in bindings
    }
    abc_cues = [cue for cue in cues if cue.observed_spelling == "ABC"]
    assert len(abc_cues) >= 3
    assert len({cue.context_id for cue in abc_cues}) > 1
    assert any(cue.occurrence_ordinal_in_context == 2 for cue in abc_cues)
    assert all("char_start" not in cue.model_dump() for cue in cues)
    assert all("source_block_id" not in cue.model_dump() for cue in cues)
    assert set(candidate_bindings) == {cue.candidate_id for cue in cues}
    assert set(candidate_bindings.values()) == {
        candidate.occurrence_id for candidate in seed.candidate_occurrences
    }


def test_terminology_input_retains_candidate_free_context_for_discovery() -> None:
    parsed = _parsed(
        [
            (ContentType.TEXT, "ABC has a source-defined meaning.", ["Terms"], 1),
            (
                ContentType.TEXT,
                "The unrecognized label Zeta is described here.",
                ["Terms"],
                2,
            ),
        ]
    )
    cues, contexts, _, _ = build_compact_term_candidate_cues(
        parsed, _seed(parsed), parsed_sha256=PARSED_SHA256
    )
    assert len({cue.context_id for cue in cues}) < len(contexts)
    task = build_terminology_task_input(
        "part_1", source_contexts=contexts, candidates=cues
    )
    assert len(task.source_contexts) == len(contexts)
    assert len(task.candidates) == len(cues)
    with pytest.raises(ValueError, match="outside its source partition"):
        build_terminology_task_input(
            "part_2",
            source_contexts=[contexts[-1]],
            candidates=cues,
        )


def test_new_identifier_occurrences_resolve_from_exact_quotes_only() -> None:
    parsed = _parsed(
        [
            (ContentType.TEXT, "ABC first meaning; ABC second meaning.", ["Terms"], 4),
        ]
    )
    _, _, bindings, _ = build_compact_term_candidate_cues(
        parsed, _seed(parsed), parsed_sha256=PARSED_SHA256
    )
    resolved_status, locator = resolve_new_literal_occurrence(
        parsed,
        bindings,
        NewLiteralOccurrenceV2(
            context_id="ctx_1",
            observed_spelling="ABC",
            exact_source_quote="ABC first meaning",
        ),
    )
    assert resolved_status == "resolved"
    assert locator is not None
    assert locator.char_start == parsed.blocks[0].text.index("ABC")
    assert parsed.blocks[0].text[locator.char_start : locator.char_end] == "ABC"

    repeated_status, repeated_locator = resolve_new_literal_occurrence(
        parsed,
        bindings,
        NewLiteralOccurrenceV2(
            context_id="ctx_1",
            observed_spelling="ABC",
            exact_source_quote="ABC",
        ),
    )
    assert repeated_status == "ambiguous"
    assert repeated_locator is None

    unknown_status, unknown_locator = resolve_new_literal_occurrence(
        parsed,
        bindings,
        NewLiteralOccurrenceV2(
            context_id="ctx_1",
            observed_spelling="XYZ",
            exact_source_quote="XYZ absent from source",
        ),
    )
    assert unknown_status == "unresolved"
    assert unknown_locator is None


def test_new_occurrence_must_be_absent_from_deterministic_seed() -> None:
    parsed = _parsed([(ContentType.TEXT, "ABC is defined here.", ["Terms"], 4)])
    seed = _seed(parsed)
    seeded = seed.candidate_occurrences[0]
    assert (
        check_new_occurrence_against_seed(
            seeded.locator,
            observed_spelling=seeded.observed_spelling,
            seed=seed,
        )
        == "already_seeded"
    )

    start = parsed.blocks[0].text.index("defined")
    unknown_locator = seeded.locator.model_copy(
        update={"char_start": start, "char_end": start + len("defined")}
    )
    assert (
        check_new_occurrence_against_seed(
            unknown_locator,
            observed_spelling="defined",
            seed=seed,
        )
        == "not_in_seed"
    )

    null_span_candidate = seeded.model_copy(
        update={
            "locator": seeded.locator.model_copy(
                update={"char_start": None, "char_end": None}
            )
        }
    )
    partial_seed = seed.model_copy(
        update={"candidate_occurrences": [null_span_candidate]}
    )
    assert (
        check_new_occurrence_against_seed(
            unknown_locator,
            observed_spelling=seeded.observed_spelling,
            seed=partial_seed,
        )
        == "ambiguous"
    )


def test_navigation_source_row_is_distinct_from_cross_partition_destination() -> None:
    parsed = _parsed(
        [
            (ContentType.HEADING, "Contents", ["Front Matter"], 1),
            (ContentType.TABLE, "Analysis ........ iv", ["Contents"], 1),
            (ContentType.HEADING, "Analysis", ["Chapter 4", "Analysis"], 7),
        ]
    )
    structure = StructuralListCandidateV1(
        kind="table_of_contents",
        heading_block_id="block_0",
        content_block_ids=["block_1"],
        status="candidate",
    )
    row_inventory = extract_structural_rows(parsed, [structure])
    row = row_inventory.rows[0]
    assert set(row.roles) == {"table", "table_of_contents"}
    assert row.cell_boundaries_available is False

    row_cues, row_bindings = _navigation_row_bindings(row_inventory.rows)
    assert row_cues[0].row_candidate_id == "row_1"
    assert row_cues[0].model_dump().get("row_id") is None
    reference = SourceNavigationReferenceV2(
        source_row_candidate_id=row_cues[0].row_candidate_id,
        label="Analysis",
        printed_page_label="iv",
    )
    response = NavigationTaskResponseV2(
        schema_version="semantic-source-navigation-task-response-v2",
        section_descriptions=[],
        omitted_section_descriptions=[],
        source_navigation_references=[reference],
    )
    validate_navigation_response_bindings(
        response,
        expected_section_candidate_ids=set(),
        source_rows=row_inventory.rows,
        row_candidate_id_to_row_id=row_bindings,
    )
    bound_references = bind_navigation_references(
        response,
        expected_section_candidate_ids=set(),
        source_rows=row_inventory.rows,
        row_candidate_id_to_row_id=row_bindings,
    )
    bound_reference = bound_references[0]
    assert isinstance(bound_reference, BoundSourceNavigationReferenceV2)
    assert bound_reference.source_row_id == row.row_id
    resolution = resolve_navigation_destination(
        bound_reference,
        source_rows=row_inventory.rows,
        parsed=parsed,
        printed_to_physical_pages={"iv": [7]},
    )
    assert resolution.status == "resolved"
    assert resolution.resolution_basis == "printed_page_mapping_and_heading"
    assert resolution.source_evidence.page_number == 1
    assert resolution.physical_destinations[0].page_number == 7
    assert (
        resolution.source_evidence.block_id
        != resolution.physical_destinations[0].block_id
    )


def test_navigation_rejects_label_combined_across_separate_source_cells() -> None:
    parsed = _parsed(
        [
            (ContentType.HEADING, "Contents", ["Front Matter"], 1),
            (ContentType.TABLE, "| 1.0 | Overview ........ 7 |", ["Contents"], 1),
        ]
    )
    structure = StructuralListCandidateV1(
        kind="table_of_contents",
        heading_block_id="block_0",
        content_block_ids=["block_1"],
        status="candidate",
    )
    rows = extract_structural_rows(parsed, [structure]).rows
    cues, bindings = _navigation_row_bindings(rows)

    combined_label = NavigationTaskResponseV2(
        schema_version="semantic-source-navigation-task-response-v2",
        section_descriptions=[],
        omitted_section_descriptions=[],
        source_navigation_references=[
            SourceNavigationReferenceV2(
                source_row_candidate_id=cues[0].row_candidate_id,
                label="1.0 Overview",
                printed_page_label=None,
            )
        ],
    )
    with pytest.raises(ValueError, match="label is not present in its source row"):
        validate_navigation_response_bindings(
            combined_label,
            expected_section_candidate_ids=set(),
            source_rows=rows,
            row_candidate_id_to_row_id=bindings,
        )

    heading_only_label = combined_label.model_copy(
        update={
            "source_navigation_references": [
                combined_label.source_navigation_references[0].model_copy(
                    update={"label": "Overview"}
                )
            ]
        }
    )
    validate_navigation_response_bindings(
        heading_only_label,
        expected_section_candidate_ids=set(),
        source_rows=rows,
        row_candidate_id_to_row_id=bindings,
    )


def test_navigation_ambiguous_unresolved_and_printed_physical_pages() -> None:
    parsed = _parsed(
        [
            (ContentType.TABLE, "Calibration ........ 3", ["Contents"], 1),
            (ContentType.HEADING, "Calibration", ["Chapter 1"], 8),
            (ContentType.HEADING, "Calibration", ["Appendix"], 12),
        ]
    )
    row_inventory = extract_structural_rows(parsed)
    row_cues, row_bindings = _navigation_row_bindings(row_inventory.rows)
    reference = SourceNavigationReferenceV2(
        source_row_candidate_id=row_cues[0].row_candidate_id,
        label="Calibration",
        printed_page_label="3",
    )
    bound_reference = bind_navigation_references(
        NavigationTaskResponseV2(
            schema_version="semantic-source-navigation-task-response-v2",
            section_descriptions=[],
            omitted_section_descriptions=[],
            source_navigation_references=[reference],
        ),
        expected_section_candidate_ids=set(),
        source_rows=row_inventory.rows,
        row_candidate_id_to_row_id=row_bindings,
    )[0]
    ambiguous = resolve_navigation_destination(
        bound_reference,
        source_rows=row_inventory.rows,
        parsed=parsed,
    )
    assert ambiguous.status == "ambiguous"
    assert {item.page_number for item in ambiguous.physical_destinations} == {8, 12}

    mapped = resolve_navigation_destination(
        bound_reference,
        source_rows=row_inventory.rows,
        parsed=parsed,
        printed_to_physical_pages={"3": [8]},
    )
    assert mapped.status == "resolved"
    assert mapped.physical_destinations[0].page_number == 8
    assert mapped.physical_destinations[0].page_number != int(
        bound_reference.printed_page_label
    )

    missing_parsed = _parsed(
        [(ContentType.TABLE, "Not found ........ 99", ["Contents"], 1)]
    )
    missing_rows = extract_structural_rows(missing_parsed)
    missing_cues, missing_bindings = _navigation_row_bindings(missing_rows.rows)
    unresolved_reference = SourceNavigationReferenceV2(
        source_row_candidate_id=missing_cues[0].row_candidate_id,
        label="Not found",
        printed_page_label=None,
    )
    unresolved_bound = bind_navigation_references(
        NavigationTaskResponseV2(
            schema_version="semantic-source-navigation-task-response-v2",
            section_descriptions=[],
            omitted_section_descriptions=[],
            source_navigation_references=[unresolved_reference],
        ),
        expected_section_candidate_ids=set(),
        source_rows=missing_rows.rows,
        row_candidate_id_to_row_id=missing_bindings,
    )[0]
    unresolved = resolve_navigation_destination(
        unresolved_bound,
        source_rows=missing_rows.rows,
        parsed=missing_parsed,
    )
    assert unresolved.status == "unresolved"

    with pytest.raises(ValueError, match="unknown row candidate"):
        validate_navigation_response_bindings(
            NavigationTaskResponseV2(
                schema_version="semantic-source-navigation-task-response-v2",
                section_descriptions=[],
                omitted_section_descriptions=[],
                source_navigation_references=[
                    SourceNavigationReferenceV2(
                        source_row_candidate_id="row_999",
                        label="Calibration",
                        printed_page_label="3",
                    )
                ],
            ),
            expected_section_candidate_ids=set(),
            source_rows=row_inventory.rows,
            row_candidate_id_to_row_id=row_bindings,
        )


def test_navigation_payload_reuses_compact_topics_and_marks_selective_omissions() -> (
    None
):
    parsed = _parsed(
        [
            (ContentType.HEADING, "Contents", ["Contents"], 1),
            (
                ContentType.TABLE,
                "Scope ........ iv\nParameters ........ 4",
                ["Contents"],
                1,
            ),
            (ContentType.HEADING, "Scope", ["Chapter 1", "Scope"], 2),
            (ContentType.TEXT, "Scope objective details.", ["Chapter 1", "Scope"], 2),
            (ContentType.HEADING, "Parameters", ["Chapter 2", "Parameters"], 4),
            (
                ContentType.TEXT,
                "Parameter descriptions.",
                ["Chapter 2", "Parameters"],
                4,
            ),
        ]
    )
    contexts, _ = create_task_contexts(parsed)
    context_id_by_block = {
        f"block_{index}": f"ctx_{index + 1}" for index in range(len(parsed.blocks))
    }
    scope_observation = DocumentTopicObservationV2(
        topic=_claim("Scope", "ctx_4"),
        description=_claim("The source defines its scope.", "ctx_4"),
    )
    parameter_observation = DocumentTopicObservationV2(
        topic=_claim("Parameters", "ctx_6"),
        description=_claim("The source describes parameters.", "ctx_6"),
    )
    topic_cues, _ = build_topic_observation_cues(
        [scope_observation, parameter_observation]
    )
    requests, _ = build_section_description_requests(
        _seed(parsed), topic_cues, context_id_by_block=context_id_by_block
    )
    toc_candidate = StructuralListCandidateV1(
        kind="table_of_contents",
        heading_block_id="block_0",
        content_block_ids=["block_1"],
        status="candidate",
    )
    structural_rows = extract_structural_rows(parsed, [toc_candidate])
    toc_rows = [row for row in structural_rows.rows if "table_of_contents" in row.roles]
    row_cues, row_bindings = build_navigation_row_cues(
        toc_rows, context_id_by_block=context_id_by_block
    )
    task_input = build_navigation_task_input(
        section_requests=requests,
        topic_observations=topic_cues,
        source_contexts=contexts,
        source_rows=row_cues,
    )

    assert isinstance(task_input, NavigationTaskInputV2)
    assert {context.context_id for context in task_input.source_contexts} == {
        "ctx_1",
        "ctx_3",
        "ctx_5",
    }
    assert [item.observation_id for item in task_input.topic_observations] == [
        "obs_1",
        "obs_2",
    ]
    assert all(
        "source_block_id" not in row.model_dump() for row in task_input.source_rows
    )
    assert navigation_allowed_context_ids(task_input) >= {
        "ctx_1",
        "ctx_3",
        "ctx_4",
        "ctx_5",
        "ctx_6",
    }
    assert set(row_bindings) == {row.row_candidate_id for row in row_cues}

    scope_section_id = next(
        item.section_candidate_id
        for item in requests
        if item.heading_path[-1] == "Scope"
    )
    parameter_section_id = next(
        item.section_candidate_id
        for item in requests
        if item.heading_path[-1] == "Parameters"
    )
    response = NavigationTaskResponseV2(
        schema_version="semantic-source-navigation-task-response-v2",
        section_descriptions=[
            SectionDescriptionResponseV2(
                section_candidate_id=scope_section_id,
                description=_claim("Defines the manual's scope.", "ctx_4"),
            )
        ],
        omitted_section_descriptions=[
            OmittedSectionDescriptionV2(
                section_candidate_id="sec_1", reason="heading_sufficient"
            ),
            OmittedSectionDescriptionV2(
                section_candidate_id=parameter_section_id,
                reason="duplicate_or_redundant",
            ),
        ],
        source_navigation_references=[],
    )
    validate_navigation_response_bindings(
        response,
        expected_section_candidate_ids={item.section_candidate_id for item in requests},
        source_rows=structural_rows.rows,
        row_candidate_id_to_row_id=row_bindings,
    )

    incomplete = response.model_copy(
        update={
            "omitted_section_descriptions": response.omitted_section_descriptions[:1]
        }
    )
    with pytest.raises(ValueError, match="account for every section"):
        validate_navigation_response_bindings(
            incomplete,
            expected_section_candidate_ids={
                item.section_candidate_id for item in requests
            },
            source_rows=structural_rows.rows,
            row_candidate_id_to_row_id=row_bindings,
        )


def test_structural_table_extraction_preserves_literal_rows_not_cells() -> None:
    table_text = (
        "Term | Meaning\nABC | Alpha Beta Code\nNMR | Nuclear Magnetic Resonance\n"
    )
    parsed = _parsed([(ContentType.TABLE, table_text, ["Appendix", "Terms"], 9)])
    rows = extract_structural_rows(parsed)

    assert rows.table_block_count == 1
    assert [row.row_text for row in rows.rows] == table_text.rstrip("\n").split("\n")
    for row in rows.rows:
        assert parsed.blocks[0].text[row.char_start : row.char_end] == row.row_text
        assert row.cell_boundaries_available is False
        assert "cells" not in row.model_dump()


def test_structural_partition_planner_prefers_whole_document_then_packs_units() -> None:
    parsed = _parsed(
        [
            (ContentType.TEXT, "aa", ["Manual", "A"], 1),
            (ContentType.TEXT, "bb", ["Manual", "A"], 1),
            (ContentType.TEXT, "cc", ["Manual", "B"], 2),
            (ContentType.TEXT, "dd", ["Manual", "B"], 2),
            (ContentType.TEXT, "eee", ["Manual", "C", "C.1"], 3),
        ]
    )
    all_ids = [block.id for block in parsed.blocks]
    whole = plan_source_partitions(
        parsed,
        arm_input_budgets={"qwen4": 20},
        measure_input_tokens=lambda _arm, ids: sum(
            len(block.text) for block in parsed.blocks if block.id in ids
        ),
    )
    assert whole.strategy == "complete_document"
    assert whole.arm_names == ("qwen4",)
    assert whole.partitions == (tuple(all_ids),)

    split = plan_source_partitions(
        parsed,
        arm_input_budgets={"qwen4": 7},
        measure_input_tokens=lambda _arm, ids: sum(
            len(block.text) for block in parsed.blocks if block.id in ids
        ),
    )
    assert split.strategy == "structural_partitions"
    observed = [block_id for part in split.partitions for block_id in part]
    observed.extend(split.unfit_block_ids)
    assert observed == all_ids
    assert all(size <= 7 for size in dict(split.measured_input_tokens_by_arm)["qwen4"])
    assert split.partitions[0] == ("block_0", "block_1")


def test_structural_partition_planner_preserves_unfit_block_without_truncation() -> (
    None
):
    parsed = _parsed([(ContentType.TEXT, "too-large", ["Manual", "Section"], 1)])
    plan = plan_source_partitions(
        parsed,
        arm_input_budgets={"qwen4": 3},
        measure_input_tokens=lambda _arm, ids: 20 * len(ids),
    )
    assert plan.partitions == ()
    assert plan.unfit_block_ids == ("block_0",)


def test_source_partitions_fit_single_and_multiple_model_arms() -> None:
    parsed = _parsed(
        [
            (ContentType.TEXT, "aa", ["Manual", "A"], 1),
            (ContentType.TEXT, "bb", ["Manual", "A"], 1),
            (ContentType.TEXT, "cc", ["Manual", "B"], 2),
            (ContentType.TEXT, "dd", ["Manual", "B"], 2),
            (ContentType.TEXT, "e", ["Manual", "C"], 3),
        ]
    )
    by_id = {block.id: block for block in parsed.blocks}

    def measure(arm_name: str, block_ids: list[str]) -> int:
        source_size = sum(len(by_id[block_id].text) for block_id in block_ids)
        return source_size + (2 if arm_name == "frontier" else 0)

    plan = plan_source_partitions(
        parsed,
        arm_input_budgets={"qwen4": 5, "frontier": 8},
        measure_input_tokens=measure,
    )
    assert plan.strategy == "structural_partitions"
    assert plan.arm_names == ("qwen4", "frontier")
    assert plan.unfit_block_ids == ()
    assert [block for part in plan.partitions for block in part] == [
        f"block_{index}" for index in range(len(parsed.blocks))
    ]
    per_arm = dict(plan.measured_input_tokens_by_arm)
    for arm_name, budget in {"qwen4": 5, "frontier": 8}.items():
        assert len(per_arm[arm_name]) == len(plan.partitions)
        assert all(tokens <= budget for tokens in per_arm[arm_name])

    single_arm_plan = plan_source_partitions(
        parsed,
        arm_input_budgets={"qwen4": 5},
        measure_input_tokens=lambda _arm_name, block_ids: sum(
            len(by_id[block_id].text) for block_id in block_ids
        ),
    )
    assert single_arm_plan.arm_names == ("qwen4",)
    assert single_arm_plan.partitions == plan.partitions

    impossible = plan_source_partitions(
        _parsed([(ContentType.TEXT, "too large", ["Manual", "A"], 1)]),
        arm_input_budgets={"qwen4": 3, "frontier": 5},
        measure_input_tokens=lambda _arm, ids: 20 * len(ids),
    )
    assert impossible.partitions == ()
    assert impossible.unfit_block_ids == ("block_0",)


def test_navigation_batches_share_exact_boundaries_across_model_arms() -> None:
    observations = [
        TopicObservationCueV2(
            observation_id=f"obs_{index}",
            topic=_claim(f"Topic {index}", f"ctx_{index}"),
            description=_claim(f"Description {index}", f"ctx_{index}"),
        )
        for index in (1, 2)
    ]
    contexts = [
        TaskSourceContextV2(
            context_id=f"ctx_{index}",
            physical_page=index,
            section_path=[f"Chapter {index}"],
            content_type="heading",
            source_text=f"Chapter {index}",
        )
        for index in (1, 2)
    ]
    sections = [
        SectionDescriptionRequestV2(
            section_candidate_id=f"sec_{index}",
            heading_path=[f"Chapter {index}"],
            source_context_ids=[f"ctx_{index}"],
            topic_observation_ids=[f"obs_{index}"],
        )
        for index in (1, 2)
    ]
    rows = [
        NavigationRowCueV2(
            row_candidate_id=f"row_{index}",
            context_id=f"ctx_{index + 2}",
            row_index=index,
            roles=["table_of_contents"],
            raw_row=f"Chapter {index} ........ {index}xxx",
        )
        for index in (1, 2)
    ]

    def measure(_arm: str, task_input: NavigationTaskInputV2) -> int:
        return (
            10 * len(task_input.section_candidates)
            + 4 * len(task_input.topic_observations)
            + 4 * len(task_input.source_contexts)
            + sum(len(row.raw_row) for row in task_input.source_rows)
        )

    plan = plan_navigation_batches(
        section_requests=sections,
        topic_observations=observations,
        source_contexts=contexts,
        source_rows=rows,
        arm_input_budgets={"qwen4": 30, "frontier": 100},
        measure_input_tokens=measure,
    )
    assert plan.unfit_section_candidate_ids == ()
    assert plan.unfit_row_candidate_ids == ()
    section_batches = [
        batch for batch in plan.batches if batch.task_kind == "section_descriptions"
    ]
    row_batches = [
        batch for batch in plan.batches if batch.task_kind == "source_navigation_rows"
    ]
    assert [item for batch in section_batches for item in batch.candidate_ids] == [
        "sec_1",
        "sec_2",
    ]
    assert [item for batch in row_batches for item in batch.candidate_ids] == [
        "row_1",
        "row_2",
    ]
    assert len(section_batches) == 2
    assert len(row_batches) == 2
    for batch in plan.batches:
        assert dict(batch.measured_input_tokens_by_arm)["qwen4"] <= 30
        assert dict(batch.measured_input_tokens_by_arm)["frontier"] <= 100


def test_task_responses_preserve_unaccounted_candidates_and_validate_scope() -> None:
    response = TerminologyTaskResponseV2(
        schema_version="semantic-source-terminology-task-response-v2",
        partition_id="part_1",
        senses=[],
        non_identifier_candidate_ids=[],
        unresolved_candidate_ids=["cand_2"],
        newly_discovered_terms={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
        conflicts=[],
    )
    assert unaccounted_term_candidate_ids(
        response, expected_candidate_ids={"cand_1", "cand_2"}
    ) == ["cand_1"]
    validate_task_context_references(
        response,
        allowed_context_ids=set(),
        allowed_candidate_ids={"cand_1", "cand_2"},
    )
    with pytest.raises(ValueError, match="outside its task input"):
        validate_task_context_references(
            response,
            allowed_context_ids=set(),
            allowed_candidate_ids={"cand_1"},
        )


def test_multiple_candidate_senses_require_an_explicit_conflict_record() -> None:
    first = _term_sense("cand_1", "First context-specific interpretation.")
    second = _term_sense("cand_1", "Second context-specific interpretation.")
    base = {
        "schema_version": "semantic-source-terminology-task-response-v2",
        "partition_id": "part_1",
        "senses": [first, second],
        "non_identifier_candidate_ids": [],
        "unresolved_candidate_ids": [],
        "newly_discovered_terms": {
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
    }
    with pytest.raises(ValidationError, match="explicit conflict"):
        TerminologyTaskResponseV2(**base, conflicts=[])

    response = TerminologyTaskResponseV2(
        **base,
        conflicts=[
            TermConflictObservationV2(
                candidate_ids=["cand_1"],
                interpretations=[first, second],
                evidence_context_ids=["ctx_1"],
            )
        ],
    )
    assert (
        unaccounted_term_candidate_ids(response, expected_candidate_ids={"cand_1"})
        == []
    )


def test_schema_identities_are_new_and_inventories_remain_unbounded() -> None:
    schemas = export_task_json_schemas()
    assert len(schemas) == len(set(schemas))
    assert schemas[DOCUMENT_TOPIC_PARTITION_CONTRACT]["$id"] == (
        f"urn:seneca:{DOCUMENT_TOPIC_PARTITION_CONTRACT}"
    )
    assert "semantic-source-extraction-response-v1" not in schemas
    schema = schemas[DOCUMENT_TOPIC_PARTITION_CONTRACT]
    serialized = str(schema)
    assert "maxItems" not in serialized
    assert "additionalProperties" in serialized


def test_exported_task_schema_files_match_strict_models_without_caps() -> None:
    schemas = export_task_json_schemas()
    schema_directory = Path(__file__).resolve().parents[2] / "schemas"
    for contract, schema in schemas.items():
        assert schema["$id"] == f"urn:seneca:{contract}"
        exported = json.loads(
            (schema_directory / f"{contract}.json").read_text(encoding="utf-8")
        )
        assert exported == schema
    terminology_schema = schemas["semantic-source-terminology-task-response-v2"]
    assert "maxItems" not in json.dumps(terminology_schema)


def test_document_topic_response_requires_coverage_and_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        DocumentTopicPartitionResponseV2.model_validate(
            {
                "schema_version": DOCUMENT_TOPIC_PARTITION_CONTRACT,
                "partition_id": "part_1",
                "observations": {"status": "complete", "items": [], "omissions": []},
            }
        )
    valid_input = DocumentTopicPartitionTaskInputV2(
        schema_version="semantic-source-document-topic-task-input-v2",
        partition_id="part_1",
        source_contexts=[],
    )
    assert valid_input.partition_id == "part_1"
    with pytest.raises(ValidationError):
        DocumentTopicPartitionTaskInputV2.model_validate(
            {
                "schema_version": "semantic-source-document-topic-task-input-v2",
                "partition_id": "part_1",
                "source_contexts": [],
                "source_block_ids": ["private-id"],
            }
        )


def test_task_budget_fails_closed_when_reservations_exhaust_context() -> None:
    budget = StageTokenBudgetV2(
        effective_context_tokens=65_536,
        output_reservation_tokens=8_192,
        safety_margin_tokens=2_048,
    )
    assert budget.input_budget_tokens == 55_296
    with pytest.raises(ValueError, match="no input budget"):
        _ = StageTokenBudgetV2(
            effective_context_tokens=10,
            output_reservation_tokens=8,
            safety_margin_tokens=2,
        ).input_budget_tokens


def test_partition_budget_counts_schema_and_message_framing_exactly_once() -> None:
    parsed = _parsed([(ContentType.TEXT, "source", ["Manual", "A"], 1)])
    budget = StageTokenBudgetV2(
        effective_context_tokens=100,
        output_reservation_tokens=20,
        safety_margin_tokens=10,
    )

    def measure_exact_input(_arm_name: str, block_ids: list[str]) -> int:
        source_tokens = 6 * len(block_ids)
        schema_and_framing_tokens = 18
        return source_tokens + schema_and_framing_tokens

    plan = plan_source_partitions(
        parsed,
        arm_input_budgets={"qwen4": budget.input_budget_tokens},
        measure_input_tokens=measure_exact_input,
    )

    assert plan.partitions == (("block_0",),)
    assert dict(plan.measured_input_tokens_by_arm)["qwen4"] == (24,)


def test_whole_document_input_and_rollup_contracts_have_distinct_identities() -> None:
    whole = DocumentDiscoveryWholeTaskInputV2(
        schema_version=DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT,
        coverage_scope="complete_parsed_document",
        source_contexts=[],
    )
    assert whole.coverage_scope == "complete_parsed_document"
    whole_response = DocumentDiscoveryWholeResponseV2(
        schema_version=DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT,
        original_title=_claim("Source title", "ctx_1"),
        descriptive_title=_claim("Descriptive title", "ctx_1"),
        document_type=_claim("Technical manual", "ctx_1"),
        publisher_or_manufacturer=_claim("Publisher", "ctx_1"),
        document_number=_claim("DOC-1", "ctx_1"),
        revision=_claim("Revision D", "ctx_1"),
        language=_claim("English", "ctx_1"),
        primary_domain=_claim("Engineering", "ctx_1"),
        secondary_domains={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
        primary_subjects={
            "status": InventoryStatus.COMPLETE,
            "items": [_claim("Calibration", "ctx_1")],
            "omissions": [],
        },
        secondary_subjects={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
        abstract=_claim("A source-supported description.", "ctx_1"),
        major_topics={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
        applicability={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
        information_types={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
        limitations={
            "status": InventoryStatus.INSPECTED_NOT_FOUND,
            "items": [],
            "omissions": [],
        },
    )
    assert whole_response.schema_version == DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT
    schemas = export_task_json_schemas()
    assert schemas[DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT]["$id"] == (
        f"urn:seneca:{DOCUMENT_DISCOVERY_WHOLE_INPUT_CONTRACT}"
    )
    assert schemas[DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT]["$id"] == (
        f"urn:seneca:{DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT}"
    )
    assert schemas[DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT]["$id"] == (
        f"urn:seneca:{DOCUMENT_DISCOVERY_WHOLE_RESPONSE_CONTRACT}"
    )
    assert schemas[DOCUMENT_TOPIC_ROLLUP_CONTRACT]["$id"] == (
        f"urn:seneca:{DOCUMENT_TOPIC_ROLLUP_CONTRACT}"
    )


def test_topic_rollup_requires_complete_source_bound_reduction() -> None:
    source_observations = [
        DocumentTopicObservationV2(
            topic=_claim(f"Topic {index}", f"ctx_{index}"),
            description=_claim(f"Description {index}", f"ctx_{index}"),
        )
        for index in range(1, 4)
    ]
    cues, _ = build_topic_observation_cues(source_observations)
    task_input = DocumentTopicRollupTaskInputV2(
        schema_version="semantic-source-document-topic-rollup-task-input-v2",
        rollup_id="rollup_1",
        topic_observations=cues,
    )
    assert len(task_input.topic_observations) == len(source_observations)
    response = DocumentTopicRollupResponseV2(
        schema_version=DOCUMENT_TOPIC_ROLLUP_CONTRACT,
        rollup_id="rollup_1",
        observations=[
            TopicRollupObservationV2(
                input_observation_ids=["obs_1", "obs_2"],
                topic=_claim("Combined topic", "ctx_1"),
                description=_claim("Combined description", "ctx_2"),
            ),
            TopicRollupObservationV2(
                input_observation_ids=["obs_3"],
                topic=_claim("Topic 3", "ctx_3"),
                description=_claim("Description 3", "ctx_3"),
            ),
        ],
    )
    validate_topic_rollup_bindings(
        response,
        expected_rollup_id="rollup_1",
        input_observations=cues,
        allowed_context_ids={"ctx_1", "ctx_2", "ctx_3"},
    )
    rollup_cues, first_lineage = bind_topic_rollup_output_cues(response)
    assert [cue.observation_id for cue in rollup_cues] == ["obs_1", "obs_2"]
    second_response = DocumentTopicRollupResponseV2(
        schema_version=DOCUMENT_TOPIC_ROLLUP_CONTRACT,
        rollup_id="rollup_2",
        observations=[
            TopicRollupObservationV2(
                input_observation_ids=["obs_1", "obs_2"],
                topic=_claim("Document topic", "ctx_1"),
                description=_claim("Combined document description", "ctx_3"),
            )
        ],
    )
    validate_topic_rollup_bindings(
        second_response,
        expected_rollup_id="rollup_2",
        input_observations=rollup_cues,
        allowed_context_ids={"ctx_1", "ctx_2", "ctx_3"},
    )
    _, second_lineage = bind_topic_rollup_output_cues(
        second_response,
        input_lineage_by_id=first_lineage,
    )
    assert second_lineage == {"obs_1": ("obs_1", "obs_2", "obs_3")}

    non_reducing = response.model_copy(
        update={
            "observations": [
                TopicRollupObservationV2(
                    input_observation_ids=[f"obs_{index}"],
                    topic=_claim(f"Topic {index}", f"ctx_{index}"),
                    description=_claim(f"Description {index}", f"ctx_{index}"),
                )
                for index in range(1, 4)
            ]
        }
    )
    with pytest.raises(ValueError, match="reduce the observation count"):
        validate_topic_rollup_bindings(
            non_reducing,
            expected_rollup_id="rollup_1",
            input_observations=cues,
            allowed_context_ids={"ctx_1", "ctx_2", "ctx_3"},
        )

    wrong_lineage = response.model_copy(
        update={
            "observations": [
                response.observations[0].model_copy(
                    update={"description": _claim("Unsupported lineage", "ctx_3")}
                ),
                response.observations[1],
            ]
        }
    )
    with pytest.raises(ValueError, match="outside its input lineage"):
        validate_topic_rollup_bindings(
            wrong_lineage,
            expected_rollup_id="rollup_1",
            input_observations=cues,
            allowed_context_ids={"ctx_1", "ctx_2", "ctx_3"},
        )


def test_host_consolidation_merges_only_exact_duplicates_and_retains_contexts() -> None:
    first = DocumentTopicObservationV2(
        topic=_claim("Density", "ctx_1"),
        description=_claim("Measurement of density", "ctx_1"),
    )
    duplicate = DocumentTopicObservationV2(
        topic=_claim("Density", "ctx_2"),
        description=_claim("Measurement of density", "ctx_2"),
    )
    distinct = DocumentTopicObservationV2(
        topic=_claim("Density", "ctx_3"),
        description=_claim("Different procedure", "ctx_3"),
    )
    result = consolidate_exact_topic_observations(
        [first, duplicate, distinct],
        allowed_context_ids={"ctx_1", "ctx_2", "ctx_3"},
    )
    assert result.exact_duplicate_count == 1
    assert len(result.observations) == 2
    assert result.observations[0].topic.evidence_context_ids == ["ctx_1", "ctx_2"]
    assert result.observations[0].description.evidence_context_ids == [
        "ctx_1",
        "ctx_2",
    ]
    with pytest.raises(ValueError, match="outside the source"):
        consolidate_exact_topic_observations([first], allowed_context_ids={"ctx_2"})


def test_discovery_aggregation_preflight_keeps_tail_for_later_level() -> None:
    observations = [
        DocumentTopicObservationV2(
            topic=_claim(f"T{index}", f"ctx_{index}"),
            description=_claim(f"D{index}", f"ctx_{index}"),
        )
        for index in range(1, 6)
    ]
    cues, _ = build_topic_observation_cues(observations)
    plan = plan_discovery_aggregation(
        cues,
        final_input_budget_tokens=55,
        rollup_input_budget_tokens=29,
        measure_final_input_tokens=lambda items: 10 + 10 * len(items),
        measure_rollup_input_tokens=lambda items: 5 + 12 * len(items),
    )
    assert plan.strategy == "hierarchical_rollup"
    assert plan.rollup_batches == (("obs_1", "obs_2"), ("obs_3", "obs_4"))
    assert plan.passthrough_observation_ids == ("obs_5",)
    assert plan.unfit_observation_ids == ()
    assert plan.maximum_rollup_calls == 4
    assert plan.synthesis_input_tokens == 60


def test_discovery_aggregation_reports_single_observation_that_cannot_fit() -> None:
    observations = [
        DocumentTopicObservationV2(
            topic=_claim("Topic", "ctx_1"),
            description=_claim("Description", "ctx_1"),
        )
    ]
    cues, _ = build_topic_observation_cues(observations)
    plan = plan_discovery_aggregation(
        cues,
        final_input_budget_tokens=4,
        rollup_input_budget_tokens=30,
        measure_final_input_tokens=lambda items: 10 + 10 * len(items),
        measure_rollup_input_tokens=lambda items: 5 + 12 * len(items),
    )
    assert plan.strategy == "blocked"
    assert plan.unfit_observation_ids == ("obs_1",)


def test_structural_rows_require_real_artifact_and_known_source_blocks() -> None:
    parsed = _parsed([(ContentType.TEXT, "Terms", ["Appendix"], 2)])
    invalid_candidate = StructuralListCandidateV1(
        kind="table_of_contents",
        heading_block_id="block_0",
        content_block_ids=["block_missing"],
        status="candidate",
    )
    with pytest.raises(ValueError, match="unknown source block"):
        extract_structural_rows(parsed, [invalid_candidate])

    parsed.parsed_artifact_id = None
    with pytest.raises(ValueError, match="requires a parsed artifact identity"):
        extract_structural_rows(parsed)

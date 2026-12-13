from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import StrictStr, ValidationError

from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.ingestion.semantic_catalog import (
    _stored_profile_id,
    build_semantic_source_profile,
)
from offline_rag.ingestion.semantic_profile_discovery import (
    DETERMINISTIC_SEED_CONTRACT,
    DISCOVERY_PROFILE_CONTRACT,
    DOCUMENT_AGGREGATION_RESPONSE_CONTRACT,
    EXTRACTION_RESPONSE_CONTRACT,
    ApplicabilityV1,
    ConceptRecordV1,
    ConflictRecordV1,
    DerivationMethod,
    DiscoveryProductV1,
    DocumentDiscoveryAggregationResponseV1,
    EvidenceInventory,
    EvidenceLocatorV1,
    EvidenceValue,
    ExtractionApplicabilityV1,
    ExtractionClaimV1,
    ExtractionConflictV1,
    ExtractionDiscoveryV1,
    ExtractionGlossaryEntryV1,
    ExtractionIdentifierSenseV1,
    ExtractionIndexEntryV1,
    ExtractionInventoryV1,
    ExtractionNavigationEntryV1,
    ExtractionNavigationV1,
    ExtractionOccurrenceV1,
    ExtractionRelatedConceptV1,
    ExtractionSectionV1,
    ExtractionTerminologyV1,
    ExtractionTopicV1,
    IdentifierKind,
    IdentifierSenseV1,
    InventoryStatus,
    NavigationProductV1,
    ProductCoverageV1,
    ProfileExecutionProvenanceV1,
    QualityProductV1,
    ReviewState,
    SemanticDiscoveryProfileV1,
    SourceExtractionResponseV1,
    TerminologyProductV1,
    TermOccurrenceV1,
    ValueStatus,
    deterministic_seed_identity,
    export_json_schemas,
    extract_deterministic_discovery_seed,
    profile_identity,
    seal_profile_identity,
    source_identity_for_parsed,
    validate_extraction_response_source_binding,
    validate_profile_source_binding,
    validate_seed_source_binding,
)

PARSED_SHA256 = "b" * 64


def _parsed_document(*, block_count: int = 9) -> ParsedDocument:
    document_id = "doc_" + "a" * 64
    source_blocks = [
        (ContentType.HEADING, "Contents", ["Contents"], 1),
        (ContentType.TEXT, "Tools ........ 2", ["Contents"], 1),
        (ContentType.HEADING, "Tools", ["Tools"], 2),
        (
            ContentType.TEXT,
            "NMR (Nuclear Magnetic Resonance) appears. NMR noise uses ToolAlpha and ToolBeta.",
            ["Tools"],
            2,
        ),
        (
            ContentType.TEXT,
            "ABC (Alpha Beta Code) is used. ABC (Alternate Borehole Concept) is also used. QRS is unresolved.",
            ["Tools"],
            2,
        ),
        (
            ContentType.TABLE,
            "GR | Gamma Ray | API | CURVE_X",
            ["Tools", "Measurements"],
            3,
        ),
        (ContentType.HEADING, "Glossary", ["Glossary"], 4),
        (ContentType.TEXT, "NMR: nuclear magnetic resonance", ["Glossary"], 4),
        (ContentType.TEXT, "Additional source note.", ["Glossary"], 4),
        (ContentType.HEADING, "Index", ["Index"], 5),
        (ContentType.TEXT, "NMR ........ 64", ["Index"], 5),
    ]
    source_blocks = source_blocks[:block_count]
    blocks = [
        ContentBlock(
            id=f"b{index}",
            document_id=document_id,
            order=index,
            content_type=content_type,
            text=text,
            section_path=section_path,
            page_number=page_number,
            metadata={},
        )
        for index, (content_type, text, section_path, page_number) in enumerate(
            source_blocks
        )
    ]
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="private-source.pdf",
            title="Synthetic technical manual",
            content_hash="a" * 64,
            ingested_at=datetime(2026, 12, 13, tzinfo=UTC),
            parser_version="fixture-v1",
        ),
        blocks=blocks,
        parser_name="synthetic-parser",
        parser_version="1.0",
        parsed_artifact_id="parsed_" + "c" * 64,
        parse_config_hash="cfg_" + "d" * 64,
    )


def _ev(
    value,
    *,
    locator: EvidenceLocatorV1 | None = None,
    status: ValueStatus = ValueStatus.EXPLICIT_SOURCE,
    method: DerivationMethod = DerivationMethod.SOURCE_QUOTE,
):
    evidence = [locator] if locator is not None else []
    return EvidenceValue(
        value=value,
        status=status,
        evidence=evidence,
        derivation_method=method,
        review_state=ReviewState.UNREVIEWED,
    )


def _empty_inventory(model=EvidenceInventory):
    return model(
        status=InventoryStatus.INSPECTED_NOT_FOUND,
        items=[],
        inspected_source_block_ids=[],
        omissions=[],
    )


def _minimal_profile(parsed: ParsedDocument) -> SemanticDiscoveryProfileV1:
    loc = EvidenceLocatorV1(block_id="b4", page_number=2, char_start=0, char_end=3)
    unknown = lambda: _ev(None, status=ValueStatus.UNKNOWN)
    applicability = ApplicabilityV1(
        manufacturer=unknown(),
        tool_or_instrument=unknown(),
        revision=unknown(),
        software_or_firmware=unknown(),
        acquisition_mode=unknown(),
        use_context=unknown(),
    )
    discovery = DiscoveryProductV1(
        original_title=_ev("Synthetic technical manual", locator=loc),
        descriptive_title=_ev("Technical manual", locator=loc),
        document_type=_ev("manual", locator=loc),
        publisher_or_manufacturer=unknown(),
        document_number=unknown(),
        revision=unknown(),
        language=unknown(),
        primary_domain=unknown(),
        secondary_domains=_empty_inventory(),
        primary_subjects=_empty_inventory(),
        secondary_subjects=_empty_inventory(),
        abstract=unknown(),
        major_topics=_empty_inventory(),
        applicability=_empty_inventory(),
        information_types=_empty_inventory(),
        limitations=_empty_inventory(),
        navigation_ref="navigation-1",
        terminology_ref="terminology-1",
        quality_ref="quality-1",
    )

    concepts = [
        ConceptRecordV1(
            concept_id="concept-abc",
            preferred_label=_ev("ABC", locator=loc),
            concept_type=_ev("technical acronym", locator=loc),
        )
    ]
    first_start = parsed.blocks[4].text.index("ABC")
    second_start = parsed.blocks[4].text.index("ABC", first_start + 3)
    first_occurrence = TermOccurrenceV1(
        occurrence_id="occurrence-abc-1",
        observed_spelling="ABC",
        normalized_lookup_label="abc",
        concept_id="concept-abc",
        sense_id="sense-abc-1",
        identifier_kind=IdentifierKind.ACRONYM,
        locator=EvidenceLocatorV1(
            block_id="b4",
            page_number=2,
            char_start=first_start,
            char_end=first_start + 3,
        ),
    )
    second_occurrence = TermOccurrenceV1(
        occurrence_id="occurrence-abc-2",
        observed_spelling="ABC",
        normalized_lookup_label="abc",
        concept_id="concept-abc",
        sense_id="sense-abc-2",
        identifier_kind=IdentifierKind.ACRONYM,
        locator=EvidenceLocatorV1(
            block_id="b4",
            page_number=2,
            char_start=second_start,
            char_end=second_start + 3,
        ),
    )

    def sense(sense_id: str, expansion: str, occurrence_id: str):
        return IdentifierSenseV1(
            sense_id=sense_id,
            concept_id="concept-abc",
            observed_label=_ev("ABC", locator=loc),
            normalized_lookup_label=_ev("abc", locator=loc),
            identifier_kind=_ev(IdentifierKind.ACRONYM, locator=loc),
            exact_source_expansion=_ev(expansion, locator=loc),
            preferred_concept_or_measurement=_ev(expansion, locator=loc),
            definition=_ev(expansion, locator=loc),
            quantity_or_property_kind=unknown(),
            source_unit=unknown(),
            applicability=applicability,
            verified_aliases=_empty_inventory(),
            related_concepts=_empty_inventory(),
            external_mapping=None,
            occurrence_ids=[occurrence_id],
            definition_evidence=[loc],
        )

    senses = [
        sense("sense-abc-1", "Alpha Beta Code", first_occurrence.occurrence_id),
        sense(
            "sense-abc-2",
            "Alternate Borehole Concept",
            second_occurrence.occurrence_id,
        ),
    ]
    terminology = TerminologyProductV1(
        terminology_id="terminology-1",
        concepts=EvidenceInventory(
            status=InventoryStatus.COMPLETE,
            items=concepts,
            inspected_source_block_ids=["b4"],
            omissions=[],
        ),
        acronyms=EvidenceInventory(
            status=InventoryStatus.COMPLETE,
            items=senses,
            inspected_source_block_ids=["b4"],
            omissions=[],
        ),
        mnemonics=_empty_inventory(),
        other_identifiers=_empty_inventory(),
        occurrences=EvidenceInventory(
            status=InventoryStatus.COMPLETE,
            items=[first_occurrence, second_occurrence],
            inspected_source_block_ids=["b4"],
            omissions=[],
        ),
        conflicts=EvidenceInventory(
            status=InventoryStatus.COMPLETE,
            items=[
                ConflictRecordV1(
                    conflict_id="conflict-abc",
                    identifier_label="ABC",
                    competing_sense_ids=["sense-abc-1", "sense-abc-2"],
                    evidence=[loc],
                    resolution_status="unresolved",
                    resolution_evidence=[],
                )
            ],
            inspected_source_block_ids=["b4"],
            omissions=[],
        ),
    )
    navigation = NavigationProductV1(
        navigation_id="navigation-1",
        table_of_contents=_empty_inventory(),
        sections=_empty_inventory(),
        source_glossary=_empty_inventory(),
        source_index=_empty_inventory(),
    )
    all_block_ids = [block.id for block in parsed.blocks]
    quality = QualityProductV1(
        quality_id="quality-1",
        coverage=[
            ProductCoverageV1(
                product=product,
                status=InventoryStatus.COMPLETE,
                expected_source_block_count=len(all_block_ids),
                processed_source_block_ids=all_block_ids,
                omitted_source_block_ids=[],
                omissions=[],
            )
            for product in ("discovery", "navigation", "terminology", "quality")
        ],
        field_status=[],
        validation="source_bound",
        source_support_review="unreviewed",
    )
    profile = SemanticDiscoveryProfileV1(
        schema_version=DISCOVERY_PROFILE_CONTRACT,
        profile_id="semprofdisc_" + ("0" * 64),
        source_identity=source_identity_for_parsed(parsed, parsed_sha256=PARSED_SHA256),
        discovery=discovery,
        navigation=navigation,
        terminology=terminology,
        quality=quality,
        provenance=ProfileExecutionProvenanceV1(
            extraction_contract="extraction-test-v1",
            prompt_contract="prompt-test-v1",
            prompt_sha256="1" * 64,
            response_schema_sha256="2" * 64,
            deterministic_seed_contract=DETERMINISTIC_SEED_CONTRACT,
            provider_identity=None,
            model_identity=None,
            model_configuration_sha256=None,
            normalization_contract=None,
        ),
    )
    return seal_profile_identity(profile)


def _empty_extraction_claim():
    return ExtractionClaimV1[StrictStr](
        value=None,
        status=ValueStatus.UNKNOWN,
        evidence=[],
        derivation_method=DerivationMethod.NONE,
    )


def _empty_extraction_inventory(item_type):
    return ExtractionInventoryV1[item_type](
        status=InventoryStatus.INSPECTED_NOT_FOUND,
        items=[],
        omissions=[],
    )


def _minimal_extraction_response(parsed: ParsedDocument) -> SourceExtractionResponseV1:
    text = parsed.blocks[3].text
    start = text.index("NMR")
    locator = EvidenceLocatorV1(
        block_id="b3", page_number=2, char_start=start, char_end=start + 3
    )
    explicit_label = ExtractionClaimV1[StrictStr](
        value="NMR",
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence=[locator],
        derivation_method=DerivationMethod.SOURCE_QUOTE,
    )
    kind_claim = ExtractionClaimV1[IdentifierKind](
        value=IdentifierKind.ACRONYM,
        status=ValueStatus.DERIVED_SUPPORTED,
        evidence=[locator],
        derivation_method=DerivationMethod.DETERMINISTIC_PATTERN,
    )
    occurrence = ExtractionOccurrenceV1(
        observed_spelling="NMR",
        normalized_lookup_label="nmr",
        locator=locator,
    )
    sense = ExtractionIdentifierSenseV1(
        observed_label=explicit_label,
        normalized_lookup_label=explicit_label,
        identifier_kind=kind_claim,
        exact_source_expansion=_empty_extraction_claim(),
        preferred_concept_or_measurement=_empty_extraction_claim(),
        definition=_empty_extraction_claim(),
        quantity_or_property_kind=_empty_extraction_claim(),
        source_unit=_empty_extraction_claim(),
        applicability=ExtractionApplicabilityV1(
            manufacturer=_empty_extraction_claim(),
            tool_or_instrument=_empty_extraction_claim(),
            revision=_empty_extraction_claim(),
            software_or_firmware=_empty_extraction_claim(),
            acquisition_mode=_empty_extraction_claim(),
            use_context=_empty_extraction_claim(),
        ),
        verified_aliases=_empty_extraction_inventory(ExtractionClaimV1[StrictStr]),
        related_concepts=_empty_extraction_inventory(ExtractionRelatedConceptV1),
        external_mapping=None,
        occurrences=ExtractionInventoryV1[ExtractionOccurrenceV1](
            status=InventoryStatus.COMPLETE,
            items=[occurrence],
            omissions=[],
        ),
        definition_evidence=[],
    )

    def empty_claim_inventory():
        return _empty_extraction_inventory(ExtractionClaimV1[StrictStr])

    discovery = ExtractionDiscoveryV1(
        original_title=_empty_extraction_claim(),
        descriptive_title=_empty_extraction_claim(),
        document_type=_empty_extraction_claim(),
        publisher_or_manufacturer=_empty_extraction_claim(),
        document_number=_empty_extraction_claim(),
        revision=_empty_extraction_claim(),
        language=_empty_extraction_claim(),
        primary_domain=_empty_extraction_claim(),
        secondary_domains=empty_claim_inventory(),
        primary_subjects=empty_claim_inventory(),
        secondary_subjects=empty_claim_inventory(),
        abstract=_empty_extraction_claim(),
        major_topics=_empty_extraction_inventory(ExtractionTopicV1),
        applicability=_empty_extraction_inventory(ExtractionApplicabilityV1),
        information_types=empty_claim_inventory(),
        limitations=empty_claim_inventory(),
    )
    navigation = ExtractionNavigationV1(
        table_of_contents=_empty_extraction_inventory(ExtractionNavigationEntryV1),
        sections=_empty_extraction_inventory(ExtractionSectionV1),
        source_glossary=_empty_extraction_inventory(ExtractionGlossaryEntryV1),
        source_index=_empty_extraction_inventory(ExtractionIndexEntryV1),
    )
    terminology = ExtractionTerminologyV1(
        acronyms=ExtractionInventoryV1[ExtractionIdentifierSenseV1](
            status=InventoryStatus.COMPLETE,
            items=[sense],
            omissions=[],
        ),
        mnemonics=_empty_extraction_inventory(ExtractionIdentifierSenseV1),
        other_identifiers=_empty_extraction_inventory(ExtractionIdentifierSenseV1),
        concepts=empty_claim_inventory(),
        conflicts=_empty_extraction_inventory(ExtractionConflictV1),
    )
    return SourceExtractionResponseV1(
        schema_version=EXTRACTION_RESPONSE_CONTRACT,
        discovery=discovery,
        navigation=navigation,
        terminology=terminology,
    )


def test_contract_schemas_are_distinct_strict_and_unbounded():
    schemas = export_json_schemas()
    expected = {
        DISCOVERY_PROFILE_CONTRACT,
        EXTRACTION_RESPONSE_CONTRACT,
        DOCUMENT_AGGREGATION_RESPONSE_CONTRACT,
        DETERMINISTIC_SEED_CONTRACT,
    }
    assert set(schemas) == expected
    schema_ids = {schema["$id"] for schema in schemas.values()}
    assert schema_ids == {f"urn:seneca:{contract}" for contract in expected}
    assert len(schema_ids) == len(expected)
    profile_schema = schemas[DISCOVERY_PROFILE_CONTRACT]
    assert (
        profile_schema["properties"]["schema_version"]["const"]
        == DISCOVERY_PROFILE_CONTRACT
    )
    assert profile_schema["additionalProperties"] is False
    serialized = json.dumps(schemas)
    assert "semantic-source-profile-v2" not in serialized
    assert "semantic-source-profile-enriched-v2" not in serialized
    assert "maxItems" not in serialized
    assert "max_items" not in serialized

    schema_root = Path(__file__).resolve().parents[2] / "schemas"
    for contract, schema in schemas.items():
        checked_in = json.loads((schema_root / f"{contract}.json").read_text())
        assert checked_in == schema

    def require_closed_objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False
            for value in node.values():
                require_closed_objects(value)
        elif isinstance(node, list):
            for value in node:
                require_closed_objects(value)

    for schema in schemas.values():
        require_closed_objects(schema)


def test_model_responses_require_acronym_and_mnemonic_inventories():
    with pytest.raises(ValidationError):
        SourceExtractionResponseV1.model_validate(
            {"schema_version": EXTRACTION_RESPONSE_CONTRACT}
        )
    with pytest.raises(ValidationError):
        DocumentDiscoveryAggregationResponseV1.model_validate(
            {"schema_version": DOCUMENT_AGGREGATION_RESPONSE_CONTRACT}
        )
    with pytest.raises(ValidationError):
        ExtractionInventoryV1[dict].model_validate(
            {"status": "complete", "items": [], "omissions": []}
        )


def test_extraction_response_requires_exact_in_scope_source_occurrences():
    parsed = _parsed_document()
    response = _minimal_extraction_response(parsed)
    validate_extraction_response_source_binding(
        response, parsed, permitted_block_ids={"b3"}
    )

    with pytest.raises(ValueError, match="escapes its permitted partition"):
        validate_extraction_response_source_binding(
            response, parsed, permitted_block_ids={"b4"}
        )

    occurrence = response.terminology.acronyms.items[0].occurrences.items[0]
    invalid_occurrence = occurrence.model_copy(
        update={
            "locator": occurrence.locator.model_copy(
                update={"char_start": occurrence.locator.char_start + 1}
            )
        }
    )
    invalid_occurrences = response.terminology.acronyms.items[0].occurrences.model_copy(
        update={"items": [invalid_occurrence]}
    )
    invalid_sense = response.terminology.acronyms.items[0].model_copy(
        update={"occurrences": invalid_occurrences}
    )
    invalid_acronyms = response.terminology.acronyms.model_copy(
        update={"items": [invalid_sense]}
    )
    invalid_terminology = response.terminology.model_copy(
        update={"acronyms": invalid_acronyms}
    )
    invalid_response = response.model_copy(update={"terminology": invalid_terminology})
    with pytest.raises(ValueError, match="does not match source text"):
        validate_extraction_response_source_binding(
            invalid_response, parsed, permitted_block_ids={"b3"}
        )


def test_profile_keeps_ambiguous_senses_and_repeated_occurrences_distinct():
    parsed = _parsed_document()
    profile = _minimal_profile(parsed)
    validate_profile_source_binding(profile, parsed, parsed_sha256=PARSED_SHA256)

    assert profile.profile_id == profile_identity(profile)
    assert profile.terminology.acronyms.items[0].sense_id != (
        profile.terminology.acronyms.items[1].sense_id
    )
    assert profile.terminology.occurrences.items[0].observed_spelling == "ABC"
    assert profile.terminology.occurrences.items[1].observed_spelling == "ABC"
    assert profile.terminology.conflicts.items[0].resolution_status == "unresolved"


def test_profile_identity_binds_semantics_and_contract_not_runtime_receipt():
    parsed = _parsed_document()
    profile = _minimal_profile(parsed)
    changed_content = profile.model_copy(
        update={
            "discovery": profile.discovery.model_copy(
                update={
                    "abstract": _ev(
                        "Changed",
                        locator=EvidenceLocatorV1(
                            block_id="b4", page_number=2, char_start=0, char_end=3
                        ),
                    )
                }
            )
        }
    )
    changed_prompt = profile.model_copy(
        update={
            "provenance": profile.provenance.model_copy(
                update={"prompt_sha256": "3" * 64}
            )
        }
    )
    changed_receipt = profile.model_copy(
        update={
            "provenance": profile.provenance.model_copy(
                update={
                    "provider_identity": "provider:test",
                    "model_identity": "model:test",
                    "model_configuration_sha256": "4" * 64,
                }
            )
        }
    )
    assert profile_identity(changed_content) != profile.profile_id
    assert profile_identity(changed_prompt) != profile.profile_id
    assert profile_identity(changed_receipt) == profile.profile_id


def test_deterministic_seed_is_repeatable_partial_and_unbounded():
    parsed = _parsed_document(block_count=11)
    first = extract_deterministic_discovery_seed(
        parsed, parsed_sha256=PARSED_SHA256, omitted_source_block_ids=["b8"]
    )
    second = extract_deterministic_discovery_seed(
        parsed, parsed_sha256=PARSED_SHA256, omitted_source_block_ids=["b8"]
    )
    validate_seed_source_binding(first, parsed, parsed_sha256=PARSED_SHA256)
    assert first.seed_id == second.seed_id == deterministic_seed_identity(first)
    assert "b8" in first.omitted_source_block_ids
    assert "b8" not in first.processed_source_block_ids
    assert any(
        item.kind == "table_of_contents" for item in first.explicit_structure_candidates
    )
    assert {item.kind for item in first.explicit_structure_candidates} == {
        "table_of_contents",
        "glossary",
        "back_of_book_index",
    }
    assert any(item.locator.block_id == "b5" for item in first.candidate_occurrences)
    assert {item.label_text for item in first.parenthetical_associations} == {
        "NMR",
        "ABC",
    }

    identifier_text = ", ".join(f"ZX{index:04d}" for index in range(350))
    large_parsed = _parsed_document(block_count=3)
    large_parsed = large_parsed.model_copy(
        update={
            "blocks": [
                *large_parsed.blocks[:2],
                large_parsed.blocks[2].model_copy(update={"text": identifier_text}),
            ]
        }
    )
    large_seed = extract_deterministic_discovery_seed(
        large_parsed, parsed_sha256=PARSED_SHA256
    )
    assert len(large_seed.candidate_occurrences) >= 350


def test_seed_source_binding_rejects_forged_locator_and_identity():
    parsed = _parsed_document()
    seed = extract_deterministic_discovery_seed(parsed, parsed_sha256=PARSED_SHA256)
    candidate = seed.candidate_occurrences[0]
    invalid_candidate = candidate.model_copy(
        update={
            "locator": candidate.locator.model_copy(
                update={"block_id": "missing-block"}
            )
        }
    )
    invalid_seed = seed.model_copy(
        update={
            "candidate_occurrences": [
                invalid_candidate,
                *seed.candidate_occurrences[1:],
            ]
        }
    )
    invalid_seed = invalid_seed.model_copy(
        update={"seed_id": deterministic_seed_identity(invalid_seed)}
    )
    with pytest.raises(ValueError, match="unknown source block"):
        validate_seed_source_binding(invalid_seed, parsed, parsed_sha256=PARSED_SHA256)

    with pytest.raises(ValueError, match="identity"):
        validate_seed_source_binding(seed, parsed, parsed_sha256="e" * 64)


def test_profile_source_binding_rejects_bad_page_span_and_wrong_source():
    parsed = _parsed_document()
    profile = _minimal_profile(parsed)
    occurrence = profile.terminology.occurrences.items[0]
    bad_occurrence = occurrence.model_copy(
        update={"locator": occurrence.locator.model_copy(update={"page_number": 99})}
    )
    bad_inventory = profile.terminology.occurrences.model_copy(
        update={"items": [bad_occurrence, *profile.terminology.occurrences.items[1:]]}
    )
    bad_terminology = profile.terminology.model_copy(
        update={"occurrences": bad_inventory}
    )
    bad_profile = seal_profile_identity(
        profile.model_copy(update={"terminology": bad_terminology})
    )
    with pytest.raises(ValueError, match="page"):
        validate_profile_source_binding(
            bad_profile, parsed, parsed_sha256=PARSED_SHA256
        )
    with pytest.raises(ValueError, match="source identity"):
        validate_profile_source_binding(profile, parsed, parsed_sha256="f" * 64)


def test_legacy_semantic_profile_identity_and_reader_remain_available():
    parsed = _parsed_document()
    legacy = build_semantic_source_profile(parsed)
    assert legacy.schema_version in {
        "semantic-source-profile-v1",
        "semantic-source-profile-v2",
    }
    assert legacy.profile_id == _stored_profile_id(legacy)
    assert "semantic-source-profile-v2" != DISCOVERY_PROFILE_CONTRACT

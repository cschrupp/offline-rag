"""Provider-free qualification for shared SP02 execution and materialization."""

from __future__ import annotations

import hashlib
import json
import stat
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.generation.protocol import (
    GeneratorRequest,
    GeneratorResponse,
)
from offline_rag.ingestion import semantic_profile_tasks as tasks
from offline_rag.ingestion.semantic_enrichment import _EnrichmentCheckpointStore
from offline_rag.ingestion.semantic_profile_discovery import (
    DerivationMethod,
    IdentifierKind,
    InventoryStatus,
    ProfileExecutionProvenanceV1,
    ValueStatus,
    deterministic_seed_identity,
    extract_deterministic_discovery_seed,
)
from offline_rag.ingestion.semantic_profile_execution import (
    SemanticProfileContextBudgetExceeded,
    SemanticProfileExecutionCancelled,
    SemanticProfileExecutionError,
    SemanticProfileInvalidOutput,
    SemanticProfileTaskSpec,
    execute_semantic_profile_task,
)
from offline_rag.ingestion.semantic_profile_materializer import (
    DiscoveryTaskBinding,
    NavigationTaskBinding,
    TerminologyTaskBinding,
    _project_profile,
)
from offline_rag.ingestion.semantic_profile_tasks import (
    ApplicabilityClaimsV2,
    ContextualClaimV2,
    DocumentDiscoveryFieldsV2,
    NavigationTaskResponseV2,
    OmittedSectionDescriptionV2,
    TaskInventoryV2,
    TerminologyTaskResponseV2,
    build_compact_term_candidate_cues,
    build_navigation_task_input,
    build_section_description_requests,
    build_terminology_task_input,
    create_task_contexts,
    extract_structural_rows,
)


class _ScriptedGenerator:
    def __init__(self, outcomes: list[Any]) -> None:
        self.outcomes = list(outcomes)
        self.requests: list[GeneratorRequest] = []

    def generate(self, request: GeneratorRequest) -> GeneratorResponse:
        self.requests.append(request)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def probe(self) -> Any:
        raise AssertionError("SP02 execution must not probe the provider")


def _task_spec(
    *,
    execution_identity: dict[str, str] | None = None,
) -> SemanticProfileTaskSpec:
    contexts, _ = tasks.create_task_contexts(_parsed_document())
    return SemanticProfileTaskSpec(
        task_id="task-1",
        instructions="Use only the supplied source.",
        input_model=tasks.DocumentTopicPartitionTaskInputV2(
            schema_version=tasks.DOCUMENT_TOPIC_TASK_INPUT_CONTRACT,
            partition_id="part_1",
            source_contexts=contexts,
        ),
        model="test-model",
        max_output_tokens=64,
        execution_identity=execution_identity
        or {
            "provider": "scripted-test-provider",
            "model_digest": "sha256:" + "a" * 64,
            "configuration_sha256": "b" * 64,
            "arm": "scripted",
        },
    )


def _measure(request: GeneratorRequest) -> int:
    # The synthetic provider's framing contract is one byte per token.
    return sum(len(message.content.encode()) + 1 for message in request.messages) + len(
        json.dumps(request.response_format, sort_keys=True).encode()
    )


def _execute(
    spec: SemanticProfileTaskSpec,
    generator: _ScriptedGenerator,
    store: _EnrichmentCheckpointStore,
    *,
    maximum_calls: int = 4,
    context_tokens: int = 16000,
    cancelled=None,
):
    return execute_semantic_profile_task(
        spec,
        generator=generator,
        checkpoint_store=store,
        measure_input_tokens=_measure,
        tokenizer_identity="fake-whitespace-v1",
        effective_context_tokens=context_tokens,
        safety_margin_tokens=16,
        maximum_provider_calls=maximum_calls,
        cancelled=cancelled,
    )


def _valid_response() -> GeneratorResponse:
    return GeneratorResponse(
        content=tasks.DocumentTopicPartitionResponseV2(
            schema_version=tasks.DOCUMENT_TOPIC_PARTITION_CONTRACT,
            partition_id="part_1",
            observations=_empty_task_inventory(),
        ).model_dump_json(),
        usage={
            "completion_tokens": 5,
            "prompt_tokens": 17,
            "provider_debug": "secret source phrase",
        },
        finish_reason="stop",
        http_status=200,
    )


def test_sp02_executor_validates_caches_and_records_content_free_usage(
    tmp_path: Path,
) -> None:
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-a")

    class RequestInspectingGenerator(_ScriptedGenerator):
        def generate(self, request: GeneratorRequest) -> GeneratorResponse:
            attempt = store.load_attempt(1)
            retained = store.load_request_for_attempt(1)
            expected = json.dumps(
                asdict(request),
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            ).encode("utf-8")
            assert attempt["status"] == "started"
            assert retained == expected
            assert (
                attempt["request_artifact"]["sha256"]
                == hashlib.sha256(expected).hexdigest()
            )
            return super().generate(request)

    generator = RequestInspectingGenerator([_valid_response()])
    spec = _task_spec()

    first = _execute(spec, generator, store)
    second = _execute(spec, generator, store)

    assert first.response.model_dump_json() == _valid_response().content
    assert first.observation.submitted is True
    assert first.observation.http_status == 200
    assert first.observation.output_tokens == 5
    assert second.observation.cache_hit is True
    assert second.observation.submitted is False
    assert len(generator.requests) == 1
    attempt = store.load_attempt(1)
    assert attempt["status"] == "completed_validated"
    assert attempt["provider_observation"]["http_status"] == 200
    assert attempt["provider_observation"]["usage"]["prompt_tokens"] == 17
    assert "secret source phrase" not in json.dumps(attempt)
    assert "provider_debug" not in json.dumps(attempt)
    expected_request = json.dumps(
        asdict(generator.requests[0]),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    assert store.load_request_for_attempt(1) == expected_request
    assert (
        attempt["request_artifact"]["sha256"]
        == hashlib.sha256(expected_request).hexdigest()
    )
    request_file = store.root / attempt["request_artifact"]["path"]
    assert stat.S_IMODE(request_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(store.root.stat().st_mode) == 0o700
    assert stat.S_IMODE((store.root / "requests").stat().st_mode) == 0o700


def test_sp02_executor_identity_changes_do_not_reuse_a_cache_entry(
    tmp_path: Path,
) -> None:
    generator = _ScriptedGenerator([_valid_response(), _valid_response()])
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-b")
    first = _execute(_task_spec(), generator, store)
    changed = _task_spec(
        execution_identity={
            "provider": "another-provider",
            "model_digest": "sha256:" + "a" * 64,
            "configuration_sha256": "b" * 64,
            "arm": "scripted",
        }
    )
    second = _execute(changed, generator, store)
    assert first.observation.call_key != second.observation.call_key
    assert second.observation.submitted is True
    assert len(generator.requests) == 2


def test_sp02_executor_rejects_unbound_handles_and_records_failure(
    tmp_path: Path,
) -> None:
    unbound = ContextualClaimV2[str](
        value="secret source phrase",
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence_context_ids=["ctx_9"],
        derivation_method=DerivationMethod.SOURCE_QUOTE,
    )
    response = tasks.DocumentTopicPartitionResponseV2(
        schema_version=tasks.DOCUMENT_TOPIC_PARTITION_CONTRACT,
        partition_id="part_1",
        observations=TaskInventoryV2(
            status=InventoryStatus.COMPLETE,
            omissions=[],
            items=[
                tasks.DocumentTopicObservationV2(topic=unbound, description=unbound)
            ],
        ),
    )
    generator = _ScriptedGenerator(
        [
            GeneratorResponse(
                content=response.model_dump_json(),
                usage={"completion_tokens": 3},
                finish_reason="stop",
                http_status=200,
            )
        ]
    )
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-c")
    with pytest.raises(SemanticProfileInvalidOutput):
        _execute(_task_spec(), generator, store)
    attempt = store.load_attempt(1)
    assert attempt["status"] == "invalid_output"
    assert attempt["provider_observation"]["output_tokens"] == 3
    serialized = json.dumps(attempt)
    assert "secret source phrase" not in serialized
    assert "ctx_9" not in serialized
    valid = _ScriptedGenerator([_valid_response()])
    assert _execute(_task_spec(), valid, store).observation.submitted
    empty = _task_spec()
    with pytest.raises(ValueError, match="requires source contexts"):
        _execute(
            replace(
                empty,
                input_model=empty.input_model.model_copy(
                    update={"source_contexts": []},
                ),
            ),
            valid,
            store,
        )
    assert len(valid.requests) == 1


def test_sp02_executor_rejects_truncation_and_context_overflow(
    tmp_path: Path,
) -> None:
    generator = _ScriptedGenerator(
        [
            GeneratorResponse(
                content="{}",
                usage={"completion_tokens": 64},
                finish_reason="length",
                http_status=200,
            )
        ]
    )
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-d")
    with pytest.raises(SemanticProfileInvalidOutput, match="output limit"):
        _execute(_task_spec(), generator, store)
    assert store.load_attempt(1)["status"] == "incomplete_output"
    invalid_response = store.load_invalid_response_for_attempt(1)
    assert invalid_response["response"]["content"] == "{}"
    assert invalid_response["validation_diagnostics"][0]["type"] == (
        "SemanticEnrichmentOutputTruncatedError"
    )
    assert store.count_completed() == 0

    with pytest.raises(SemanticProfileContextBudgetExceeded):
        _execute(
            _task_spec(),
            generator,
            store,
            context_tokens=1,
        )
    assert len(generator.requests) == 1


def test_sp02_executor_persists_sanitized_provider_failure_and_can_resume(
    tmp_path: Path,
) -> None:
    class ProviderFailure(RuntimeError):
        status_code = 503

        def __str__(self) -> str:
            return "secret source phrase and token=private"

    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-provider-error")
    failing = _ScriptedGenerator([ProviderFailure()])
    with pytest.raises(SemanticProfileExecutionError, match="provider failed"):
        _execute(_task_spec(), failing, store)

    attempt = store.load_attempt(1)
    assert attempt["status"] == "provider_error"
    assert attempt["provider_error"] == {"class": "ProviderFailure"}
    assert attempt["provider_observation"]["http_status"] == 503
    assert "secret source phrase" not in json.dumps(attempt)
    assert "private" not in json.dumps(attempt)

    resumed = _ScriptedGenerator([_valid_response()])
    result = _execute(_task_spec(), resumed, store)
    assert result.observation.status == "completed_validated"
    assert store.load_attempt(2)["status"] == "completed_validated"


def test_sp02_executor_requires_identity_and_rejects_malformed_json(
    tmp_path: Path,
) -> None:
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-invalid")
    no_identity = replace(_task_spec(), execution_identity={})
    generator = _ScriptedGenerator([_valid_response()])
    with pytest.raises(ValueError, match="complete execution identity"):
        _execute(no_identity, generator, store)

    malformed = _ScriptedGenerator(
        [
            GeneratorResponse(
                content="{not-json",
                usage={"completion_tokens": 2},
                finish_reason="stop",
                http_status=200,
            )
        ]
    )
    with pytest.raises(SemanticProfileInvalidOutput):
        _execute(_task_spec(), malformed, store)
    attempt = store.load_attempt(1)
    assert attempt["status"] == "invalid_output"
    assert "not-json" not in json.dumps(attempt)
    retained = store.load_invalid_response_for_attempt(1)
    assert retained["response"]["content"] == "{not-json"
    assert "Expecting property name" in retained["validation_diagnostics"][0]["message"]
    assert store.count_completed() == 0


def test_sp02_invalid_semantic_response_is_private_and_never_a_checkpoint(
    tmp_path: Path,
) -> None:
    invalid_response = tasks.DocumentTopicPartitionResponseV2(
        schema_version=tasks.DOCUMENT_TOPIC_PARTITION_CONTRACT,
        partition_id="part_2",
        observations=_empty_task_inventory(),
    )
    generated = GeneratorResponse(
        content=invalid_response.model_dump_json(),
        usage={"completion_tokens": 7, "prompt_tokens": 31},
        finish_reason="stop",
        http_status=200,
    )
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-invalid-body")
    with pytest.raises(SemanticProfileInvalidOutput):
        _execute(_task_spec(), _ScriptedGenerator([generated]), store)

    attempt = store.load_attempt(1)
    assert attempt["status"] == "invalid_output"
    assert attempt["validation_errors"] == [{"type": "ValueError"}]
    assert store.count_completed() == 0
    assert store.load(attempt["call_key"]) is None
    artifact = store.load_invalid_response_for_attempt(1)
    assert artifact["response"]["content"] == generated.content
    assert artifact["response"]["usage"] == {
        "completion_tokens": 7,
        "prompt_tokens": 31,
    }
    assert artifact["validation_diagnostics"] == [
        {
            "type": "ValueError",
            "location": [],
            "message": "SP02 response task identity differs from the request",
        }
    ]
    artifact_path = store.root / attempt["invalid_response_artifact"]["path"]
    assert stat.S_IMODE(artifact_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(artifact_path.parent.stat().st_mode) == 0o700

    retry = _ScriptedGenerator([_valid_response()])
    result = _execute(_task_spec(), retry, store)
    assert result.observation.submitted is True
    assert retry.requests
    assert store.count_completed() == 1


def test_sp02_executor_cancellation_and_provider_budget_are_pre_submission(
    tmp_path: Path,
) -> None:
    generator = _ScriptedGenerator([_valid_response()])
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-e")
    with pytest.raises(SemanticProfileExecutionCancelled):
        _execute(_task_spec(), generator, store, cancelled=lambda: True)
    with pytest.raises(SemanticProfileExecutionError, match="budget is exhausted"):
        _execute(_task_spec(), generator, store, maximum_calls=0)
    assert generator.requests == []
    assert store.count_attempts() == 0


def test_sp02_executor_resume_after_interrupted_attempt(tmp_path: Path) -> None:
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-f")
    interrupted_generator = _ScriptedGenerator([KeyboardInterrupt()])
    with pytest.raises(KeyboardInterrupt):
        _execute(_task_spec(), interrupted_generator, store)
    assert store.load_attempt(1)["status"] == "started"
    request_bytes = store.load_request_for_attempt(1)
    assert (
        hashlib.sha256(request_bytes).hexdigest()
        == store.load_attempt(1)["request_artifact"]["sha256"]
    )

    resumed_store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-f")
    assert resumed_store.load_attempt(1)["status"] == "interrupted_unknown"
    resumed_generator = _ScriptedGenerator([_valid_response()])
    result = _execute(_task_spec(), resumed_generator, resumed_store)
    assert result.observation.submitted is True
    assert resumed_store.count_attempts() == 2
    assert resumed_store.load_attempt(2)["status"] == "completed_validated"


def test_sp02_failed_and_interrupted_attempts_remain_charged(tmp_path: Path) -> None:
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-charged-attempts")

    class ProviderFailure(RuntimeError):
        pass

    failed = _ScriptedGenerator([ProviderFailure()])
    with pytest.raises(SemanticProfileExecutionError, match="provider failed"):
        _execute(_task_spec(), failed, store, maximum_calls=1)
    assert store.load_attempt(1)["status"] == "provider_error"
    assert store.load_request_for_attempt(1)

    resumed = _ScriptedGenerator([_valid_response()])
    with pytest.raises(SemanticProfileExecutionError, match="budget is exhausted"):
        _execute(_task_spec(), resumed, store, maximum_calls=1)
    assert resumed.requests == []
    assert store.count_attempts() == 1


def test_sp02_request_artifact_checksum_is_verified_on_read(tmp_path: Path) -> None:
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="scope-request-digest")
    generator = _ScriptedGenerator([_valid_response()])
    _execute(_task_spec(), generator, store)
    attempt = store.load_attempt(1)
    request_path = store.root / attempt["request_artifact"]["path"]
    request_path.write_bytes(b"tampered")

    with pytest.raises(ValueError, match="checksum mismatch"):
        store.load_request_for_attempt(1)


def _parsed_document(
    text: str = "The NMR instrument is described here.",
) -> ParsedDocument:
    document_id = "doc_" + "a" * 64
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="synthetic://sp02-materializer",
            title="Synthetic technical source",
            content_hash="c" * 64,
            ingested_at=datetime(2026, 12, 14, tzinfo=UTC),
            parser_version="fixture-v1",
        ),
        blocks=[
            ContentBlock(
                id="block_0",
                document_id=document_id,
                order=0,
                content_type=ContentType.HEADING,
                text="Technical overview",
                section_path=["Technical overview"],
                page_number=1,
            ),
            ContentBlock(
                id="block_1",
                document_id=document_id,
                order=1,
                content_type=ContentType.TEXT,
                text=text,
                section_path=["Technical overview"],
                page_number=2,
            ),
        ],
        parser_name="fixture-parser",
        parser_version="1",
        parsed_artifact_id="parsed_" + "d" * 64,
        parse_config_hash="cfg_" + "e" * 64,
    )


def _unknown_claim(context_ids: list[str] | None = None) -> ContextualClaimV2[Any]:
    return ContextualClaimV2(
        value=None,
        status=ValueStatus.UNKNOWN,
        evidence_context_ids=context_ids or [],
        derivation_method=DerivationMethod.NONE,
    )


def _empty_task_inventory() -> TaskInventoryV2[Any]:
    return TaskInventoryV2(
        status=InventoryStatus.INSPECTED_NOT_FOUND,
        items=[],
        omissions=[],
    )


def _materialization_inputs(parsed: ParsedDocument):
    parsed_sha256 = hashlib.sha256(parsed.model_dump_json().encode()).hexdigest()
    seed = extract_deterministic_discovery_seed(parsed, parsed_sha256=parsed_sha256)
    seed = seed.model_copy(update={"seed_id": deterministic_seed_identity(seed)})
    model_contexts, private_bindings = create_task_contexts(parsed)

    unknown = _unknown_claim()
    applicability = ApplicabilityClaimsV2(
        manufacturer=unknown,
        tool_or_instrument=_unknown_claim(),
        revision=_unknown_claim(),
        software_or_firmware=_unknown_claim(),
        acquisition_mode=_unknown_claim(),
        use_context=_unknown_claim(),
    )
    discovery_response = DocumentDiscoveryFieldsV2(
        original_title=_unknown_claim(),
        descriptive_title=_unknown_claim(),
        document_type=_unknown_claim(),
        publisher_or_manufacturer=_unknown_claim(),
        document_number=_unknown_claim(),
        revision=_unknown_claim(),
        language=_unknown_claim(),
        primary_domain=_unknown_claim(),
        secondary_domains=_empty_task_inventory(),
        primary_subjects=_empty_task_inventory(),
        secondary_subjects=_empty_task_inventory(),
        abstract=_unknown_claim(),
        major_topics=_empty_task_inventory(),
        applicability=TaskInventoryV2(
            status=InventoryStatus.PARTIAL,
            items=[applicability],
            omissions=[],
        ),
        information_types=_empty_task_inventory(),
        limitations=_empty_task_inventory(),
    )
    discovery = DiscoveryTaskBinding(
        response=discovery_response,
        source_contexts=tuple(model_contexts),
        context_bindings=tuple(private_bindings),
    )

    context_id_by_block = {
        binding.source_block_id: binding.context_id for binding in private_bindings
    }
    section_requests, _ = build_section_description_requests(
        seed, [], context_id_by_block=context_id_by_block
    )
    navigation_input = build_navigation_task_input(
        section_requests=section_requests,
        topic_observations=[],
        source_contexts=model_contexts,
        source_rows=[],
    )
    navigation_response = NavigationTaskResponseV2(
        schema_version="semantic-source-navigation-task-response-v2",
        section_descriptions=[],
        omitted_section_descriptions=[
            OmittedSectionDescriptionV2(
                section_candidate_id=item.section_candidate_id,
                reason="heading_sufficient",
            )
            for item in section_requests
        ],
        source_navigation_references=[],
    )
    navigation_context_ids = {
        item.context_id for item in navigation_input.source_contexts
    }
    navigation_bindings = tuple(
        item for item in private_bindings if item.context_id in navigation_context_ids
    )
    navigation_rows = tuple(
        extract_structural_rows(parsed, seed.explicit_structure_candidates).rows
    )
    navigation = NavigationTaskBinding(
        task_input=navigation_input,
        response=navigation_response,
        context_bindings=navigation_bindings,
        source_rows=navigation_rows,
    )

    candidates, term_contexts, term_bindings, candidate_map = (
        build_compact_term_candidate_cues(parsed, seed, parsed_sha256=parsed_sha256)
    )
    terminology_input = build_terminology_task_input(
        "part_1", source_contexts=term_contexts, candidates=candidates
    )
    terminology_response = TerminologyTaskResponseV2(
        schema_version="semantic-source-terminology-task-response-v2",
        partition_id="part_1",
        senses=[],
        non_identifier_candidate_ids=[],
        unresolved_candidate_ids=[item.candidate_id for item in candidates],
        newly_discovered_terms=_empty_task_inventory(),
        conflicts=[],
    )
    terminology = TerminologyTaskBinding(
        task_input=terminology_input,
        response=terminology_response,
        context_bindings=tuple(term_bindings),
        candidate_id_to_occurrence_id=candidate_map,
    )

    provenance = ProfileExecutionProvenanceV1(
        extraction_contract="synthetic-sp02-test-v1",
        prompt_contract="synthetic-prompt-v1",
        prompt_sha256="1" * 64,
        response_schema_sha256="2" * 64,
        deterministic_seed_contract=seed.extractor_contract,
        provider_identity="scripted-test-provider",
        model_identity="test-model@sha256:" + "a" * 64,
        model_configuration_sha256="b" * 64,
        normalization_contract=None,
    )
    return parsed_sha256, seed, discovery, navigation, terminology, provenance


def test_materializer_preserves_unknowns_and_partial_product_coverage() -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, discovery, navigation, terminology, provenance = (
        _materialization_inputs(parsed)
    )
    profile = _project_profile(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        discovery=discovery,
        navigation_batches=(navigation,),
        terminology_batches=(terminology,),
        provenance=provenance,
    )

    assert profile.quality.validation == "source_bound"
    assert profile.discovery.applicability.items == []
    assert profile.discovery.applicability.status is InventoryStatus.PARTIAL
    assert (
        "no source-supported value"
        in profile.discovery.applicability.omissions[0].reason
    )
    assert profile.navigation.sections.status is InventoryStatus.PARTIAL
    assert profile.quality.coverage[0].status is InventoryStatus.COMPLETE
    assert profile.quality.coverage[1].status is InventoryStatus.PARTIAL
    assert profile.terminology.occurrences.items
    assert all(
        item.identifier_kind is IdentifierKind.UNCLASSIFIED_CANDIDATE
        for item in profile.terminology.occurrences.items
    )


def test_materializer_rejects_private_context_drift() -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, discovery, navigation, terminology, provenance = (
        _materialization_inputs(parsed)
    )
    changed_binding = navigation.context_bindings[0].model_copy(
        update={"source_text": "different source text"}
    )
    changed_navigation = NavigationTaskBinding(
        task_input=navigation.task_input,
        response=navigation.response,
        context_bindings=(changed_binding,),
        source_rows=navigation.source_rows,
    )
    with pytest.raises(ValueError, match="does not match its parsed source block"):
        _project_profile(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            discovery=discovery,
            navigation_batches=(changed_navigation,),
            terminology_batches=(terminology,),
            provenance=provenance,
        )


def test_materializer_rejects_discovery_context_handle_outside_input() -> None:
    parsed = _parsed_document()
    parsed_sha256, seed, discovery, navigation, terminology, provenance = (
        _materialization_inputs(parsed)
    )
    forged_title = ContextualClaimV2(
        value="unsupported title",
        status=ValueStatus.EXPLICIT_SOURCE,
        evidence_context_ids=["ctx_999"],
        derivation_method=DerivationMethod.SOURCE_QUOTE,
    )
    changed_discovery = DiscoveryTaskBinding(
        response=discovery.response.model_copy(
            update={"descriptive_title": forged_title}
        ),
        source_contexts=discovery.source_contexts,
        context_bindings=discovery.context_bindings,
    )
    with pytest.raises(ValueError, match="outside its task input"):
        _project_profile(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            discovery=changed_discovery,
            navigation_batches=(navigation,),
            terminology_batches=(terminology,),
            provenance=provenance,
        )


def test_materializer_rejects_candidate_identity_substitution() -> None:
    parsed = _parsed_document("NMR and API labels appear in this source.")
    parsed_sha256, seed, discovery, navigation, terminology, provenance = (
        _materialization_inputs(parsed)
    )
    assert len(terminology.candidate_id_to_occurrence_id) >= 2
    candidate_ids = sorted(terminology.candidate_id_to_occurrence_id)
    changed_map = dict(terminology.candidate_id_to_occurrence_id)
    changed_map[candidate_ids[0]], changed_map[candidate_ids[1]] = (
        changed_map[candidate_ids[1]],
        changed_map[candidate_ids[0]],
    )
    changed_terminology = TerminologyTaskBinding(
        task_input=terminology.task_input,
        response=terminology.response,
        context_bindings=terminology.context_bindings,
        candidate_id_to_occurrence_id=changed_map,
    )
    with pytest.raises(ValueError, match="candidate ID does not match the seed"):
        _project_profile(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            discovery=discovery,
            navigation_batches=(navigation,),
            terminology_batches=(changed_terminology,),
            provenance=provenance,
        )


def test_materializer_retains_ambiguous_competing_definitions() -> None:
    from offline_rag.ingestion.semantic_profile_tasks import (
        TermApplicabilityV2,
        TermConflictObservationV2,
        TermSenseObservationV2,
    )

    parsed = _parsed_document("NMR has two documented contextual senses.")
    parsed_sha256, seed, discovery, navigation, terminology, provenance = (
        _materialization_inputs(parsed)
    )
    assert len(terminology.task_input.candidates) == 1
    cue = terminology.task_input.candidates[0]
    evidence_context = cue.context_id

    def supported(value: Any) -> ContextualClaimV2[Any]:
        return ContextualClaimV2(
            value=value,
            status=ValueStatus.DERIVED_SUPPORTED,
            evidence_context_ids=[evidence_context],
            derivation_method=DerivationMethod.MODEL_INTERPRETATION,
        )

    def unknown() -> ContextualClaimV2[Any]:
        return _unknown_claim()

    def interpretation(
        definition: str,
        kind: IdentifierKind = IdentifierKind.ACRONYM,
    ) -> TermSenseObservationV2:
        return TermSenseObservationV2(
            observed_label=cue.observed_spelling,
            candidate_ids=[cue.candidate_id],
            identifier_kind=supported(kind),
            exact_source_expansion=unknown(),
            preferred_concept_or_measurement=unknown(),
            definition=supported(definition),
            quantity_or_property_kind=unknown(),
            source_unit=unknown(),
            applicability=TermApplicabilityV2(
                manufacturer=unknown(),
                tool_or_instrument=unknown(),
                revision=unknown(),
                software_or_firmware=unknown(),
                acquisition_mode=unknown(),
                use_context=unknown(),
            ),
            verified_aliases=[],
            related_concepts=[],
        )

    conflict = TermConflictObservationV2(
        candidate_ids=[cue.candidate_id],
        interpretations=[
            interpretation("First context-specific interpretation."),
            interpretation(
                "Second context-specific interpretation.",
                IdentifierKind.CURVE_MNEMONIC,
            ),
        ],
        evidence_context_ids=[evidence_context],
    )
    response = TerminologyTaskResponseV2(
        schema_version="semantic-source-terminology-task-response-v2",
        partition_id=terminology.task_input.partition_id,
        senses=[],
        non_identifier_candidate_ids=[],
        unresolved_candidate_ids=[],
        newly_discovered_terms=_empty_task_inventory(),
        conflicts=[conflict],
    )
    changed_terminology = TerminologyTaskBinding(
        task_input=terminology.task_input,
        response=response,
        context_bindings=terminology.context_bindings,
        candidate_id_to_occurrence_id=terminology.candidate_id_to_occurrence_id,
    )

    profile = _project_profile(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        discovery=discovery,
        navigation_batches=(navigation,),
        terminology_batches=(changed_terminology,),
        provenance=provenance,
    )
    preserved = profile.terminology.conflicts.items[0]
    assert len(preserved.competing_sense_ids) == 2
    definitions = {
        sense.definition.value
        for sense in (
            *profile.terminology.acronyms.items,
            *profile.terminology.mnemonics.items,
        )
    }
    assert definitions == {
        "First context-specific interpretation.",
        "Second context-specific interpretation.",
    }
    assert profile.terminology.acronyms.status is InventoryStatus.PARTIAL
    assert profile.terminology.mnemonics.status is InventoryStatus.PARTIAL


def test_unresolved_identifier_kind_keeps_taxonomy_inventories_partial() -> None:
    from offline_rag.ingestion.semantic_profile_tasks import (
        TermApplicabilityV2,
        TermSenseObservationV2,
    )

    parsed = _parsed_document("NMR appears in this source.")
    parsed_sha256, seed, discovery, navigation, terminology, provenance = (
        _materialization_inputs(parsed)
    )
    cue = terminology.task_input.candidates[0]

    def supported(value: Any) -> ContextualClaimV2[Any]:
        return ContextualClaimV2(
            value=value,
            status=ValueStatus.DERIVED_SUPPORTED,
            evidence_context_ids=[cue.context_id],
            derivation_method=DerivationMethod.MODEL_INTERPRETATION,
        )

    unknown = _unknown_claim([cue.context_id])
    unresolved_kind = TermSenseObservationV2(
        observed_label=cue.observed_spelling,
        candidate_ids=[cue.candidate_id],
        identifier_kind=unknown,
        exact_source_expansion=_unknown_claim(),
        preferred_concept_or_measurement=_unknown_claim(),
        definition=supported("A source-supported unresolved identifier sense."),
        quantity_or_property_kind=_unknown_claim(),
        source_unit=_unknown_claim(),
        applicability=TermApplicabilityV2(
            manufacturer=_unknown_claim(),
            tool_or_instrument=_unknown_claim(),
            revision=_unknown_claim(),
            software_or_firmware=_unknown_claim(),
            acquisition_mode=_unknown_claim(),
            use_context=_unknown_claim(),
        ),
        verified_aliases=[],
        related_concepts=[],
    )
    response = terminology.response.model_copy(
        update={"senses": [unresolved_kind], "unresolved_candidate_ids": []}
    )
    changed_terminology = TerminologyTaskBinding(
        task_input=terminology.task_input,
        response=response,
        context_bindings=terminology.context_bindings,
        candidate_id_to_occurrence_id=terminology.candidate_id_to_occurrence_id,
    )

    profile = _project_profile(
        parsed,
        parsed_sha256=parsed_sha256,
        seed=seed,
        discovery=discovery,
        navigation_batches=(navigation,),
        terminology_batches=(changed_terminology,),
        provenance=provenance,
    )

    assert profile.terminology.acronyms.status is InventoryStatus.PARTIAL
    assert profile.terminology.mnemonics.status is InventoryStatus.PARTIAL
    assert profile.terminology.occurrences.items[0].identifier_kind is (
        IdentifierKind.UNCLASSIFIED_CANDIDATE
    )

    classified = unresolved_kind.model_copy(
        update={"identifier_kind": supported(IdentifierKind.ACRONYM)}
    )
    for status, expected in (
        (InventoryStatus.INSPECTED_NOT_FOUND, InventoryStatus.COMPLETE),
        (InventoryStatus.PARTIAL, InventoryStatus.PARTIAL),
        (InventoryStatus.UNAVAILABLE, InventoryStatus.PARTIAL),
    ):
        classified_response = response.model_copy(
            update={
                "senses": [classified],
                "newly_discovered_terms": response.newly_discovered_terms.model_copy(
                    update={"status": status},
                ),
            }
        )
        projected = _project_profile(
            parsed,
            parsed_sha256=parsed_sha256,
            seed=seed,
            discovery=discovery,
            navigation_batches=(navigation,),
            provenance=provenance,
            terminology_batches=(replace(terminology, response=classified_response),),
        )
        assert len(projected.terminology.acronyms.items) == 1
        assert projected.terminology.acronyms.status is expected


def qualify_profile_lineage(parsed: ParsedDocument, tmp_path: Path) -> None:
    """Exercise the real task contracts from a canonically ingested fixture."""
    from offline_rag.ingestion.semantic_profile_execution import build_task_request
    from offline_rag.ingestion.semantic_profile_materializer import (
        materialize_semantic_discovery_profile,
    )

    parsed_sha, seed, discovery, _, terminology, provenance = _materialization_inputs(
        parsed
    )
    contexts, bindings = create_task_contexts(parsed)
    context_for_block = {
        binding.source_block_id: context
        for binding, context in zip(bindings, contexts, strict=True)
    }
    store = _EnrichmentCheckpointStore(tmp_path, scope_hash="integrated-profile")
    base = _task_spec()

    def partition(block_ids: list[str]) -> SemanticProfileTaskSpec:
        ordinal = (
            parsed.blocks.index(
                next(block for block in parsed.blocks if block.id == block_ids[0])
            )
            + 1
        )
        return replace(
            base,
            task_id=f"partition-{ordinal}",
            input_model=tasks.DocumentTopicPartitionTaskInputV2(
                schema_version=tasks.DOCUMENT_TOPIC_TASK_INPUT_CONTRACT,
                partition_id=f"part_{ordinal}",
                source_contexts=[context_for_block[block_id] for block_id in block_ids],
            ),
        )

    def planner_measure(_arm, block_ids):
        return _measure(build_task_request(partition(block_ids)))

    partition_budget = max(
        planner_measure("scripted", [block.id]) for block in parsed.blocks
    )
    plan = tasks.plan_source_partitions(
        parsed,
        arm_input_budgets={"scripted": partition_budget},
        measure_input_tokens=planner_measure,
    )
    assert len(plan.partitions) == 2
    specs = [partition(list(block_ids)) for block_ids in plan.partitions]
    measured = plan.measured_input_tokens_by_arm[0][1]

    def source_topic(context):
        claim = ContextualClaimV2[str](
            value=context.source_text,
            status=ValueStatus.EXPLICIT_SOURCE,
            evidence_context_ids=[context.context_id],
            derivation_method=DerivationMethod.SOURCE_QUOTE,
        )
        return tasks.DocumentTopicObservationV2(topic=claim, description=claim)

    topics = [source_topic(context) for context in contexts]
    topic = topics[0]
    claim = topic.topic

    def execute(task_spec, output, planned=None):
        generator = _ScriptedGenerator(
            [GeneratorResponse(content=output.model_dump_json())]
        )
        completed = execute_semantic_profile_task(
            task_spec,
            generator=generator,
            checkpoint_store=store,
            measure_input_tokens=_measure,
            tokenizer_identity="scripted-byte-framing-v1",
            planned_input_tokens=planned,
            effective_context_tokens=16000,
            safety_margin_tokens=16,
            maximum_provider_calls=24,
        )
        assert generator.requests == [build_task_request(task_spec)]
        assert completed.observation.input_tokens == _measure(generator.requests[0])
        return completed

    partition_responses = [
        tasks.DocumentTopicPartitionResponseV2(
            schema_version=tasks.DOCUMENT_TOPIC_PARTITION_CONTRACT,
            partition_id=f"part_{index}",
            observations=TaskInventoryV2(
                status=InventoryStatus.COMPLETE,
                items=[item],
                omissions=[],
            ),
        )
        for index, item in enumerate(topics, start=1)
    ]
    initial = tuple(
        execute(spec, response, count)
        for spec, response, count in zip(
            specs, partition_responses, measured, strict=True
        )
    )
    with pytest.raises(ValueError, match="differs from planned"):
        execute(specs[0], partition_responses[0], measured[0] + 1)

    cues, _ = tasks.build_topic_observation_cues(topics)
    rollup_input = tasks.DocumentTopicRollupTaskInputV2(
        schema_version=tasks.DOCUMENT_TOPIC_ROLLUP_INPUT_CONTRACT,
        rollup_id="rollup_1",
        topic_observations=cues,
    )
    rollup_response = tasks.DocumentTopicRollupResponseV2(
        schema_version=tasks.DOCUMENT_TOPIC_ROLLUP_CONTRACT,
        rollup_id="rollup_1",
        observations=[
            tasks.TopicRollupObservationV2(
                input_observation_ids=["obs_1", "obs_2"],
                topic=claim,
                description=claim,
            )
        ],
    )
    rollup = execute(
        replace(base, task_id="rollup", input_model=rollup_input), rollup_response
    )
    rolled_cues, _ = tasks.build_topic_observation_cues([topic])
    synthesis_input = tasks.DocumentDiscoverySynthesisTaskInputV2(
        schema_version=tasks.DOCUMENT_DISCOVERY_SYNTHESIS_INPUT_CONTRACT,
        topic_observations=rolled_cues,
        source_identity_contexts=[],
        omissions=[],
    )
    synthesis_response = tasks.DocumentDiscoverySynthesisResponseV2(
        schema_version=tasks.DOCUMENT_DISCOVERY_SYNTHESIS_CONTRACT,
        **discovery.response.model_dump(),
    )
    synthesis = execute(
        replace(base, task_id="synthesis", input_model=synthesis_input),
        synthesis_response,
    )
    assert not terminology.task_input.candidates
    term = execute(
        replace(base, task_id="term", input_model=terminology.task_input),
        terminology.response,
    )

    def profile(results, declared=provenance, arm="scripted"):
        return materialize_semantic_discovery_profile(
            parsed,
            parsed_sha256=parsed_sha,
            seed=seed,
            results=results,
            experimental_arm=arm,
            provenance=declared,
        )

    result = profile((*initial, rollup, synthesis, term))
    assert result.quality.coverage[0].status is InventoryStatus.COMPLETE
    assert result.quality.coverage[2].status is InventoryStatus.COMPLETE
    with pytest.raises(ValueError, match="outside completed discovery lineage"):
        profile((rollup, synthesis, term))
    partial = execute(
        replace(specs[0], task_id="partial"),
        partition_responses[0].model_copy(
            update={
                "observations": partition_responses[0].observations.model_copy(
                    update={"status": InventoryStatus.PARTIAL},
                ),
            }
        ),
        measured[0],
    )
    assert (
        profile((partial, initial[1], rollup, synthesis, term))
        .quality.coverage[0]
        .status
        is InventoryStatus.PARTIAL
    )

    omitted_response = partition_responses[0]
    omission = tasks.TaskOmissionV2(
        reason="An explicit inspection gap",
        source_context_ids=[contexts[0].context_id],
    )
    omitted = execute(
        replace(specs[0], task_id="explicit-omission"),
        omitted_response.model_copy(
            update={
                "observations": omitted_response.observations.model_copy(
                    update={"omissions": [omission]}
                ),
            }
        ),
        measured[0],
    )
    coverage = profile((omitted, initial[1], rollup, synthesis, term)).quality.coverage[
        0
    ]
    assert coverage.status is InventoryStatus.PARTIAL
    assert omission.reason in [item.reason for item in coverage.omissions]

    for status in (
        InventoryStatus.PARTIAL,
        InventoryStatus.UNAVAILABLE,
        InventoryStatus.INSPECTED_NOT_FOUND,
    ):
        term_with_gap = execute(
            replace(base, task_id=f"term-{status}", input_model=terminology.task_input),
            terminology.response.model_copy(
                update={
                    "newly_discovered_terms": terminology.response.newly_discovered_terms.model_copy(
                        update={
                            "status": status,
                            "omissions": [omission]
                            if status is InventoryStatus.INSPECTED_NOT_FOUND
                            else [],
                        },
                    ),
                }
            ),
        )
        projected = profile((*initial, rollup, synthesis, term_with_gap)).terminology
        for inventory in (
            projected.acronyms,
            projected.mnemonics,
            projected.other_identifiers,
        ):
            assert inventory.status is InventoryStatus.PARTIAL
            if status is InventoryStatus.INSPECTED_NOT_FOUND:
                assert inventory.omissions[0].reason == omission.reason

    for change in (
        {"provider_identity": "other"},
        {"model_identity": "other-model"},
        {"model_configuration_sha256": "c" * 64},
    ):
        with pytest.raises(ValueError, match="differs from profile provenance or arm"):
            profile(
                (*initial, rollup, synthesis, term),
                provenance.model_copy(update=change),
            )
    with pytest.raises(ValueError, match="differs from profile provenance or arm"):
        profile((*initial, rollup, synthesis, term), arm="different")
    for changed in (
        replace(
            base, execution_identity={**base.execution_identity, "arm": "different"}
        ),
        replace(base, model="different-model"),
    ):
        mixed = execute(
            replace(changed, task_id="mixed", input_model=terminology.task_input),
            terminology.response,
        )
        with pytest.raises(ValueError, match="differs from profile provenance or arm"):
            profile((*initial, rollup, synthesis, mixed))

import json
from datetime import UTC, datetime

import pytest

from offline_rag.config.models import SemanticEnrichmentSettings
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.generation.protocol import GeneratorResponse
from offline_rag.ingestion.semantic_enrichment import (
    _EnrichmentCheckpointStore,
    enrich_semantic_source_profile,
    semantic_enrichment_config_hash,
)


class _MockGenerator:
    def __init__(self, *, long_section_description: bool = False) -> None:
        self.requests = []
        self.long_section_description = long_section_description

    def generate(self, request):
        self.requests.append(request)
        name = request.response_format["json_schema"]["name"]
        if name == "semantic_section_enrichment_v1":
            description = "Section summary grounded in the supplied excerpt."
            if self.long_section_description:
                description = " ".join(["faithful section summary"] * 50)
            payload = {
                "section_description": description,
                "keywords": ["saline fluid"],
                "concepts": ["NMR measurement"],
                "acronyms": [
                    {
                        "spelling": "NMR",
                        "expansion": "nuclear magnetic resonance",
                        "ambiguity_note": None,
                    }
                ],
                "mnemonics": [
                    {
                        "spelling": "SNR",
                        "measurement_or_definition": "signal-to-noise ratio",
                        "unit": None,
                        "equipment_context": "NMR measurement",
                        "alternative_terms": [],
                    }
                ],
                "named_entities": ["MReX"],
                "alternative_terminology": [
                    {
                        "term": "saline fluid",
                        "alternative": "saline mud",
                        "relationship": "source terminology variant",
                    }
                ],
            }
        elif name == "semantic_document_rollup_v1":
            payload = {"summary": "Condensed source-grounded section summary."}
        elif name == "semantic_document_enrichment_v2":
            payload = {
                "descriptive_title": "MReX Fluid Measurements",
                "domain": "Well logging",
                "subdomains": ["Nuclear magnetic resonance"],
                "executive_summary": "The document describes MReX measurements.",
                "detailed_summary": "The source describes measurement context and limits.",
                "keywords": ["NMR", "saline fluid"],
                "key_concepts": ["signal quality"],
                "acronyms": [
                    {
                        "spelling": "NMR",
                        "expansion": "nuclear magnetic resonance",
                        "ambiguity_note": None,
                    }
                ],
                "mnemonics": [],
                "named_entities": ["MReX"],
                "alternative_terminology": [],
            }
        else:
            raise AssertionError(f"unexpected schema name: {name}")
        return GeneratorResponse(
            content=json.dumps(payload),
            usage={"prompt_tokens": 17, "completion_tokens": 11},
        )

    def probe(self):
        raise AssertionError("enrichment must not probe a provider")


def _parsed_document(section_count: int = 1) -> ParsedDocument:
    document_id = "doc_" + "a" * 64
    blocks = []
    for index in range(section_count):
        blocks.append(
            ContentBlock(
                id=f"heading-{index}",
                document_id=document_id,
                order=len(blocks),
                content_type=ContentType.HEADING,
                text=f"Section {index}",
                section_path=[f"Section {index}"],
                page_number=index + 1,
            )
        )
        blocks.append(
            ContentBlock(
                id=f"body-{index}",
                document_id=document_id,
                order=len(blocks),
                content_type=ContentType.TEXT,
                text=f"MReX saline NMR measurements in section {index}.",
                section_path=[f"Section {index}"],
                page_number=index + 1,
            )
        )
    return ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="MReX.pdf",
            title="MReX",
            content_hash="b" * 64,
            ingested_at=datetime(2026, 12, 11, tzinfo=UTC),
            parser_version="fixture-v1",
        ),
        blocks=blocks,
        parser_name="fixture",
        parser_version="fixture-v1",
        parsed_artifact_id="parsed_" + "c" * 64,
        parse_config_hash="cfg_" + "d" * 64,
    )


def _settings(**overrides) -> SemanticEnrichmentSettings:
    values = {
        "enabled": True,
        "model": "approved-model",
        "approved_models": ["approved-model"],
        "model_context_tokens": 4096,
        "reserved_output_tokens": 256,
        "context_safety_margin_tokens": 128,
        "max_section_input_tokens": 512,
        "max_sections_per_document": 128,
        "max_provider_calls_per_document": 64,
        "allow_source_content_transmission": True,
    }
    values.update(overrides)
    return SemanticEnrichmentSettings(**values)


def _run(parsed, generator, tmp_path, settings=None, **execution_options):
    return enrich_semantic_source_profile(
        parsed,
        generator=generator,
        settings=settings or _settings(),
        model_config_hash="modelcfg_" + "e" * 64,
        tokenizer_artifacts=tmp_path / "tokenizers",
        checkpoint_root=tmp_path / "processed",
        **execution_options,
    )


def test_legacy_checkpoint_permissions_remain_readable_but_not_sp02_eligible(
    tmp_path,
):
    root = tmp_path / "processed"
    root.mkdir()
    scope_hash = "legacy-scope"
    store = _EnrichmentCheckpointStore(root, scope_hash=scope_hash)
    checkpoint_key = "a" * 64
    expected_payload = {"summary": "Previously validated response."}
    expected_usage = {"prompt_tokens": 12, "completion_tokens": 5}
    store.save(checkpoint_key, expected_payload, expected_usage)

    attempt_path = store.attempts_root / "0001.json"
    attempt_path.write_text(
        json.dumps(
            {
                "schema_version": "semantic-enrichment-attempt-v1",
                "sequence": 1,
                "status": "completed_validated",
            }
        ),
        encoding="utf-8",
    )
    attempt_path.chmod(0o600)
    for directory in (store.cache_root, store.root, store.attempts_root):
        directory.chmod(0o755)

    reopened = _EnrichmentCheckpointStore(root, scope_hash=scope_hash)
    assert reopened.load(checkpoint_key) == (expected_payload, expected_usage)
    assert reopened.load_attempt(1)["status"] == "completed_validated"
    assert reopened.count_completed() == 1

    with pytest.raises(ValueError, match="directory must be private"):
        reopened.bind_immutable_run_configuration(
            {"run_id": "test-run", "maximum_provider_calls": 1}
        )
    assert not (reopened.root / "sp02-run-configuration.json").exists()


def test_legacy_checkpoint_directory_must_not_be_group_or_world_writable(tmp_path):
    root = tmp_path / "processed"
    root.mkdir()
    legacy = _EnrichmentCheckpointStore(root, scope_hash="legacy-writable")
    legacy.root.chmod(0o775)

    with pytest.raises(ValueError, match="group/world-writable"):
        _EnrichmentCheckpointStore(root, scope_hash="legacy-writable")


def test_enrichment_is_source_anchored_bounded_and_cached(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    parsed = _parsed_document()
    generator = _MockGenerator()

    profile = _run(parsed, generator, tmp_path)

    assert profile.schema_version == "semantic-source-profile-v2"
    assert profile.coverage.status == "complete"
    assert profile.coverage.provider_call_count == 2
    assert "executive summary" not in generator.requests[0].messages[0].content.lower()
    assert "detailed summary" not in generator.requests[0].messages[0].content.lower()
    assert (
        "section_description"
        in generator.requests[0].response_format["json_schema"]["schema"]["required"]
    )
    assert profile.fields["source_title"].value == "MReX Fluid Measurements"
    assert profile.fields["executive_summary"].status == "derived"
    assert profile.fields["keywords"].value == ["saline fluid", "NMR"]
    assert profile.fields["key_concepts"].value == [
        "NMR measurement",
        "signal quality",
    ]
    assert profile.fields["technical_mnemonics"].value[0]["spelling"] == "SNR"
    assert profile.fields["sections"].value[0]["summary_source_block_ids"] == ["body-0"]
    assert profile.fields["acronyms"].source_block_ids == ["body-0"]
    assert all("body-0" not in str(request.messages) for request in generator.requests)
    assert "MReX saline NMR measurements" in str(generator.requests[0].messages)
    assert all(
        request.response_format["json_schema"]["strict"] is True
        for request in generator.requests
    )

    no_call_generator = _MockGenerator()
    cached = _run(parsed, no_call_generator, tmp_path)
    assert no_call_generator.requests == []
    assert cached.profile_id == profile.profile_id


def test_section_enrichment_batches_adjacent_blocks_with_local_provenance(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    parsed = _parsed_document()
    second_block = parsed.blocks[-1].model_copy(
        update={
            "id": "body-1",
            "order": len(parsed.blocks),
            "text": "A second paragraph describes saline NMR signal quality.",
        }
    )
    parsed = parsed.model_copy(update={"blocks": [*parsed.blocks, second_block]})
    generator = _MockGenerator()

    profile = _run(parsed, generator, tmp_path)

    section_requests = [
        request
        for request in generator.requests
        if request.response_format["json_schema"]["name"]
        == "semantic_section_enrichment_v1"
    ]
    assert len(section_requests) == 1
    assert "MReX saline NMR measurements" in str(section_requests[0].messages)
    assert "A second paragraph" in str(section_requests[0].messages)
    assert "body-0" not in str(section_requests[0].messages)
    assert "body-1" not in str(section_requests[0].messages)
    assert profile.coverage.covered_source_block_count == 2
    assert profile.fields["sections"].value[0]["summary_source_block_ids"] == [
        "body-0",
        "body-1",
    ]


def test_interrupted_enrichment_resumes_completed_sections(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    parsed = _parsed_document(section_count=2)

    class _InterruptAfterFirstSection(_MockGenerator):
        def generate(self, request):
            if len(self.requests) == 0:
                return super().generate(request)
            raise RuntimeError("simulated interruption")

    interrupted = _InterruptAfterFirstSection()
    with pytest.raises(RuntimeError, match="simulated interruption"):
        _run(parsed, interrupted, tmp_path)
    assert len(interrupted.requests) == 1

    resumed = _MockGenerator()
    profile = _run(parsed, resumed, tmp_path)
    # The first section was restored from its checked checkpoint.
    assert len(resumed.requests) == 2
    assert profile.coverage.summarized_section_count == 2
    assert profile.coverage.status == "complete"


def test_section_output_override_is_request_scoped_and_preserves_checkpoint_scope(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    parsed = _parsed_document(section_count=2)

    class _StopBeforeSecondSection(_MockGenerator):
        def generate(self, request):
            if len(self.requests) == 1:
                raise RuntimeError("stop before second section")
            return super().generate(request)

    settings = _settings(model_context_tokens=16384)
    initial = _StopBeforeSecondSection()
    with pytest.raises(RuntimeError, match="stop before second section"):
        _run(parsed, initial, tmp_path, settings)

    resumed = _MockGenerator()
    profile = _run(
        parsed,
        resumed,
        tmp_path,
        settings,
        section_output_reservation_overrides={1: 8192},
        section_output_reservation_override_id=(
            "mrex-section-1-confirmed-truncation-output-8192-v1"
        ),
    )

    assert profile.coverage.status == "complete"
    section_requests = [
        request
        for request in resumed.requests
        if request.response_format["json_schema"]["name"]
        == "semantic_section_enrichment_v1"
    ]
    assert len(section_requests) == 1
    assert section_requests[0].max_output_tokens == 8192
    assert semantic_enrichment_config_hash(settings) == semantic_enrichment_config_hash(
        _settings(model_context_tokens=16384)
    )
    attempt_root = next(
        (tmp_path / "processed" / "semantic-enrichment-cache").glob("*/attempts")
    )
    attempts = [json.loads(path.read_text()) for path in attempt_root.glob("*.json")]
    override = next(
        attempt
        for attempt in attempts
        if attempt.get("request_configuration_id")
        == "mrex-section-1-confirmed-truncation-output-8192-v1"
    )
    assert override["output_reservation_tokens"] == 8192
    assert override["section_index"] == 1
    assert override["additional_context_margin_tokens"] == 0


def test_aggregation_packing_margin_is_applied_to_rollups_and_document(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    settings = _settings(
        model_context_tokens=1000,
        section_output_tokens=100,
        rollup_output_tokens=200,
        document_output_tokens=300,
        context_safety_margin_tokens=80,
        max_section_input_tokens=100,
        max_provider_calls_per_document=64,
    )
    generator = _MockGenerator(long_section_description=True)

    profile = _run(
        _parsed_document(section_count=12),
        generator,
        tmp_path,
        settings,
        aggregation_packing_margin_tokens=200,
        aggregation_packing_configuration_id="fixture-aggregation-margin-v1",
    )

    assert profile.coverage.status == "complete"
    attempts_root = next(
        (tmp_path / "processed" / "semantic-enrichment-cache").glob("*/attempts")
    )
    aggregation_attempts = [
        json.loads(path.read_text())
        for path in attempts_root.glob("*.json")
        if json.loads(path.read_text()).get("stage") in {"rollup", "document"}
    ]
    assert aggregation_attempts
    assert all(
        attempt["additional_context_margin_tokens"] == 200
        and attempt["request_configuration_id"] == "fixture-aggregation-margin-v1"
        for attempt in aggregation_attempts
    )


def test_long_document_rolls_up_sections_without_dropping_them(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    generator = _MockGenerator(long_section_description=True)
    settings = _settings(
        model_context_tokens=1000,
        section_output_tokens=100,
        rollup_output_tokens=200,
        document_output_tokens=300,
        context_safety_margin_tokens=80,
        max_section_input_tokens=100,
        max_provider_calls_per_document=64,
    )

    profile = _run(_parsed_document(section_count=12), generator, tmp_path, settings)

    assert profile.coverage.status == "complete"
    assert profile.coverage.summarized_section_count == 12
    assert any(
        request.response_format["json_schema"]["name"] == "semantic_document_rollup_v1"
        for request in generator.requests
    )
    budgets = {
        request.response_format["json_schema"]["name"]: request.max_output_tokens
        for request in generator.requests
        if request.response_format["json_schema"]["name"]
        != "semantic_document_rollup_v1"
    }
    assert budgets == {
        "semantic_section_enrichment_v1": 100,
        "semantic_document_enrichment_v2": 300,
    }
    assert {
        request.max_output_tokens
        for request in generator.requests
        if request.response_format["json_schema"]["name"]
        == "semantic_document_rollup_v1"
    } == {200}
    assert len(generator.requests) <= settings.max_provider_calls_per_document


def test_enrichment_uses_independent_stage_output_reservations(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    settings = _settings(
        model_context_tokens=1800,
        section_output_tokens=111,
        rollup_output_tokens=222,
        document_output_tokens=333,
        context_safety_margin_tokens=80,
        max_section_input_tokens=100,
        max_provider_calls_per_document=64,
    )
    generator = _MockGenerator(long_section_description=True)

    profile = _run(_parsed_document(section_count=12), generator, tmp_path, settings)

    assert profile.coverage.status == "complete"
    observed = {}
    for request in generator.requests:
        name = request.response_format["json_schema"]["name"]
        observed.setdefault(name, set()).add(request.max_output_tokens)
    assert observed["semantic_section_enrichment_v1"] == {111}
    assert observed["semantic_document_rollup_v1"] == {222}
    assert observed["semantic_document_enrichment_v2"] == {333}


def test_legacy_shared_output_reservation_migrates_to_each_stage():
    settings = SemanticEnrichmentSettings(reserved_output_tokens=777)

    assert settings.section_output_tokens == 777
    assert settings.rollup_output_tokens == 777
    assert settings.document_output_tokens == 777


def test_stage_output_reservations_change_enrichment_identity():
    baseline = _settings()
    changed = _settings(document_output_tokens=2048)

    assert semantic_enrichment_config_hash(baseline) != semantic_enrichment_config_hash(
        changed
    )


def test_structured_enrichment_result_with_length_finish_is_rejected(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _LengthFinishedGenerator(_MockGenerator):
        def generate(self, request):
            response = super().generate(request)
            return GeneratorResponse(
                content=response.content,
                usage=response.usage,
                finish_reason="length",
            )

    generator = _LengthFinishedGenerator()
    profile = _run(_parsed_document(), generator, tmp_path)

    store_root = tmp_path / "processed" / "semantic-enrichment-cache"
    attempts = list(store_root.rglob("attempts/*.json"))
    assert len(generator.requests) == 2
    assert len(attempts) == 2
    assert all(
        json.loads(path.read_text())["status"] == "truncated_output"
        for path in attempts
    )
    assert profile.coverage.status == "partial"
    assert profile.fields["sections"].value[0]["summary_status"] == "incomplete"
    assert (
        "provider reported finish_reason=length"
        in generator.requests[1].messages[-1].content
    )
    job_states = list(store_root.rglob("job-state.json"))
    assert len(job_states) == 1
    assert json.loads(job_states[0].read_text())["status"] == "incomplete"
    assert list(store_root.glob("[0-9a-f]*.json")) == []


def test_nested_semantic_fields_enforce_required_properties_and_extra_forbid():
    from pydantic import ValidationError

    from offline_rag.ingestion.semantic_enrichment import _SectionOutput

    valid = {
        "section_description": "A source-supported section summary.",
        "keywords": [],
        "concepts": [],
        "acronyms": [],
        "mnemonics": [],
        "named_entities": [],
        "alternative_terminology": [],
    }
    invalid_values = []
    missing_acronym_property = {
        **valid,
        "acronyms": [{"spelling": "NMR", "expansion": None}],
    }
    invalid_values.append(missing_acronym_property)
    extra_mnemonic_property = {
        **valid,
        "mnemonics": [
            {
                "spelling": "SNR",
                "measurement_or_definition": None,
                "unit": None,
                "equipment_context": None,
                "alternative_terms": [],
                "unsupported": "value",
            }
        ],
    }
    invalid_values.append(extra_mnemonic_property)
    missing_alternative_relation = {
        **valid,
        "alternative_terminology": [
            {"term": "saline fluid", "alternative": "saline mud"}
        ],
    }
    invalid_values.append(missing_alternative_relation)

    for value in invalid_values:
        with pytest.raises(ValidationError):
            _SectionOutput.model_validate(value)


def test_schema_invalid_response_gets_one_corrective_retry_and_is_checkpointed(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _InvalidOnceGenerator(_MockGenerator):
        def generate(self, request):
            if not self.requests:
                self.requests.append(request)
                invalid = {
                    "section_description": "An invalid first section response.",
                    "keywords": [],
                    "acronyms": [],
                    "mnemonics": [],
                    "named_entities": [],
                    "alternative_terminology": [],
                    "unexpected": True,
                }
                return GeneratorResponse(content=json.dumps(invalid))
            return super().generate(request)

    generator = _InvalidOnceGenerator()
    profile = _run(_parsed_document(), generator, tmp_path)

    assert profile.coverage.status == "complete"
    assert profile.coverage.provider_call_count == 3
    assert len(generator.requests) == 3
    first, correction, _document = generator.requests
    assert first.messages[:2] == correction.messages[:2]
    assert len(correction.messages) == 3
    assert '"code":"missing"' in correction.messages[-1].content
    assert "unexpected" in correction.messages[-1].content
    assert "An invalid first section response" not in correction.messages[-1].content
    attempt_files = list(
        (tmp_path / "processed" / "semantic-enrichment-cache").rglob("attempts/*.json")
    )
    assert [json.loads(path.read_text())["status"] for path in attempt_files] == [
        "schema_invalid",
        "validated",
        "validated",
    ]


def test_missing_section_field_is_extracted_once_and_provenance_is_checkpointed(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter
    from offline_rag.ingestion.semantic_enrichment import (
        _SectionOutput,
        _validate_checkpoint_output,
    )

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _MissingConceptsGenerator(_MockGenerator):
        def generate(self, request):
            schema_name = request.response_format["json_schema"]["name"]
            if schema_name == "semantic_section_enrichment_v1":
                response = super().generate(request)
                payload = json.loads(response.content)
                payload.pop("concepts")
                return GeneratorResponse(
                    content=json.dumps(payload),
                    usage=response.usage,
                    finish_reason=response.finish_reason,
                )
            if schema_name == "semantic_section_missing_fields_v1":
                self.requests.append(request)
                assert request.response_format["json_schema"]["schema"]["required"] == [
                    "concepts"
                ]
                assert "MReX saline NMR measurements" in request.messages[1].content
                assert request.metadata["stage"] == "section_field_recovery"
                return GeneratorResponse(
                    content=json.dumps({"concepts": ["NMR measurement"]}),
                    usage={"prompt_tokens": 13, "completion_tokens": 4},
                )
            return super().generate(request)

    generator = _MissingConceptsGenerator()
    profile = _run(_parsed_document(), generator, tmp_path)

    assert profile.coverage.status == "complete"
    assert profile.fields["key_concepts"].value == [
        "NMR measurement",
        "signal quality",
    ]
    assert len(generator.requests) == 4
    attempt_root = next(
        (tmp_path / "processed" / "semantic-enrichment-cache").rglob("attempts")
    )
    attempts = [
        json.loads(path.read_text()) for path in sorted(attempt_root.glob("*.json"))
    ]
    assert [item["status"] for item in attempts] == [
        "schema_invalid",
        "schema_invalid",
        "field_recovery_validated",
        "validated",
    ]
    recovery = attempts[2]["field_recovery"]
    assert recovery["required_fields"] == ["concepts"]
    assert recovery["field_provenance"][0]["field"] == "concepts"
    assert recovery["field_provenance"][0]["source_block_ids"] == ["body-0"]
    assert recovery["merged_canonical_validation"] is True
    assert recovery["prompt_contract"] == (
        "semantic-section-missing-field-recovery-prompt-v1"
    )

    cache_entry = next(
        (
            path
            for path in (tmp_path / "processed" / "semantic-enrichment-cache").rglob(
                "*.json"
            )
            if "attempts" not in path.parts
            and path.name != "job-state.json"
            and "_semantic_enrichment_field_recovery"
            in json.loads(path.read_text()).get("usage", {})
        ),
        None,
    )
    assert cache_entry is not None
    cached = json.loads(cache_entry.read_text())
    _validate_checkpoint_output(
        cached["payload"], cached["usage"], output_model=_SectionOutput
    )
    before = cache_entry.read_bytes()
    no_call = _MockGenerator()
    resumed = _run(_parsed_document(), no_call, tmp_path)
    assert resumed.profile_id == profile.profile_id
    assert no_call.requests == []
    assert cache_entry.read_bytes() == before


def test_invalid_field_recovery_marks_section_and_continues_other_sections(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _FailFirstSectionFieldRecovery(_MockGenerator):
        def generate(self, request):
            schema_name = request.response_format["json_schema"]["name"]
            if schema_name == "semantic_section_enrichment_v1":
                response = super().generate(request)
                if "Section 0" in request.messages[1].content:
                    payload = json.loads(response.content)
                    payload.pop("concepts")
                    return GeneratorResponse(content=json.dumps(payload))
                return response
            if schema_name == "semantic_section_missing_fields_v1":
                self.requests.append(request)
                return GeneratorResponse(
                    content=json.dumps(
                        {"concepts": ["NMR measurement"], "unrequested": "reject"}
                    )
                )
            raise AssertionError(
                "document aggregation must not use incomplete sections"
            )

    generator = _FailFirstSectionFieldRecovery()
    profile = _run(_parsed_document(section_count=2), generator, tmp_path)

    assert profile.coverage.status == "partial"
    assert profile.coverage.summarized_section_count == 1
    assert profile.coverage.omitted_section_count == 1
    rows = profile.fields["sections"].value
    assert rows[0]["summary_status"] == "incomplete"
    assert rows[0]["failed_call_count"] == 1
    assert rows[0]["failure_codes"]
    assert rows[1]["summary_status"] == "derived"
    assert profile.fields["executive_summary"].status == "unavailable"
    assert len(generator.requests) == 4
    attempt_root = next(
        (tmp_path / "processed" / "semantic-enrichment-cache").rglob("attempts")
    )
    attempts = [
        json.loads(path.read_text()) for path in sorted(attempt_root.glob("*.json"))
    ]
    assert [item["status"] for item in attempts] == [
        "schema_invalid",
        "schema_invalid",
        "schema_invalid",
        "validated",
    ]
    job_state = json.loads(
        next(
            (tmp_path / "processed" / "semantic-enrichment-cache").rglob(
                "job-state.json"
            )
        ).read_text()
    )
    assert job_state["status"] == "incomplete"
    assert job_state["failure_reason"] == "section_validation_incomplete"

    resumed = _FailFirstSectionFieldRecovery()
    resumed_profile = _run(_parsed_document(section_count=2), resumed, tmp_path)
    assert resumed_profile.coverage.status == "partial"
    assert all(
        request.response_format["json_schema"]["name"]
        != "semantic_section_missing_fields_v1"
        for request in resumed.requests
    )
    assert len(resumed.requests) == 2


def test_missing_field_recovery_respects_cumulative_provider_call_budget(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter
    from offline_rag.ingestion.semantic_enrichment import (
        SemanticEnrichmentCallBudgetExceeded,
    )

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _MissingConceptsGenerator(_MockGenerator):
        def generate(self, request):
            if request.response_format["json_schema"]["name"] == (
                "semantic_section_enrichment_v1"
            ):
                response = super().generate(request)
                payload = json.loads(response.content)
                payload.pop("concepts")
                return GeneratorResponse(content=json.dumps(payload))
            raise AssertionError("field recovery must be charged before provider call")

    generator = _MissingConceptsGenerator()
    with pytest.raises(SemanticEnrichmentCallBudgetExceeded):
        _run(
            _parsed_document(),
            generator,
            tmp_path,
            _settings(max_provider_calls_per_document=2),
        )
    assert len(generator.requests) == 2
    attempts = sorted(
        (tmp_path / "processed" / "semantic-enrichment-cache").rglob("attempts/*.json")
    )
    assert len(attempts) == 2
    assert all(
        json.loads(path.read_text())["status"] == "schema_invalid" for path in attempts
    )


def test_failed_corrective_attempt_keeps_prior_checkpoint_and_resumes(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _FailAfterFirstSection(_MockGenerator):
        def generate(self, request):
            if not self.requests:
                return super().generate(request)
            self.requests.append(request)
            invalid = {
                "section_description": "Invalid response.",
                "keywords": [],
                "concepts": [],
                "acronyms": [],
                "mnemonics": [],
                "named_entities": [],
                "alternative_terminology": [],
                "extra": True,
            }
            return GeneratorResponse(content=json.dumps(invalid))

    failed = _FailAfterFirstSection()
    parsed = _parsed_document(section_count=2)
    partial = _run(parsed, failed, tmp_path)
    assert partial.coverage.status == "partial"
    assert partial.fields["sections"].value[1]["summary_status"] == "incomplete"

    cache_root = tmp_path / "processed" / "semantic-enrichment-cache"
    cached_outputs = [
        path
        for path in cache_root.rglob("*.json")
        if "attempts" not in path.parts and path.name != "job-state.json"
    ]
    assert len(cached_outputs) == 1
    job_state_path = next(cache_root.rglob("job-state.json"))
    job_state = json.loads(job_state_path.read_text())
    assert job_state["status"] == "incomplete"
    assert job_state["section_index"] == 1
    assert job_state["completed_checkpoint_count"] == 1
    assert job_state["provider_attempt_count"] == 3
    assert job_state["failure_reason"] == "section_validation_incomplete"

    resumed = _MockGenerator()
    profile = _run(parsed, resumed, tmp_path)
    assert profile.coverage.status == "complete"
    assert profile.coverage.provider_call_count == 5
    assert len(resumed.requests) == 2


def test_call_budget_counts_both_invalid_attempts_and_stops(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter
    from offline_rag.ingestion.semantic_enrichment import (
        SemanticEnrichmentCallBudgetExceeded,
    )

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _InvalidGenerator(_MockGenerator):
        def generate(self, request):
            self.requests.append(request)
            return GeneratorResponse(
                content=json.dumps({"section_description": "missing required fields"})
            )

    generator = _InvalidGenerator()
    with pytest.raises(SemanticEnrichmentCallBudgetExceeded):
        _run(
            _parsed_document(),
            generator,
            tmp_path,
            _settings(max_provider_calls_per_document=2),
        )
    assert len(generator.requests) == 2
    cache_root = tmp_path / "processed" / "semantic-enrichment-cache"
    attempts = sorted(cache_root.rglob("attempts/*.json"))
    assert len(attempts) == 2
    assert all(
        json.loads(path.read_text())["status"] == "schema_invalid" for path in attempts
    )
    job_state = json.loads(next(cache_root.rglob("job-state.json")).read_text())
    assert job_state["failure_reason"] == "provider_call_budget_exhausted"


def test_provider_transport_failure_is_recorded_without_retry(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _ProviderFailureGenerator(_MockGenerator):
        def generate(self, request):
            self.requests.append(request)
            raise TimeoutError("provider timed out")

    generator = _ProviderFailureGenerator()
    with pytest.raises(TimeoutError, match="provider timed out"):
        _run(_parsed_document(), generator, tmp_path)

    assert len(generator.requests) == 1
    cache_root = tmp_path / "processed" / "semantic-enrichment-cache"
    attempt = next(cache_root.rglob("attempts/*.json"))
    record = json.loads(attempt.read_text())
    assert record["status"] == "provider_failure"
    assert record["validation_errors"][0]["code"] == "TimeoutError"
    job_state = json.loads(next(cache_root.rglob("job-state.json")).read_text())
    assert job_state["status"] == "incomplete"
    assert job_state["failure_reason"] == "provider_failure"


def test_structured_output_provider_rejection_is_section_local(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _StructuredOutputRejected(RuntimeError):
        failure_reason = "provider_error"
        http_status = 502
        provider_error_type = "structured_output_failed"
        provider_error_code = "structured_output_failed"

    class _FirstSectionRejectedGenerator(_MockGenerator):
        def generate(self, request):
            name = request.response_format["json_schema"]["name"]
            if name == "semantic_section_enrichment_v1" and not any(
                item.response_format["json_schema"]["name"]
                == "semantic_section_enrichment_v1"
                for item in self.requests
            ):
                self.requests.append(request)
                raise _StructuredOutputRejected("HTTP 502")
            return super().generate(request)

    generator = _FirstSectionRejectedGenerator()
    profile = _run(_parsed_document(section_count=2), generator, tmp_path)

    section_rows = profile.fields["sections"].value
    assert profile.coverage.status == "partial"
    assert section_rows[0]["summary_status"] == "incomplete"
    assert section_rows[0]["failure_codes"][0]["code"] == (
        "provider_structured_output_rejected"
    )
    assert section_rows[1]["summary_status"] == "derived"
    assert len(generator.requests) == 2
    attempt_records = sorted(
        (tmp_path / "processed" / "semantic-enrichment-cache").rglob("attempts/*.json")
    )
    first_attempt = json.loads(attempt_records[0].read_text())
    assert first_attempt["status"] == "structured_output_rejected"
    assert first_attempt["provider_error"] == {
        "failure_reason": "provider_error",
        "http_status": 502,
        "provider_error_type": "structured_output_failed",
        "provider_error_code": "structured_output_failed",
    }


def test_preexisting_structured_rejection_is_preserved_without_replay(
    tmp_path, monkeypatch
):
    import hashlib

    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _StructuredOutputRejected(RuntimeError):
        failure_reason = "provider_error"
        http_status = 502
        provider_error_type = "structured_output_failed"
        provider_error_code = "structured_output_failed"

    class _FirstSectionRejectedGenerator(_MockGenerator):
        def generate(self, request):
            name = request.response_format["json_schema"]["name"]
            section_requests = [
                item
                for item in self.requests
                if item.response_format["json_schema"]["name"]
                == "semantic_section_enrichment_v1"
            ]
            if name == "semantic_section_enrichment_v1" and len(section_requests) == 0:
                self.requests.append(request)
                raise _StructuredOutputRejected("HTTP 502")
            return super().generate(request)

    parsed = _parsed_document(section_count=2)
    first_generator = _FirstSectionRejectedGenerator()
    first_profile = _run(parsed, first_generator, tmp_path)
    assert first_profile.fields["sections"].value[0]["summary_status"] == "incomplete"

    attempt_path = next(
        (tmp_path / "processed" / "semantic-enrichment-cache").rglob(
            "attempts/0001.json"
        )
    )
    attempt = json.loads(attempt_path.read_text())
    evidence_hash = hashlib.sha256(b"validated private provider record").hexdigest()
    terminal_failure = {
        "attempt_sequence": 1,
        "section_index": 0,
        "provider_http_status": 502,
        "provider_error_type": "structured_output_failed",
        "provider_error_code": "structured_output_failed",
        "provider_evidence_sha256": evidence_hash,
    }
    resumed_generator = _MockGenerator()
    resumed_profile = _run(
        parsed,
        resumed_generator,
        tmp_path,
        preexisting_section_failures={attempt["call_key"]: terminal_failure},
    )

    assert resumed_generator.requests == []
    assert resumed_profile.coverage.status == "partial"
    assert resumed_profile.fields["sections"].value[0]["summary_status"] == "incomplete"
    assert resumed_profile.fields["sections"].value[1]["summary_status"] == "derived"


def test_stage_prompts_and_validation_contracts_have_separate_identities():
    from offline_rag.ingestion.semantic_enrichment import (
        _STAGE_PROMPTS,
        _stage_prompt_sha256,
    )

    assert len({contract for contract, _ in _STAGE_PROMPTS.values()}) == 3
    hashes = _stage_prompt_sha256()
    assert len(set(hashes.values())) == 3
    assert "executive summary" not in _STAGE_PROMPTS["section"][1].lower()
    assert "empty array" in _STAGE_PROMPTS["section"][1].lower()
    assert "2,400 characters" in _STAGE_PROMPTS["rollup"][1]
    assert "14,000 characters" in _STAGE_PROMPTS["document"][1]


def test_call_budget_records_partial_coverage_and_preserves_section_fields(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    generator = _MockGenerator()
    settings = _settings(max_provider_calls_per_document=2)

    profile = _run(_parsed_document(section_count=3), generator, tmp_path, settings)

    assert len(generator.requests) == 1
    assert profile.coverage.status == "partial"
    assert profile.coverage.omitted_section_count == 2
    assert profile.fields["sections"].value[0]["summary_status"] == "derived"
    assert profile.fields["sections"].value[1]["summary_status"] == "not_attempted"
    assert profile.fields["keywords"].value == ["saline fluid"]
    assert profile.fields["technical_mnemonics"].value[0]["spelling"] == "SNR"


def test_partial_fragment_does_not_claim_full_block_coverage(tmp_path, monkeypatch):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    parsed = _parsed_document()
    long_block = parsed.blocks[-1].model_copy(
        update={
            "text": " ".join(
                f"technical paragraph token {index}" for index in range(40)
            )
        }
    )
    parsed = parsed.model_copy(update={"blocks": [parsed.blocks[0], long_block]})
    settings = _settings(
        max_section_input_tokens=20,
        max_provider_calls_per_document=2,
    )

    profile = _run(parsed, _MockGenerator(), tmp_path, settings)

    assert profile.coverage.status == "partial"
    assert profile.coverage.covered_source_block_count == 0
    assert profile.coverage.omitted_source_block_count == 2
    assert profile.coverage.partially_summarized_section_count == 1
    assert profile.coverage.summarized_section_count == 0
    assert profile.coverage.omitted_section_count == 0
    assert profile.fields["sections"].value[0]["summary_status"] == "partial"
    assert profile.fields["sections"].value[0]["summary_source_block_ids"] == ["body-0"]


def test_enrichment_identity_tracks_model_context_and_preserves_profile_v1_identity():
    from offline_rag.ingestion.semantic_catalog import (
        _stored_profile_id,
        build_semantic_source_profile,
    )

    left = _settings()
    right = _settings(model_context_tokens=8192)
    assert semantic_enrichment_config_hash(left) != semantic_enrichment_config_hash(
        right
    )

    profile = build_semantic_source_profile(_parsed_document())
    copied = profile.model_copy(
        update={"model_identity": "not-part-of-v1", "model_config_hash": "changed"}
    )
    assert _stored_profile_id(copied) == profile.profile_id


def test_provider_settings_enforce_explicit_enrichment_network_policy():
    from offline_rag.config.models import AppSettings
    from offline_rag.ingestion.semantic_enrichment import (
        semantic_enrichment_provider_settings,
    )

    local = AppSettings(
        semantic_enrichment=_settings(
            base_url="http://127.0.0.1:11434/v1",
            approved_endpoints=["http://127.0.0.1:11434/v1"],
        )
    )
    local_provider_settings = semantic_enrichment_provider_settings(local)
    assert local_provider_settings.project.strict_offline is True
    assert (
        local_provider_settings.generation.base_url
        == local.semantic_enrichment.base_url
    )

    private = AppSettings(
        semantic_enrichment=_settings(
            base_url="http://192.168.2.140:8080/v1",
            approved_endpoints=["http://192.168.2.140:8080/v1"],
            network_policy="private_network",
        )
    )
    private_provider_settings = semantic_enrichment_provider_settings(private)
    assert private_provider_settings.project.strict_offline is True

    public = AppSettings(
        semantic_enrichment=_settings(
            base_url="https://example.invalid/v1",
            approved_endpoints=["https://example.invalid/v1"],
            network_policy="private_network",
        )
    )
    with pytest.raises(ValueError, match="endpoint rejected"):
        semantic_enrichment_provider_settings(public)


def test_keyword_overflow_is_normalized_and_overflow_is_preserved_privately(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter
    from offline_rag.ingestion.semantic_enrichment import (
        SEMANTIC_ENRICHMENT_NORMALIZATION_POLICY,
        semantic_enrichment_normalization_identity,
    )

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _OverflowKeywordsGenerator(_MockGenerator):
        def generate(self, request):
            response = super().generate(request)
            if request.response_format["json_schema"]["name"] != (
                "semantic_section_enrichment_v1"
            ):
                return response
            payload = json.loads(response.content)
            payload["keywords"] = [
                *(f"technical-term-{index}" for index in range(26)),
                "technical-term-0",
            ]
            return GeneratorResponse(
                content=json.dumps(payload),
                usage=response.usage,
                finish_reason=response.finish_reason,
            )

    generator = _OverflowKeywordsGenerator()
    profile = _run(_parsed_document(), generator, tmp_path)
    cache_root = tmp_path / "processed" / "semantic-enrichment-cache"
    attempt_paths = sorted(cache_root.rglob("attempts/*.json"))
    section_attempt = json.loads(attempt_paths[0].read_text())

    assert profile.coverage.status == "complete"
    assert len(generator.requests) == 2  # One section and document aggregation.
    assert section_attempt["status"] == "normalized"
    assert section_attempt["raw_schema_conformance"] is False
    assert section_attempt["normalized_acceptance"] is True
    assert section_attempt["normalization"]["policy"] == (
        SEMANTIC_ENRICHMENT_NORMALIZATION_POLICY
    )
    assert section_attempt["normalization"]["retained_items"] == [
        f"technical-term-{index}" for index in range(24)
    ]
    assert section_attempt["normalization"]["overflow_terms"] == [
        "technical-term-24",
        "technical-term-25",
    ]
    assert section_attempt["normalization"]["removed_exact_duplicates"] == [
        "technical-term-0"
    ]
    assert profile.fields["keywords"].value[:24] == [
        f"technical-term-{index}" for index in range(24)
    ]

    cache_entries = [
        json.loads(path.read_text())
        for path in cache_root.rglob("*.json")
        if "attempts" not in path.parts and path.name != "job-state.json"
    ]
    normalized_entry = next(
        entry
        for entry in cache_entries
        if entry["usage"]
        .get("_semantic_enrichment_normalization", {})
        .get("normalized_acceptance")
    )
    assert (
        normalized_entry["usage"]["_semantic_enrichment_normalization"]
        == (section_attempt["normalization"])
    )
    assert (
        section_attempt["normalization"]["sha256"]
        == (semantic_enrichment_normalization_identity()["sha256"])
    )


@pytest.mark.parametrize(
    ("invalid_keyword", "extra_field"),
    [(17, False), ("term-24", True)],
)
def test_keyword_normalization_rejects_malformed_or_unrelated_schema_errors(
    tmp_path, monkeypatch, invalid_keyword, extra_field
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )

    class _InvalidKeywordGenerator(_MockGenerator):
        def generate(self, request):
            response = super().generate(request)
            if request.response_format["json_schema"]["name"] != (
                "semantic_section_enrichment_v1"
            ):
                return response
            payload = json.loads(response.content)
            keywords = [f"term-{index}" for index in range(25)]
            keywords[-1] = invalid_keyword
            payload["keywords"] = keywords
            if extra_field:
                payload["mnemonics"] = [
                    {
                        "spelling": "NMR",
                        "measurement_or_definition": None,
                        "unit": None,
                        "equipment_context": None,
                        "alternative_terms": [],
                        "unapproved": "must remain invalid",
                    }
                ]
            return GeneratorResponse(
                content=json.dumps(payload),
                usage=response.usage,
                finish_reason=response.finish_reason,
            )

    generator = _InvalidKeywordGenerator()
    profile = _run(_parsed_document(), generator, tmp_path)
    assert profile.coverage.status == "partial"

    assert len(generator.requests) == 2
    cache_root = tmp_path / "processed" / "semantic-enrichment-cache"
    attempts = sorted(cache_root.rglob("attempts/*.json"))
    assert len(attempts) == 2
    records = [json.loads(path.read_text()) for path in attempts]
    assert all(record["status"] == "schema_invalid" for record in records)
    assert all(record["normalized_acceptance"] is False for record in records)
    assert all("normalization" not in record for record in records)
    if extra_field:
        assert any(
            issue["code"] == "extra_forbidden"
            for issue in records[0]["validation_errors"]
        )
    else:
        assert any(
            issue["code"] in {"string_type", "too_long"}
            for issue in records[0]["validation_errors"]
        )


def test_unchanged_raw_checkpoints_remain_compatible_without_identity_rewrite(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import TiktokenTokenCounter
    from offline_rag.ingestion.semantic_enrichment import _canonical

    monkeypatch.setattr(
        TiktokenTokenCounter, "count", lambda _self, text: len(text.split())
    )
    parsed = _parsed_document()
    original = _run(parsed, _MockGenerator(), tmp_path)
    cache_root = tmp_path / "processed" / "semantic-enrichment-cache"
    checkpoint_paths = [
        path
        for path in cache_root.rglob("*.json")
        if "attempts" not in path.parts and path.name != "job-state.json"
    ]
    before = {path: path.read_bytes() for path in checkpoint_paths}

    # Simulate a checkpoint produced before the separately versioned
    # normalization policy existed. Keep its original key, scope, payload and
    # checksum consistent; the strict current schema is revalidated on reuse.
    for path in checkpoint_paths:
        entry = json.loads(path.read_text())
        entry["usage"].pop("_semantic_enrichment_normalization", None)
        entry["sha256"] = (
            __import__("hashlib")
            .sha256(_canonical({"payload": entry["payload"], "usage": entry["usage"]}))
            .hexdigest()
        )
        path.write_text(json.dumps(entry, sort_keys=True, separators=(",", ":")))
    legacy_bytes = {path: path.read_bytes() for path in checkpoint_paths}

    class _NoCallGenerator(_MockGenerator):
        def generate(self, request):
            raise AssertionError("compatible validated checkpoint must be reused")

    resumed = _run(parsed, _NoCallGenerator(), tmp_path)
    assert resumed.profile_id == original.profile_id
    assert {path: path.read_bytes() for path in checkpoint_paths} == legacy_bytes
    assert all(before[path] != legacy_bytes[path] for path in checkpoint_paths)


def test_normalized_checkpoint_rejects_a_different_policy_identity():
    from offline_rag.ingestion.semantic_enrichment import (
        _SectionOutput,
        _validate_checkpoint_output,
    )

    payload = {
        "section_description": "A source-supported section summary.",
        "keywords": [],
        "concepts": [],
        "acronyms": [],
        "mnemonics": [],
        "named_entities": [],
        "alternative_terminology": [],
    }
    usage = {
        "_semantic_enrichment_normalization": {
            "policy": "keyword-overflow-normalization-v0",
            "sha256": "0" * 64,
            "raw_schema_conformance": False,
            "normalized_acceptance": True,
            "field": "keywords",
            "overflow_terms": ["overflow-term"],
        }
    }

    with pytest.raises(ValueError, match="normalization policy mismatch"):
        _validate_checkpoint_output(payload, usage, output_model=_SectionOutput)


def test_ingestion_keeps_source_usable_when_enrichment_provider_fails(
    tmp_path, monkeypatch
):
    from offline_rag.chunking.tokenize import FakeTokenCounter
    from offline_rag.config.models import AppSettings, PathSettings
    from offline_rag.domain.ingestion import IngestionStatus
    from offline_rag.ingestion.pipeline import run_ingestion

    monkeypatch.setattr(
        "offline_rag.ingestion.semantic_enrichment.TiktokenTokenCounter",
        lambda **_kwargs: FakeTokenCounter(),
    )

    source = tmp_path / "mrex.txt"
    source.write_text("MReX measurements use NMR in saline fluids.", encoding="utf-8")
    paths = PathSettings(
        processed=tmp_path / "processed",
        manifests=tmp_path / "manifests",
        corpora=tmp_path / "corpora",
        tokenizer_artifacts=tmp_path / "tokenizers",
    )
    settings = AppSettings(paths=paths, semantic_enrichment=_settings())

    class _UnavailableGenerator:
        def generate(self, request):
            raise RuntimeError("controlled provider outage")

        def probe(self):
            raise AssertionError("ingestion must not probe enrichment provider")

    report = run_ingestion(
        settings=settings,
        inputs=[source],
        corpus_name="ssc-semantic-test",
        semantic_enrichment_generator=_UnavailableGenerator(),
    )

    assert report.status is IngestionStatus.SUCCESS
    assert len(report.files) == 1
    assert report.files[0].metadata["semantic_profile_status"] == "deterministic_only"
    assert report.files[0].metadata["semantic_profile_failure_class"] == "RuntimeError"
    assert report.files[0].parsed_artifact_id is not None

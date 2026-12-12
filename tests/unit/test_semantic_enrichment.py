import json
from datetime import UTC, datetime

import pytest

from offline_rag.config.models import SemanticEnrichmentSettings
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.generation.protocol import GeneratorResponse
from offline_rag.ingestion.semantic_enrichment import (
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


def _run(parsed, generator, tmp_path, settings=None):
    return enrich_semantic_source_profile(
        parsed,
        generator=generator,
        settings=settings or _settings(),
        model_config_hash="modelcfg_" + "e" * 64,
        tokenizer_artifacts=tmp_path / "tokenizers",
        checkpoint_root=tmp_path / "processed",
    )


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
        model_context_tokens=1000,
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
    from offline_rag.ingestion.semantic_enrichment import (
        SemanticEnrichmentOutputTruncatedError,
    )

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

    with pytest.raises(
        SemanticEnrichmentOutputTruncatedError, match="output-token limit"
    ):
        _run(_parsed_document(), _LengthFinishedGenerator(), tmp_path)

    checkpoint_files = list((tmp_path / "processed").rglob("*.json"))
    assert checkpoint_files == []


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
    assert profile.fields["sections"].value[1]["summary_status"] == "unavailable"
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

from __future__ import annotations

from types import SimpleNamespace

from offline_rag.evaluation.ssc_passage_enrichment import (
    PASSAGE_ENRICHMENT_CONTRACT,
    bind_section_descriptions,
    metadata_fits_without_displacing_passage,
    render_enriched_passage,
)


def _chunk(**updates):
    values = {
        "document_id": "doc-a",
        "section_path": ["Chapter 1", "Section 1.1"],
        "page_start": 10,
        "page_end": 11,
        "source_block_ids": ["block-a", "block-b"],
        "text": "Original passage.",
    }
    values.update(updates)
    return SimpleNamespace(**values)


def _profile(**section_updates):
    section = {
        "section_index": 0,
        "heading_path": ["Chapter 1", "Section 1.1"],
        "page_start": 10,
        "page_end": 11,
        "source_block_ids": ["block-a", "block-b"],
        "summary_source_block_ids": ["block-a"],
        "summary_status": "derived",
        "summary": "A grounded section description.",
    }
    section.update(section_updates)
    return {
        "document_id": "doc-a",
        "fields": {"sections": {"status": "derived", "value": [section]}},
    }


def test_binds_description_only_with_exact_structural_provenance() -> None:
    bound = bind_section_descriptions(chunk=_chunk(), profile=_profile())

    assert len(bound) == 1
    assert bound[0].section_index == 0
    assert bound[0].matched_source_block_ids == ("block-a", "block-b")
    assert bound[0].summary_source_block_ids == ("block-a",)
    assert len(bound[0].identity) == 64


def test_rejects_mismatched_document_page_heading_or_block() -> None:
    cases = (
        (_chunk(document_id="doc-b"), _profile()),
        (_chunk(section_path=["Chapter 1", "Section 1.2"]), _profile()),
        (_chunk(page_start=20, page_end=21), _profile()),
        (_chunk(source_block_ids=["block-z"]), _profile()),
        (_chunk(), _profile(summary_source_block_ids=["outside"])),
        (_chunk(page_start=None), _profile()),
        (_chunk(), _profile(summary_status="incomplete")),
    )

    for chunk, profile in cases:
        assert bind_section_descriptions(chunk=chunk, profile=profile) == ()


def test_unqualified_or_malformed_section_field_fails_closed() -> None:
    profile = _profile()
    profile["fields"]["sections"]["status"] = "partial"
    assert bind_section_descriptions(chunk=_chunk(), profile=profile) == ()

    profile = _profile()
    profile["fields"]["sections"]["value"] = {"not": "a list"}
    assert bind_section_descriptions(chunk=_chunk(), profile=profile) == ()


def test_rendering_keeps_original_passage_byte_prefix() -> None:
    original = "Original passage.\nExact source bytes remain here."
    bound = bind_section_descriptions(chunk=_chunk(), profile=_profile())

    enriched = render_enriched_passage(original, bound)

    assert enriched.startswith(original)
    assert "Section headings: Chapter 1 > Section 1.1" in enriched
    assert "A grounded section description." in enriched
    assert render_enriched_passage(original, ()) == original
    assert PASSAGE_ENRICHMENT_CONTRACT == "section-description-heading-passage-v1"


def test_token_safety_requires_full_suffix_fit_and_exact_prefix() -> None:
    assert metadata_fits_without_displacing_passage(
        original_text="Original.",
        enriched_text="Original. Added.",
        original_token_count=2,
        enriched_token_count=3,
        max_sequence_tokens=3,
    )
    assert metadata_fits_without_displacing_passage(
        original_text="Original.",
        enriched_text="Original. Added.",
        original_token_count=2,
        enriched_token_count=3,
        max_sequence_tokens=4,
    )
    assert not metadata_fits_without_displacing_passage(
        original_text="Original.",
        enriched_text="Original. Added.",
        original_token_count=2,
        enriched_token_count=4,
        max_sequence_tokens=3,
    )
    assert not metadata_fits_without_displacing_passage(
        original_text="Original.",
        enriched_text="Altered. Added.",
        original_token_count=2,
        enriched_token_count=3,
        max_sequence_tokens=3,
    )
    assert not metadata_fits_without_displacing_passage(
        original_text="Original.",
        enriched_text="Original.",
        original_token_count=3,
        enriched_token_count=3,
        max_sequence_tokens=3,
    )

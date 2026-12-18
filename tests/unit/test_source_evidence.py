"""Tests for canonical deterministic source-evidence primitives."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from offline_rag.domain.blocks import ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.ingestion.source_evidence import (
    EvidenceLocatorV1,
    IdentifierKind,
    SourceIdentityV1,
    TermOccurrenceV1,
    source_identity_for_parsed,
)


def _parsed_document() -> ParsedDocument:
    return ParsedDocument(
        document=Document(
            document_id="doc_fixture",
            source_uri="fixture.pdf",
            content_hash="a" * 64,
            ingested_at=datetime(2026, 12, 18, tzinfo=UTC),
            parser_version="fixture-1",
        ),
        parser_name="docling",
        parser_version="fixture-1",
        parsed_artifact_id="parsed_fixture",
        parse_config_hash="parsecfg_fixture",
    )


def test_source_identity_is_bound_to_exact_parsed_artifact() -> None:
    parsed = _parsed_document()

    identity = source_identity_for_parsed(parsed, parsed_sha256="b" * 64)

    assert identity.model_dump(mode="json") == {
        "document_id": "doc_fixture",
        "source_sha256": "a" * 64,
        "parsed_artifact_id": "parsed_fixture",
        "parsed_sha256": "b" * 64,
        "parse_config_hash": "parsecfg_fixture",
        "parser_name": "docling",
        "parser_version": "fixture-1",
    }
    assert SourceIdentityV1.model_validate(identity.model_dump()) == identity


def test_evidence_locator_requires_a_complete_nonempty_span() -> None:
    locator = EvidenceLocatorV1(
        block_id="block_1",
        page_number=2,
        char_start=4,
        char_end=7,
    )
    assert locator.model_dump(mode="json") == {
        "block_id": "block_1",
        "page_number": 2,
        "char_start": 4,
        "char_end": 7,
    }

    with pytest.raises(ValidationError):
        EvidenceLocatorV1(
            block_id="block_1",
            page_number=2,
            char_start=4,
            char_end=None,
        )
    with pytest.raises(ValidationError):
        EvidenceLocatorV1(
            block_id="block_1",
            page_number=2,
            char_start=7,
            char_end=4,
        )


def test_term_occurrence_keeps_uninterpreted_source_candidate() -> None:
    occurrence = TermOccurrenceV1(
        occurrence_id="occurrence_1",
        observed_spelling="NMR",
        normalized_lookup_label="nmr",
        concept_id=None,
        sense_id=None,
        identifier_kind=IdentifierKind.UNCLASSIFIED_CANDIDATE,
        locator=EvidenceLocatorV1(
            block_id="block_1",
            page_number=2,
            char_start=4,
            char_end=7,
        ),
    )

    assert occurrence.identifier_kind is IdentifierKind.UNCLASSIFIED_CANDIDATE
    assert occurrence.concept_id is None
    assert occurrence.sense_id is None

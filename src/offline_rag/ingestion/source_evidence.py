"""Shared, deterministic identities and locators for source evidence."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, model_validator

from offline_rag.domain.blocks import ParsedDocument

NonEmptyStrictStr = Annotated[StrictStr, Field(min_length=1)]
Sha256 = Annotated[StrictStr, Field(pattern=r"^[a-f0-9]{64}$")]
PositiveStrictInt = Annotated[StrictInt, Field(ge=1)]
NonNegativeStrictInt = Annotated[StrictInt, Field(ge=0)]


class StrictModel(BaseModel):
    """Base for immutable, non-coercing source-evidence records."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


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
    def validate_span(self) -> Self:
        if (self.char_start is None) != (self.char_end is None):
            raise ValueError("char_start and char_end must be supplied together")
        if (
            self.char_start is not None
            and self.char_end is not None
            and self.char_end <= self.char_start
        ):
            raise ValueError("character span must be non-empty")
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


class TermOccurrenceV1(StrictModel):
    occurrence_id: NonEmptyStrictStr
    observed_spelling: NonEmptyStrictStr
    normalized_lookup_label: NonEmptyStrictStr
    concept_id: NonEmptyStrictStr | None
    sense_id: NonEmptyStrictStr | None
    identifier_kind: IdentifierKind
    locator: EvidenceLocatorV1


def source_identity_for_parsed(
    parsed: ParsedDocument, *, parsed_sha256: str
) -> SourceIdentityV1:
    """Bind source observations to the exact parsed-artifact bytes."""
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


__all__ = [
    "EvidenceLocatorV1",
    "IdentifierKind",
    "NonEmptyStrictStr",
    "NonNegativeStrictInt",
    "PositiveStrictInt",
    "Sha256",
    "SourceIdentityV1",
    "StrictModel",
    "TermOccurrenceV1",
    "source_identity_for_parsed",
]

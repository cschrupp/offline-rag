"""Versioned semantic profiles derived from immutable parsed source artifacts.

The first profile contract is deliberately provider-free. It records structural
facts that can be extracted without inference and marks semantic fields as
unavailable until an explicitly authorized enrichment provider is configured.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.ingestion.io import atomic_write_text

SEMANTIC_PROFILE_CONTRACT = "semantic-source-profile-v1"
SEMANTIC_ENRICHED_PROFILE_CONTRACT = "semantic-source-profile-enriched-v2"
SEMANTIC_CATALOG_CONTRACT = "semantic-source-catalog-v1"


class ProfileField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["explicit", "derived", "unknown", "unavailable"]
    value: object | None = None
    source_block_ids: list[str] = Field(default_factory=list)
    note: str | None = None


class SemanticProfileCoverage(BaseModel):
    """Bounded coverage and provider-token accounting for generated fields."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["complete", "partial", "failed"]
    source_block_count: int = Field(ge=0)
    covered_source_block_count: int = Field(ge=0)
    expected_section_count: int = Field(ge=0)
    summarized_section_count: int = Field(ge=0)
    partially_summarized_section_count: int = Field(default=0, ge=0)
    omitted_section_count: int = Field(ge=0)
    omitted_source_block_count: int = Field(default=0, ge=0)
    provider_call_count: int = Field(ge=0)
    estimated_input_tokens: int = Field(ge=0)
    reported_prompt_tokens: int | None = Field(default=None, ge=0)
    reported_completion_tokens: int | None = Field(default=None, ge=0)


class SemanticSourceProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[
        "semantic-source-profile-v1", "semantic-source-profile-v2"
    ] = SEMANTIC_PROFILE_CONTRACT
    profile_id: str
    document_id: str
    content_hash: str
    parsed_artifact_id: str
    parse_config_hash: str
    enrichment_contract: str = SEMANTIC_PROFILE_CONTRACT
    model_identity: str | None = None
    model_config_hash: str | None = None
    prompt_contract: str | None = None
    prompt_sha256: str | None = None
    coverage: SemanticProfileCoverage | None = None
    created_at: datetime
    fields: dict[str, ProfileField]


class SemanticCatalogSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    source_name: str
    content_hash: str
    parsed_artifact_id: str
    parse_config_hash: str
    profile_id: str | None = None
    profile_status: Literal["available", "missing", "invalid"]


class SemanticSourceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["semantic-source-catalog-v1"] = SEMANTIC_CATALOG_CONTRACT
    catalog_id: str
    workspace_id: str
    snapshot_id: str
    created_at: datetime
    sources: list[SemanticCatalogSource]


def _stored_profile_id(profile: SemanticSourceProfile) -> str:
    """Recompute profile identity so altered persisted fields fail closed."""
    identity = {
        "contract": profile.enrichment_contract,
        "document_id": profile.document_id,
        "content_hash": profile.content_hash,
        "parsed_artifact_id": profile.parsed_artifact_id,
        "parse_config_hash": profile.parse_config_hash,
        "fields": {
            name: field.model_dump(mode="json")
            for name, field in sorted(profile.fields.items())
        },
    }
    if profile.schema_version == "semantic-source-profile-v2":
        identity.update(
            {
                "schema_version": profile.schema_version,
                "model_identity": profile.model_identity,
                "model_config_hash": profile.model_config_hash,
                "prompt_contract": profile.prompt_contract,
                "prompt_sha256": profile.prompt_sha256,
                "coverage": (
                    None
                    if profile.coverage is None
                    else profile.coverage.model_dump(mode="json")
                ),
            }
        )
    digest = hashlib.sha256(
        json.dumps(
            identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    ).hexdigest()
    return f"semprof_{digest}"


def _block_ids(blocks: list[ContentBlock]) -> list[str]:
    return [block.id for block in blocks]


def _structural_sections(parsed: ParsedDocument) -> list[dict[str, object]]:
    sections: list[dict[str, object]] = []
    section_by_path: dict[tuple[str, ...], dict[str, object]] = {}
    for block in parsed.blocks:
        path = tuple(part.strip() for part in block.section_path if part.strip())
        if not path:
            continue
        section = section_by_path.get(path)
        if section is None:
            section = {
                "heading_path": list(path),
                "source_block_ids": [],
                "page_start": block.page_number,
                "page_end": block.page_number,
                "summary": None,
                "summary_status": "unavailable",
            }
            section_by_path[path] = section
            sections.append(section)
        block_ids = section["source_block_ids"]
        assert isinstance(block_ids, list)
        block_ids.append(block.id)
        if block.page_number is not None:
            if section["page_start"] is None:
                section["page_start"] = block.page_number
            section["page_end"] = block.page_number
    return sections


def _explicit_structures(parsed: ParsedDocument) -> tuple[ProfileField, ProfileField]:
    toc_blocks: list[ContentBlock] = []
    index_blocks: list[ContentBlock] = []
    for block in parsed.blocks:
        if block.content_type is not ContentType.HEADING:
            continue
        title = block.text.strip().casefold()
        if title in {"contents", "table of contents", "contents and index"}:
            toc_blocks.append(block)
        if title in {"index", "subject index", "back-of-book index"}:
            index_blocks.append(block)

    def structure_field(matches: list[object], kind: str) -> ProfileField:
        if not matches:
            return ProfileField(
                status="unknown", value=[], note=f"no explicit {kind} heading found"
            )
        first_order = matches[0].order
        after = [b for b in parsed.blocks if b.order > first_order]
        entries: list[dict[str, object]] = []
        for block in after:
            if block.content_type is ContentType.HEADING:
                break
            text = block.text.strip()
            if text:
                entries.append(
                    {
                        "text": text,
                        "page": block.page_number,
                        "source_block_id": block.id,
                    }
                )
        return ProfileField(
            status="explicit" if entries else "unknown",
            value=entries,
            source_block_ids=[matches[0].id]
            + [entry["source_block_id"] for entry in entries],
            note=(
                "literal blocks after the explicit heading up to the next heading; "
                "parser structure may make this list partial"
                if entries
                else f"{kind} heading found without extractable entries"
            ),
        )

    return structure_field(toc_blocks, "table of contents"), structure_field(
        index_blocks, "back-of-book index"
    )


_ACRONYM_DEFINITION = re.compile(
    r"\b([A-Z][A-Z0-9/&-]{1,15})\s*\(([^()]{3,160})\)"
    r"|\b([^()]{3,160})\s*\(([A-Z][A-Z0-9/&-]{1,15})\)"
)
_UPPER_IDENTIFIER = re.compile(r"\b[A-Z][A-Za-z0-9/&-]{2,15}\b")


def _terminology(parsed: ParsedDocument) -> tuple[ProfileField, ProfileField]:
    definitions: dict[tuple[str, str], list[str]] = {}
    identifiers: dict[str, list[str]] = {}
    for block in parsed.blocks:
        for match in _ACRONYM_DEFINITION.finditer(block.text):
            acronym, expansion, expansion2, acronym2 = match.groups()
            key = acronym or acronym2
            value = expansion or expansion2
            if key and value:
                definitions.setdefault((key, value.strip()), []).append(block.id)
        for token in _UPPER_IDENTIFIER.findall(block.text):
            identifiers.setdefault(token, []).append(block.id)

    acronym_values = [
        {"spelling": key, "expansion": value, "source_block_ids": ids}
        for (key, value), ids in sorted(definitions.items())
    ]
    mnemonic_values = [
        {
            "spelling": term,
            "definition": None,
            "source_block_ids": ids,
            "definition_status": "unknown",
        }
        for term, ids in sorted(identifiers.items())
    ]
    return (
        ProfileField(
            status="derived" if acronym_values else "unknown",
            value=acronym_values,
            source_block_ids=sorted(
                {item for row in acronym_values for item in row["source_block_ids"]}
            ),
            note="literal parenthetical patterns only; meanings may be ambiguous",
        ),
        ProfileField(
            status="derived" if mnemonic_values else "unknown",
            value=mnemonic_values,
            source_block_ids=sorted(
                {item for row in mnemonic_values for item in row["source_block_ids"]}
            ),
            note="uppercase identifiers are discovery candidates, not verified mnemonics",
        ),
    )


_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'-]{2,}")
_PROPER_NAME = re.compile(
    r"\b(?:[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?)(?:\s+[A-Z][a-z]+(?:[-'][A-Z]?[a-z]+)?){0,3}\b"
)
_ALTERNATIVE_TERM = re.compile(
    r"\b(?:also known as|also called|also termed|also referred to as|or called)\s+"
    r"([^.;:]{2,100})",
    flags=re.IGNORECASE,
)
_COMMON_WORDS = {
    "about",
    "after",
    "also",
    "among",
    "because",
    "between",
    "could",
    "during",
    "each",
    "from",
    "have",
    "into",
    "more",
    "most",
    "other",
    "over",
    "should",
    "that",
    "their",
    "there",
    "these",
    "this",
    "those",
    "through",
    "under",
    "using",
    "when",
    "where",
    "which",
    "while",
    "with",
    "would",
}


def _lexical_metadata(
    parsed: ParsedDocument,
) -> tuple[ProfileField, ProfileField, ProfileField]:
    """Extract bounded lexical candidates and literal alternative-term phrases."""
    frequencies: dict[str, int] = {}
    blocks_by_word: dict[str, set[str]] = {}
    named_candidates: dict[str, set[str]] = {}
    alternatives: dict[tuple[str, str], set[str]] = {}
    for block in parsed.blocks:
        for match in _WORD.finditer(block.text):
            normalized = match.group(0).casefold()
            if normalized in _COMMON_WORDS or len(normalized) < 4:
                continue
            frequencies[normalized] = frequencies.get(normalized, 0) + 1
            blocks_by_word.setdefault(normalized, set()).add(block.id)
        for match in _ALTERNATIVE_TERM.finditer(block.text):
            phrase = " ".join(match.group(1).split()).strip(" ,()[]")
            if phrase:
                start = max(0, match.start() - 120)
                statement = " ".join(block.text[start : match.end()].split())
                alternatives.setdefault((statement, phrase), set()).add(block.id)
        for match in _PROPER_NAME.finditer(block.text):
            candidate = match.group(0).strip()
            if candidate.casefold() not in {"the", "this", "that"}:
                named_candidates.setdefault(candidate, set()).add(block.id)

    ranked = sorted(frequencies, key=lambda word: (-frequencies[word], word))[:64]
    keyword_values = [
        {
            "term": word,
            "frequency": frequencies[word],
            "source_block_ids": sorted(blocks_by_word[word]),
        }
        for word in ranked
    ]
    alternative_values = [
        {
            "source_statement": left,
            "alternative_phrase": right,
            "source_block_ids": sorted(block_ids),
        }
        for (left, right), block_ids in sorted(alternatives.items())
    ]
    named_values = [
        {"candidate": term, "source_block_ids": sorted(block_ids)}
        for term, block_ids in sorted(named_candidates.items())[:256]
    ]
    return (
        ProfileField(
            status="derived" if keyword_values else "unknown",
            value=keyword_values,
            source_block_ids=sorted(
                {
                    block_id
                    for item in keyword_values
                    for block_id in item["source_block_ids"]
                }
            ),
            note=(
                "frequency-ranked lexical candidates; not human- or model-validated keywords"
            ),
        ),
        ProfileField(
            status="derived" if named_values else "unknown",
            value=named_values,
            source_block_ids=sorted(
                {
                    block_id
                    for item in named_values
                    for block_id in item["source_block_ids"]
                }
            ),
            note="capitalized phrase candidates; entity types and references are unverified",
        ),
        ProfileField(
            status="explicit" if alternative_values else "unknown",
            value=alternative_values,
            source_block_ids=sorted(
                {
                    block_id
                    for item in alternative_values
                    for block_id in item["source_block_ids"]
                }
            ),
            note=(
                "literal alternative-term phrases found in one source block; not inferred synonyms"
            ),
        ),
    )


def build_semantic_source_profile(parsed: ParsedDocument) -> SemanticSourceProfile:
    """Build a deterministic, source-anchored profile without model inference."""
    if not parsed.parsed_artifact_id or not parsed.parse_config_hash:
        raise ValueError("parsed artifact identity is required for semantic profile")
    headings = [
        block for block in parsed.blocks if block.content_type is ContentType.HEADING
    ]
    toc, back_index = _explicit_structures(parsed)
    acronyms, mnemonics = _terminology(parsed)
    keywords, named_entities, alternatives = _lexical_metadata(parsed)
    title = parsed.document.title.strip() if parsed.document.title else ""
    title_field = ProfileField(
        status="derived"
        if title and title != parsed.document.document_id
        else "unknown",
        value=title if title and title != parsed.document.document_id else None,
        source_block_ids=[],
        note=(
            "parser-provided title, currently derived from the source filename"
            if title and title != parsed.document.document_id
            else "no source title recorded"
        ),
    )
    heading_values = [
        {"text": block.text, "source_block_id": block.id, "page": block.page_number}
        for block in headings
    ]
    fields = {
        "source_title": title_field,
        "domain": ProfileField(status="unavailable", value=None),
        "executive_summary": ProfileField(status="unavailable", value=None),
        "detailed_summary": ProfileField(status="unavailable", value=None),
        "table_of_contents": toc,
        "back_of_book_index": back_index,
        "sections": ProfileField(
            status="derived" if heading_values else "unknown",
            value=_structural_sections(parsed),
            source_block_ids=_block_ids(headings),
            note="parser-provided heading hierarchy; not a generated section summary",
        ),
        "headings": ProfileField(
            status="explicit" if heading_values else "unknown",
            value=heading_values,
            source_block_ids=_block_ids(headings),
        ),
        "acronyms": acronyms,
        "technical_identifiers": mnemonics,
        "keywords": keywords,
        "named_entities": named_entities,
        "alternative_terminology": alternatives,
    }
    profile = SemanticSourceProfile(
        profile_id="pending",
        document_id=parsed.document.document_id,
        content_hash=parsed.document.content_hash,
        parsed_artifact_id=parsed.parsed_artifact_id or "",
        parse_config_hash=parsed.parse_config_hash or "",
        created_at=datetime.now(UTC),
        fields=fields,
    )
    return profile.model_copy(update={"profile_id": _stored_profile_id(profile)})


def semantic_catalog_id(
    workspace_id: str, snapshot_id: str, sources: list[SemanticCatalogSource]
) -> str:
    payload = {
        "contract": SEMANTIC_CATALOG_CONTRACT,
        "workspace_id": workspace_id,
        "snapshot_id": snapshot_id,
        "sources": [source.model_dump(mode="json") for source in sources],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return f"semcat_{digest}"


class SemanticCatalogStore:
    """Content-checked persistence for source profiles and snapshot catalogs."""

    def __init__(self, processed_root: Path, workspace_root: Path) -> None:
        self.profile_root = processed_root / "semantic-profiles"
        self.workspace_root = workspace_root

    def save_profile(self, profile: SemanticSourceProfile) -> SemanticSourceProfile:
        self.profile_root.mkdir(parents=True, exist_ok=True)
        processed_root = self.profile_root.parent.resolve(strict=True)
        if self.profile_root.is_symlink():
            raise ValueError("semantic profile directory must not be a symlink")
        resolved_profile_root = self.profile_root.resolve(strict=True)
        if resolved_profile_root.parent != processed_root:
            raise ValueError("semantic profile directory escapes processed root")
        path = self.profile_root / f"{profile.profile_id}.json"
        if path.is_symlink():
            raise ValueError("semantic profile paths must not be symlinks")
        if profile.profile_id != _stored_profile_id(profile):
            raise ValueError("semantic profile identity mismatch")
        if path.exists():
            existing = SemanticSourceProfile.model_validate_json(
                path.read_text(encoding="utf-8")
            )
            if (
                existing.model_copy(update={"created_at": profile.created_at})
                != profile
            ):
                raise ValueError(
                    "semantic profile identity conflicts with stored content"
                )
            return existing
        atomic_write_text(path, profile.model_dump_json())
        return profile

    def load_profile(self, profile_id: str) -> SemanticSourceProfile | None:
        if not re.fullmatch(r"semprof_[a-f0-9]{64}", profile_id):
            return None
        path = self.profile_root / f"{profile_id}.json"
        if self.profile_root.is_symlink() or path.is_symlink():
            return None
        try:
            processed_root = self.profile_root.parent.resolve(strict=True)
            resolved_root = self.profile_root.resolve(strict=True)
            if resolved_root.parent != processed_root:
                return None
            if path.resolve(strict=True).parent != resolved_root:
                return None
            profile = SemanticSourceProfile.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError, TypeError):
            return None
        return (
            profile
            if profile.profile_id == profile_id == _stored_profile_id(profile)
            else None
        )

    def find_profile_for_source(
        self,
        *,
        document_id: str,
        content_hash: str,
        parsed_artifact_id: str,
        parse_config_hash: str,
        model_config_hash: str | None = None,
    ) -> SemanticSourceProfile | None:
        """Find an immutable matching profile, preferring enriched/cache matches.

        Profile files are content-addressed. The directory scan is deliberately
        read-only; it avoids a mutable "current profile" pointer that could
        change an already-published catalog's lineage.
        """
        if self.profile_root.is_symlink() or not self.profile_root.is_dir():
            return None
        matches: list[SemanticSourceProfile] = []
        try:
            paths = list(self.profile_root.glob("semprof_*.json"))
        except OSError:
            return None
        for path in paths:
            profile_id = path.stem
            profile = self.load_profile(profile_id)
            if profile is None or (
                profile.document_id != document_id
                or profile.content_hash != content_hash
                or profile.parsed_artifact_id != parsed_artifact_id
                or profile.parse_config_hash != parse_config_hash
            ):
                continue
            if model_config_hash is not None:
                if profile.model_config_hash == model_config_hash:
                    return profile
                continue
            matches.append(profile)
        if not matches:
            return None
        matches.sort(
            key=lambda profile: (
                profile.coverage is not None and profile.coverage.status == "complete",
                profile.schema_version == "semantic-source-profile-v2",
                profile.created_at,
                profile.profile_id,
            )
        )
        return matches[-1]

    def save_catalog(self, catalog: SemanticSourceCatalog) -> SemanticSourceCatalog:
        if not re.fullmatch(r"ws_[a-f0-9]{32}", catalog.workspace_id):
            raise ValueError("invalid workspace identity")
        if not re.fullmatch(r"snap_[a-f0-9]{64}", catalog.snapshot_id):
            raise ValueError("invalid snapshot identity")
        expected_id = semantic_catalog_id(
            catalog.workspace_id, catalog.snapshot_id, catalog.sources
        )
        if catalog.catalog_id != expected_id:
            raise ValueError("semantic catalog identity mismatch")
        root = (
            self.workspace_root / catalog.workspace_id / "product" / "semantic-catalogs"
        )
        root.mkdir(parents=True, exist_ok=True)
        workspace_root = self.workspace_root.resolve(strict=True)
        workspace_dir = self.workspace_root / catalog.workspace_id
        if any(
            candidate.is_symlink()
            for candidate in (workspace_dir, workspace_dir / "product", root)
        ):
            raise ValueError("semantic catalog directory must not be a symlink")
        resolved_root = root.resolve(strict=True)
        if workspace_root not in resolved_root.parents:
            raise ValueError("semantic catalog directory escapes workspace root")
        path = root / f"{catalog.snapshot_id}.json"
        if path.is_symlink():
            raise ValueError("semantic catalog file must not be a symlink")
        payload = catalog.model_dump_json()
        if path.exists():
            existing = SemanticSourceCatalog.model_validate_json(
                path.read_text(encoding="utf-8")
            )
            if existing.catalog_id == catalog.catalog_id:
                return existing
            # Preserve the first catalog bound to a snapshot and store later
            # profile versions under their own immutable identity.
            version_root = root / "by-id"
            version_root.mkdir(parents=True, exist_ok=True)
            if version_root.is_symlink() or version_root.resolve(
                strict=True
            ).parent != root.resolve(strict=True):
                raise ValueError("versioned semantic catalog directory is invalid")
            path = version_root / f"{catalog.catalog_id}.json"
            if path.is_symlink():
                raise ValueError(
                    "versioned semantic catalog file must not be a symlink"
                )
            if path.exists():
                existing = SemanticSourceCatalog.model_validate_json(
                    path.read_text(encoding="utf-8")
                )
                if existing.catalog_id != catalog.catalog_id:
                    raise ValueError("versioned semantic catalog identity conflicts")
                return existing
        atomic_write_text(path, payload)
        return catalog

    def load_catalog_by_id(
        self, workspace_id: str, catalog_id: str
    ) -> SemanticSourceCatalog | None:
        """Load an immutable catalog version by its scientific identity."""
        if not re.fullmatch(r"ws_[a-f0-9]{32}", workspace_id):
            return None
        if not re.fullmatch(r"semcat_[a-f0-9]{64}", catalog_id):
            return None
        root = self.workspace_root / workspace_id / "product" / "semantic-catalogs"
        path = root / "by-id" / f"{catalog_id}.json"
        if path.is_symlink() or any(
            candidate.is_symlink()
            for candidate in (
                self.workspace_root / workspace_id,
                self.workspace_root / workspace_id / "product",
                root,
                root / "by-id",
            )
        ):
            return None
        try:
            workspace_root = self.workspace_root.resolve(strict=True)
            resolved_path = path.resolve(strict=True)
            if workspace_root not in resolved_path.parents:
                return None
            catalog = SemanticSourceCatalog.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError, TypeError):
            return None
        expected_id = semantic_catalog_id(
            catalog.workspace_id, catalog.snapshot_id, catalog.sources
        )
        if (
            catalog.workspace_id != workspace_id
            or catalog.catalog_id != catalog_id
            or expected_id != catalog_id
        ):
            return None
        return catalog

    def load_catalog(
        self, workspace_id: str, snapshot_id: str
    ) -> SemanticSourceCatalog | None:
        if not re.fullmatch(r"ws_[a-f0-9]{32}", workspace_id):
            return None
        if not re.fullmatch(r"snap_[a-f0-9]{64}", snapshot_id):
            return None
        path = (
            self.workspace_root
            / workspace_id
            / "product"
            / "semantic-catalogs"
            / f"{snapshot_id}.json"
        )
        if path.is_symlink() or any(
            candidate.is_symlink()
            for candidate in (
                self.workspace_root / workspace_id,
                self.workspace_root / workspace_id / "product",
                self.workspace_root / workspace_id / "product" / "semantic-catalogs",
            )
        ):
            return None
        try:
            workspace_root = self.workspace_root.resolve(strict=True)
            resolved_path = path.resolve(strict=True)
            if workspace_root not in resolved_path.parents:
                return None
            catalog = SemanticSourceCatalog.model_validate_json(
                path.read_text(encoding="utf-8")
            )
        except (OSError, ValueError, TypeError):
            return None
        expected_id = semantic_catalog_id(workspace_id, snapshot_id, catalog.sources)
        if (
            catalog.workspace_id != workspace_id
            or catalog.snapshot_id != snapshot_id
            or catalog.catalog_id != expected_id
        ):
            return None
        return catalog

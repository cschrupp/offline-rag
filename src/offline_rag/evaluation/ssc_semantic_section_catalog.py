"""Snapshot-bound semantic section records for isolated SSC experiments.

This module defines the deterministic record and candidate-nomination
contracts used by the SSC section-catalog development experiment. It does not
change the application's active retrieval path.
"""

from __future__ import annotations

import hashlib
import json
import unicodedata
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

SEMANTIC_SECTION_RECORD_CONTRACT = "snapshot-semantic-section-record-v1"
SECTION_NOMINATION_POLICY = "top10-section-child2-additional6-direct30-v1"
SECTION_QUERY_REPRESENTATION = "heading-path-and-validated-summary-values-v2"
SECTION_RECORD_DEDUPLICATION = "nfkc-whitespace-exact-case-v1"


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _nonempty_string_tuple(value: object, *, field: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"{field} must be a nonempty sequence")
    items = tuple(item for item in value if isinstance(item, str) and item.strip())
    if len(items) != len(value):
        raise ValueError(f"{field} contains an invalid value")
    return items


def _page(value: object, *, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{field} must be a positive page number")
    return value


def _normalize_representation(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text)
    return " ".join(normalized.split())


@dataclass(frozen=True, slots=True)
class SectionRecordBinding:
    """One provenance-bound source section and its original child mappings."""

    workspace_id: str
    workspace_revision: int
    snapshot_id: str
    source_document_id: str
    source_name: str
    source_version_hash: str
    parsed_artifact_id: str
    profile_id: str
    profile_sha256: str
    profile_coverage_status: str
    section_identity: str
    section_ordinal: int
    heading_path: tuple[str, ...]
    page_start: int
    page_end: int
    section_source_block_ids: tuple[str, ...]
    heading_source_block_ids: tuple[str, ...]
    description: str | None
    description_source_block_ids: tuple[str, ...]
    description_validation_status: str
    eligible_child_ids: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.workspace_revision < 0 or self.section_ordinal < 0:
            raise ValueError("revision and section ordinal must be nonnegative")
        if self.page_end < self.page_start:
            raise ValueError("section page range is invalid")
        if not self.heading_path or not self.section_source_block_ids:
            raise ValueError("section binding requires headings and source blocks")
        if len(set(self.eligible_child_ids)) != len(self.eligible_child_ids):
            raise ValueError("section binding contains duplicate child mappings")
        if self.description is None:
            if self.description_source_block_ids:
                raise ValueError("heading-only binding cannot claim description blocks")
        elif (
            not self.description.strip()
            or not self.description_source_block_ids
            or not set(self.description_source_block_ids).issubset(
                self.section_source_block_ids
            )
        ):
            raise ValueError("description provenance is not bound to the section")


@dataclass(frozen=True, slots=True)
class SemanticSectionRecord:
    """A unique searchable value with all equivalent section bindings."""

    record_id: str
    representation_text: str
    representation_sha256: str
    bindings: tuple[SectionRecordBinding, ...]

    @property
    def eligible_child_ids(self) -> tuple[str, ...]:
        """Return child IDs mapped through any bound section."""
        return tuple(
            sorted(
                {
                    child_id
                    for binding in self.bindings
                    for child_id in binding.eligible_child_ids
                }
            )
        )


@dataclass(frozen=True, slots=True)
class RankedSectionRecord:
    """A section-record identity and its 1-based fused catalog rank."""

    record_id: str
    rank: int

    def __post_init__(self) -> None:
        if self.rank < 1:
            raise ValueError("section record ranks are 1-based")


@dataclass(frozen=True, slots=True)
class CatalogNomination:
    """One child nomination with every section path that produced it."""

    chunk_id: str
    section_record_id: str
    section_identity: str
    section_record_rank: int
    child_rank_within_section: int
    original_passage_cosine: float


@dataclass(frozen=True, slots=True)
class CandidateAcquisitionResult:
    """Direct-plus-catalog pool and its complete candidate provenance."""

    candidate_ids: tuple[str, ...]
    direct_candidate_ids: tuple[str, ...]
    additional_catalog_candidate_ids: tuple[str, ...]
    displaced_direct_candidate_ids: tuple[str, ...]
    nomination_provenance: Mapping[str, tuple[CatalogNomination, ...]]
    excluded_nomination_ids: tuple[str, ...]


def render_section_representation(
    heading_path: Sequence[str], description: str | None
) -> str:
    """Render source-derived heading and description values only."""
    headings = _nonempty_string_tuple(heading_path, field="heading_path")
    text = " > ".join(headings)
    if description is not None:
        if not isinstance(description, str) or not description.strip():
            raise ValueError("description must be nonblank when supplied")
        text += "\n" + description.strip()
    return text


def render_section_metadata_value(binding: SectionRecordBinding) -> dict[str, Any]:
    """Return the value-level metadata object used by the rewrite prompt."""
    value: dict[str, Any] = {"headings": list(binding.heading_path)}
    if binding.description is not None:
        value["description"] = binding.description
    return value


def bind_section_to_children(
    *,
    section: Mapping[str, Any],
    source: Mapping[str, Any],
    profile: Mapping[str, Any],
    profile_sha256: str,
    workspace_id: str,
    workspace_revision: int,
    snapshot_id: str,
    children: Sequence[Any],
) -> SectionRecordBinding:
    """Bind a section to eligible original children using structural evidence.

    Eligibility requires the exact source document, overlapping page spans,
    matching hierarchical section path (the section may be an ancestor), and
    shared immutable source-block identity. Descriptions additionally require
    their block IDs to be a subset of the section's source blocks.
    """
    document_id = str(source.get("document_id", ""))
    if not document_id or profile.get("document_id") != document_id:
        raise ValueError("profile and source document identities differ")
    if source.get("content_hash") != profile.get("content_hash"):
        raise ValueError("profile and source version identities differ")
    if source.get("parsed_artifact_id") != profile.get("parsed_artifact_id"):
        raise ValueError("profile and parsed artifact identities differ")

    heading_path = _nonempty_string_tuple(
        section.get("heading_path"), field="heading_path"
    )
    section_blocks = _nonempty_string_tuple(
        section.get("source_block_ids"), field="section source_block_ids"
    )
    page_start = _page(section.get("page_start"), field="page_start")
    page_end = _page(section.get("page_end"), field="page_end")
    if page_end < page_start:
        raise ValueError("section page range is invalid")

    summary = section.get("summary")
    summary_status = section.get("summary_status")
    summary_sources_raw = section.get("summary_source_block_ids")
    description: str | None = None
    description_sources: tuple[str, ...] = ()
    validation_status = "heading-only"
    if summary_status == "derived" and isinstance(summary, str) and summary.strip():
        description_sources = _nonempty_string_tuple(
            summary_sources_raw, field="summary_source_block_ids"
        )
        if not set(description_sources).issubset(section_blocks):
            raise ValueError("description blocks exceed section source blocks")
        description = summary.strip()
        validation_status = "schema-valid-unreviewed"

    matched_heading_blocks: set[str] = set()
    raw_headings = (profile.get("fields") or {}).get("headings", {})
    heading_values = (
        raw_headings.get("value", []) if isinstance(raw_headings, Mapping) else []
    )
    if isinstance(heading_values, list):
        for heading in heading_values:
            if (
                not isinstance(heading, Mapping)
                or heading.get("text") not in heading_path
            ):
                continue
            block_id = heading.get("source_block_id")
            page = heading.get("page")
            if (
                isinstance(block_id, str)
                and block_id in section_blocks
                and isinstance(page, int)
                and page_start <= page <= page_end
            ):
                matched_heading_blocks.add(block_id)

    eligible_children: list[str] = []
    for child in children:
        if getattr(child, "document_id", None) != document_id:
            continue
        child_start = getattr(child, "page_start", None)
        child_end = getattr(child, "page_end", None)
        if (
            not isinstance(child_start, int)
            or not isinstance(child_end, int)
            or child_end < page_start
            or page_end < child_start
        ):
            continue
        child_path = tuple(getattr(child, "section_path", ()) or ())
        has_prefix_path = child_path[: len(heading_path)] == heading_path
        # Standalone heading records are admitted only with exact page and
        # source-block overlap above. Matching a single heading anywhere in
        # the parsed path lets uncovered structural headings map to children
        # without weakening the stronger multi-level section-path rule.
        has_bound_single_heading = (
            len(heading_path) == 1 and heading_path[0] in child_path
        )
        if not (has_prefix_path or has_bound_single_heading):
            continue
        child_blocks = set(getattr(child, "source_block_ids", ()) or ())
        if not child_blocks.intersection(section_blocks):
            continue
        if description is not None and not child_blocks.intersection(
            description_sources
        ):
            continue
        eligible_children.append(str(child.chunk_id))

    ordinal_value = section.get("section_index")
    if ordinal_value is None:
        ordinal_value = section.get("_section_ordinal")
    if isinstance(ordinal_value, bool) or not isinstance(ordinal_value, int):
        raise TypeError("section requires a stable profile ordinal")
    source_name = str(source.get("source_name", ""))
    if not source_name:
        raise ValueError("source display name is required")
    profile_id = str(profile.get("profile_id", ""))
    if not profile_id or len(profile_sha256) != 64:
        raise ValueError("profile identity and digest are required")
    coverage = profile.get("coverage")
    if isinstance(coverage, Mapping):
        coverage_status = str(coverage.get("status", "unknown"))
    elif description is None:
        coverage_status = "structural-only"
    else:
        coverage_status = "partial"

    section_identity_payload = {
        "contract": SEMANTIC_SECTION_RECORD_CONTRACT,
        "workspace_id": workspace_id,
        "workspace_revision": workspace_revision,
        "snapshot_id": snapshot_id,
        "source_document_id": document_id,
        "source_version_hash": source["content_hash"],
        "parsed_artifact_id": source["parsed_artifact_id"],
        "profile_id": profile_id,
        "profile_sha256": profile_sha256,
        "section_ordinal": ordinal_value,
        "heading_path": heading_path,
        "page_start": page_start,
        "page_end": page_end,
        "section_source_block_ids": sorted(set(section_blocks)),
    }
    section_identity = _sha256(section_identity_payload)
    return SectionRecordBinding(
        workspace_id=workspace_id,
        workspace_revision=workspace_revision,
        snapshot_id=snapshot_id,
        source_document_id=document_id,
        source_name=source_name,
        source_version_hash=str(source["content_hash"]),
        parsed_artifact_id=str(source["parsed_artifact_id"]),
        profile_id=profile_id,
        profile_sha256=profile_sha256,
        profile_coverage_status=coverage_status,
        section_identity=section_identity,
        section_ordinal=ordinal_value,
        heading_path=heading_path,
        page_start=page_start,
        page_end=page_end,
        section_source_block_ids=tuple(sorted(set(section_blocks))),
        heading_source_block_ids=tuple(sorted(matched_heading_blocks)),
        description=description,
        description_source_block_ids=tuple(sorted(set(description_sources))),
        description_validation_status=validation_status,
        eligible_child_ids=tuple(sorted(set(eligible_children))),
    )


def build_semantic_section_records(
    bindings: Sequence[SectionRecordBinding],
) -> tuple[SemanticSectionRecord, ...]:
    """Deduplicate equivalent text while retaining every provenance binding."""
    groups: dict[str, list[tuple[str, SectionRecordBinding]]] = defaultdict(list)
    for binding in bindings:
        text = render_section_representation(binding.heading_path, binding.description)
        normalized = _normalize_representation(text)
        groups[normalized].append((text, binding))

    records: list[SemanticSectionRecord] = []
    for normalized, values in groups.items():
        # The normalized value is an explicit whitespace-only serialization
        # rule. It does not case-fold technical names or alter punctuation.
        representation = min(text for text, _binding in values)
        grouped_bindings = tuple(
            sorted(
                {binding for _text, binding in values},
                key=lambda item: item.section_identity,
            )
        )
        representation_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        identity = {
            "contract": SEMANTIC_SECTION_RECORD_CONTRACT,
            "deduplication": SECTION_RECORD_DEDUPLICATION,
            "representation_sha256": representation_hash,
            "binding_section_identities": [
                item.section_identity for item in grouped_bindings
            ],
        }
        records.append(
            SemanticSectionRecord(
                record_id=f"semsection_{_sha256(identity)}",
                representation_text=representation,
                representation_sha256=representation_hash,
                bindings=grouped_bindings,
            )
        )
    return tuple(sorted(records, key=lambda item: item.record_id))


def acquire_candidates_with_catalog(
    *,
    direct_candidate_ids: Sequence[str],
    ranked_section_records: Sequence[RankedSectionRecord],
    records_by_id: Mapping[str, SemanticSectionRecord],
    child_vectors: Mapping[str, Sequence[float]],
    query_vector: Sequence[float],
    source_scope_document_ids: frozenset[str],
    direct_candidate_limit: int = 30,
    section_record_limit: int = 10,
    children_per_section: int = 2,
    additional_catalog_limit: int = 6,
) -> CandidateAcquisitionResult:
    """Apply the frozen section nomination policy to a direct candidate list.

    The first ``direct_candidate_limit - additional_catalog_limit`` direct
    candidates keep their slots. At most ``additional_catalog_limit`` new
    children are inserted after that prefix; candidates already in the full
    direct list retain both paths without consuming a new slot. Unused slots
    are backfilled in direct-rank order.
    """
    if (
        min(
            direct_candidate_limit,
            section_record_limit,
            children_per_section,
            additional_catalog_limit,
        )
        < 0
    ):
        raise ValueError("candidate limits must be nonnegative")
    if additional_catalog_limit > direct_candidate_limit:
        raise ValueError("catalog nominations cannot exceed final candidate limit")
    direct = tuple(direct_candidate_ids[:direct_candidate_limit])
    if len(set(direct)) != len(direct):
        raise ValueError("direct candidate list must be deduplicated")
    allowed_docs = set(source_scope_document_ids)
    if not allowed_docs:
        raise ValueError("source scope must not be empty")

    query = tuple(float(value) for value in query_vector)
    if not query:
        raise ValueError("query vector must not be empty")
    ranked_sections = sorted(
        ranked_section_records,
        key=lambda item: (item.rank, item.record_id),
    )[:section_record_limit]
    if len({item.record_id for item in ranked_sections}) != len(ranked_sections):
        raise ValueError("ranked section records must be unique")

    section_candidates: dict[str, tuple[int, str, SectionRecordBinding]] = {}
    for ranked in ranked_sections:
        record = records_by_id.get(ranked.record_id)
        if record is None:
            raise ValueError(f"unknown semantic section record: {ranked.record_id}")
        for binding in record.bindings:
            if binding.source_document_id not in allowed_docs:
                raise ValueError(
                    "semantic section record escapes selected source scope"
                )
            existing = section_candidates.get(binding.section_identity)
            path = (ranked.rank, ranked.record_id, binding)
            if existing is None or path[:2] < existing[:2]:
                section_candidates[binding.section_identity] = path

    nomination_paths: dict[str, list[CatalogNomination]] = defaultdict(list)
    for section_identity, (record_rank, record_id, binding) in sorted(
        section_candidates.items(), key=lambda item: (item[1][0], item[0])
    ):
        scored_children: list[tuple[float, str]] = []
        for child_id in binding.eligible_child_ids:
            vector = child_vectors.get(child_id)
            if vector is None:
                raise ValueError(f"missing original passage vector: {child_id}")
            if len(vector) != len(query):
                raise ValueError(f"passage/query vector dimension mismatch: {child_id}")
            score = sum(
                float(left) * float(right) for left, right in zip(vector, query)
            )
            scored_children.append((score, child_id))
        scored_children.sort(key=lambda item: (-item[0], item[1]))
        for child_rank, (score, child_id) in enumerate(
            scored_children[:children_per_section], start=1
        ):
            nomination_paths[child_id].append(
                CatalogNomination(
                    chunk_id=child_id,
                    section_record_id=record_id,
                    section_identity=section_identity,
                    section_record_rank=record_rank,
                    child_rank_within_section=child_rank,
                    original_passage_cosine=score,
                )
            )

    direct_set = set(direct)
    for nominations in nomination_paths.values():
        nominations.sort(
            key=lambda item: (
                item.section_record_rank,
                item.section_identity,
                item.child_rank_within_section,
                item.section_record_id,
            )
        )
    unique_new_nominees = [
        child_id
        for child_id in sorted(
            nomination_paths,
            key=lambda child_id: (
                nomination_paths[child_id][0].section_record_rank,
                nomination_paths[child_id][0].section_identity,
                nomination_paths[child_id][0].child_rank_within_section,
                child_id,
            ),
        )
        if child_id not in direct_set
    ]
    selected_additions = tuple(unique_new_nominees[:additional_catalog_limit])
    excluded_additions = tuple(unique_new_nominees[additional_catalog_limit:])

    direct_prefix_count = max(0, direct_candidate_limit - additional_catalog_limit)
    prefix = list(direct[:direct_prefix_count])
    final = prefix + list(selected_additions)
    for child_id in direct[direct_prefix_count:]:
        if len(final) >= direct_candidate_limit:
            break
        if child_id not in final:
            final.append(child_id)
    # A short direct list can leave capacity after all backfill is exhausted.
    final = final[:direct_candidate_limit]
    displaced = tuple(child_id for child_id in direct if child_id not in set(final))
    return CandidateAcquisitionResult(
        candidate_ids=tuple(final),
        direct_candidate_ids=direct,
        additional_catalog_candidate_ids=selected_additions,
        displaced_direct_candidate_ids=displaced,
        nomination_provenance={
            child_id: tuple(paths)
            for child_id, paths in sorted(nomination_paths.items())
        },
        excluded_nomination_ids=excluded_additions,
    )


__all__ = [
    "SECTION_NOMINATION_POLICY",
    "SECTION_QUERY_REPRESENTATION",
    "SEMANTIC_SECTION_RECORD_CONTRACT",
    "CandidateAcquisitionResult",
    "CatalogNomination",
    "RankedSectionRecord",
    "SectionRecordBinding",
    "SemanticSectionRecord",
    "acquire_candidates_with_catalog",
    "bind_section_to_children",
    "build_semantic_section_records",
    "render_section_representation",
]

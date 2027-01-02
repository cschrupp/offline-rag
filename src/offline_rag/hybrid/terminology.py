"""Bounded, source-bound terminology evidence acquisition."""

from __future__ import annotations

import hashlib
import json
import math
import re
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from offline_rag.config.models import AppSettings
from offline_rag.context.store import ChunkStructureStore
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import ParsedDocument
from offline_rag.domain.corpus import CorpusManifest
from offline_rag.domain.indexing import FusionProvenance, HybridCandidate
from offline_rag.ingestion.docling_structure import (
    load_docling_native_structure_sidecar,
)
from offline_rag.ingestion.persistence import processed_artifact_path
from offline_rag.ingestion.semantic_source_analysis import (
    ExplicitAbbreviationCandidate,
    MnemonicDictionaryCandidate,
    analyze_native_document_structure,
    extract_explicit_abbreviation_candidates,
    extract_literal_identifier_occurrences,
    extract_mnemonic_dictionary_candidates,
    is_literal_identifier_candidate,
)
from offline_rag.ingestion.source_evidence import TermOccurrenceV1
from offline_rag.ingestion.source_native_terminology import (
    SourceNativeTerminologyProjectionV2,
)

TERMINOLOGY_ACQUISITION_CONTRACT = "terminology-complement-interleave-v1"
TERMINOLOGY_VALUE_RANKING_CONTRACT = "term-value-idf-exact-corroborated-orthographic-v1"
TERMINOLOGY_RECORD_SCAN_LIMIT = 100_000
TERMINOLOGY_BLOCK_SCAN_LIMIT = 25_000
TERMINOLOGY_DOCUMENT_LIMIT = 128
TERMINOLOGY_CHILD_MAPPING_LIMIT = 100_000
TERMINOLOGY_NOMINEE_LIMIT = 30
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-./][a-z0-9]+)*")
_QUERY_IDENTIFIER_RE = re.compile(
    r"(?<!\w)[A-Za-z][A-Za-z0-9]*(?:[&/.-][A-Za-z0-9]+)*(?!\w)"
)
_STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "according",
        "and",
        "are",
        "as",
        "does",
        "for",
        "from",
        "how",
        "in",
        "is",
        "mean",
        "of",
        "or",
        "source",
        "stand",
        "the",
        "these",
        "this",
        "to",
        "what",
        "which",
        "with",
    }
)


class TerminologyAcquisitionError(RuntimeError):
    """Fail-closed error for a snapshot-bound term lookup."""


@dataclass(frozen=True, slots=True)
class TerminologyEvidenceRecord:
    """One source-bound occurrence or extraction candidate used only for search."""

    record_id: str
    document_id: str
    source_name: str
    source_content_hash: str
    parsed_artifact_id: str
    source_block_id: str
    page_number: int | None
    section_path: tuple[str, ...]
    observed_identifier: str
    search_values: tuple[str, ...]
    record_kind: str
    support_state: str
    snapshot_id: str
    occurrence_id: str | None = None
    char_start: int | None = None
    char_end: int | None = None
    expansion_source_block_id: str | None = None
    expansion_char_start: int | None = None
    expansion_char_end: int | None = None
    native_dictionary_record_id: str | None = None
    native_table_ref: str | None = None
    native_identifier_cell_ref: str | None = None
    native_description_cell_ref: str | None = None
    native_structure_sidecar_id: str | None = None
    native_structure_sidecar_sha256: str | None = None
    workspace_source_id: str | None = None
    source_version: int | None = None


@dataclass(frozen=True, slots=True)
class TerminologyLookupResult:
    """Bounded candidates plus content-free lookup accounting."""

    candidates: tuple[HybridCandidate, ...]
    record_count: int
    matched_record_count: int
    orthographic_match_count: int
    mapped_child_count: int
    eligible_document_count: int
    scanned_block_count: int
    elapsed_ms: int
    contract_id: str = TERMINOLOGY_VALUE_RANKING_CONTRACT


@dataclass(frozen=True, slots=True)
class _SnapshotEntryView:
    document_id: str
    source_name: str
    source_content_hash: str
    parsed_artifact_id: str
    parsed: ParsedDocument
    section_by_block_id: dict[str, tuple[str, ...]]
    snapshot_id: str
    native_structure_sidecar_id: str | None
    native_structure_sidecar_sha256: str | None


def _record_identity(payload: dict[str, object]) -> str:
    encoded = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _tokens(value: str) -> set[str]:
    return {
        token
        for token in _TOKEN_RE.findall(value.casefold())
        if token not in _STOP_WORDS and len(token) > 1
    }


def _orthographic_key(value: str) -> str:
    """Fold punctuation only; callers require source-corroborated variants."""
    return "".join(character for character in value.casefold() if character.isalnum())


def _append_record(
    records: list[TerminologyEvidenceRecord],
    *,
    document_id: str,
    source_name: str,
    source_content_hash: str,
    parsed_artifact_id: str,
    source_block_id: str,
    page_number: int | None,
    section_path: tuple[str, ...],
    observed_identifier: str,
    search_values: Iterable[str],
    record_kind: str,
    support_state: str,
    snapshot_id: str,
    occurrence_id: str | None = None,
    char_start: int | None = None,
    char_end: int | None = None,
    expansion_source_block_id: str | None = None,
    expansion_char_start: int | None = None,
    expansion_char_end: int | None = None,
    native_structure_sidecar_id: str | None = None,
    native_structure_sidecar_sha256: str | None = None,
    native_dictionary_record_id: str | None = None,
    native_table_ref: str | None = None,
    native_identifier_cell_ref: str | None = None,
    native_description_cell_ref: str | None = None,
    workspace_source_id: str | None = None,
    source_version: int | None = None,
) -> None:
    values = tuple(value for value in search_values if value and value.strip())
    if not values:
        return
    if len(records) >= TERMINOLOGY_RECORD_SCAN_LIMIT:
        raise TerminologyAcquisitionError("terminology record ceiling exceeded")
    identity = {
        "document_id": document_id,
        "source_content_hash": source_content_hash,
        "parsed_artifact_id": parsed_artifact_id,
        "source_block_id": source_block_id,
        "observed_identifier": observed_identifier,
        "search_values": values,
        "record_kind": record_kind,
        "snapshot_id": snapshot_id,
        "occurrence_id": occurrence_id,
        "char_start": char_start,
        "char_end": char_end,
        "expansion_source_block_id": expansion_source_block_id,
        "expansion_char_start": expansion_char_start,
        "expansion_char_end": expansion_char_end,
        "native_structure_sidecar_id": native_structure_sidecar_id,
        "native_structure_sidecar_sha256": native_structure_sidecar_sha256,
        "native_dictionary_record_id": native_dictionary_record_id,
        "native_table_ref": native_table_ref,
        "native_identifier_cell_ref": native_identifier_cell_ref,
        "native_description_cell_ref": native_description_cell_ref,
        "workspace_source_id": workspace_source_id,
        "source_version": source_version,
    }
    records.append(
        TerminologyEvidenceRecord(
            record_id=_record_identity(identity),
            document_id=document_id,
            source_name=source_name,
            source_content_hash=source_content_hash,
            parsed_artifact_id=parsed_artifact_id,
            source_block_id=source_block_id,
            page_number=page_number,
            section_path=section_path,
            observed_identifier=observed_identifier,
            search_values=values,
            record_kind=record_kind,
            support_state=support_state,
            snapshot_id=snapshot_id,
            occurrence_id=occurrence_id,
            char_start=char_start,
            char_end=char_end,
            expansion_source_block_id=expansion_source_block_id,
            expansion_char_start=expansion_char_start,
            expansion_char_end=expansion_char_end,
            native_dictionary_record_id=native_dictionary_record_id,
            native_table_ref=native_table_ref,
            native_identifier_cell_ref=native_identifier_cell_ref,
            native_description_cell_ref=native_description_cell_ref,
            native_structure_sidecar_id=native_structure_sidecar_id,
            native_structure_sidecar_sha256=native_structure_sidecar_sha256,
            workspace_source_id=workspace_source_id,
            source_version=source_version,
        )
    )


def _add_literal_occurrence(
    records: list[TerminologyEvidenceRecord],
    occurrence: TermOccurrenceV1,
    *,
    entry: _SnapshotEntryView,
) -> None:
    _append_record(
        records,
        document_id=entry.document_id,
        source_name=entry.source_name,
        source_content_hash=entry.source_content_hash,
        parsed_artifact_id=entry.parsed_artifact_id,
        source_block_id=occurrence.locator.block_id,
        page_number=occurrence.locator.page_number,
        section_path=entry.section_by_block_id.get(occurrence.locator.block_id, ()),
        observed_identifier=occurrence.observed_spelling,
        search_values=(occurrence.observed_spelling,),
        record_kind="literal_identifier_occurrence",
        support_state="candidate_not_classified",
        snapshot_id=entry.snapshot_id,
        occurrence_id=occurrence.occurrence_id,
        char_start=occurrence.locator.char_start,
        char_end=occurrence.locator.char_end,
    )


def _add_abbreviation_candidate(
    records: list[TerminologyEvidenceRecord],
    candidate: ExplicitAbbreviationCandidate,
    *,
    entry: _SnapshotEntryView,
) -> None:
    if not is_literal_identifier_candidate(candidate.occurrence.observed_spelling):
        return
    _append_record(
        records,
        document_id=entry.document_id,
        source_name=entry.source_name,
        source_content_hash=entry.source_content_hash,
        parsed_artifact_id=entry.parsed_artifact_id,
        source_block_id=candidate.occurrence.locator.block_id,
        page_number=candidate.occurrence.locator.page_number,
        section_path=candidate.contextual_section_path,
        observed_identifier=candidate.occurrence.observed_spelling,
        search_values=(candidate.occurrence.observed_spelling, candidate.expansion),
        record_kind="explicit_definition_candidate",
        support_state="candidate_not_reviewed",
        snapshot_id=entry.snapshot_id,
        occurrence_id=candidate.occurrence.occurrence_id,
        char_start=candidate.occurrence.locator.char_start,
        char_end=candidate.occurrence.locator.char_end,
        expansion_source_block_id=candidate.expansion_locator.block_id,
        expansion_char_start=candidate.expansion_locator.char_start,
        expansion_char_end=candidate.expansion_locator.char_end,
    )


def _add_dictionary_candidate(
    records: list[TerminologyEvidenceRecord],
    candidate: MnemonicDictionaryCandidate,
    *,
    entry: _SnapshotEntryView,
) -> None:
    if (
        candidate.status != "candidate"
        or candidate.block_binding_status != "exact_block_bound"
        or candidate.cell_association_status != "available"
        or not candidate.source_block_id
        or not candidate.identifier_candidate
        or not candidate.description
    ):
        return
    _append_record(
        records,
        document_id=entry.document_id,
        source_name=entry.source_name,
        source_content_hash=entry.source_content_hash,
        parsed_artifact_id=entry.parsed_artifact_id,
        source_block_id=candidate.source_block_id,
        page_number=(candidate.physical_pages[0] if candidate.physical_pages else None),
        section_path=candidate.parsed_section_path or (),
        observed_identifier=candidate.identifier_candidate,
        search_values=(
            candidate.identifier_candidate,
            candidate.description,
            candidate.acquisition_mode or "",
        ),
        record_kind="native_dictionary_candidate",
        support_state="parser_observed_candidate",
        snapshot_id=entry.snapshot_id,
        native_structure_sidecar_id=candidate.native_structure_sidecar_id,
        native_structure_sidecar_sha256=entry.native_structure_sidecar_sha256,
    )


def records_from_native_projection(
    projection: SourceNativeTerminologyProjectionV2,
    *,
    source_name: str,
    snapshot_id: str,
    max_records: int = TERMINOLOGY_RECORD_SCAN_LIMIT,
) -> tuple[TerminologyEvidenceRecord, ...]:
    """Project only exact native dictionary rows into lookup hypotheses."""
    if max_records < 0 or max_records > TERMINOLOGY_RECORD_SCAN_LIMIT:
        raise TerminologyAcquisitionError("native terminology record limit is invalid")
    binding = projection.source_binding
    if binding.snapshot_id != snapshot_id:
        raise TerminologyAcquisitionError(
            "native terminology projection belongs to another snapshot"
        )
    if (
        projection.native_structure_status != "available"
        or not binding.native_structure_sidecar_id
        or not binding.native_structure_sidecar_sha256
    ):
        return ()
    output: list[TerminologyEvidenceRecord] = []
    for row in projection.dictionary_records:
        if (
            row.support_state != "parser_observed_candidate"
            or row.table_block_binding_status != "exact_block_bound"
            or row.cell_association_status != "available"
        ):
            continue
        identifier_locator = row.cell_locators.get("identifier")
        description_locator = row.cell_locators.get("description")
        if (
            identifier_locator is None
            or description_locator is None
            or identifier_locator.block_binding_status != "exact_block_bound"
            or description_locator.block_binding_status != "exact_block_bound"
        ):
            continue
        source_block_ids = tuple(
            dict.fromkeys(
                block_id
                for block_id in (
                    identifier_locator.source_block_id,
                    description_locator.source_block_id,
                )
                if block_id is not None
            )
        )
        if (
            not source_block_ids
            or not row.observed_identifier
            or not row.source_description
        ):
            continue
        for source_block_id in source_block_ids:
            if len(output) >= max_records:
                raise TerminologyAcquisitionError(
                    "native terminology record ceiling exceeded"
                )
            values: list[str] = [row.observed_identifier, row.source_description]
            if row.explicit_row_mode:
                values.append(row.explicit_row_mode)
            record_id = _record_identity(
                {
                    "snapshot_id": snapshot_id,
                    "workspace_source_id": binding.source_id,
                    "source_version": binding.source_version,
                    "source_content_hash": binding.source.source_sha256,
                    "parsed_artifact_id": binding.source.parsed_artifact_id,
                    "native_structure_sidecar_id": binding.native_structure_sidecar_id,
                    "row_record_id": row.record_id,
                    "source_block_id": source_block_id,
                }
            )
            output.append(
                TerminologyEvidenceRecord(
                    record_id=record_id,
                    document_id=binding.source.document_id,
                    source_name=source_name,
                    source_content_hash=binding.source.source_sha256,
                    parsed_artifact_id=binding.source.parsed_artifact_id,
                    source_block_id=source_block_id,
                    page_number=(
                        identifier_locator.physical_pages[0]
                        if identifier_locator.physical_pages
                        else None
                    ),
                    section_path=tuple(row.parsed_section_path or ()),
                    observed_identifier=row.observed_identifier,
                    search_values=tuple(values),
                    record_kind="native_dictionary_candidate",
                    support_state="parser_observed_candidate",
                    snapshot_id=snapshot_id,
                    native_dictionary_record_id=row.record_id,
                    native_table_ref=row.table_ref,
                    native_identifier_cell_ref=identifier_locator.cell_ref,
                    native_description_cell_ref=description_locator.cell_ref,
                    native_structure_sidecar_id=(binding.native_structure_sidecar_id),
                    native_structure_sidecar_sha256=(
                        binding.native_structure_sidecar_sha256
                    ),
                    workspace_source_id=binding.source_id,
                    source_version=binding.source_version,
                )
            )
    return tuple(output)


class TerminologyAcquisitionIndex:
    """Immutable in-memory projection built from one pinned corpus snapshot."""

    def __init__(
        self,
        *,
        snapshot_id: str,
        corpus_id: str,
        chunk_set_id: str,
        records: tuple[TerminologyEvidenceRecord, ...],
        store: ChunkStructureStore,
        scanned_block_count: int,
        source_identity_by_document: dict[str, tuple[str, str]] | None = None,
    ) -> None:
        if store.corpus_id != corpus_id or store.chunk_set_id != chunk_set_id:
            raise TerminologyAcquisitionError(
                "term index and chunk store binding differ"
            )
        if scanned_block_count > TERMINOLOGY_BLOCK_SCAN_LIMIT:
            raise TerminologyAcquisitionError(
                "terminology source scan ceiling exceeded"
            )
        if len(records) > TERMINOLOGY_RECORD_SCAN_LIMIT:
            raise TerminologyAcquisitionError("terminology record ceiling exceeded")
        self.snapshot_id = snapshot_id
        self.corpus_id = corpus_id
        self.chunk_set_id = chunk_set_id
        self.records = records
        self.store = store
        self.scanned_block_count = scanned_block_count
        self.source_identity_by_document = source_identity_by_document or {
            record.document_id: (
                record.source_content_hash,
                record.parsed_artifact_id,
            )
            for record in records
        }
        for record in records:
            expected = self.source_identity_by_document.get(record.document_id)
            if record.snapshot_id != snapshot_id or expected != (
                record.source_content_hash,
                record.parsed_artifact_id,
            ):
                raise TerminologyAcquisitionError(
                    "terminology record is outside the pinned source snapshot"
                )
        self._children_by_source_block: dict[tuple[str, str], tuple[str, ...]] = {}
        temporary: dict[tuple[str, str], list[str]] = defaultdict(list)
        mapping_edges = 0
        for child in store.children.values():
            for source_block_id in dict.fromkeys(child.source_block_ids):
                if mapping_edges >= TERMINOLOGY_CHILD_MAPPING_LIMIT:
                    raise TerminologyAcquisitionError(
                        "terminology child mapping ceiling exceeded"
                    )
                mapping_edges += 1
                temporary[(child.document_id, source_block_id)].append(child.chunk_id)
        self.child_mapping_edge_count = mapping_edges
        for key, child_ids in temporary.items():
            self._children_by_source_block[key] = tuple(
                sorted(
                    child_ids,
                    key=lambda child_id: (store.get_child(child_id).order, child_id),
                )
            )

    @classmethod
    def from_snapshot(
        cls,
        settings: AppSettings,
        *,
        snapshot_id: str,
        corpus_id: str,
        chunk_set_id: str,
        corpus_manifest: CorpusManifest,
        store: ChunkStructureStore,
        checkpoint: Callable[[str], None] | None = None,
    ) -> TerminologyAcquisitionIndex:
        if len(corpus_manifest.documents) > TERMINOLOGY_DOCUMENT_LIMIT:
            raise TerminologyAcquisitionError("terminology document ceiling exceeded")
        records: list[TerminologyEvidenceRecord] = []
        scanned_blocks = 0
        for entry in corpus_manifest.documents:
            if checkpoint is not None:
                checkpoint("before_terminology_source_scan")
            path = processed_artifact_path(
                settings.paths.processed, entry.parsed_artifact_id
            )
            try:
                data = path.read_bytes()
            except OSError as exc:
                raise TerminologyAcquisitionError(
                    "pinned parsed source is unavailable"
                ) from exc
            if artifact_bytes_hash(data) != entry.processed_artifact_hash:
                raise TerminologyAcquisitionError(
                    "pinned parsed source checksum mismatch"
                )
            try:
                parsed = ParsedDocument.model_validate_json(data)
            except ValueError as exc:
                raise TerminologyAcquisitionError(
                    "pinned parsed source validation failed"
                ) from exc
            if (
                parsed.parsed_artifact_id != entry.parsed_artifact_id
                or parsed.document.document_id != entry.document_id
                or parsed.document.content_hash != entry.source_content_hash
                or parsed.parse_config_hash != entry.parse_config_hash
            ):
                raise TerminologyAcquisitionError(
                    "pinned parsed source identity mismatch"
                )
            scanned_blocks += len(parsed.blocks)
            if scanned_blocks > TERMINOLOGY_BLOCK_SCAN_LIMIT:
                raise TerminologyAcquisitionError(
                    "terminology source scan ceiling exceeded"
                )
            source_view = _SnapshotEntryView(
                document_id=entry.document_id,
                source_name=entry.source_name,
                source_content_hash=entry.source_content_hash,
                parsed_artifact_id=entry.parsed_artifact_id,
                parsed=parsed,
                section_by_block_id={
                    block.id: tuple(block.section_path) for block in parsed.blocks
                },
                snapshot_id=snapshot_id,
                native_structure_sidecar_id=entry.native_structure_sidecar_id,
                native_structure_sidecar_sha256=entry.native_structure_sidecar_hash,
            )
            for occurrence in extract_literal_identifier_occurrences(parsed):
                _add_literal_occurrence(records, occurrence, entry=source_view)
            for candidate in extract_explicit_abbreviation_candidates(parsed):
                _add_abbreviation_candidate(
                    records,
                    candidate,
                    entry=source_view,
                )
            if entry.native_structure_sidecar_id is not None:
                sidecar = load_docling_native_structure_sidecar(
                    settings.paths.processed,
                    entry.native_structure_sidecar_id,
                    parsed,
                    parsed_sha256=hashlib.sha256(data).hexdigest(),
                    expected_digest=entry.native_structure_sidecar_hash,
                )
                native = analyze_native_document_structure(
                    sidecar, parsed, parsed_sha256=hashlib.sha256(data).hexdigest()
                )
                for candidate in extract_mnemonic_dictionary_candidates(native):
                    _add_dictionary_candidate(
                        records,
                        candidate,
                        entry=source_view,
                    )
            if checkpoint is not None:
                checkpoint("after_terminology_source_scan")
        if len(records) > TERMINOLOGY_RECORD_SCAN_LIMIT:
            raise TerminologyAcquisitionError("terminology record ceiling exceeded")
        return cls(
            snapshot_id=snapshot_id,
            corpus_id=corpus_id,
            chunk_set_id=chunk_set_id,
            records=tuple(records),
            store=store,
            scanned_block_count=scanned_blocks,
            source_identity_by_document={
                entry.document_id: (
                    entry.source_content_hash,
                    entry.parsed_artifact_id,
                )
                for entry in corpus_manifest.documents
            },
        )

    def lookup(
        self,
        query: str,
        *,
        document_ids: frozenset[str],
        limit: int = TERMINOLOGY_NOMINEE_LIMIT,
        extra_records: tuple[TerminologyEvidenceRecord, ...] = (),
        checkpoint: Callable[[str], None] | None = None,
    ) -> TerminologyLookupResult:
        if limit < 0 or limit > TERMINOLOGY_NOMINEE_LIMIT:
            raise TerminologyAcquisitionError("terminology nominee ceiling exceeded")
        if len(self.records) + len(extra_records) > TERMINOLOGY_RECORD_SCAN_LIMIT:
            raise TerminologyAcquisitionError(
                "combined terminology record ceiling exceeded"
            )
        if not query.strip() or not document_ids:
            return TerminologyLookupResult(
                candidates=(),
                record_count=len(self.records),
                matched_record_count=0,
                orthographic_match_count=0,
                mapped_child_count=0,
                eligible_document_count=0,
                scanned_block_count=self.scanned_block_count,
                elapsed_ms=0,
            )
        started = time.perf_counter()
        for record in extra_records:
            expected = self.source_identity_by_document.get(record.document_id)
            if (
                record.snapshot_id != self.snapshot_id
                or expected != (record.source_content_hash, record.parsed_artifact_id)
                or not record.native_structure_sidecar_id
                or not record.native_structure_sidecar_sha256
                or not record.workspace_source_id
                or record.source_version is None
            ):
                raise TerminologyAcquisitionError(
                    "native terminology record binding mismatch"
                )
        scoped_records = [
            record
            for record in (*self.records, *extra_records)
            if record.document_id in document_ids
        ]
        indexed_documents = {
            child.document_id for child in self.store.children.values()
        }
        if any(
            record.document_id not in indexed_documents for record in scoped_records
        ):
            raise TerminologyAcquisitionError("term record escaped the chunk snapshot")
        query_tokens = _tokens(query)
        query_labels = {
            " ".join(label.casefold().split())
            for label in _QUERY_IDENTIFIER_RE.findall(query)
            if is_literal_identifier_candidate(label)
        }
        source_forms_by_scope: dict[tuple[str, tuple[str, ...], str], set[str]] = (
            defaultdict(set)
        )
        for record in scoped_records:
            if record.record_kind != "literal_identifier_occurrence":
                continue
            spelling = " ".join(record.observed_identifier.casefold().split())
            key = _orthographic_key(spelling)
            if sum(character.isalpha() for character in key) < 2:
                continue
            source_forms_by_scope[(record.document_id, record.section_path, key)].add(
                spelling
            )
        corroborated_variant_keys = {
            key
            for (
                _document_id,
                _section_path,
                key,
            ), spellings in source_forms_by_scope.items()
            if len(spellings) > 1
        }
        query_variant_keys = {
            _orthographic_key(label)
            for label in query_labels
            if sum(character.isalpha() for character in _orthographic_key(label)) >= 2
        }.intersection(corroborated_variant_keys)
        document_frequency: Counter[str] = Counter()
        for index, record in enumerate(scoped_records):
            if checkpoint is not None and index % 2048 == 0:
                checkpoint("terminology_lookup_record_scan")
            document_frequency.update(set(_tokens(" ".join(record.search_values))))
        record_scores: list[tuple[float, TerminologyEvidenceRecord, str]] = []
        for index, record in enumerate(scoped_records):
            if checkpoint is not None and index % 2048 == 0:
                checkpoint("terminology_lookup_record_score")
            label = " ".join(record.observed_identifier.casefold().split())
            exact_label = bool(label and label in query_labels)
            orthographic_variant = (
                not exact_label
                and record.record_kind == "literal_identifier_occurrence"
                and _orthographic_key(label) in query_variant_keys
                and len(
                    source_forms_by_scope.get(
                        (
                            record.document_id,
                            record.section_path,
                            _orthographic_key(label),
                        ),
                        (),
                    )
                )
                > 1
            )
            value_tokens = _tokens(" ".join(record.search_values))
            overlap = query_tokens.intersection(value_tokens)
            if (
                record.record_kind == "literal_identifier_occurrence"
                and not exact_label
                and not orthographic_variant
            ):
                continue
            if not exact_label and not orthographic_variant and not overlap:
                continue
            score = 10.0 if exact_label else (8.0 if orthographic_variant else 0.0)
            score += sum(
                math.log((len(scoped_records) + 1) / (document_frequency[token] + 1))
                + 1.0
                for token in overlap
            )
            if exact_label and record.record_kind == "explicit_definition_candidate":
                score += 2.0
            match_kind = (
                "exact_identifier"
                if exact_label
                else (
                    "source_corroborated_orthographic_variant"
                    if orthographic_variant
                    else "value_overlap"
                )
            )
            record_scores.append((score, record, match_kind))
        record_scores.sort(
            key=lambda item: (
                -item[0],
                item[1].document_id,
                item[1].page_number or 0,
                item[1].record_id,
            )
        )
        per_child: dict[str, tuple[float, TerminologyEvidenceRecord, str]] = {}
        mapped_count = 0
        orthographic_match_count = 0
        for index, (score, record, match_kind) in enumerate(record_scores):
            if checkpoint is not None and index % 2048 == 0:
                checkpoint("terminology_lookup_child_mapping")
            if match_kind == "source_corroborated_orthographic_variant":
                orthographic_match_count += 1
            child_ids = self._children_by_source_block.get(
                (record.document_id, record.source_block_id), ()
            )
            for child_id in child_ids:
                if mapped_count >= TERMINOLOGY_CHILD_MAPPING_LIMIT:
                    raise TerminologyAcquisitionError(
                        "terminology query child mapping ceiling exceeded"
                    )
                mapped_count += 1
                previous = per_child.get(child_id)
                if previous is None or score > previous[0]:
                    per_child[child_id] = (score, record, match_kind)
        ranked = sorted(
            per_child.items(),
            key=lambda item: (
                -item[1][0],
                item[1][1].document_id,
                self.store.get_child(item[0]).order,
                item[0],
            ),
        )
        candidates: list[HybridCandidate] = []
        for rank, (child_id, (score, record, match_kind)) in enumerate(
            ranked[:limit], start=1
        ):
            child = self.store.get_child(child_id)
            candidates.append(
                HybridCandidate(
                    rank=rank,
                    score=score,
                    chunk_id=child.chunk_id,
                    document_id=child.document_id,
                    parent_chunk_id=child.parent_chunk_id,
                    previous_chunk_id=child.previous_chunk_id,
                    next_chunk_id=child.next_chunk_id,
                    text=child.text,
                    section_path=child.section_path,
                    page_start=child.page_start,
                    page_end=child.page_end,
                    line_start=child.line_start,
                    line_end=child.line_end,
                    token_count=child.token_count,
                    fusion=FusionProvenance(rrf_score=0.0),
                    metadata={
                        "acquisition_channel": "terminology",
                        "terminology_record_id": record.record_id,
                        "terminology_record_kind": record.record_kind,
                        "terminology_match_kind": match_kind,
                        "terminology_support_state": record.support_state,
                        "terminology_source_content_hash": record.source_content_hash,
                        "terminology_parsed_artifact_id": record.parsed_artifact_id,
                        "terminology_source_block_id": record.source_block_id,
                        "terminology_source_page": record.page_number,
                        "terminology_native_sidecar_id": record.native_structure_sidecar_id,
                        "terminology_contract": TERMINOLOGY_ACQUISITION_CONTRACT,
                    },
                )
            )
        return TerminologyLookupResult(
            candidates=tuple(candidates),
            record_count=len(scoped_records),
            matched_record_count=len(record_scores),
            orthographic_match_count=orthographic_match_count,
            mapped_child_count=mapped_count,
            eligible_document_count=len(
                {record.document_id for record in scoped_records}
            ),
            scanned_block_count=self.scanned_block_count,
            elapsed_ms=int((time.perf_counter() - started) * 1000),
        )


def interleave_complementary_candidates(
    *,
    direct: tuple[HybridCandidate, ...],
    terminology: tuple[HybridCandidate, ...],
    c3: tuple[HybridCandidate, ...],
    limit: int = TERMINOLOGY_NOMINEE_LIMIT,
    preferred_document_ids: frozenset[str] = frozenset(),
) -> tuple[HybridCandidate, ...]:
    """Apply the frozen terminology-first unique nomination allocation."""
    if limit < 0 or limit > TERMINOLOGY_NOMINEE_LIMIT:
        raise ValueError("combined complementary nominee limit is invalid")
    if (
        len(terminology) > TERMINOLOGY_NOMINEE_LIMIT
        or len(c3) > TERMINOLOGY_NOMINEE_LIMIT
    ):
        raise ValueError("per-channel complementary nominee ceiling exceeded")
    direct_ids = {item.chunk_id for item in direct}
    by_channel = (terminology, c3)
    cursors = [0, 0]
    admitted: list[HybridCandidate] = []
    channels_by_id: dict[str, set[str]] = defaultdict(set)
    lineages_by_id: dict[str, list[dict[str, object]]] = defaultdict(list)
    for index, channel_candidates in enumerate(by_channel):
        channel_name = "terminology" if index == 0 else "c3"
        for channel_position, candidate in enumerate(channel_candidates, start=1):
            if candidate.chunk_id not in direct_ids:
                channels_by_id[candidate.chunk_id].add(channel_name)
                lineage: dict[str, object] = {
                    "channel": channel_name,
                    "original_channel_rank": candidate.rank,
                    "channel_position": channel_position,
                }
                if channel_name == "terminology":
                    lineage.update(
                        {
                            "record_id": candidate.metadata.get(
                                "terminology_record_id"
                            ),
                            "record_kind": candidate.metadata.get(
                                "terminology_record_kind"
                            ),
                            "match_kind": candidate.metadata.get(
                                "terminology_match_kind"
                            ),
                        }
                    )
                else:
                    lineage.update(
                        {
                            "dense_rank": candidate.fusion.dense_rank,
                            "lexical_rank": candidate.fusion.lexical_rank,
                        }
                    )
                lineages_by_id[candidate.chunk_id].append(lineage)
    seen = set(direct_ids)
    while (preferred_document_ids or len(admitted) < limit) and any(
        cursors[index] < len(by_channel[index]) for index in (0, 1)
    ):
        progressed = False
        for index in (0, 1):
            if cursors[index] >= len(by_channel[index]):
                continue
            progressed = True
            candidate = by_channel[index][cursors[index]]
            cursors[index] += 1
            if candidate.chunk_id in seen:
                continue
            if not preferred_document_ids and len(admitted) >= limit:
                break
            seen.add(candidate.chunk_id)
            admitted.append(candidate)
        if not progressed:
            break
    selected_candidates: list[HybridCandidate] = []
    terminology_metadata_fields = (
        "terminology_record_id",
        "terminology_record_kind",
        "terminology_match_kind",
        "terminology_support_state",
        "terminology_source_content_hash",
        "terminology_parsed_artifact_id",
        "terminology_source_block_id",
        "terminology_source_page",
        "terminology_native_sidecar_id",
        "terminology_contract",
    )
    terminology_by_id = {
        candidate.chunk_id: candidate
        for candidate in terminology
        if candidate.chunk_id not in direct_ids
    }
    if preferred_document_ids:
        admitted.sort(
            key=lambda candidate: candidate.document_id not in preferred_document_ids
        )
    for rank, candidate in enumerate(admitted[:limit], start=1):
        metadata = {
            **candidate.metadata,
            "acquisition_channels": sorted(channels_by_id[candidate.chunk_id]),
            "acquisition_lineages": lineages_by_id[candidate.chunk_id],
            "combined_nomination_rank": rank,
        }
        terminology_candidate = terminology_by_id.get(candidate.chunk_id)
        if terminology_candidate is not None:
            for field in terminology_metadata_fields:
                if field in terminology_candidate.metadata:
                    metadata[field] = terminology_candidate.metadata[field]
        selected_candidates.append(
            candidate.model_copy(update={"rank": rank, "metadata": metadata})
        )
    return tuple(selected_candidates)


__all__ = [
    "TERMINOLOGY_ACQUISITION_CONTRACT",
    "TERMINOLOGY_BLOCK_SCAN_LIMIT",
    "TERMINOLOGY_CHILD_MAPPING_LIMIT",
    "TERMINOLOGY_DOCUMENT_LIMIT",
    "TERMINOLOGY_NOMINEE_LIMIT",
    "TERMINOLOGY_RECORD_SCAN_LIMIT",
    "TERMINOLOGY_VALUE_RANKING_CONTRACT",
    "TerminologyAcquisitionError",
    "TerminologyAcquisitionIndex",
    "TerminologyEvidenceRecord",
    "TerminologyLookupResult",
    "interleave_complementary_candidates",
]

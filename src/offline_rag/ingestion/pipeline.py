"""Slice 1 ingestion pipeline: discover → parse/reuse → persist → commit."""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from offline_rag.config.models import AppSettings
from offline_rag.core.ids import (
    PARSER_SCHEMA_VERSION,
    artifact_bytes_hash,
    content_hash_from_path,
    corpus_id_from_entries,
    new_execution_id,
    parse_config_hash,
    parsed_artifact_id,
)
from offline_rag.core.observability import ObservabilityReporter, report_document_phase
from offline_rag.core.progress import ProgressReporter, report_progress
from offline_rag.domain.blocks import ParsedDocument, WarningCategory
from offline_rag.domain.corpus import (
    CorpusDocumentEntry,
    CorpusManifest,
    CorpusSourceEntry,
    CorpusState,
)
from offline_rag.domain.ingestion import (
    FileIngestionResult,
    FileIngestionStatus,
    IngestionReport,
    IngestionStatus,
)
from offline_rag.ingestion.base import DocumentParseError
from offline_rag.ingestion.discovery import (
    DiscoveredSource,
    DiscoveryError,
    discover_sources,
    validate_corpus_name,
)
from offline_rag.ingestion.docling_parser import DoclingPdfParser
from offline_rag.ingestion.docling_structure import (
    NativeStructureCaptureReceiptV1,
    load_docling_native_structure_sidecar,
    load_native_capture_receipt,
    seal_native_capture_receipt,
    write_docling_native_structure_sidecar,
    write_native_capture_receipt,
)
from offline_rag.ingestion.markdown_parser import MarkdownParser
from offline_rag.ingestion.persistence import (
    corpus_state_path,
    load_corpus_state,
    processed_artifact_relpath,
    try_load_reusable_artifact,
    write_corpus_manifest,
    write_corpus_state,
    write_parsed_document,
)
from offline_rag.ingestion.semantic_catalog import (
    SemanticCatalogStore,
    build_semantic_source_profile,
)
from offline_rag.ingestion.text_parser import TextParser

if TYPE_CHECKING:
    from offline_rag.generation.protocol import Generator

ParserFactory = Callable[[], object]


@dataclass(frozen=True)
class SourceIdentity:
    """Canonical source identity supplied by a trusted product spool."""

    document_id: str
    content_hash: str


class IngestionError(RuntimeError):
    pass


class DocumentIngestionError(IngestionError):
    """Supplied document cannot be accepted (client/document fault)."""


class OCRRequiredIngestionError(DocumentIngestionError):
    """PDF has no parsed content while OCR is disabled by policy."""


class InternalIngestionError(IngestionError):
    """Internal persistence/runtime failure during ingestion."""


def _parser_for_media(
    media_type: str,
    settings: AppSettings,
) -> tuple[str, str, object, bool]:
    if media_type == "text/plain":
        parser = TextParser()
        return parser.name, parser.version, parser, False
    if media_type == "text/markdown":
        parser = MarkdownParser()
        return parser.name, parser.version, parser, False
    if media_type == "application/pdf":
        parser = DoclingPdfParser(
            artifacts_path=settings.paths.docling_artifacts,
            strict_offline=settings.project.strict_offline,
            ocr_enabled=settings.parsing.pdf.ocr_enabled,
        )
        return parser.name, parser.version, parser, settings.parsing.pdf.ocr_enabled
    raise IngestionError(f"no parser for media type: {media_type}")


def _source_entry_from_parsed(
    *,
    source: DiscoveredSource,
    parsed: ParsedDocument,
    content_hash: str,
    artifact_hash: str,
    native_structure_sidecar_id: str | None = None,
    native_structure_sidecar_hash: str | None = None,
    native_capture_receipt_id: str | None = None,
    native_capture_receipt_hash: str | None = None,
) -> CorpusSourceEntry:
    assert parsed.parsed_artifact_id
    assert parsed.parse_config_hash
    return CorpusSourceEntry(
        source_path=source.source_path,
        source_content_hash=content_hash,
        document_id=parsed.document.document_id,
        parsed_artifact_id=parsed.parsed_artifact_id,
        parse_config_hash=parsed.parse_config_hash,
        processed_artifact=processed_artifact_relpath(parsed.parsed_artifact_id),
        source_name=source.source_name,
        source_media_type=source.media_type,
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
        block_count=len(parsed.blocks),
        processed_artifact_hash=artifact_hash,
        warnings_count=len(parsed.warnings),
        native_structure_sidecar_id=native_structure_sidecar_id,
        native_structure_sidecar_hash=native_structure_sidecar_hash,
        native_capture_receipt_id=native_capture_receipt_id,
        native_capture_receipt_hash=native_capture_receipt_hash,
    )


def _reject_empty_ocr_required_pdf(parsed: ParsedDocument) -> None:
    """Reject OCR-only PDFs without rejecting short or partial text output."""
    ocr_required = any(
        warning.category is WarningCategory.OCR_REQUIRED for warning in parsed.warnings
    )
    if ocr_required and not parsed.blocks:
        raise OCRRequiredIngestionError(
            "This PDF contains no extractable text. OCR is not enabled in this "
            "installation. Convert the PDF to a searchable document using an "
            "OCR tool, then upload it again."
        )


def _states_equivalent(left: CorpusState, right: CorpusState) -> bool:
    return (
        left.corpus_name == right.corpus_name
        and left.current_corpus_id == right.current_corpus_id
        and left.current_manifest == right.current_manifest
        and left.sources == right.sources
    )


def load_active_state(
    settings: AppSettings,
    corpus_name: str,
) -> CorpusState | None:
    path = corpus_state_path(settings.paths.corpora, corpus_name)
    if not path.exists():
        return None
    state = load_corpus_state(path)
    if state.corpus_name != corpus_name:
        raise IngestionError(
            f"corpus state name mismatch: state has {state.corpus_name!r}, "
            f"requested {corpus_name!r}"
        )
    manifest_path = Path(state.current_manifest)
    if not manifest_path.is_absolute():
        manifest_path = settings.paths.manifests / Path(state.current_manifest).name
    if not manifest_path.exists():
        raise IngestionError(
            f"active corpus state references missing manifest: {state.current_manifest}"
        )
    return state


@dataclass(frozen=True)
class PublishedEmptyParse:
    """Exact artifact authorized by an unchanged workspace publication."""

    artifact_id: str
    config_hash: str
    checksum: str


def run_ingestion(
    *,
    settings: AppSettings,
    inputs: list[Path],
    corpus_name: str = "default",
    recursive: bool = False,
    root: Path | None = None,
    source_name_by_path: Mapping[str, str] | None = None,
    trusted_identities: Mapping[str, SourceIdentity] | None = None,
    published_empty_parses: Mapping[str, PublishedEmptyParse] | None = None,
    on_progress: ProgressReporter | None = None,
    on_document_phase: ObservabilityReporter | None = None,
    semantic_enrichment_generator: Generator | None = None,
    capture_docling_native_structure: bool = False,
) -> IngestionReport:
    from offline_rag.ingestion.semantic_enrichment import (
        enrich_semantic_source_profile,
        semantic_enrichment_config_hash,
    )

    started = datetime.now(tz=UTC)
    run_id = new_execution_id(prefix="ingest")
    name = validate_corpus_name(corpus_name)

    try:
        discovered, skipped = discover_sources(inputs, recursive=recursive, root=root)
    except DiscoveryError as exc:
        completed = datetime.now(tz=UTC)
        return IngestionReport(
            run_id=run_id,
            corpus_name=name,
            status=IngestionStatus.FAILED,
            started_at=started,
            completed_at=completed,
            duration_ms=int((completed - started).total_seconds() * 1000),
            errors=[str(exc)],
            metadata={"failure_class": "document"},
        )

    if source_name_by_path:
        discovered = [
            DiscoveredSource(
                absolute_path=item.absolute_path,
                source_path=item.source_path,
                source_name=source_name_by_path.get(item.source_path, item.source_name),
                media_type=item.media_type,
            )
            for item in discovered
        ]

    previous = load_active_state(settings, name)
    previous_sources = dict(previous.sources) if previous else {}

    settings.paths.processed.mkdir(parents=True, exist_ok=True)
    settings.paths.manifests.mkdir(parents=True, exist_ok=True)

    file_results: list[FileIngestionResult] = []
    candidate_sources = dict(previous_sources)
    failed = False
    document_failed = False
    internal_failed = False
    added = updated = unchanged = parsed_count = reused_count = warned = 0
    blocks_total = 0

    # Cache Docling parser instance across PDFs.
    pdf_parser: DoclingPdfParser | None = None
    documents_total = len(discovered)
    report_progress(
        on_progress,
        step="parsing_documents",
        current=0,
        total=documents_total if documents_total > 0 else None,
        unit="documents",
    )

    def _note_document_progress() -> None:
        report_progress(
            on_progress,
            step="parsing_documents",
            current=len(file_results),
            total=documents_total if documents_total > 0 else None,
            unit="documents",
        )

    for source in discovered:
        file_started = datetime.now(tz=UTC)
        doc_id: str | None = None
        try:
            try:
                if trusted_identities is not None:
                    identity = trusted_identities.get(source.source_path)
                    if not isinstance(identity, SourceIdentity):
                        raise InternalIngestionError("trusted source identity missing")
                    doc_id = identity.document_id
                    content_hash = identity.content_hash
                    if (
                        not isinstance(content_hash, str)
                        or len(content_hash) != 64
                        or any(
                            character not in "0123456789abcdef"
                            for character in content_hash
                        )
                        or doc_id != f"doc_{content_hash}"
                    ):
                        raise InternalIngestionError(
                            "trusted source identity inconsistent"
                        )
                else:
                    content_hash = content_hash_from_path(source.absolute_path)
                    doc_id = f"doc_{content_hash}"
            except ValueError as exc:
                raise DocumentIngestionError("source file is empty") from exc
            except OSError as exc:
                raise InternalIngestionError("source read failed") from exc
            report_document_phase(
                on_document_phase,
                document_id=doc_id,
                source_name=source.source_name,
                phase="parsing",
            )
            try:
                parser_name, parser_version, parser, ocr_enabled = _parser_for_media(
                    source.media_type, settings
                )
            except IngestionError as exc:
                raise DocumentIngestionError(str(exc)) from exc
            if isinstance(parser, DoclingPdfParser):
                if pdf_parser is None:
                    pdf_parser = parser
                parser = pdf_parser

            if isinstance(parser, DoclingPdfParser):
                cfg_hash = parser.parse_config_hash()
            else:
                cfg_hash = parse_config_hash(
                    parser_name=parser_name,
                    parser_version=parser_version,
                    ocr_enabled=ocr_enabled,
                )
            artifact_id = parsed_artifact_id(doc_id, cfg_hash)

            reused = try_load_reusable_artifact(
                settings.paths.processed,
                artifact_id,
                expected_document_id=doc_id,
                expected_parse_config_hash=cfg_hash,
            )
            published_empty = (published_empty_parses or {}).get(doc_id)
            if published_empty is not None and (
                reused is None
                or artifact_id != published_empty.artifact_id
                or cfg_hash != published_empty.config_hash
                or reused[1] != published_empty.checksum
                or reused[0].document.content_hash != content_hash
                or reused[0].blocks
                or not any(
                    warning.category is WarningCategory.OCR_REQUIRED
                    for warning in reused[0].warnings
                )
            ):
                raise DocumentIngestionError(
                    "published non-searchable artifact failed verification"
                )
            prior_source_entry = previous_sources.get(source.source_path)
            native_sidecar = None
            native_sidecar_id: str | None = None
            native_sidecar_hash: str | None = None
            native_receipt_id: str | None = None
            native_receipt_hash: str | None = None
            native_receipt_metadata: dict[str, object] | None = None
            native_capture_result = None
            parsed_persistence_ms = 0
            if reused is not None:
                parsed, artifact_hash = reused
                if published_empty is None:
                    _reject_empty_ocr_required_pdf(parsed)
                status = FileIngestionStatus.REUSED
                reused_count += 1
                if capture_docling_native_structure and isinstance(
                    parser, DoclingPdfParser
                ):
                    try:
                        parsed_sha256 = hashlib.sha256(
                            parsed.model_dump_json().encode("utf-8")
                        ).hexdigest()
                        has_bound_sidecar = bool(
                            prior_source_entry is not None
                            and prior_source_entry.parsed_artifact_id == artifact_id
                            and prior_source_entry.native_structure_sidecar_id
                            and prior_source_entry.native_structure_sidecar_hash
                            and prior_source_entry.native_capture_receipt_id
                            and prior_source_entry.native_capture_receipt_hash
                        )
                        if has_bound_sidecar:
                            assert prior_source_entry is not None
                            native_sidecar = load_docling_native_structure_sidecar(
                                settings.paths.processed,
                                prior_source_entry.native_structure_sidecar_id,
                                parsed,
                                parsed_sha256=parsed_sha256,
                                model_artifact_root=settings.paths.docling_artifacts,
                            )
                            expected_sidecar_hash = (
                                "art_"
                                + hashlib.sha256(
                                    native_sidecar.model_dump_json().encode("utf-8")
                                ).hexdigest()
                            )
                            if (
                                prior_source_entry.native_structure_sidecar_hash
                                != expected_sidecar_hash
                            ):
                                raise ValueError(
                                    "native sidecar checksum does not match corpus state"
                                )
                            receipt = load_native_capture_receipt(
                                settings.paths.processed,
                                prior_source_entry.native_capture_receipt_id,
                                native_sidecar,
                            )
                            receipt_hash = artifact_bytes_hash(
                                receipt.model_dump_json().encode("utf-8")
                            )
                            if (
                                prior_source_entry.native_capture_receipt_hash
                                != receipt_hash
                            ):
                                raise ValueError(
                                    "native capture receipt checksum does not match corpus state"
                                )
                            native_sidecar_id = native_sidecar.sidecar_id
                            native_sidecar_hash = expected_sidecar_hash
                            native_receipt_id = receipt.receipt_id
                            native_receipt_hash = receipt_hash
                            native_receipt_metadata = {
                                "status": "reused",
                                "sidecar_id": native_sidecar_id,
                                "sidecar_hash": native_sidecar_hash,
                                "receipt_id": native_receipt_id,
                                "receipt_hash": native_receipt_hash,
                            }
                        else:
                            # An existing ParsedDocument can receive its first
                            # sidecar through one verified conversion. Existing
                            # sidecars are reused above without reconversion.
                            native_capture_result = parser.parse_with_native_structure(
                                source.absolute_path,
                                document_id=doc_id,
                                content_hash=content_hash,
                            )
                            captured_parsed = native_capture_result.parsed_document
                            if (
                                captured_parsed.model_dump_json()
                                != parsed.model_dump_json()
                            ):
                                raise ValueError(
                                    "native capture conversion differs from the reusable parsed artifact"
                                )
                            native_sidecar = native_capture_result.sidecar
                    except Exception as exc:
                        raise InternalIngestionError(
                            "native structure reuse or capture validation failed"
                        ) from exc
            else:
                try:
                    if isinstance(parser, DoclingPdfParser):
                        if capture_docling_native_structure:
                            native_capture_result = parser.parse_with_native_structure(
                                source.absolute_path,
                                document_id=doc_id,
                                content_hash=content_hash,
                            )
                            parsed = native_capture_result.parsed_document
                            native_sidecar = native_capture_result.sidecar
                        else:
                            parsed = parser.parse(
                                source.absolute_path,
                                document_id=doc_id,
                                content_hash=content_hash,
                            )
                    else:
                        try:
                            source_bytes = source.absolute_path.read_bytes()
                        except OSError as exc:
                            raise InternalIngestionError("source read failed") from exc
                        if not source_bytes:
                            raise DocumentIngestionError("source file is empty")
                        parsed = parser.parse(
                            source.absolute_path,
                            document_id=doc_id,
                            content_hash=content_hash,
                            source_bytes=source_bytes,
                        )
                except DocumentParseError as exc:
                    raise DocumentIngestionError("document parse failed") from exc
                except DocumentIngestionError:
                    raise
                except Exception as exc:
                    # Unexpected parser/runtime faults are internal, not client
                    # document faults, unless the adapter raised DocumentParseError.
                    raise InternalIngestionError("parser runtime failure") from exc
                # Ensure identity fields are set for native parsers too.
                parsed = parsed.model_copy(
                    update={
                        "parsed_artifact_id": artifact_id,
                        "parse_config_hash": cfg_hash,
                    }
                )
                _reject_empty_ocr_required_pdf(parsed)
                try:
                    persistence_started = time.perf_counter()
                    _, artifact_hash = write_parsed_document(
                        settings.paths.processed, parsed
                    )
                    parsed_persistence_ms = max(
                        0, int((time.perf_counter() - persistence_started) * 1000)
                    )
                except Exception as exc:
                    raise InternalIngestionError("artifact persistence failed") from exc
                status = FileIngestionStatus.PARSED
                parsed_count += 1

            if native_sidecar is not None and native_capture_result is not None:
                parsed_sha256 = hashlib.sha256(
                    parsed.model_dump_json().encode("utf-8")
                ).hexdigest()
                native_timing = dict(native_capture_result.telemetry.stage_durations_ms)
                native_timing["parsed_artifact_persistence"] = parsed_persistence_ms
                try:
                    sidecar_path, native_sidecar_hash = (
                        write_docling_native_structure_sidecar(
                            settings.paths.processed,
                            native_sidecar,
                            parsed,
                            parsed_sha256=parsed_sha256,
                            timing_sink_ms=native_timing,
                        )
                    )
                except Exception as exc:
                    raise InternalIngestionError(
                        "native structure sidecar publication failed"
                    ) from exc
                native_sidecar_id = native_sidecar.sidecar_id
                receipt = seal_native_capture_receipt(
                    NativeStructureCaptureReceiptV1(
                        schema_version="docling-native-capture-receipt-v1",
                        receipt_id="doccap_" + "0" * 64,
                        sidecar_id=native_sidecar_id,
                        sidecar_sha256=hashlib.sha256(
                            native_sidecar.model_dump_json().encode("utf-8")
                        ).hexdigest(),
                        source_sha256=content_hash,
                        parsed_sha256=parsed_sha256,
                        parse_config_hash=cfg_hash,
                        model_artifact_tree_sha256=(
                            native_sidecar.model_artifacts.tree_sha256
                        ),
                        stage_durations_ms=native_timing,
                        conversion_warning_count=(
                            native_capture_result.telemetry.conversion_warning_count
                        ),
                        conversion_warning_classes=(
                            native_capture_result.telemetry.conversion_warning_classes
                        ),
                        table_markdown_fallback_count=(
                            native_capture_result.telemetry.table_markdown_fallback_count
                        ),
                        unsupported_label_count=(
                            native_capture_result.telemetry.unsupported_label_count
                        ),
                    )
                )
                try:
                    receipt_path, receipt_hash = write_native_capture_receipt(
                        settings.paths.processed, receipt, native_sidecar
                    )
                except Exception as exc:
                    raise InternalIngestionError(
                        "native structure telemetry publication failed"
                    ) from exc
                native_receipt_id = receipt.receipt_id
                native_receipt_hash = receipt_hash
                native_receipt_metadata = {
                    "status": "captured",
                    "sidecar_id": native_sidecar_id,
                    "sidecar_hash": native_sidecar_hash,
                    "receipt_id": native_receipt_id,
                    "receipt_hash": native_receipt_hash,
                    "receipt_path": receipt_path.relative_to(
                        settings.paths.processed
                    ).as_posix(),
                    "sidecar_path": sidecar_path.relative_to(
                        settings.paths.processed
                    ).as_posix(),
                }

            if (
                native_sidecar is None
                and prior_source_entry is not None
                and prior_source_entry.parsed_artifact_id == artifact_id
            ):
                native_sidecar_id = prior_source_entry.native_structure_sidecar_id
                native_sidecar_hash = prior_source_entry.native_structure_sidecar_hash
                native_receipt_id = prior_source_entry.native_capture_receipt_id
                native_receipt_hash = prior_source_entry.native_capture_receipt_hash

            entry = _source_entry_from_parsed(
                source=source,
                parsed=parsed,
                content_hash=content_hash,
                artifact_hash=artifact_hash,
                native_structure_sidecar_id=native_sidecar_id,
                native_structure_sidecar_hash=native_sidecar_hash,
                native_capture_receipt_id=native_receipt_id,
                native_capture_receipt_hash=native_receipt_hash,
            )
            semantic_profile_status = "available"
            semantic_profile_failure: str | None = None
            semantic_profile_coverage: dict[str, object] | None = None
            try:
                catalog_store = SemanticCatalogStore(
                    settings.paths.processed, settings.paths.workspaces
                )
                deterministic_profile = catalog_store.save_profile(
                    build_semantic_source_profile(parsed)
                )
                if settings.semantic_enrichment.enabled:
                    enrichment_hash = semantic_enrichment_config_hash(
                        settings.semantic_enrichment
                    )
                    profile = catalog_store.find_profile_for_source(
                        document_id=entry.document_id,
                        content_hash=entry.source_content_hash,
                        parsed_artifact_id=entry.parsed_artifact_id,
                        parse_config_hash=entry.parse_config_hash,
                        model_config_hash=enrichment_hash,
                    )
                    if (
                        profile is not None
                        and profile.coverage is not None
                        and profile.coverage.status == "complete"
                    ):
                        semantic_profile_status = "enriched_cache_reused"
                    elif semantic_enrichment_generator is None:
                        semantic_profile_status = "deterministic_only"
                        semantic_profile_failure = "provider_unavailable"
                    else:
                        profile = enrich_semantic_source_profile(
                            parsed,
                            generator=semantic_enrichment_generator,
                            settings=settings.semantic_enrichment,
                            model_config_hash=enrichment_hash,
                            tokenizer_artifacts=settings.paths.tokenizer_artifacts,
                            checkpoint_root=settings.paths.processed,
                        )
                        profile = catalog_store.save_profile(profile)
                        semantic_profile_status = (
                            "enriched"
                            if profile.coverage
                            and profile.coverage.status == "complete"
                            else "enriched_partial"
                        )
                    if profile is not None and profile.coverage is not None:
                        semantic_profile_coverage = profile.coverage.model_dump(
                            mode="json"
                        )
                else:
                    profile = deterministic_profile
            except Exception as exc:
                # Enrichment is derived metadata. A profile failure must not
                # invalidate otherwise usable source evidence or publication.
                semantic_profile_status = "deterministic_only"
                semantic_profile_failure = type(exc).__name__
            prior = previous_sources.get(source.source_path)
            if prior is None:
                # New path; may still be content reuse.
                if any(
                    existing.document_id == entry.document_id
                    and existing.parsed_artifact_id == entry.parsed_artifact_id
                    for existing in previous_sources.values()
                ):
                    unchanged += 1
                else:
                    added += 1
            elif (
                prior.source_content_hash == entry.source_content_hash
                and prior.parsed_artifact_id == entry.parsed_artifact_id
            ):
                unchanged += 1
            else:
                updated += 1

            candidate_sources[source.source_path] = entry
            blocks_total += entry.block_count
            if entry.warnings_count:
                warned += 1
            duration = int((datetime.now(tz=UTC) - file_started).total_seconds() * 1000)
            file_results.append(
                FileIngestionResult(
                    source_path=source.source_path,
                    source_name=source.source_name,
                    absolute_path=str(source.absolute_path),
                    status=status,
                    document_id=entry.document_id,
                    parsed_artifact_id=entry.parsed_artifact_id,
                    parser_name=entry.parser_name,
                    parser_version=entry.parser_version,
                    block_count=entry.block_count,
                    warning_count=entry.warnings_count,
                    warnings=parsed.warnings,
                    duration_ms=duration,
                    processed_artifact=entry.processed_artifact,
                    metadata={
                        "semantic_profile_status": semantic_profile_status,
                        **(
                            {"native_structure_capture": native_receipt_metadata}
                            if native_receipt_metadata is not None
                            else {}
                        ),
                        **(
                            {"semantic_profile_coverage": semantic_profile_coverage}
                            if semantic_profile_coverage is not None
                            else {}
                        ),
                        **(
                            {"semantic_profile_failure_class": semantic_profile_failure}
                            if semantic_profile_failure
                            else {}
                        ),
                    },
                )
            )
            report_document_phase(
                on_document_phase,
                document_id=entry.document_id,
                source_name=source.source_name,
                phase="parsed",
            )
            _note_document_progress()
        except DocumentIngestionError as exc:
            failed = True
            document_failed = True
            duration = int((datetime.now(tz=UTC) - file_started).total_seconds() * 1000)
            file_results.append(
                FileIngestionResult(
                    source_path=source.source_path,
                    source_name=source.source_name,
                    absolute_path=str(source.absolute_path),
                    status=FileIngestionStatus.FAILED,
                    document_id=doc_id,
                    duration_ms=duration,
                    error=str(exc),
                    metadata={
                        "failure_class": "document",
                        **(
                            {"failure_reason": "ocr_required"}
                            if isinstance(exc, OCRRequiredIngestionError)
                            else {}
                        ),
                    },
                )
            )
            if doc_id is not None:
                phase = "requires_ocr" if "ocr" in str(exc).lower() else "failed"
                report_document_phase(
                    on_document_phase,
                    document_id=doc_id,
                    source_name=source.source_name,
                    phase=phase,
                )
            _note_document_progress()
        except InternalIngestionError as exc:
            failed = True
            internal_failed = True
            duration = int((datetime.now(tz=UTC) - file_started).total_seconds() * 1000)
            file_results.append(
                FileIngestionResult(
                    source_path=source.source_path,
                    source_name=source.source_name,
                    absolute_path=str(source.absolute_path),
                    status=FileIngestionStatus.FAILED,
                    document_id=doc_id,
                    duration_ms=duration,
                    error=str(exc),
                    metadata={"failure_class": "internal"},
                )
            )
            if doc_id is not None:
                report_document_phase(
                    on_document_phase,
                    document_id=doc_id,
                    source_name=source.source_name,
                    phase="failed",
                )
            _note_document_progress()
        except Exception as exc:
            # Unknown faults are internal — never present as client document errors.
            failed = True
            internal_failed = True
            duration = int((datetime.now(tz=UTC) - file_started).total_seconds() * 1000)
            file_results.append(
                FileIngestionResult(
                    source_path=source.source_path,
                    source_name=source.source_name,
                    absolute_path=str(source.absolute_path),
                    status=FileIngestionStatus.FAILED,
                    document_id=doc_id,
                    duration_ms=duration,
                    error=str(exc),
                    metadata={"failure_class": "internal"},
                )
            )
            if doc_id is not None:
                report_document_phase(
                    on_document_phase,
                    document_id=doc_id,
                    source_name=source.source_name,
                    phase="failed",
                )
            _note_document_progress()

    completed = datetime.now(tz=UTC)
    duration_ms = int((completed - started).total_seconds() * 1000)

    if failed:
        if internal_failed:
            failure_class = "internal"
        elif document_failed:
            failure_class = "document"
        else:
            failure_class = "internal"
        return IngestionReport(
            run_id=run_id,
            corpus_name=name,
            status=IngestionStatus.FAILED,
            started_at=started,
            completed_at=completed,
            duration_ms=duration_ms,
            files_discovered=len(discovered),
            files_parsed=parsed_count,
            files_reused=reused_count,
            files_added=added,
            files_updated=updated,
            files_unchanged=unchanged,
            files_failed=sum(
                1 for item in file_results if item.status == FileIngestionStatus.FAILED
            ),
            files_warned=warned,
            blocks_total=blocks_total,
            unsupported_files_skipped=skipped,
            files=file_results,
            errors=["one or more sources failed; active corpus state was not updated"],
            metadata={
                "failure_class": failure_class,
                **(
                    {"failure_reason": "ocr_required"}
                    if any(
                        item.metadata.get("failure_reason") == "ocr_required"
                        for item in file_results
                    )
                    else {}
                ),
            },
        )

    # Build full-corpus snapshot from candidate_sources.
    # Use a corpus-level parse hash that ignores per-file parser differences by
    # hashing the sorted set of per-source parse configs + schema.
    parse_identity = {
        "parser_schema_version": PARSER_SCHEMA_VERSION,
        "ocr_enabled": settings.parsing.pdf.ocr_enabled,
        "sources": sorted(
            {
                entry.source_path: {
                    "document_id": entry.document_id,
                    "parse_config_hash": entry.parse_config_hash,
                    "parsed_artifact_id": entry.parsed_artifact_id,
                }
                for entry in candidate_sources.values()
            }.items()
        ),
    }
    # Simpler stable config hash for corpus: schema + ocr + sorted artifact ids
    from offline_rag.core.ids import canonical_config_hash

    corpus_parse_hash = canonical_config_hash(
        {
            "parser_schema_version": PARSER_SCHEMA_VERSION,
            "ocr_enabled": settings.parsing.pdf.ocr_enabled,
            "entries": [
                {
                    "document_id": entry.document_id,
                    "source_content_hash": entry.source_content_hash,
                    "parsed_artifact_id": entry.parsed_artifact_id,
                    "parse_config_hash": entry.parse_config_hash,
                    "processed_artifact_hash": entry.processed_artifact_hash,
                    **(
                        {
                            "native_structure_sidecar_id": entry.native_structure_sidecar_id,
                            "native_structure_sidecar_hash": entry.native_structure_sidecar_hash,
                        }
                        if entry.native_structure_sidecar_id is not None
                        else {}
                    ),
                }
                for entry in sorted(
                    candidate_sources.values(), key=lambda e: e.document_id
                )
            ],
        }
    )
    _ = parse_identity  # reserved for future diagnostics

    identities = [
        {
            "document_id": entry.document_id,
            "source_content_hash": entry.source_content_hash,
            "processed_artifact_hash": entry.processed_artifact_hash,
            "parsed_artifact_id": entry.parsed_artifact_id,
            **(
                {
                    "native_structure_sidecar_id": entry.native_structure_sidecar_id,
                    "native_structure_sidecar_hash": entry.native_structure_sidecar_hash,
                }
                if entry.native_structure_sidecar_id is not None
                else {}
            ),
        }
        for entry in candidate_sources.values()
    ]
    corpus_id = corpus_id_from_entries(
        schema_version="offline-rag-corpus-manifest-v1",
        parse_cfg_hash=corpus_parse_hash,
        document_identities=identities,
    )

    documents = [
        CorpusDocumentEntry(
            document_id=entry.document_id,
            source_path=entry.source_path,
            source_name=entry.source_name,
            source_content_hash=entry.source_content_hash,
            source_size_bytes=0,
            source_media_type=entry.source_media_type,
            parser_name=entry.parser_name,
            parser_version=entry.parser_version,
            block_count=entry.block_count,
            processed_artifact=entry.processed_artifact,
            processed_artifact_hash=entry.processed_artifact_hash,
            parsed_artifact_id=entry.parsed_artifact_id,
            parse_config_hash=entry.parse_config_hash,
            warnings_count=entry.warnings_count,
            native_structure_sidecar_id=entry.native_structure_sidecar_id,
            native_structure_sidecar_hash=entry.native_structure_sidecar_hash,
        )
        for entry in sorted(candidate_sources.values(), key=lambda e: e.source_path)
    ]
    size_by_path = {
        item.source_path: item.absolute_path.stat().st_size for item in discovered
    }
    prior_sizes: dict[str, int] = {}
    if previous is not None:
        try:
            from offline_rag.ingestion.persistence import load_corpus_manifest

            prior_manifest_path = (
                settings.paths.manifests / Path(previous.current_manifest).name
            )
            if prior_manifest_path.exists():
                prior_manifest = load_corpus_manifest(prior_manifest_path)
                prior_sizes = {
                    doc.source_path: doc.source_size_bytes
                    for doc in prior_manifest.documents
                }
        except OSError, ValueError, TypeError:
            prior_sizes = {}

    documents = [
        doc.model_copy(
            update={
                "source_size_bytes": size_by_path.get(
                    doc.source_path, prior_sizes.get(doc.source_path, 0)
                )
            }
        )
        for doc in documents
    ]

    parser_environment: dict[str, object] = {
        "parser_schema_version": PARSER_SCHEMA_VERSION,
        "ocr_enabled": settings.parsing.pdf.ocr_enabled,
    }
    if any(
        entry.source_media_type == "application/pdf"
        for entry in candidate_sources.values()
    ):
        parser_environment["docling_pdf"] = DoclingPdfParser(
            artifacts_path=settings.paths.docling_artifacts,
            strict_offline=settings.project.strict_offline,
            ocr_enabled=settings.parsing.pdf.ocr_enabled,
        ).parser_stack_provenance()

    manifest = CorpusManifest(
        corpus_id=corpus_id,
        corpus_hash=corpus_id,
        created_at=completed,
        config_hash=corpus_parse_hash,
        documents=documents,
        parser_environment=parser_environment,
    )
    manifest_path = write_corpus_manifest(settings.paths.manifests, manifest)
    relative_manifest = f"manifests/{manifest_path.name}"

    new_state = CorpusState(
        corpus_name=name,
        current_corpus_id=corpus_id,
        current_manifest=relative_manifest,
        sources=candidate_sources,
        created_at=previous.created_at if previous else completed,
        updated_at=completed,
    )

    status = IngestionStatus.SUCCESS
    if previous is not None and _states_equivalent(
        previous.model_copy(
            update={
                "updated_at": previous.updated_at,
                "created_at": previous.created_at,
            }
        ),
        new_state.model_copy(
            update={
                "updated_at": previous.updated_at,
                "created_at": previous.created_at,
            }
        ),
    ):
        status = IngestionStatus.NO_OP
    else:
        # Compare without timestamps
        if previous is not None and (
            previous.current_corpus_id == new_state.current_corpus_id
            and previous.sources == new_state.sources
        ):
            status = IngestionStatus.NO_OP
        else:
            write_corpus_state(
                corpus_state_path(settings.paths.corpora, name), new_state
            )

    return IngestionReport(
        run_id=run_id,
        corpus_name=name,
        status=status,
        started_at=started,
        completed_at=completed,
        duration_ms=duration_ms,
        files_discovered=len(discovered),
        files_parsed=parsed_count,
        files_reused=reused_count,
        files_added=added,
        files_updated=updated,
        files_unchanged=unchanged,
        files_failed=0,
        files_warned=warned,
        blocks_total=blocks_total,
        unsupported_files_skipped=skipped,
        corpus_id=corpus_id,
        manifest_path=relative_manifest,
        files=file_results,
    )

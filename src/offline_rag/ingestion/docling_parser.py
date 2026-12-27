"""Docling PDF adapter translating Docling output into project-owned models."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version as distribution_version
from io import BytesIO
from pathlib import Path

from offline_rag.core.ids import (
    DOCLING_PDF_PARSER_VERSION,
    block_id_from_parts,
    parse_config_hash,
    parsed_artifact_id,
)
from offline_rag.domain.blocks import (
    ContentBlock,
    ContentType,
    ParsedDocument,
    ParseWarning,
    SourceLocator,
    WarningCategory,
)
from offline_rag.domain.documents import Document
from offline_rag.ingestion.base import DocumentParseError
from offline_rag.ingestion.docling_artifacts import require_docling_artifacts
from offline_rag.ingestion.docling_structure import DoclingNativeStructureSidecarV1


@dataclass(frozen=True)
class DoclingNativeStructureCaptureTelemetry:
    """Content-free measurements collected only during opt-in capture."""

    stage_durations_ms: dict[str, int]
    conversion_warning_count: int
    conversion_warning_classes: dict[str, int]
    table_markdown_fallback_count: int
    unsupported_label_count: int
    capture_failure_class: str | None = None


@dataclass(frozen=True)
class DoclingNativeStructureParseResult:
    """One parser result and its opt-in native-structure companion."""

    parsed_document: ParsedDocument
    sidecar: DoclingNativeStructureSidecarV1
    telemetry: DoclingNativeStructureCaptureTelemetry


class DoclingNativeStructureCaptureError(RuntimeError):
    """Optional capture failure, with a parsed result when conversion completed."""

    def __init__(
        self,
        failure_class: str,
        *,
        parsed_document: ParsedDocument | None = None,
    ) -> None:
        super().__init__(failure_class)
        self.failure_class = failure_class
        self.parsed_document = parsed_document


@dataclass(frozen=True, slots=True)
class PdfOutlineEntry:
    """One embedded PDF outline observation without parsed-page decoding."""

    ordinal: int
    level: int
    label: str
    original_label: str | None
    marker: str | None
    parent_ordinal: int | None
    physical_page_number: int | None
    destination_kind: str | None
    destination_x: float | None
    destination_y: float | None


@dataclass(frozen=True, slots=True)
class PdfOutlineReadResult:
    """Page count and authored outline observations from parser metadata."""

    page_count: int
    entries: tuple[PdfOutlineEntry, ...]


def read_pdf_outline_metadata(pdf_bytes: bytes) -> PdfOutlineReadResult:
    """Read PDF outline metadata while scheduling no physical page decoding."""
    from docling_parse.pdf_parser import (
        DoclingThreadedPdfParser,
        ThreadedPdfParserConfig,
    )

    parser = DoclingThreadedPdfParser(ThreadedPdfParserConfig(threads=1))
    key = parser.load(BytesIO(pdf_bytes), page_numbers=[])
    try:
        page_count = parser.page_count(key)
        if parser.scheduled_page_count(key) != 0:
            raise RuntimeError(
                "outline inspection unexpectedly scheduled page decoding"
            )
        annotations = parser.get_annotations(key)
        table_of_contents = (
            annotations.table_of_contents if annotations is not None else None
        )
        raw_entries = list(table_of_contents.iterate()) if table_of_contents else []
        entries: list[PdfOutlineEntry] = []
        stack: list[tuple[int, int]] = []
        for ordinal, (level, entry) in enumerate(raw_entries):
            while stack and stack[-1][0] >= level:
                stack.pop()
            parent_ordinal = stack[-1][1] if stack else None
            stack.append((level, ordinal))
            label = getattr(entry, "text", None)
            if not isinstance(label, str) or not label.strip():
                raise ValueError(
                    "PDF outline contains an entry without an authored label"
                )
            destination = getattr(entry, "destination", None)
            page_number = (
                getattr(destination, "page_no", None)
                if destination is not None
                else None
            )
            point = getattr(destination, "point", None) if destination else None
            kind = getattr(destination, "kind", None) if destination else None
            entries.append(
                PdfOutlineEntry(
                    ordinal=ordinal,
                    level=level,
                    label=label,
                    original_label=(
                        entry.orig
                        if isinstance(getattr(entry, "orig", None), str)
                        else None
                    ),
                    marker=(
                        entry.marker
                        if isinstance(getattr(entry, "marker", None), str)
                        else None
                    ),
                    parent_ordinal=parent_ordinal,
                    physical_page_number=(
                        page_number
                        if isinstance(page_number, int)
                        and not isinstance(page_number, bool)
                        else None
                    ),
                    destination_kind=(
                        getattr(kind, "value", str(kind)) if kind is not None else None
                    ),
                    destination_x=(
                        float(point.x)
                        if point is not None and point.x is not None
                        else None
                    ),
                    destination_y=(
                        float(point.y)
                        if point is not None and point.y is not None
                        else None
                    ),
                )
            )
        return PdfOutlineReadResult(page_count=page_count, entries=tuple(entries))
    finally:
        parser.unload(key)


class DoclingPdfParser:
    name = "docling_pdf"
    version = DOCLING_PDF_PARSER_VERSION

    def __init__(
        self,
        *,
        artifacts_path: Path,
        strict_offline: bool = True,
        ocr_enabled: bool = False,
    ) -> None:
        self.artifacts_path = Path(artifacts_path)
        self.strict_offline = strict_offline
        self.ocr_enabled = ocr_enabled
        self._converter = None

    def _build_converter(self):
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        resolved = require_docling_artifacts(self.artifacts_path)
        options = PdfPipelineOptions(
            artifacts_path=resolved,
            enable_remote_services=False,
            allow_external_plugins=False,
            do_ocr=self.ocr_enabled,
            do_table_structure=True,
            generate_page_images=False,
            generate_picture_images=False,
        )
        return DocumentConverter(
            format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
        )

    def _converter_instance(self):
        if self._converter is None:
            self._converter = self._build_converter()
        return self._converter

    def parser_stack_provenance(self) -> dict[str, str | bool]:
        """Return identity-bearing versions and policy for the active PDF stack."""
        return {
            "backend_identity": (
                "docling.backend.docling_parse_backend."
                "ThreadedDoclingParseDocumentBackend"
            ),
            "docling_version": distribution_version("docling"),
            "docling_core_version": distribution_version("docling-core"),
            "docling_parse_version": distribution_version("docling-parse"),
            "ocr_enabled": self.ocr_enabled,
        }

    def parse_config_hash(self) -> str:
        """Return the PDF parse identity including the resolved native stack."""
        return parse_config_hash(
            parser_name=self.name,
            parser_version=self.version,
            ocr_enabled=self.ocr_enabled,
            extra=self.parser_stack_provenance(),
        )

    def parse(
        self,
        path: Path,
        *,
        document_id: str,
        content_hash: str,
    ) -> ParsedDocument:
        parsed, _, _, _ = self._parse_document_with_native(
            path,
            document_id=document_id,
            content_hash=content_hash,
            capture_native_structure=False,
        )
        return parsed

    def parse_with_native_structure(
        self,
        path: Path,
        *,
        document_id: str,
        content_hash: str,
    ) -> DoclingNativeStructureParseResult:
        """Capture native Docling data from the same conversion as ParsedDocument.

        The expensive model checksum pass and native serialization are opt-in.
        The ordinary ``parse`` entry point remains the production default.
        """
        from offline_rag.ingestion.docling_structure import (
            build_docling_native_structure_sidecar,
            fingerprint_docling_artifacts,
        )

        source_sha256 = self._file_sha256(path)
        if source_sha256 != content_hash:
            raise ValueError(
                "source file checksum does not match the supplied identity"
            )
        try:
            artifact_root = require_docling_artifacts(self.artifacts_path)
            timing: dict[str, int] = {}
            started = time.perf_counter()
            model_artifacts_before = fingerprint_docling_artifacts(artifact_root)
            timing["model_artifact_hash_before"] = max(
                0, int((time.perf_counter() - started) * 1000)
            )
        except Exception as exc:
            # No conversion has started, so the caller may use the ordinary
            # parser once and preserve canonical ingestion without retrying it.
            raise DoclingNativeStructureCaptureError(
                "capture_preflight_failed"
            ) from exc
        parsed, docling_document, mapped_blocks, parser_telemetry = (
            self._parse_document_with_native(
                path,
                document_id=document_id,
                content_hash=content_hash,
                capture_native_structure=True,
            )
        )
        if self._file_sha256(path) != source_sha256:
            raise RuntimeError("source file changed during native structure capture")
        if parser_telemetry.capture_failure_class is not None:
            raise DoclingNativeStructureCaptureError(
                parser_telemetry.capture_failure_class,
                parsed_document=parsed,
            )
        try:
            started = time.perf_counter()
            model_artifacts_after = fingerprint_docling_artifacts(artifact_root)
            timing["model_artifact_hash_after"] = max(
                0, int((time.perf_counter() - started) * 1000)
            )
            if model_artifacts_before != model_artifacts_after:
                raise RuntimeError(
                    "Docling model artifacts changed during native capture"
                )
            parsed_sha256 = hashlib.sha256(
                parsed.model_dump_json().encode("utf-8")
            ).hexdigest()
            sidecar = build_docling_native_structure_sidecar(
                docling_document=docling_document,
                parsed=parsed,
                parsed_sha256=parsed_sha256,
                parser_stack=self.parser_stack_provenance(),
                model_artifacts=model_artifacts_before,
                parsed_block_ids_by_native_ref=mapped_blocks or {},
                timing_sink_ms=timing,
            )
            started = time.perf_counter()
            from offline_rag.ingestion.docling_structure import (
                validate_docling_native_structure_sidecar,
            )

            validate_docling_native_structure_sidecar(
                sidecar, parsed, parsed_sha256=parsed_sha256
            )
            timing["sidecar_validation"] = max(
                0, int((time.perf_counter() - started) * 1000)
            )
        except Exception as exc:
            raise DoclingNativeStructureCaptureError(
                "capture_validation_failed", parsed_document=parsed
            ) from exc
        timing.update(parser_telemetry.stage_durations_ms)
        return DoclingNativeStructureParseResult(
            parsed_document=parsed,
            sidecar=sidecar,
            telemetry=DoclingNativeStructureCaptureTelemetry(
                stage_durations_ms=timing,
                conversion_warning_count=parser_telemetry.conversion_warning_count,
                conversion_warning_classes=parser_telemetry.conversion_warning_classes,
                table_markdown_fallback_count=(
                    parser_telemetry.table_markdown_fallback_count
                ),
                unsupported_label_count=parser_telemetry.unsupported_label_count,
            ),
        )

    @staticmethod
    def _file_sha256(path: Path) -> str:
        with Path(path).open("rb") as stream:
            return hashlib.file_digest(stream, "sha256").hexdigest()

    def _parse_document_with_native(
        self,
        path: Path,
        *,
        document_id: str,
        content_hash: str,
        capture_native_structure: bool,
    ) -> tuple[
        ParsedDocument,
        object | None,
        dict[str, list[str]] | None,
        DoclingNativeStructureCaptureTelemetry,
    ]:
        # Docling reads the path directly. The supplied digest is the trusted
        # source identity in the product path.
        # Converter construction / artifact faults propagate as unexpected runtime
        # errors (internal). Only typed conversion/input failures become
        # DocumentParseError (document_invalid).
        initialization_started = (
            time.perf_counter() if capture_native_structure else 0.0
        )
        converter_was_initialized = self._converter is not None
        converter = self._converter_instance()
        initialization_ms = (
            0
            if converter_was_initialized or not capture_native_structure
            else max(0, int((time.perf_counter() - initialization_started) * 1000))
        )
        from docling.datamodel.base_models import ConversionStatus
        from docling.exceptions import ConversionError

        conversion_started = time.perf_counter() if capture_native_structure else 0.0
        try:
            result = converter.convert(path)
        except ConversionError as exc:
            raise DocumentParseError("pdf document conversion failed") from exc

        status = getattr(result, "status", None)
        if status is ConversionStatus.FAILURE:
            raise DocumentParseError("pdf document conversion failed")
        conversion_ms = (
            max(0, int((time.perf_counter() - conversion_started) * 1000))
            if capture_native_structure
            else 0
        )
        docling_doc = result.document

        blocks: list[ContentBlock] = []
        warnings: list[ParseWarning] = []
        mapped_block_ids: dict[str, list[str]] | None = (
            {} if capture_native_structure else None
        )
        heading_stack: list[str] = []
        text_chars = 0
        table_markdown_fallback_count = 0
        unsupported_label_count = 0
        capture_failure_class: str | None = None
        projection_started = time.perf_counter() if capture_native_structure else 0.0

        from docling_core.types.doc import DocItemLabel, TableItem, TextItem

        for item, _level in docling_doc.iterate_items():
            label = getattr(item, "label", None)
            page_no = None
            if getattr(item, "prov", None):
                try:
                    page_no = int(item.prov[0].page_no)
                except (AttributeError, IndexError, TypeError, ValueError):
                    page_no = None

            locator = (
                SourceLocator(page_number=page_no) if page_no is not None else None
            )

            if label in {DocItemLabel.TITLE, DocItemLabel.SECTION_HEADER}:
                text = item.text.strip() if getattr(item, "text", None) else ""
                if not text:
                    continue
                # Reset stack for title; for section headers keep shallow hierarchy by text only.
                if label == DocItemLabel.TITLE:
                    heading_stack = [text]
                else:
                    # Approximate hierarchy: keep previous titles and append.
                    if heading_stack and heading_stack[-1] == text:
                        pass
                    else:
                        # Pop last heading when encountering a same-ish depth is unknown;
                        # keep a simple stack of recent headers for section_path inheritance.
                        if len(heading_stack) >= 3:
                            heading_stack = heading_stack[:1]
                        heading_stack.append(text)
                content_type = ContentType.HEADING
                body = text
                metadata: dict = {
                    "docling_label": str(
                        label.value if hasattr(label, "value") else label
                    )
                }
            elif label == DocItemLabel.LIST_ITEM:
                text = item.text.strip() if getattr(item, "text", None) else ""
                if not text:
                    continue
                content_type = ContentType.LIST
                body = f"- {text}"
                metadata = {}
            elif label == DocItemLabel.CODE:
                text = item.text if getattr(item, "text", None) else ""
                if not text.strip():
                    continue
                content_type = ContentType.CODE
                body = text
                metadata = {}
            elif isinstance(item, TableItem) or label == DocItemLabel.TABLE:
                try:
                    body = item.export_to_markdown(doc=docling_doc)
                except (AttributeError, TypeError, ValueError, RuntimeError):
                    if capture_native_structure:
                        table_markdown_fallback_count += 1
                    body = getattr(item, "text", None) or " "
                if not str(body).strip():
                    continue
                content_type = ContentType.TABLE
                body = str(body).strip()
                metadata = {}
            elif isinstance(item, TextItem) or label in {
                DocItemLabel.TEXT,
                DocItemLabel.PARAGRAPH,
                DocItemLabel.CAPTION,
                DocItemLabel.FOOTNOTE,
                DocItemLabel.PAGE_HEADER,
                DocItemLabel.PAGE_FOOTER,
            }:
                text = item.text.strip() if getattr(item, "text", None) else ""
                if not text:
                    continue
                content_type = ContentType.TEXT
                body = text
                metadata = {}
            else:
                text = getattr(item, "text", None)
                if not text or not str(text).strip():
                    continue
                content_type = ContentType.TEXT
                body = str(text).strip()
                metadata = {
                    "docling_label": str(
                        label.value if hasattr(label, "value") else label
                    ),
                }
                warnings.append(
                    ParseWarning(
                        category=WarningCategory.UNSUPPORTED_STRUCTURE,
                        message=f"Mapped unsupported Docling label to text: {label}",
                        source_path=path.name,
                    )
                )
                if capture_native_structure:
                    unsupported_label_count += 1

            text_chars += len(body)
            order = len(blocks)
            section_path = list(heading_stack)
            # Heading block's section_path includes itself.
            block = ContentBlock(
                id=block_id_from_parts(document_id, order, content_type.value, body),
                document_id=document_id,
                order=order,
                content_type=content_type,
                text=body,
                page_number=page_no,
                section_path=section_path,
                source_locator=locator,
                metadata=metadata,
            )
            blocks.append(block)
            if capture_native_structure:
                try:
                    native_ref = getattr(item, "self_ref", None)
                except (
                    AttributeError,
                    IndexError,
                    KeyError,
                    OSError,
                    RuntimeError,
                    TypeError,
                    ValueError,
                ):
                    capture_failure_class = "native_element_mapping_failed"
                else:
                    if isinstance(native_ref, str) and native_ref:
                        assert mapped_block_ids is not None
                        mapped_block_ids.setdefault(native_ref, []).append(block.id)

        if text_chars < 40 and not self.ocr_enabled:
            warnings.append(
                ParseWarning(
                    category=WarningCategory.OCR_REQUIRED,
                    message=(
                        "PDF appears to contain little or no machine-readable text. "
                        "OCR is disabled by current parsing policy. "
                        "Re-ingest with parsing.pdf.ocr_enabled=true if appropriate."
                    ),
                    source_path=path.name,
                )
            )

        stack_provenance = self.parser_stack_provenance()
        cfg_hash = self.parse_config_hash()
        artifact_id = parsed_artifact_id(document_id, cfg_hash)
        document = Document(
            document_id=document_id,
            source_uri=path.name,
            title=path.stem,
            mime_type="application/pdf",
            content_hash=content_hash,
            ingested_at=datetime(1970, 1, 1, tzinfo=UTC),
            parser_version=self.version,
            metadata={
                "parser_name": self.name,
                "docling_version": stack_provenance["docling_version"],
                "ocr_enabled": self.ocr_enabled,
                "parser_stack": stack_provenance,
            },
        )
        parsed = ParsedDocument(
            document=document,
            blocks=blocks,
            parser_name=self.name,
            parser_version=self.version,
            warnings=warnings,
            parsed_artifact_id=artifact_id,
            parse_config_hash=cfg_hash,
            metadata={
                "docling_version": stack_provenance["docling_version"],
                "parser_stack": stack_provenance,
            },
        )
        projection_ms = (
            max(0, int((time.perf_counter() - projection_started) * 1000))
            if capture_native_structure
            else 0
        )
        warning_classes: dict[str, int] = {}
        warning_count = 0
        if capture_native_structure:
            try:
                for error in getattr(result, "errors", ()) or ():
                    warning_count += 1
                    class_name = type(error).__name__[:80]
                    warning_classes[class_name] = warning_classes.get(class_name, 0) + 1
            except Exception:  # noqa: BLE001 - telemetry is optional after parsing.
                # Conversion telemetry is supplementary. Once the canonical
                # ParsedDocument exists, a broken telemetry iterator must not
                # discard it or trigger a second conversion.
                warning_count = 0
                warning_classes = {}
                capture_failure_class = (
                    capture_failure_class or "conversion_telemetry_unavailable"
                )
        telemetry = DoclingNativeStructureCaptureTelemetry(
            stage_durations_ms={
                "converter_initialization": initialization_ms,
                "docling_conversion": conversion_ms if capture_native_structure else 0,
                "parsed_block_projection": projection_ms,
            },
            conversion_warning_count=warning_count,
            conversion_warning_classes=warning_classes,
            table_markdown_fallback_count=table_markdown_fallback_count,
            unsupported_label_count=unsupported_label_count,
            capture_failure_class=capture_failure_class,
        )
        return (
            parsed,
            docling_doc if capture_native_structure else None,
            mapped_block_ids,
            telemetry,
        )

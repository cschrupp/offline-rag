"""Associate supplementary Docling capture with the existing corpus source state."""

from pathlib import Path

from offline_rag.domain.blocks import ParsedDocument
from offline_rag.domain.corpus import CorpusSourceEntry
from offline_rag.ingestion.docling_parser import (
    DoclingNativeStructureParseResult,
    DoclingPdfParser,
)
from offline_rag.ingestion.docling_structure import (
    NativeStructureCaptureReceiptV1,
    load_docling_native_structure_sidecar,
    load_native_capture_receipt,
    seal_native_capture_receipt,
    write_docling_native_structure_sidecar,
    write_native_capture_receipt,
)
from offline_rag.ingestion.io import read_pinned_artifact


def retain_native_capture(
    root: Path,
    source_path: Path,
    parser: DoclingPdfParser,
    parsed: ParsedDocument,
    entry: CorpusSourceEntry,
    prior: CorpusSourceEntry | None,
    *,
    enabled: bool,
    result: DoclingNativeStructureParseResult | None,
    persistence_ms: int,
) -> tuple[CorpusSourceEntry, dict[str, object] | None]:
    """Verify, carry forward, or attach capture without changing corpus identity."""
    bindings = {}
    same_parse = (
        prior is not None and prior.parsed_artifact_id == entry.parsed_artifact_id
    )
    if same_parse and prior is not None:
        bindings = prior.model_dump(
            include={
                "native_structure_sidecar_id",
                "native_structure_sidecar_hash",
                "native_capture_receipt_id",
                "native_capture_receipt_hash",
            }
        )
    if not enabled:
        return entry.model_copy(update=bindings), None

    pinned = (
        prior.processed_artifact_hash
        if same_parse and prior is not None
        else entry.processed_artifact_hash
    )
    data = read_pinned_artifact(root, f"{entry.parsed_artifact_id}.json", pinned)
    if data != parsed.model_dump_json().encode("utf-8"):
        raise ValueError("parsed artifact bytes do not match the pinned capture source")
    parsed_sha256 = pinned.removeprefix("art_")
    if same_parse and prior is not None and prior.native_structure_sidecar_id:
        if not prior.native_capture_receipt_id:
            raise ValueError("native capture receipt is missing")
        sidecar = load_docling_native_structure_sidecar(
            root,
            prior.native_structure_sidecar_id,
            parsed,
            parsed_sha256=parsed_sha256,
            model_artifact_root=parser.artifacts_path,
            expected_digest=prior.native_structure_sidecar_hash,
        )
        load_native_capture_receipt(
            root,
            prior.native_capture_receipt_id,
            sidecar,
            expected_digest=prior.native_capture_receipt_hash,
        )
        return entry.model_copy(update=bindings), {"status": "reused", **bindings}

    if result is None:
        result = parser.parse_with_native_structure(
            source_path,
            document_id=entry.document_id,
            content_hash=entry.source_content_hash,
        )
    if result.parsed_document.model_dump_json().encode("utf-8") != data:
        raise ValueError(
            "native capture conversion differs from the pinned parsed artifact"
        )
    sidecar = result.sidecar
    telemetry = result.telemetry
    timing = {
        **telemetry.stage_durations_ms,
        "parsed_artifact_persistence": persistence_ms,
    }
    _, sidecar_digest = write_docling_native_structure_sidecar(
        root,
        sidecar,
        parsed,
        parsed_sha256=parsed_sha256,
        timing_sink_ms=timing,
    )
    receipt = seal_native_capture_receipt(
        NativeStructureCaptureReceiptV1(
            schema_version="docling-native-capture-receipt-v1",
            receipt_id="doccap_" + "0" * 64,
            sidecar_id=sidecar.sidecar_id,
            sidecar_sha256=sidecar_digest.removeprefix("art_"),
            source_sha256=entry.source_content_hash,
            parsed_sha256=parsed_sha256,
            parse_config_hash=entry.parse_config_hash,
            model_artifact_tree_sha256=sidecar.model_artifacts.tree_sha256,
            stage_durations_ms=timing,
            conversion_warning_count=telemetry.conversion_warning_count,
            conversion_warning_classes=telemetry.conversion_warning_classes,
            table_markdown_fallback_count=telemetry.table_markdown_fallback_count,
            unsupported_label_count=telemetry.unsupported_label_count,
        )
    )
    _, receipt_digest = write_native_capture_receipt(root, receipt, sidecar)
    bindings = {
        "native_structure_sidecar_id": sidecar.sidecar_id,
        "native_structure_sidecar_hash": sidecar_digest,
        "native_capture_receipt_id": receipt.receipt_id,
        "native_capture_receipt_hash": receipt_digest,
    }
    return entry.model_copy(update=bindings), {"status": "captured", **bindings}

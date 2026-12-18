"""Read-only, snapshot-bound source-native inspection."""

from __future__ import annotations

import hashlib

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.publication import ProductPublicationRegistry
from offline_rag.app.workspace.inspection_companion import InspectionCompanionStore
from offline_rag.app.workspace.models import WorkspaceStatus
from offline_rag.app.workspace.source_content import load_active_source_content
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.config.models import AppSettings
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import ParsedDocument
from offline_rag.ingestion.docling_parser import read_pdf_outline_metadata
from offline_rag.ingestion.docling_structure import (
    load_docling_native_structure_sidecar,
)
from offline_rag.ingestion.io import read_pinned_artifact
from offline_rag.ingestion.semantic_profile_discovery import source_identity_for_parsed
from offline_rag.ingestion.semantic_source_analysis import (
    analyze_native_document_structure,
)
from offline_rag.ingestion.source_native_navigation import (
    NavigationSourceBindingV1,
    build_source_native_navigation_projection,
)
from offline_rag.ingestion.source_native_terminology import (
    SourceNativeInspectionV3,
    build_source_native_inspection_v3,
    build_source_native_terminology_projection,
)


def load_source_inspection(
    settings: AppSettings,
    *,
    publication: ProductPublicationRegistry,
    workspace_id: str,
    source_id: str,
    expected_snapshot_id: str,
) -> SourceNativeInspectionV3:
    """Derive the source inspection products without modifying source artifacts."""
    record = WorkspaceStore(settings).get(workspace_id)
    if record.status is WorkspaceStatus.TOMBSTONED:
        raise AppError(
            ErrorCode.WORKSPACE_UNKNOWN,
            details=SafeErrorDetails(workspace_id=workspace_id),
        )
    if (
        record.current_snapshot_id is None
        or record.current_snapshot_id != expected_snapshot_id
    ):
        raise AppError(
            ErrorCode.SNAPSHOT_UNAVAILABLE,
            details=SafeErrorDetails(
                workspace_id=workspace_id,
                snapshot_id=expected_snapshot_id,
                reason="source_navigation_snapshot_mismatch",
            ),
        )
    source = next(
        (
            item
            for item in record.sources
            if item.active and item.source_id == source_id
        ),
        None,
    )
    if source is None or source.document_id is None or source.content_hash is None:
        raise AppError(
            ErrorCode.SOURCE_UNKNOWN,
            details=SafeErrorDetails(workspace_id=workspace_id, source_id=source_id),
        )

    try:
        snapshot = publication.resolve_snapshot(
            record.backing_corpus_name, record.current_snapshot_id
        )
        manifest_entry = next(
            (
                item
                for item in snapshot.corpus_manifest.documents
                if item.document_id == source.document_id
            ),
            None,
        )
        if (
            manifest_entry is None
            or manifest_entry.source_content_hash != source.content_hash
        ):
            raise ValueError("source does not match the current snapshot manifest")
        source_payload = load_active_source_content(
            settings, workspace_id=workspace_id, source_id=source_id
        )
        source_bytes = source_payload.data
        source_sha256 = hashlib.sha256(source_bytes).hexdigest()
        if source_sha256 != source.content_hash or (
            source.byte_size is not None and len(source_bytes) != source.byte_size
        ):
            raise ValueError("active source bytes do not match the workspace identity")
        if source_payload.content_type != "application/pdf":
            raise ValueError(
                "source-native PDF navigation is unavailable for this media type"
            )

        parsed_bytes = read_pinned_artifact(
            settings.paths.processed,
            f"{manifest_entry.parsed_artifact_id}.json",
            manifest_entry.processed_artifact_hash,
        )
        if artifact_bytes_hash(parsed_bytes) != manifest_entry.processed_artifact_hash:
            raise ValueError("parsed artifact checksum mismatch")
        parsed = ParsedDocument.model_validate_json(parsed_bytes)
        if (
            parsed.document.document_id != source.document_id
            or parsed.document.content_hash != source.content_hash
            or parsed.parsed_artifact_id != manifest_entry.parsed_artifact_id
            or parsed.parse_config_hash != manifest_entry.parse_config_hash
        ):
            raise ValueError("parsed document identity does not match the snapshot")
        parsed_sha256 = hashlib.sha256(parsed_bytes).hexdigest()
        source_identity = source_identity_for_parsed(
            parsed, parsed_sha256=parsed_sha256
        )

        outline = read_pdf_outline_metadata(source_bytes)
        selected_companion_id = getattr(record, "inspection_companion_id", None)
        companion_status = "unavailable"
        companion_binding = None
        selection_invalid = False
        if selected_companion_id is not None:
            try:
                companion, _companion_digest = InspectionCompanionStore(settings).load(
                    selected_companion_id,
                    expected_workspace_id=workspace_id,
                    expected_snapshot_id=record.current_snapshot_id,
                )
                companion_status = "available"
                companion_binding = next(
                    (
                        item
                        for item in companion.sources
                        if item.workspace_source_id == source_id
                    ),
                    None,
                )
                if companion_binding is not None and (
                    companion_binding.source_version != source.version
                    or companion_binding.source != source_identity
                ):
                    raise ValueError(
                        "companion source version or parse binding conflicts"
                    )
            except OSError, ValueError, TypeError, RuntimeError:
                companion_status = "invalid"
                selection_invalid = True

        sidecar = None
        resolved_sidecar_sha256 = None
        native_status = "unavailable"
        if selection_invalid:
            native_status = "invalid"
        else:
            legacy_id = manifest_entry.native_structure_sidecar_id
            legacy_digest = manifest_entry.native_structure_sidecar_hash
            companion_id = (
                companion_binding.native_structure_sidecar_id
                if companion_binding is not None
                else None
            )
            companion_digest = (
                "art_" + companion_binding.native_structure_sidecar_sha256
                if companion_binding is not None
                else None
            )
            binding_conflict = bool(
                companion_id is not None
                and legacy_id is not None
                and (companion_id != legacy_id or companion_digest != legacy_digest)
            )
            if binding_conflict:
                companion_status = "conflict"
                native_status = "invalid"
            else:
                sidecar_id = companion_id or legacy_id
                sidecar_digest = companion_digest or legacy_digest
                if sidecar_id is not None:
                    try:
                        sidecar = load_docling_native_structure_sidecar(
                            settings.paths.processed,
                            sidecar_id,
                            parsed,
                            parsed_sha256=parsed_sha256,
                            expected_digest=sidecar_digest,
                        )
                        if companion_binding is not None:
                            from offline_rag.app.workspace.inspection_enrollment import (
                                _verify_provenance_artifact,
                            )

                            _verify_provenance_artifact(
                                settings,
                                binding=companion_binding,
                                sidecar=sidecar,
                            )
                        resolved_sidecar_sha256 = sidecar_digest.removeprefix("art_")
                        native_status = "available"
                    except OSError, ValueError, TypeError, RuntimeError:
                        sidecar = None
                        resolved_sidecar_sha256 = None
                        native_status = "invalid"
                        companion_status = (
                            "invalid" if companion_id is not None else companion_status
                        )
        binding = NavigationSourceBindingV1(
            workspace_id=workspace_id,
            workspace_revision=record.revision,
            snapshot_id=record.current_snapshot_id,
            source_id=source_id,
            source_version=source.version,
            source=source_identity,
            native_structure_sidecar_id=(sidecar.sidecar_id if sidecar else None),
            native_structure_sidecar_sha256=resolved_sidecar_sha256,
        )
        native_analysis = (
            analyze_native_document_structure(
                sidecar, parsed, parsed_sha256=parsed_sha256
            )
            if sidecar is not None
            else None
        )
        navigation = build_source_native_navigation_projection(
            source_binding=binding,
            parsed=parsed,
            page_count=outline.page_count,
            outline_entries=outline.entries,
            native_headings=native_analysis.headings if native_analysis else (),
            native_structure_sidecar_id=(
                native_analysis.native_structure_sidecar_id if native_analysis else None
            ),
        )
        terminology = build_source_native_terminology_projection(
            source_binding=binding,
            parsed=parsed,
            native_analysis=native_analysis,
            navigation=navigation,
            native_structure_status=native_status,
        )
        return build_source_native_inspection_v3(
            navigation,
            terminology,
            inspection_companion_id=selected_companion_id,
            inspection_companion_status=companion_status,
        )
    except AppError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError) as exc:
        raise AppError(
            ErrorCode.SNAPSHOT_UNAVAILABLE,
            details=SafeErrorDetails(
                workspace_id=workspace_id,
                snapshot_id=expected_snapshot_id,
                source_id=source_id,
                reason="source_navigation_unavailable",
            ),
        ) from exc

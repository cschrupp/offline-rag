"""Explicit enrollment of verified native sidecars into workspace inspection."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.publication import ProductPublicationRegistry
from offline_rag.app.workspace.inspection_companion import (
    InspectionCompanionStore,
    InspectionCompanionV1,
    InspectionProvenanceV1,
    InspectionSourceBindingV1,
    build_inspection_companion,
)
from offline_rag.app.workspace.leases import WorkspaceMutationLease
from offline_rag.app.workspace.models import (
    SourceVersionRecord,
    WorkspaceRecord,
    WorkspaceStatus,
)
from offline_rag.app.workspace.source_content import load_active_source_content
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.config.models import AppSettings
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import ParsedDocument
from offline_rag.domain.corpus import (
    CorpusDocumentEntry,
    CorpusManifest,
    CorpusSourceEntry,
    CorpusState,
)
from offline_rag.domain.ingestion import IngestionReport
from offline_rag.ingestion.docling_structure import (
    DoclingNativeStructureSidecarV1,
    load_docling_native_structure_sidecar,
    load_native_capture_receipt,
)
from offline_rag.ingestion.io import read_pinned_artifact
from offline_rag.ingestion.persistence import (
    corpus_state_path,
    load_corpus_manifest,
    load_corpus_state,
)
from offline_rag.ingestion.semantic_profile_discovery import (
    source_identity_for_parsed,
)


@dataclass(frozen=True)
class InspectionEnrollmentResult:
    workspace_id: str
    source_id: str
    snapshot_id: str
    inspection_companion_id: str
    inspection_companion_sha256: str
    workspace_revision: int
    provenance_kind: str
    idempotent: bool


@dataclass(frozen=True)
class InspectionCompanionPreparation:
    """Supplementary companion ready to select with a candidate publication."""

    inspection_companion_id: str | None
    inspection_companion_sha256: str | None
    status: str
    reason: str | None = None


def _verify_carried_binding(
    settings: AppSettings,
    *,
    binding: InspectionSourceBindingV1,
    source: SourceVersionRecord | None,
    manifest_entry: CorpusDocumentEntry | None,
    state_entry: CorpusSourceEntry | None,
    workspace_id: str,
) -> None:
    """Revalidate an old binding before it is carried to a new snapshot."""
    if source is None or not isinstance(manifest_entry, CorpusDocumentEntry):
        raise ValueError("carried source is missing from the new snapshot")
    if state_entry is None:
        raise ValueError("carried source is missing from the candidate corpus state")
    if (
        not source.active
        or source.version != binding.source_version
        or source.document_id != binding.source.document_id
        or source.content_hash != binding.source.source_sha256
    ):
        raise ValueError("carried source version no longer matches the binding")
    source_payload = load_active_source_content(
        settings,
        workspace_id=workspace_id,
        source_id=binding.workspace_source_id,
    )
    if hashlib.sha256(source_payload.data).hexdigest() != binding.source.source_sha256:
        raise ValueError("carried workspace source bytes changed")
    if (
        state_entry.document_id != binding.source.document_id
        or state_entry.source_content_hash != binding.source.source_sha256
        or state_entry.parsed_artifact_id != binding.source.parsed_artifact_id
        or state_entry.parse_config_hash != binding.source.parse_config_hash
        or state_entry.processed_artifact_hash.removeprefix("art_")
        != binding.source.parsed_sha256
        or manifest_entry.source_content_hash != binding.source.source_sha256
        or manifest_entry.parsed_artifact_id != binding.source.parsed_artifact_id
        or manifest_entry.parse_config_hash != binding.source.parse_config_hash
        or manifest_entry.processed_artifact_hash != state_entry.processed_artifact_hash
    ):
        raise ValueError("carried source parse identity changed")
    parsed_bytes = read_pinned_artifact(
        settings.paths.processed,
        f"{binding.source.parsed_artifact_id}.json",
        state_entry.processed_artifact_hash,
    )
    parsed_sha256 = hashlib.sha256(parsed_bytes).hexdigest()
    parsed = ParsedDocument.model_validate_json(parsed_bytes)
    if (
        source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
        != binding.source
    ):
        raise ValueError("carried parsed artifact identity conflicts")
    sidecar_digest = f"art_{binding.native_structure_sidecar_sha256}"
    sidecar = load_docling_native_structure_sidecar(
        settings.paths.processed,
        binding.native_structure_sidecar_id,
        parsed,
        parsed_sha256=parsed_sha256,
        expected_digest=sidecar_digest,
    )
    legacy_id = manifest_entry.native_structure_sidecar_id
    legacy_digest = manifest_entry.native_structure_sidecar_hash
    if legacy_id is not None and (
        legacy_id != sidecar.sidecar_id or legacy_digest != sidecar_digest
    ):
        raise ValueError("carried binding conflicts with legacy snapshot binding")
    _verify_provenance_artifact(settings, binding=binding, sidecar=sidecar)


def verified_companion_bindings(
    settings: AppSettings,
    *,
    workspace_id: str,
    companion: InspectionCompanionV1,
    active_sources: Sequence[SourceVersionRecord],
    manifest: CorpusManifest,
    state: CorpusState,
) -> tuple[list[InspectionSourceBindingV1], bool]:
    """Retain only exact bindings that still validate under a selected snapshot."""
    source_by_id = {item.source_id: item for item in active_sources if item.active}
    manifest_by_document = {item.document_id: item for item in manifest.documents}
    state_by_document = {item.document_id: item for item in state.sources.values()}
    verified: list[InspectionSourceBindingV1] = []
    incomplete = False
    for binding in companion.sources:
        source = source_by_id.get(binding.workspace_source_id)
        if source is None:
            continue
        manifest_entry = manifest_by_document.get(binding.source.document_id)
        state_entry = state_by_document.get(binding.source.document_id)
        candidate_binding = binding
        if source.version != binding.source_version:
            # A managed replacement can increment the workspace source version
            # while preserving the exact source bytes and parsed artifact. Carry
            # the sidecar only when the candidate publication proves those
            # identities are unchanged; _verify_carried_binding then rechecks
            # the raw bytes, parsed artifact and sidecar itself.
            same_parsed_source = (
                source.active
                and source.document_id == binding.source.document_id
                and source.content_hash == binding.source.source_sha256
                and manifest_entry is not None
                and state_entry is not None
                and manifest_entry.document_id == binding.source.document_id
                and manifest_entry.source_content_hash == binding.source.source_sha256
                and manifest_entry.parsed_artifact_id
                == binding.source.parsed_artifact_id
                and manifest_entry.parse_config_hash == binding.source.parse_config_hash
                and manifest_entry.processed_artifact_hash
                == state_entry.processed_artifact_hash
                and state_entry.document_id == binding.source.document_id
                and state_entry.source_content_hash == binding.source.source_sha256
                and state_entry.parsed_artifact_id == binding.source.parsed_artifact_id
                and state_entry.parse_config_hash == binding.source.parse_config_hash
                and state_entry.processed_artifact_hash.removeprefix("art_")
                == binding.source.parsed_sha256
            )
            if not same_parsed_source:
                incomplete = True
                continue
            candidate_binding = binding.model_copy(
                update={"source_version": source.version}
            )
        try:
            _verify_carried_binding(
                settings,
                binding=candidate_binding,
                source=source,
                manifest_entry=manifest_entry,
                state_entry=state_entry,
                workspace_id=workspace_id,
            )
        except OSError, ValueError, TypeError, RuntimeError:
            incomplete = True
            continue
        verified.append(candidate_binding)
    return verified, incomplete


def _binding_from_fresh_capture(
    settings: AppSettings,
    *,
    source: SourceVersionRecord,
    state_entry: CorpusSourceEntry | None,
    manifest_entry: CorpusDocumentEntry | None,
) -> InspectionSourceBindingV1:
    """Validate one fresh capture report against its candidate source binding."""
    if not isinstance(manifest_entry, CorpusDocumentEntry) or state_entry is None:
        raise ValueError("fresh capture is absent from the candidate publication")
    if (
        source.document_id != state_entry.document_id
        or source.content_hash != state_entry.source_content_hash
        or manifest_entry.document_id != state_entry.document_id
        or manifest_entry.source_content_hash != state_entry.source_content_hash
        or manifest_entry.parsed_artifact_id != state_entry.parsed_artifact_id
        or manifest_entry.parse_config_hash != state_entry.parse_config_hash
        or manifest_entry.processed_artifact_hash != state_entry.processed_artifact_hash
    ):
        raise ValueError("fresh capture source binding conflicts")
    if (
        not state_entry.native_structure_sidecar_id
        or not state_entry.native_structure_sidecar_hash
    ):
        raise ValueError("fresh capture sidecar binding is missing")
    if (
        not state_entry.native_capture_receipt_id
        or not state_entry.native_capture_receipt_hash
    ):
        raise ValueError("fresh capture receipt binding is missing")
    parsed_bytes = read_pinned_artifact(
        settings.paths.processed,
        f"{state_entry.parsed_artifact_id}.json",
        state_entry.processed_artifact_hash,
    )
    parsed_sha256 = hashlib.sha256(parsed_bytes).hexdigest()
    parsed = ParsedDocument.model_validate_json(parsed_bytes)
    source_identity = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    if (
        parsed.document.content_hash != source.content_hash
        or parsed.document.document_id != source.document_id
        or source_identity.parsed_artifact_id != state_entry.parsed_artifact_id
        or source_identity.parse_config_hash != state_entry.parse_config_hash
    ):
        raise ValueError("fresh parsed artifact does not match workspace source")
    sidecar = load_docling_native_structure_sidecar(
        settings.paths.processed,
        state_entry.native_structure_sidecar_id,
        parsed,
        parsed_sha256=parsed_sha256,
        expected_digest=state_entry.native_structure_sidecar_hash,
    )
    receipt = load_native_capture_receipt(
        settings.paths.processed,
        state_entry.native_capture_receipt_id,
        sidecar,
        expected_digest=state_entry.native_capture_receipt_hash,
    )
    provenance = InspectionProvenanceV1(
        kind="managed_capture",
        receipt_id=receipt.receipt_id,
        receipt_sha256=hashlib.sha256(
            read_pinned_artifact(
                settings.paths.processed,
                f"{receipt.receipt_id}.capture.json",
                state_entry.native_capture_receipt_hash,
            )
        ).hexdigest(),
    )
    return InspectionSourceBindingV1(
        workspace_source_id=source.source_id,
        source_version=source.version,
        source=source_identity,
        native_structure_sidecar_id=sidecar.sidecar_id,
        native_structure_sidecar_sha256=state_entry.native_structure_sidecar_hash.removeprefix(
            "art_"
        ),
        provenance=provenance,
    )


def _verify_provenance_artifact(
    settings: AppSettings,
    *,
    binding: InspectionSourceBindingV1,
    sidecar: DoclingNativeStructureSidecarV1,
) -> None:
    if binding.provenance.kind == "qualification_import":
        return
    if (
        binding.provenance.receipt_id is None
        or binding.provenance.receipt_sha256 is None
    ):
        raise ValueError("managed-capture provenance is incomplete")
    receipt_digest = f"art_{binding.provenance.receipt_sha256}"
    receipt = load_native_capture_receipt(
        settings.paths.processed,
        binding.provenance.receipt_id,
        sidecar,
        expected_digest=receipt_digest,
    )
    if receipt.sidecar_id != binding.native_structure_sidecar_id:
        raise ValueError("capture receipt sidecar identity conflicts")


def prepare_inspection_companion_for_publication(
    settings: AppSettings,
    *,
    previous_record: WorkspaceRecord,
    desired_sources: Sequence[SourceVersionRecord],
    candidate_snapshot_id: str,
    candidate_corpus_root: Path,
    candidate_manifest_root: Path,
    corpus_name: str,
    ingestion_report: IngestionReport,
) -> InspectionCompanionPreparation:
    """Prepare a snapshot-bound companion before its workspace commit.

    Only bindings from the prior selected companion and captures completed by
    this fresh-conversion request are eligible. Sidecars that happen to exist
    in corpus state are never discovered and enrolled implicitly.
    """
    state = load_corpus_state(corpus_state_path(candidate_corpus_root, corpus_name))
    if not state.current_manifest:
        raise ValueError("candidate corpus has no manifest")
    manifest_path = candidate_manifest_root / Path(state.current_manifest).name
    manifest = load_corpus_manifest(manifest_path)
    manifest_by_document = {item.document_id: item for item in manifest.documents}
    state_by_document = {item.document_id: item for item in state.sources.values()}
    desired_by_source = {
        item.source_id: item for item in desired_sources if item.active
    }
    desired_by_document = {
        item.document_id: item for item in desired_sources if item.active
    }

    bindings_by_source: dict[str, InspectionSourceBindingV1] = {}
    incomplete = False
    capture_outcomes = [
        (
            item.document_id,
            item.metadata.get("native_structure_capture_status"),
        )
        for item in ingestion_report.files
        if item.metadata.get("native_structure_capture_status") is not None
    ]
    successful_capture_statuses = {
        "captured",
        "reused",
        "existing_binding_retained",
    }
    if previous_record.inspection_companion_id is not None:
        try:
            previous_companion, _ = InspectionCompanionStore(settings).load(
                previous_record.inspection_companion_id,
                expected_workspace_id=previous_record.workspace_id,
                expected_snapshot_id=previous_record.current_snapshot_id,
            )
        except OSError, ValueError, TypeError, RuntimeError:
            previous_companion = None
            incomplete = True
        if previous_companion is not None:
            retained, has_invalid_bindings = verified_companion_bindings(
                settings,
                workspace_id=previous_record.workspace_id,
                companion=previous_companion,
                active_sources=list(desired_by_source.values()),
                manifest=manifest,
                state=state,
            )
            incomplete = incomplete or has_invalid_bindings
            bindings_by_source.update(
                {item.workspace_source_id: item for item in retained}
            )

    newly_captured = {
        item.document_id
        for item in ingestion_report.files
        if item.document_id
        and item.metadata.get("native_structure_capture_status") == "captured"
    }
    for document_id in sorted(newly_captured):
        source = desired_by_document.get(document_id)
        state_entry = state_by_document.get(document_id)
        manifest_entry = manifest_by_document.get(document_id)
        try:
            if source is None:
                raise ValueError("captured document is outside desired workspace set")
            binding = _binding_from_fresh_capture(
                settings,
                source=source,
                state_entry=state_entry,
                manifest_entry=manifest_entry,
            )
        except OSError, ValueError, TypeError, RuntimeError:
            incomplete = True
            continue
        bindings_by_source[source.source_id] = binding

    represented_document_ids: set[str] = set()
    for source_id in bindings_by_source:
        source = desired_by_source.get(source_id)
        if source is not None and source.document_id is not None:
            represented_document_ids.add(source.document_id)

    for document_id, status in capture_outcomes:
        if document_id is not None and document_id not in desired_by_document:
            continue
        if status in successful_capture_statuses:
            continue
        if document_id is None or document_id not in represented_document_ids:
            incomplete = True

    if not bindings_by_source:
        failed_capture = any(
            status == "failed_optional_capture"
            and (document_id is None or document_id in desired_by_document)
            for document_id, status in capture_outcomes
        )
        return InspectionCompanionPreparation(
            inspection_companion_id=None,
            inspection_companion_sha256=None,
            status="failed" if failed_capture else "unavailable",
            reason=(
                "native_capture_failed"
                if failed_capture
                else "no_verified_native_binding"
            ),
        )

    companion = build_inspection_companion(
        workspace_id=previous_record.workspace_id,
        snapshot_id=candidate_snapshot_id,
        sources=list(bindings_by_source.values()),
    )
    digest = InspectionCompanionStore(settings).save(companion)
    return InspectionCompanionPreparation(
        inspection_companion_id=companion.inspection_companion_id,
        inspection_companion_sha256=digest.removeprefix("art_"),
        status="partial" if incomplete else "available",
        reason="some_native_bindings_unavailable" if incomplete else None,
    )


def enroll_existing_native_sidecar(
    settings: AppSettings,
    *,
    publication: ProductPublicationRegistry,
    workspace_id: str,
    source_id: str,
    native_structure_sidecar_id: str,
    expected_revision: int,
    expected_snapshot_id: str,
    qualification_evidence_references: Sequence[str] = (),
) -> InspectionEnrollmentResult:
    """Verify and select one source sidecar without rebuilding retrieval data.

    Qualification evidence references are accepted only by this application
    service (there is no HTTP field or filesystem-path input). They are recorded
    as provenance for an explicitly imported retained artifact, not as a native
    conversion receipt.
    """
    if re.fullmatch(r"docstruct_[a-f0-9]{64}", native_structure_sidecar_id) is None:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="invalid_native_sidecar_id"),
        )
    if len(qualification_evidence_references) > 32 or any(
        not value or len(value) > 256 for value in qualification_evidence_references
    ):
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="invalid_qualification_evidence_reference"),
        )

    store = WorkspaceStore(settings)
    with WorkspaceMutationLease(settings, workspace_id) as lease:
        record = store.get(workspace_id)
        if record.status is WorkspaceStatus.TOMBSTONED:
            raise AppError(
                ErrorCode.WORKSPACE_UNKNOWN,
                details=SafeErrorDetails(workspace_id=workspace_id),
            )
        if record.revision != expected_revision:
            raise AppError(
                ErrorCode.WORKSPACE_CONFLICT,
                details=SafeErrorDetails(
                    workspace_id=workspace_id, reason="revision_conflict"
                ),
            )
        if record.current_snapshot_id != expected_snapshot_id:
            raise AppError(
                ErrorCode.WORKSPACE_CONFLICT,
                details=SafeErrorDetails(
                    workspace_id=workspace_id,
                    snapshot_id=expected_snapshot_id,
                    reason="snapshot_conflict",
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
                details=SafeErrorDetails(
                    workspace_id=workspace_id, source_id=source_id
                ),
            )

        try:
            snapshot = publication.resolve_snapshot(
                record.backing_corpus_name, expected_snapshot_id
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
                raise ValueError("source does not match current snapshot")
            state_path = corpus_state_path(
                settings.paths.corpora, record.backing_corpus_name
            )
            corpus_state = (
                load_corpus_state(state_path) if state_path.exists() else None
            )
            if corpus_state is None and not qualification_evidence_references:
                raise ValueError(
                    "managed sidecar enrollment requires current corpus state"
                )
            if corpus_state is not None:
                corpus_entry = next(
                    (
                        item
                        for item in corpus_state.sources.values()
                        if item.document_id == source.document_id
                    ),
                    None,
                )
                if (
                    corpus_entry is None
                    or corpus_entry.parsed_artifact_id
                    != manifest_entry.parsed_artifact_id
                    or corpus_entry.parse_config_hash
                    != manifest_entry.parse_config_hash
                    or corpus_entry.processed_artifact_hash
                    != manifest_entry.processed_artifact_hash
                ):
                    raise ValueError(
                        "current corpus parse binding conflicts with snapshot"
                    )
            source_payload = load_active_source_content(
                settings, workspace_id=workspace_id, source_id=source_id
            )
            source_bytes = source_payload.data
            source_sha256 = hashlib.sha256(source_bytes).hexdigest()
            if source_sha256 != source.content_hash:
                raise ValueError("active source bytes do not match workspace source")
            parsed_bytes = read_pinned_artifact(
                settings.paths.processed,
                f"{manifest_entry.parsed_artifact_id}.json",
                manifest_entry.processed_artifact_hash,
            )
            parsed_sha256 = hashlib.sha256(parsed_bytes).hexdigest()
            if parsed_sha256 != manifest_entry.processed_artifact_hash.removeprefix(
                "art_"
            ):
                raise ValueError("parsed artifact checksum mismatch")
            parsed = ParsedDocument.model_validate_json(parsed_bytes)
            if (
                parsed.document.document_id != source.document_id
                or parsed.document.content_hash != source.content_hash
                or parsed.parsed_artifact_id != manifest_entry.parsed_artifact_id
                or parsed.parse_config_hash != manifest_entry.parse_config_hash
            ):
                raise ValueError("parsed artifact binding does not match source")
            source_identity = source_identity_for_parsed(
                parsed, parsed_sha256=parsed_sha256
            )

            sidecar_bytes = read_pinned_artifact(
                settings.paths.processed,
                f"{native_structure_sidecar_id}.json",
                None,
            )
            sidecar_digest = artifact_bytes_hash(sidecar_bytes)
            sidecar_sha256 = sidecar_digest.removeprefix("art_")
            sidecar = load_docling_native_structure_sidecar(
                settings.paths.processed,
                native_structure_sidecar_id,
                parsed,
                parsed_sha256=parsed_sha256,
                expected_digest=sidecar_digest,
            )

            existing_bindings: list[InspectionSourceBindingV1] = []
            existing_companion = None
            existing_companion_digest = None
            existing_bindings_incomplete = False
            if record.inspection_companion_id is not None:
                if corpus_state is None:
                    raise ValueError(
                        "selected companion cannot be carried without current corpus state"
                    )
                existing_companion, existing_companion_digest = (
                    InspectionCompanionStore(settings).load(
                        record.inspection_companion_id,
                        expected_workspace_id=workspace_id,
                        expected_snapshot_id=expected_snapshot_id,
                    )
                )
                existing_bindings, existing_bindings_incomplete = (
                    verified_companion_bindings(
                        settings,
                        workspace_id=workspace_id,
                        companion=existing_companion,
                        active_sources=record.sources,
                        manifest=snapshot.corpus_manifest,
                        state=corpus_state,
                    )
                )
            old = next(
                (
                    item
                    for item in existing_bindings
                    if item.workspace_source_id == source_id
                ),
                None,
            )
            if (
                old is not None
                and not existing_bindings_incomplete
                and (
                    old.source_version == source.version
                    and old.source == source_identity
                    and old.native_structure_sidecar_id == sidecar.sidecar_id
                    and old.native_structure_sidecar_sha256 == sidecar_sha256
                )
            ):
                legacy_id = manifest_entry.native_structure_sidecar_id
                legacy_digest = manifest_entry.native_structure_sidecar_hash
                if legacy_id is not None and (
                    legacy_id != sidecar.sidecar_id or legacy_digest != sidecar_digest
                ):
                    raise ValueError(
                        "requested sidecar conflicts with the immutable legacy binding"
                    )
                return InspectionEnrollmentResult(
                    workspace_id=workspace_id,
                    source_id=source_id,
                    snapshot_id=expected_snapshot_id,
                    inspection_companion_id=existing_companion.inspection_companion_id,
                    inspection_companion_sha256=existing_companion_digest.removeprefix(
                        "art_"
                    ),
                    workspace_revision=record.revision,
                    provenance_kind=old.provenance.kind,
                    idempotent=True,
                )

            provenance = _verified_provenance(
                settings,
                corpus_name=record.backing_corpus_name,
                document_id=source.document_id,
                source_sha256=source_sha256,
                parsed_sha256=parsed_sha256,
                sidecar_id=sidecar.sidecar_id,
                sidecar_sha256=sidecar_sha256,
                qualification_evidence_references=qualification_evidence_references,
            )
            binding = InspectionSourceBindingV1(
                workspace_source_id=source.source_id,
                source_version=source.version,
                source=source_identity,
                native_structure_sidecar_id=sidecar.sidecar_id,
                native_structure_sidecar_sha256=sidecar_sha256,
                provenance=provenance,
            )

            legacy_id = manifest_entry.native_structure_sidecar_id
            legacy_digest = manifest_entry.native_structure_sidecar_hash
            if legacy_id is not None and (
                legacy_id != sidecar.sidecar_id or legacy_digest != sidecar_digest
            ):
                raise ValueError(
                    "requested sidecar conflicts with the immutable legacy binding"
                )

            if old is not None:
                existing_bindings.remove(old)
            existing_bindings.append(binding)
            companion = build_inspection_companion(
                workspace_id=workspace_id,
                snapshot_id=expected_snapshot_id,
                sources=existing_bindings,
            )
            companion_digest = InspectionCompanionStore(settings).save(companion)
            selected = store.select_inspection_companion(
                workspace_id,
                inspection_companion_id=companion.inspection_companion_id,
                expected_revision=expected_revision,
                expected_snapshot_id=expected_snapshot_id,
                lease=lease,
            )
            return InspectionEnrollmentResult(
                workspace_id=workspace_id,
                source_id=source_id,
                snapshot_id=expected_snapshot_id,
                inspection_companion_id=companion.inspection_companion_id,
                inspection_companion_sha256=companion_digest.removeprefix("art_"),
                workspace_revision=selected.revision,
                provenance_kind=provenance.kind,
                idempotent=False,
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
                    reason="inspection_sidecar_enrollment_unavailable",
                ),
            ) from exc


def _verified_provenance(
    settings: AppSettings,
    *,
    corpus_name: str,
    document_id: str,
    source_sha256: str,
    parsed_sha256: str,
    sidecar_id: str,
    sidecar_sha256: str,
    qualification_evidence_references: Sequence[str],
) -> InspectionProvenanceV1:
    state_path = corpus_state_path(settings.paths.corpora, corpus_name)
    if state_path.exists():
        state = load_corpus_state(state_path)
        entry = next(
            (
                item
                for item in state.sources.values()
                if item.document_id == document_id
            ),
            None,
        )
        if entry is not None and entry.native_structure_sidecar_id == sidecar_id:
            if entry.native_structure_sidecar_hash is None:
                raise ValueError("corpus source has no sidecar digest")
            if entry.native_structure_sidecar_hash.removeprefix("art_") != (
                sidecar_sha256
            ):
                raise ValueError("corpus source sidecar digest conflicts")
            if (
                entry.source_content_hash != source_sha256
                or entry.processed_artifact_hash.removeprefix("art_") != parsed_sha256
            ):
                raise ValueError("capture receipt source binding conflicts")
            if entry.native_capture_receipt_id and entry.native_capture_receipt_hash:
                receipt_bytes = read_pinned_artifact(
                    settings.paths.processed,
                    f"{entry.native_capture_receipt_id}.capture.json",
                    entry.native_capture_receipt_hash,
                )
                receipt_sha256 = hashlib.sha256(receipt_bytes).hexdigest()
                sidecar = load_docling_native_structure_sidecar(
                    settings.paths.processed,
                    sidecar_id,
                    ParsedDocument.model_validate_json(
                        read_pinned_artifact(
                            settings.paths.processed,
                            f"{entry.parsed_artifact_id}.json",
                            entry.processed_artifact_hash,
                        )
                    ),
                    parsed_sha256=parsed_sha256,
                    expected_digest=f"art_{sidecar_sha256}",
                )
                load_native_capture_receipt(
                    settings.paths.processed,
                    entry.native_capture_receipt_id,
                    sidecar,
                    expected_digest=entry.native_capture_receipt_hash,
                )
                # The operation ID is generated locally; the receipt remains the
                # authoritative capture provenance identity.
                return InspectionProvenanceV1(
                    kind="managed_capture",
                    receipt_id=entry.native_capture_receipt_id,
                    receipt_sha256=receipt_sha256,
                )

    if not qualification_evidence_references:
        raise ValueError(
            "existing sidecar has no verified capture or import provenance"
        )
    return InspectionProvenanceV1(
        kind="qualification_import",
        evidence_references=sorted(set(qualification_evidence_references)),
    )

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from offline_rag.app.errors import AppError
from offline_rag.app.workspace import inspection_enrollment
from offline_rag.app.workspace.inspection_companion import (
    InspectionCompanionStore,
    InspectionProvenanceV1,
    InspectionSourceBindingV1,
    build_inspection_companion,
)
from offline_rag.app.workspace.inspection_enrollment import (
    prepare_inspection_companion_for_publication,
    verified_companion_bindings,
)
from offline_rag.app.workspace.models import (
    SourceVersionRecord,
    WorkspaceRecord,
    WorkspaceStatus,
    new_empty_workspace,
)
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.config import load_settings
from offline_rag.domain.blocks import ParsedDocument
from offline_rag.domain.corpus import CorpusDocumentEntry
from offline_rag.domain.documents import Document
from offline_rag.ingestion.semantic_profile_discovery import (
    SourceIdentityV1,
    source_identity_for_parsed,
)


def _settings(tmp_path: Path):
    settings = load_settings(
        yaml_paths=[],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(tmp_path / "data"),
            "OFFLINE_RAG_MODELS_DIR": str(tmp_path / "models"),
            "OFFLINE_RAG_STRICT_OFFLINE": "false",
        },
    )
    settings.paths.processed.mkdir(parents=True, exist_ok=True)
    settings.paths.workspaces.mkdir(parents=True, exist_ok=True)
    return settings


def _binding(sidecar_suffix: str = "f") -> InspectionSourceBindingV1:
    return InspectionSourceBindingV1(
        workspace_source_id="src_fixture",
        source_version=1,
        source=SourceIdentityV1(
            document_id="doc_" + "a" * 64,
            source_sha256="a" * 64,
            parsed_artifact_id="parsed_" + "b" * 64,
            parsed_sha256="b" * 64,
            parse_config_hash="cfg_" + "c" * 64,
            parser_name="docling",
            parser_version="1.0",
        ),
        native_structure_sidecar_id="docstruct_" + sidecar_suffix * 64,
        native_structure_sidecar_sha256=sidecar_suffix * 64,
        provenance=InspectionProvenanceV1(
            kind="qualification_import",
            evidence_references=["sha256:" + "d" * 64],
        ),
    )


def test_companion_identity_is_deterministic_and_binds_all_source_artifacts() -> None:
    first = build_inspection_companion(
        workspace_id="ws_fixture", snapshot_id="snap_fixture", sources=[_binding()]
    )
    repeated = build_inspection_companion(
        workspace_id="ws_fixture", snapshot_id="snap_fixture", sources=[_binding()]
    )
    changed_sidecar = build_inspection_companion(
        workspace_id="ws_fixture",
        snapshot_id="snap_fixture",
        sources=[_binding("e")],
    )

    assert first.inspection_companion_id == repeated.inspection_companion_id
    assert first.inspection_companion_id != changed_sidecar.inspection_companion_id
    assert first.sources[0].source.parsed_artifact_id == "parsed_" + "b" * 64


def test_companion_rejects_incomplete_import_provenance() -> None:
    with pytest.raises(ValidationError):
        InspectionProvenanceV1(
            kind="qualification_import",
            evidence_references=[],
        )


@pytest.mark.parametrize(
    "unbound_status",
    [
        "failed_optional_capture",
        "not_captured_reused_parse",
        "existing_binding_retained",
        "reused",
    ],
)
def test_unverified_capture_outcome_keeps_mixed_companion_partial(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unbound_status: str,
) -> None:
    settings = _settings(tmp_path)
    good_source = SimpleNamespace(
        source_id="src_good", document_id="doc_good", active=True
    )
    failed_source = SimpleNamespace(
        source_id="src_failed", document_id="doc_failed", active=True
    )
    state = SimpleNamespace(
        current_manifest="manifest.json",
        sources={
            "good": SimpleNamespace(document_id="doc_good"),
            "failed": SimpleNamespace(document_id="doc_failed"),
        },
    )
    manifest = SimpleNamespace(
        documents=[
            SimpleNamespace(document_id="doc_good"),
            SimpleNamespace(document_id="doc_failed"),
        ]
    )
    monkeypatch.setattr(
        inspection_enrollment,
        "corpus_state_path",
        lambda *_args: tmp_path / "state.json",
    )
    monkeypatch.setattr(inspection_enrollment, "load_corpus_state", lambda _path: state)
    monkeypatch.setattr(
        inspection_enrollment, "load_corpus_manifest", lambda _path: manifest
    )
    good_binding = _binding().model_copy(
        update={"workspace_source_id": good_source.source_id}
    )
    monkeypatch.setattr(
        inspection_enrollment,
        "_binding_from_fresh_capture",
        lambda *_args, **_kwargs: good_binding,
    )

    saved_companions = []

    class FakeCompanionStore:
        def __init__(self, _settings):
            pass

        def save(self, companion):
            saved_companions.append(companion)
            return "art_" + "a" * 64

    monkeypatch.setattr(
        inspection_enrollment, "InspectionCompanionStore", FakeCompanionStore
    )

    report = SimpleNamespace(
        files=[
            SimpleNamespace(
                document_id="doc_good",
                metadata={"native_structure_capture_status": "captured"},
            ),
            SimpleNamespace(
                document_id="doc_failed",
                metadata={"native_structure_capture_status": unbound_status},
            ),
        ]
    )
    result = prepare_inspection_companion_for_publication(
        settings,
        previous_record=SimpleNamespace(
            inspection_companion_id=None, workspace_id="ws_fixture"
        ),
        desired_sources=[good_source, failed_source],
        candidate_snapshot_id="snap_candidate",
        candidate_corpus_root=tmp_path,
        candidate_manifest_root=tmp_path,
        corpus_name="fixture",
        ingestion_report=report,
    )

    assert result.inspection_companion_id is not None
    assert result.status == "partial"
    assert result.reason == "some_native_bindings_unavailable"
    assert len(saved_companions) == 1
    assert [item.workspace_source_id for item in saved_companions[0].sources] == [
        good_source.source_id
    ]


def test_reused_parse_is_available_when_verified_prior_binding_is_retained(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    source = SimpleNamespace(source_id="src_good", document_id="doc_good", active=True)
    binding = _binding().model_copy(
        update={
            "workspace_source_id": source.source_id,
            "source": _binding().source.model_copy(update={"document_id": "doc_good"}),
        }
    )
    previous_companion = build_inspection_companion(
        workspace_id="ws_fixture",
        snapshot_id="snap_previous",
        sources=[binding],
    )
    monkeypatch.setattr(
        inspection_enrollment,
        "corpus_state_path",
        lambda *_args: tmp_path / "state.json",
    )
    monkeypatch.setattr(
        inspection_enrollment,
        "load_corpus_state",
        lambda _path: SimpleNamespace(
            current_manifest="manifest.json",
            sources={"good": SimpleNamespace(document_id="doc_good")},
        ),
    )
    monkeypatch.setattr(
        inspection_enrollment,
        "load_corpus_manifest",
        lambda _path: SimpleNamespace(
            documents=[SimpleNamespace(document_id="doc_good")]
        ),
    )

    class FakeCompanionStore:
        def __init__(self, _settings):
            pass

        def load(self, *_args, **_kwargs):
            return previous_companion, "art_" + "a" * 64

        def save(self, _companion):
            return "art_" + "b" * 64

    monkeypatch.setattr(
        inspection_enrollment, "InspectionCompanionStore", FakeCompanionStore
    )
    monkeypatch.setattr(
        inspection_enrollment,
        "verified_companion_bindings",
        lambda *_args, **_kwargs: ([binding], False),
    )
    report = SimpleNamespace(
        files=[
            SimpleNamespace(
                document_id="doc_good",
                metadata={
                    "native_structure_capture_status": "not_captured_reused_parse"
                },
            )
        ]
    )

    result = prepare_inspection_companion_for_publication(
        settings,
        previous_record=SimpleNamespace(
            inspection_companion_id=previous_companion.inspection_companion_id,
            current_snapshot_id="snap_previous",
            workspace_id="ws_fixture",
        ),
        desired_sources=[source],
        candidate_snapshot_id="snap_reused",
        candidate_corpus_root=tmp_path,
        candidate_manifest_root=tmp_path,
        corpus_name="fixture",
        ingestion_report=report,
    )

    assert result.status == "available"
    assert result.reason is None
    assert result.inspection_companion_id is not None


def test_verified_companion_binding_carries_identical_parse_to_new_source_version(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    original = _binding()
    companion = build_inspection_companion(
        workspace_id="ws_fixture", snapshot_id="snap_fixture", sources=[original]
    )
    source = SourceVersionRecord(
        source_id=original.workspace_source_id,
        version=2,
        display_name="manual.pdf",
        content_type="application/pdf",
        byte_size=12,
        content_hash=original.source.source_sha256,
        document_id=original.source.document_id,
        vault_object_id="vobj_fixture_v2",
        created_at=datetime.now(UTC),
        active_from_revision=2,
    )
    manifest_entry = SimpleNamespace(
        document_id=original.source.document_id,
        source_content_hash=original.source.source_sha256,
        parsed_artifact_id=original.source.parsed_artifact_id,
        parse_config_hash=original.source.parse_config_hash,
        processed_artifact_hash="art_" + original.source.parsed_sha256,
    )
    state_entry = SimpleNamespace(
        document_id=original.source.document_id,
        source_content_hash=original.source.source_sha256,
        parsed_artifact_id=original.source.parsed_artifact_id,
        parse_config_hash=original.source.parse_config_hash,
        processed_artifact_hash="art_" + original.source.parsed_sha256,
    )
    verified_versions: list[int] = []

    def verify_binding(_settings, *, binding, **_kwargs):
        verified_versions.append(binding.source_version)

    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment._verify_carried_binding",
        verify_binding,
    )

    retained, incomplete = verified_companion_bindings(
        settings,
        workspace_id="ws_fixture",
        companion=companion,
        active_sources=[source],
        manifest=SimpleNamespace(documents=[manifest_entry]),
        state=SimpleNamespace(sources={original.source.document_id: state_entry}),
    )

    assert not incomplete
    assert verified_versions == [2]
    assert len(retained) == 1
    assert retained[0].source_version == 2
    assert retained[0].source == original.source
    assert (
        retained[0].native_structure_sidecar_id == original.native_structure_sidecar_id
    )


def test_verified_companion_binding_does_not_carry_changed_source_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    original = _binding()
    companion = build_inspection_companion(
        workspace_id="ws_fixture", snapshot_id="snap_fixture", sources=[original]
    )
    source = SourceVersionRecord(
        source_id=original.workspace_source_id,
        version=2,
        display_name="manual.pdf",
        content_type="application/pdf",
        byte_size=12,
        content_hash="e" * 64,
        document_id=original.source.document_id,
        vault_object_id="vobj_fixture_v2",
        created_at=datetime.now(UTC),
        active_from_revision=2,
    )
    manifest_entry = SimpleNamespace(
        document_id=original.source.document_id,
        source_content_hash=original.source.source_sha256,
        parsed_artifact_id=original.source.parsed_artifact_id,
        parse_config_hash=original.source.parse_config_hash,
        processed_artifact_hash="art_" + original.source.parsed_sha256,
    )
    state_entry = SimpleNamespace(
        document_id=original.source.document_id,
        source_content_hash=original.source.source_sha256,
        parsed_artifact_id=original.source.parsed_artifact_id,
        parse_config_hash=original.source.parse_config_hash,
        processed_artifact_hash="art_" + original.source.parsed_sha256,
    )
    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment._verify_carried_binding",
        lambda *_args, **_kwargs: pytest.fail(
            "changed source bytes must not be carried"
        ),
    )

    retained, incomplete = verified_companion_bindings(
        settings,
        workspace_id="ws_fixture",
        companion=companion,
        active_sources=[source],
        manifest=SimpleNamespace(documents=[manifest_entry]),
        state=SimpleNamespace(sources={original.source.document_id: state_entry}),
    )

    assert retained == []
    assert incomplete


def test_carried_companion_revalidates_exact_source_and_parse_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _settings(tmp_path)
    source_bytes = b"verified source bytes"
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    parsed = ParsedDocument(
        document=Document(
            document_id="doc_" + source_sha256,
            source_uri="fixture://manual.pdf",
            title="Verified fixture",
            content_hash=source_sha256,
            ingested_at=datetime.now(UTC),
            parser_version="fixture-1",
        ),
        parser_name="fixture-parser",
        parser_version="1.0",
        parsed_artifact_id="parsed_" + "b" * 64,
        parse_config_hash="cfg_" + "c" * 64,
    )
    parsed_bytes = parsed.model_dump_json().encode("utf-8")
    parsed_sha256 = hashlib.sha256(parsed_bytes).hexdigest()
    source_identity = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    original = InspectionSourceBindingV1(
        workspace_source_id="src_verified",
        source_version=1,
        source=source_identity,
        native_structure_sidecar_id="docstruct_" + "f" * 64,
        native_structure_sidecar_sha256="f" * 64,
        provenance=InspectionProvenanceV1(
            kind="qualification_import",
            evidence_references=["sha256:" + "d" * 64],
        ),
    )
    companion = build_inspection_companion(
        workspace_id="ws_fixture", snapshot_id="snap_fixture", sources=[original]
    )
    source = SourceVersionRecord(
        source_id=original.workspace_source_id,
        version=2,
        display_name="manual.pdf",
        content_type="application/pdf",
        byte_size=len(source_bytes),
        content_hash=source_sha256,
        document_id=source_identity.document_id,
        vault_object_id="vobj_verified_v2",
        created_at=datetime.now(UTC),
        active_from_revision=2,
    )
    manifest_entry = CorpusDocumentEntry(
        document_id=source_identity.document_id,
        source_path="manual.pdf",
        source_name="manual.pdf",
        source_content_hash=source_sha256,
        source_size_bytes=len(source_bytes),
        source_media_type="application/pdf",
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
        block_count=0,
        processed_artifact=source_identity.parsed_artifact_id,
        parsed_artifact_id=source_identity.parsed_artifact_id,
        parse_config_hash=source_identity.parse_config_hash,
        processed_artifact_hash="art_" + parsed_sha256,
    )
    state_entry = SimpleNamespace(
        document_id=source_identity.document_id,
        source_content_hash=source_sha256,
        parsed_artifact_id=source_identity.parsed_artifact_id,
        parse_config_hash=source_identity.parse_config_hash,
        processed_artifact_hash="art_" + parsed_sha256,
    )
    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment.load_active_source_content",
        lambda *_args, **_kwargs: SimpleNamespace(data=source_bytes),
    )
    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment.read_pinned_artifact",
        lambda *_args, **_kwargs: parsed_bytes,
    )
    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment.load_docling_native_structure_sidecar",
        lambda *_args, **_kwargs: SimpleNamespace(
            sidecar_id=original.native_structure_sidecar_id
        ),
    )
    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment._verify_provenance_artifact",
        lambda *_args, **_kwargs: None,
    )
    failures: list[Exception] = []
    verify_carried_binding = inspection_enrollment._verify_carried_binding

    def verify_with_capture(*args, **kwargs):
        try:
            verify_carried_binding(*args, **kwargs)
        except Exception as exc:
            failures.append(exc)
            raise

    monkeypatch.setattr(
        "offline_rag.app.workspace.inspection_enrollment._verify_carried_binding",
        verify_with_capture,
    )

    retained, incomplete = verified_companion_bindings(
        settings,
        workspace_id="ws_fixture",
        companion=companion,
        active_sources=[source],
        manifest=SimpleNamespace(documents=[manifest_entry]),
        state=SimpleNamespace(sources={source_identity.document_id: state_entry}),
    )

    assert not incomplete, repr(failures)
    assert len(retained) == 1
    assert retained[0].source_version == 2
    assert retained[0].source == source_identity
    assert (
        retained[0].native_structure_sidecar_id == original.native_structure_sidecar_id
    )


def test_companion_store_is_immutable_and_verifies_workspace_snapshot(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    companion = build_inspection_companion(
        workspace_id="ws_fixture", snapshot_id="snap_fixture", sources=[_binding()]
    )
    store = InspectionCompanionStore(settings)
    digest = store.save(companion)
    loaded, loaded_digest = store.load(
        companion.inspection_companion_id,
        expected_workspace_id="ws_fixture",
        expected_snapshot_id="snap_fixture",
    )

    assert loaded == companion
    assert loaded_digest == digest
    with pytest.raises(ValueError, match="another workspace"):
        store.load(
            companion.inspection_companion_id,
            expected_workspace_id="ws_other",
        )

    store.path_for(companion.inspection_companion_id).write_text(
        companion.model_copy(update={"snapshot_id": "snap_other"}).model_dump_json(),
        encoding="utf-8",
    )
    with pytest.raises(ValidationError):
        store.load(companion.inspection_companion_id)


def test_workspace_companion_selection_uses_revision_and_snapshot_cas(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store = WorkspaceStore(settings)
    empty = new_empty_workspace(title="Inspection Fixture")
    active = empty.model_copy(
        update={
            "status": WorkspaceStatus.ACTIVE,
            "current_snapshot_id": "snap_fixture",
            "sources": [
                SourceVersionRecord(
                    source_id="src_fixture",
                    version=1,
                    display_name="manual.pdf",
                    vault_object_id="vobj_" + "a" * 32,
                    content_hash="a" * 64,
                    document_id="doc_" + "a" * 64,
                    created_at=datetime.now(UTC),
                    active_from_revision=1,
                )
            ],
        }
    )
    store.create(active)
    companion = build_inspection_companion(
        workspace_id=active.workspace_id,
        snapshot_id="snap_fixture",
        sources=[_binding()],
    )
    InspectionCompanionStore(settings).save(companion)
    companion_id = companion.inspection_companion_id

    selected = store.select_inspection_companion(
        active.workspace_id,
        inspection_companion_id=companion_id,
        expected_revision=1,
        expected_snapshot_id="snap_fixture",
    )
    repeated = store.select_inspection_companion(
        active.workspace_id,
        inspection_companion_id=companion_id,
        expected_revision=2,
        expected_snapshot_id="snap_fixture",
    )

    assert selected.revision == 2
    assert selected.current_snapshot_id == "snap_fixture"
    assert repeated.revision == 2
    with pytest.raises(AppError):
        store.select_inspection_companion(
            active.workspace_id,
            inspection_companion_id=companion_id,
            expected_revision=1,
            expected_snapshot_id="snap_fixture",
        )
    with pytest.raises(AppError):
        store.select_inspection_companion(
            active.workspace_id,
            inspection_companion_id=companion_id,
            expected_revision=2,
            expected_snapshot_id="snap_other",
        )


def test_workspace_companion_selection_rejects_unpersisted_or_foreign_source(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    store = WorkspaceStore(settings)
    empty = new_empty_workspace(title="Inspection Fixture")
    active = empty.model_copy(
        update={
            "status": WorkspaceStatus.ACTIVE,
            "current_snapshot_id": "snap_fixture",
            "sources": [
                SourceVersionRecord(
                    source_id="src_fixture",
                    version=1,
                    display_name="manual.pdf",
                    vault_object_id="vobj_" + "a" * 32,
                    content_hash="a" * 64,
                    document_id="doc_" + "a" * 64,
                    created_at=datetime.now(UTC),
                    active_from_revision=1,
                )
            ],
        }
    )
    store.create(active)
    missing = build_inspection_companion(
        workspace_id=active.workspace_id,
        snapshot_id="snap_fixture",
        sources=[_binding()],
    )
    with pytest.raises(AppError):
        store.select_inspection_companion(
            active.workspace_id,
            inspection_companion_id=missing.inspection_companion_id,
            expected_revision=1,
            expected_snapshot_id="snap_fixture",
        )

    foreign = build_inspection_companion(
        workspace_id=active.workspace_id,
        snapshot_id="snap_fixture",
        sources=[_binding().model_copy(update={"workspace_source_id": "src_other"})],
    )
    InspectionCompanionStore(settings).save(foreign)
    with pytest.raises(AppError):
        store.select_inspection_companion(
            active.workspace_id,
            inspection_companion_id=foreign.inspection_companion_id,
            expected_revision=1,
            expected_snapshot_id="snap_fixture",
        )


def test_workspace_companion_fields_must_bind_the_current_snapshot() -> None:
    empty = new_empty_workspace(title="Inspection Fixture")
    with pytest.raises(ValidationError):
        WorkspaceRecord.model_validate(
            empty.model_copy(
                update={
                    "inspection_companion_id": "inspcomp_" + "e" * 64,
                    "inspection_companion_snapshot_id": "snap_stale",
                }
            ).model_dump()
        )

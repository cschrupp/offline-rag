"""Durable workspace catalog persistence (Slice 16A)."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from pydantic import ValidationError

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.workspace.leases import WorkspaceMutationLease
from offline_rag.app.workspace.models import (
    WorkspaceRecord,
    WorkspaceStatus,
    advance_revision,
    utc_now,
)
from offline_rag.config.models import AppSettings
from offline_rag.ingestion.io import atomic_write_text

T = TypeVar("T")


class WorkspaceStore:
    """Filesystem-backed workspace catalog under ``settings.paths.workspaces``.

    Revision compare-and-set mutations serialize on ``WorkspaceMutationLease``.
    While a cross-registry transition journal is present (EMPTY transition or
    non-empty publication transition), ordinary mutations fail closed so recovery
    cannot overwrite concurrent metadata changes. Only the owning coordinator may
    write through the fence, via ``allow_during_journal``.
    """

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.root = settings.paths.workspaces

    def workspace_dir(self, workspace_id: str) -> Path:
        self._validate_workspace_id(workspace_id)
        return self.root / workspace_id

    def workspace_path(self, workspace_id: str) -> Path:
        return self.workspace_dir(workspace_id) / "workspace.json"

    def empty_transition_journal_path(self, workspace_id: str) -> Path:
        return self.workspace_dir(workspace_id) / "journal" / "empty_transition.json"

    def publication_transition_journal_path(self, workspace_id: str) -> Path:
        return (
            self.workspace_dir(workspace_id) / "journal" / "publication_transition.json"
        )

    @staticmethod
    def _validate_workspace_id(workspace_id: str) -> None:
        if (
            not workspace_id
            or "/" in workspace_id
            or "\\" in workspace_id
            or ".." in workspace_id
            or not workspace_id.startswith("ws_")
        ):
            raise AppError(
                ErrorCode.REQUEST_INVALID,
                details=SafeErrorDetails(reason="invalid_workspace_id"),
            )

    def _with_lease(
        self,
        workspace_id: str,
        fn: Callable[[], T],
        *,
        lease: WorkspaceMutationLease | None = None,
    ) -> T:
        if lease is not None:
            if lease.workspace_id != workspace_id:
                raise AppError(
                    ErrorCode.REQUEST_INVALID,
                    details=SafeErrorDetails(reason="lease_workspace_mismatch"),
                )
            if not lease.held:
                raise AppError(
                    ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                    details=SafeErrorDetails(
                        workspace_id=workspace_id, reason="lease_not_held"
                    ),
                )
            return fn()
        with WorkspaceMutationLease(self.settings, workspace_id) as owned:
            return self._with_lease(workspace_id, fn, lease=owned)

    def _assert_no_transition_journal(self, workspace_id: str) -> None:
        """Fail closed while any cross-registry transition owns this workspace."""
        if self.empty_transition_journal_path(workspace_id).exists():
            raise AppError(
                ErrorCode.WORKSPACE_CONFLICT,
                details=SafeErrorDetails(
                    workspace_id=workspace_id, reason="empty_transition_in_progress"
                ),
            )
        if self.publication_transition_journal_path(workspace_id).exists():
            raise AppError(
                ErrorCode.WORKSPACE_CONFLICT,
                details=SafeErrorDetails(
                    workspace_id=workspace_id,
                    reason="publication_transition_in_progress",
                ),
            )

    def create(
        self,
        record: WorkspaceRecord,
        *,
        lease: WorkspaceMutationLease | None = None,
    ) -> WorkspaceRecord:
        def _body() -> WorkspaceRecord:
            path = self.workspace_path(record.workspace_id)
            if path.exists():
                raise AppError(
                    ErrorCode.WORKSPACE_CONFLICT,
                    details=SafeErrorDetails(
                        workspace_id=record.workspace_id, reason="workspace_exists"
                    ),
                )
            path.parent.mkdir(parents=True, exist_ok=True)
            self._write(record)
            return record

        return self._with_lease(record.workspace_id, _body, lease=lease)

    def get(self, workspace_id: str, *, include_tombstoned: bool = False) -> WorkspaceRecord:
        path = self.workspace_path(workspace_id)
        if not path.exists():
            raise AppError(
                ErrorCode.WORKSPACE_UNKNOWN,
                details=SafeErrorDetails(workspace_id=workspace_id),
            )
        record = self._read(path, workspace_id=workspace_id)
        if record.status is WorkspaceStatus.TOMBSTONED and not include_tombstoned:
            raise AppError(
                ErrorCode.WORKSPACE_UNKNOWN,
                details=SafeErrorDetails(
                    workspace_id=workspace_id, reason="workspace_tombstoned"
                ),
            )
        return record

    def save(
        self,
        record: WorkspaceRecord,
        *,
        lease: WorkspaceMutationLease | None = None,
        allow_during_journal: bool = False,
    ) -> WorkspaceRecord:
        def _body() -> WorkspaceRecord:
            path = self.workspace_path(record.workspace_id)
            if not path.exists():
                raise AppError(
                    ErrorCode.WORKSPACE_UNKNOWN,
                    details=SafeErrorDetails(workspace_id=record.workspace_id),
                )
            if not allow_during_journal:
                self._assert_no_transition_journal(record.workspace_id)
            self._write(record)
            return record

        return self._with_lease(record.workspace_id, _body, lease=lease)

    def apply_metadata_patch(
        self,
        workspace_id: str,
        *,
        expected_revision: int,
        title: str | None = None,
        description: str | None = None,
        lease: WorkspaceMutationLease | None = None,
    ) -> WorkspaceRecord:
        """Display-only mutation: advances revision; snapshot_id unchanged."""

        def _body() -> WorkspaceRecord:
            self._assert_no_transition_journal(workspace_id)
            record = self.get(workspace_id)
            if record.revision != expected_revision:
                raise AppError(
                    ErrorCode.WORKSPACE_CONFLICT,
                    details=SafeErrorDetails(
                        workspace_id=workspace_id, reason="revision_conflict"
                    ),
                )
            updates: dict[str, object] = {
                "revision": advance_revision(record.revision),
                "updated_at": utc_now(),
            }
            if title is not None:
                updates["title"] = title
            if description is not None:
                updates["description"] = description
            patched = record.model_copy(update=updates)
            self._write(patched)
            return patched

        return self._with_lease(workspace_id, _body, lease=lease)

    def select_inspection_companion(
        self,
        workspace_id: str,
        *,
        inspection_companion_id: str,
        expected_revision: int,
        expected_snapshot_id: str,
        lease: WorkspaceMutationLease | None = None,
    ) -> WorkspaceRecord:
        """Select a verified companion using workspace revision/snapshot CAS."""

        if re.fullmatch(r"inspcomp_[a-f0-9]{64}", inspection_companion_id) is None:
            raise AppError(
                ErrorCode.REQUEST_INVALID,
                details=SafeErrorDetails(reason="invalid_inspection_companion_id"),
            )

        def _body() -> WorkspaceRecord:
            self._assert_no_transition_journal(workspace_id)
            current = self.get(workspace_id)
            if current.revision != expected_revision:
                raise AppError(
                    ErrorCode.WORKSPACE_CONFLICT,
                    details=SafeErrorDetails(
                        workspace_id=workspace_id, reason="revision_conflict"
                    ),
                )
            if current.current_snapshot_id != expected_snapshot_id:
                raise AppError(
                    ErrorCode.WORKSPACE_CONFLICT,
                    details=SafeErrorDetails(
                        workspace_id=workspace_id,
                        snapshot_id=expected_snapshot_id,
                        reason="snapshot_conflict",
                    ),
                )
            from offline_rag.app.workspace.inspection_companion import (
                InspectionCompanionStore,
            )

            try:
                companion, _digest = InspectionCompanionStore(self.settings).load(
                    inspection_companion_id,
                    expected_workspace_id=workspace_id,
                    expected_snapshot_id=expected_snapshot_id,
                )
            except (OSError, ValueError, TypeError, RuntimeError) as exc:
                raise AppError(
                    ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                    details=SafeErrorDetails(
                        workspace_id=workspace_id,
                        reason="inspection_companion_not_verified",
                    ),
                ) from exc
            sources_by_id = {
                source.source_id: source
                for source in current.sources
                if source.active
            }
            for binding in companion.sources:
                source = sources_by_id.get(binding.workspace_source_id)
                if (
                    source is None
                    or source.version != binding.source_version
                    or source.document_id != binding.source.document_id
                    or source.content_hash != binding.source.source_sha256
                ):
                    raise AppError(
                        ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                        details=SafeErrorDetails(
                            workspace_id=workspace_id,
                            source_id=binding.workspace_source_id,
                            reason="inspection_companion_source_binding_mismatch",
                        ),
                    )
            if current.inspection_companion_id == inspection_companion_id:
                if current.inspection_companion_snapshot_id != expected_snapshot_id:
                    raise AppError(
                        ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                        details=SafeErrorDetails(
                            workspace_id=workspace_id,
                            reason="inspection_companion_selection_corrupt",
                        ),
                    )
                return current
            selected = current.model_copy(
                update={
                    "inspection_companion_id": inspection_companion_id,
                    "inspection_companion_snapshot_id": expected_snapshot_id,
                    "revision": advance_revision(current.revision),
                    "updated_at": utc_now(),
                }
            )
            self._write(selected)
            return selected

        return self._with_lease(workspace_id, _body, lease=lease)

    def tombstone(
        self,
        workspace_id: str,
        *,
        expected_revision: int,
        lease: WorkspaceMutationLease | None = None,
    ) -> WorkspaceRecord:
        def _body() -> WorkspaceRecord:
            self._assert_no_transition_journal(workspace_id)
            record = self.get(workspace_id)
            if record.revision != expected_revision:
                raise AppError(
                    ErrorCode.WORKSPACE_CONFLICT,
                    details=SafeErrorDetails(
                        workspace_id=workspace_id, reason="revision_conflict"
                    ),
                )
            tombstoned = record.model_copy(
                update={
                    "status": WorkspaceStatus.TOMBSTONED,
                    "current_snapshot_id": None,
                    "inspection_companion_id": None,
                    "inspection_companion_snapshot_id": None,
                    "revision": advance_revision(record.revision),
                    "updated_at": utc_now(),
                }
            )
            self._write(tombstoned)
            return tombstoned

        return self._with_lease(workspace_id, _body, lease=lease)

    def list_active(self) -> list[WorkspaceRecord]:
        if not self.root.exists():
            return []
        records: list[WorkspaceRecord] = []
        for child in sorted(self.root.iterdir()):
            if not child.is_dir() or not child.name.startswith("ws_"):
                continue
            path = child / "workspace.json"
            if not path.exists():
                continue
            try:
                record = self._read(path, workspace_id=child.name)
            except AppError:
                continue
            if record.status is WorkspaceStatus.TOMBSTONED:
                continue
            records.append(record)
        return records

    def _write(self, record: WorkspaceRecord) -> None:
        path = self.workspace_path(record.workspace_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, record.model_dump_json())

    def _read(self, path: Path, *, workspace_id: str) -> WorkspaceRecord:
        try:
            text = path.read_text(encoding="utf-8")
            record = WorkspaceRecord.model_validate_json(text)
        except (OSError, ValidationError, ValueError) as exc:
            raise AppError(
                ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=workspace_id, reason="workspace_state_corrupt"
                ),
            ) from exc
        if record.workspace_id != workspace_id:
            raise AppError(
                ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                details=SafeErrorDetails(
                    workspace_id=workspace_id, reason="workspace_id_mismatch"
                ),
            )
        return record

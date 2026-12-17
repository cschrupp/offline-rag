"""Immutable source-inspection companion artifacts and custody checks."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator

from offline_rag.config.models import AppSettings
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.ingestion.io import (
    open_artifact_root,
    publish_immutable_bytes_at,
    read_regular_file_at,
)
from offline_rag.ingestion.semantic_profile_discovery import SourceIdentityV1

INSPECTION_COMPANION_CONTRACT = "source-inspection-companion-v1"
INSPECTION_COMPANION_ID_PATTERN = re.compile(r"^inspcomp_[a-f0-9]{64}$")
SHA256_PATTERN = re.compile(r"^[a-f0-9]{64}$")


class InspectionProvenanceV1(BaseModel):
    """Verified capture or explicit import provenance for one sidecar."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: Literal["managed_capture", "qualification_import"]
    receipt_id: StrictStr | None = None
    receipt_sha256: StrictStr | None = None
    evidence_references: list[StrictStr] = Field(default_factory=list, max_length=32)

    @model_validator(mode="after")
    def _provenance_shape(self) -> InspectionProvenanceV1:
        if (self.receipt_id is None) != (self.receipt_sha256 is None):
            raise ValueError("capture receipt identity and digest must be paired")
        if self.receipt_sha256 is not None and not SHA256_PATTERN.fullmatch(
            self.receipt_sha256
        ):
            raise ValueError("capture receipt digest must be SHA-256")
        if self.kind == "managed_capture":
            if self.receipt_id is None or self.evidence_references:
                raise ValueError("managed capture requires exactly a capture receipt")
        elif self.receipt_id is not None or not self.evidence_references:
            raise ValueError(
                "qualification import requires evidence references and no capture receipt"
            )
        if self.evidence_references != sorted(set(self.evidence_references)):
            raise ValueError("provenance references must be unique and ordered")
        return self


class InspectionSourceBindingV1(BaseModel):
    """One source/version and its exact native sidecar binding."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    workspace_source_id: StrictStr = Field(min_length=1, max_length=128)
    source_version: int = Field(ge=1)
    source: SourceIdentityV1
    native_structure_sidecar_id: StrictStr = Field(pattern=r"^docstruct_[a-f0-9]{64}$")
    native_structure_sidecar_sha256: StrictStr = Field(pattern=r"^[a-f0-9]{64}$")
    provenance: InspectionProvenanceV1


class InspectionCompanionV1(BaseModel):
    """Supplementary native inspection selection for an exact snapshot."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[INSPECTION_COMPANION_CONTRACT] = (
        INSPECTION_COMPANION_CONTRACT
    )
    inspection_companion_id: StrictStr = Field(pattern=r"^inspcomp_[a-f0-9]{64}$")
    workspace_id: StrictStr = Field(min_length=1, max_length=128)
    snapshot_id: StrictStr = Field(min_length=1, max_length=256)
    sources: list[InspectionSourceBindingV1] = Field(max_length=4096)

    @model_validator(mode="after")
    def _unique_sources(self) -> InspectionCompanionV1:
        source_ids = [binding.workspace_source_id for binding in self.sources]
        if source_ids != sorted(source_ids):
            raise ValueError("companion sources must be sorted by source ID")
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("companion source bindings must be unique")
        if not self.sources:
            raise ValueError("inspection companion must contain at least one source")
        if self.inspection_companion_id != inspection_companion_identity(self):
            raise ValueError("inspection companion identity is invalid")
        return self


def _canonical_digest(value: object) -> str:
    encoded = json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def inspection_companion_identity(companion: InspectionCompanionV1) -> str:
    payload = companion.model_dump(mode="json", exclude={"inspection_companion_id"})
    return f"inspcomp_{_canonical_digest(payload)}"


def build_inspection_companion(
    *,
    workspace_id: str,
    snapshot_id: str,
    sources: list[InspectionSourceBindingV1],
) -> InspectionCompanionV1:
    ordered = sorted(sources, key=lambda item: item.workspace_source_id)
    placeholder = InspectionCompanionV1.model_construct(
        schema_version=INSPECTION_COMPANION_CONTRACT,
        inspection_companion_id="inspcomp_" + "0" * 64,
        workspace_id=workspace_id,
        snapshot_id=snapshot_id,
        sources=ordered,
    )
    return InspectionCompanionV1.model_validate(
        placeholder.model_copy(
            update={
                "inspection_companion_id": inspection_companion_identity(placeholder)
            }
        ).model_dump(mode="json")
    )


class InspectionCompanionStore:
    """Persist companions immutably beside other pinned processed artifacts."""

    def __init__(self, settings: AppSettings) -> None:
        self.root = settings.paths.processed

    def path_for(self, inspection_companion_id: str) -> Path:
        if INSPECTION_COMPANION_ID_PATTERN.fullmatch(inspection_companion_id) is None:
            raise ValueError("invalid inspection companion identity")
        return self.root / f"{inspection_companion_id}.json"

    def save(self, companion: InspectionCompanionV1) -> str:
        data = companion.model_dump_json().encode("utf-8")
        self.root.mkdir(parents=True, exist_ok=True)
        _resolved, root_fd = open_artifact_root(self.root)
        filename = self.path_for(companion.inspection_companion_id).name
        try:
            publish_immutable_bytes_at(root_fd, filename, data)
            existing = read_regular_file_at(root_fd, filename)
            loaded = InspectionCompanionV1.model_validate_json(existing)
            if loaded != companion:
                raise RuntimeError("immutable inspection companion conflicts")
            return artifact_bytes_hash(existing)
        finally:
            os.close(root_fd)

    def load(
        self,
        inspection_companion_id: str,
        *,
        expected_workspace_id: str | None = None,
        expected_snapshot_id: str | None = None,
    ) -> tuple[InspectionCompanionV1, str]:
        self.root.mkdir(parents=True, exist_ok=True)
        _resolved, root_fd = open_artifact_root(self.root)
        try:
            data = read_regular_file_at(
                root_fd, self.path_for(inspection_companion_id).name
            )
        finally:
            os.close(root_fd)
        companion = InspectionCompanionV1.model_validate_json(data)
        if companion.inspection_companion_id != inspection_companion_id:
            raise ValueError("inspection companion filename does not match identity")
        if expected_workspace_id is not None and (
            companion.workspace_id != expected_workspace_id
        ):
            raise ValueError("inspection companion belongs to another workspace")
        if expected_snapshot_id is not None and (
            companion.snapshot_id != expected_snapshot_id
        ):
            raise ValueError("inspection companion belongs to another snapshot")
        return companion, artifact_bytes_hash(data)

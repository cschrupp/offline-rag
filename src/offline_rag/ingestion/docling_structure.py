"""Opt-in, source-bound capture of Docling's native document structure.

The normal parser product remains :class:`ParsedDocument`.  This sidecar is an
optional preservation artifact for source analysis; it never changes parsed
blocks, passage text, locators, or index identity.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
from typing import Annotated, Any, Literal

from pydantic import Field, StrictBool, StrictInt, StrictStr, field_validator

from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.blocks import ParsedDocument
from offline_rag.ingestion.docling_artifacts import (
    ARTIFACT_MANIFEST_NAME,
    artifact_manifest_path,
)
from offline_rag.ingestion.io import atomic_write_text
from offline_rag.ingestion.semantic_profile_discovery import (
    Sha256,
    SourceIdentityV1,
    StrictModel,
    source_identity_for_parsed,
)

NATIVE_STRUCTURE_SIDECAR_CONTRACT = "docling-native-structure-sidecar-v1"
NATIVE_STRUCTURE_CAPTURE_CONTRACT = "docling-document-native-dump-v1"
DOCLING_ARTIFACT_TREE_CONTRACT = "docling-artifact-tree-sha256-v1"

NonEmptyStrictStr = Annotated[StrictStr, Field(min_length=1)]


class DoclingArtifactFileV1(StrictModel):
    """Checksum for one file in the parser's local artifact tree."""

    relative_path: NonEmptyStrictStr
    size_bytes: StrictInt = Field(ge=0)
    sha256: Sha256

    @field_validator("relative_path")
    @classmethod
    def validate_relative_path(cls, value: str) -> str:
        path = PurePosixPath(value)
        if (
            path.is_absolute()
            or ".." in path.parts
            or "\\" in value
            or not path.parts
            or any(part in {"", "."} for part in path.parts)
        ):
            raise ValueError("model artifact paths must be safe relative paths")
        return value


class DoclingModelArtifactsV1(StrictModel):
    """Content identity for the complete provisioned Docling model tree."""

    contract: Literal[DOCLING_ARTIFACT_TREE_CONTRACT]
    provisioning_manifest_sha256: Sha256
    tree_sha256: Sha256
    files: list[DoclingArtifactFileV1] = Field(min_length=1)

    def model_post_init(self, __context: Any, /) -> None:
        paths = [item.relative_path for item in self.files]
        if len(paths) != len(set(paths)):
            raise ValueError("Docling artifact paths must be unique")
        if paths != sorted(paths):
            raise ValueError("Docling artifact paths must be sorted")
        expected_tree_sha256 = _canonical_sha256(
            {
                "contract": self.contract,
                "provisioning_manifest_sha256": self.provisioning_manifest_sha256,
                "files": [item.model_dump(mode="json") for item in self.files],
            }
        )
        if self.tree_sha256 != expected_tree_sha256:
            raise ValueError("Docling artifact tree identity is invalid")


class DoclingParserStackV1(StrictModel):
    """Parser and native-model versions used for the captured conversion."""

    parser_name: NonEmptyStrictStr
    parser_version: NonEmptyStrictStr
    parse_config_hash: NonEmptyStrictStr
    backend_identity: NonEmptyStrictStr
    docling_version: NonEmptyStrictStr
    docling_core_version: NonEmptyStrictStr
    docling_parse_version: NonEmptyStrictStr
    ocr_enabled: StrictBool


class NativeBlockAssociationV1(StrictModel):
    """One native element's direct association with parsed blocks."""

    native_path: NonEmptyStrictStr
    native_ref: StrictStr | None
    parsed_block_ids: list[NonEmptyStrictStr]
    status: Literal["exact_block_bound", "ambiguous", "unmapped"]
    ambiguity_reason: NonEmptyStrictStr | None = None

    def model_post_init(self, __context: Any, /) -> None:
        if self.status == "exact_block_bound" and len(self.parsed_block_ids) != 1:
            raise ValueError("exact native associations must bind one parsed block")
        if self.status == "ambiguous" and self.ambiguity_reason is None:
            raise ValueError("ambiguous associations require an explicit reason")
        if self.status == "unmapped" and self.parsed_block_ids:
            raise ValueError("unmapped native elements cannot name parsed blocks")
        if self.status != "ambiguous" and self.ambiguity_reason is not None:
            raise ValueError("only ambiguous associations can have an ambiguity reason")


class DoclingNativeStructureSidecarV1(StrictModel):
    """Immutable Docling-native structure bound to existing parsed bytes."""

    schema_version: Literal[NATIVE_STRUCTURE_SIDECAR_CONTRACT]
    sidecar_id: StrictStr = Field(pattern=r"^docstruct_[a-f0-9]{64}$")
    capture_contract: Literal[NATIVE_STRUCTURE_CAPTURE_CONTRACT]
    source_identity: SourceIdentityV1
    parser_stack: DoclingParserStackV1
    model_artifacts: DoclingModelArtifactsV1
    native_document_sha256: Sha256
    native_document: dict[str, Any]
    associations: list[NativeBlockAssociationV1]

    def model_post_init(self, __context: Any, /) -> None:
        paths = [item.native_path for item in self.associations]
        if len(paths) != len(set(paths)):
            raise ValueError("native element paths must be unique")


def _canonical_json_bytes(value: object) -> bytes:
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def _canonical_sha256(value: object) -> str:
    return hashlib.sha256(_canonical_json_bytes(value)).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fingerprint_docling_artifacts(artifacts_path: Path) -> DoclingModelArtifactsV1:
    """Hash all provisioned model files without following symlinks.

    This operation is intentionally performed only when native capture is
    explicitly requested. The normal PDF ingestion path does not hash models.
    """
    root = Path(artifacts_path).expanduser().resolve(strict=True)
    manifest_path = artifact_manifest_path(root)
    if not manifest_path.is_file() or manifest_path.is_symlink():
        raise ValueError("Docling provisioning manifest is unavailable or unsafe")

    files: list[DoclingArtifactFileV1] = []
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError("Docling artifact trees cannot contain symlinks")
        if not path.is_file() or path.name in {
            ARTIFACT_MANIFEST_NAME,
            ".gitkeep",
            "README.md",
        }:
            continue
        relative_path = path.relative_to(root).as_posix()
        files.append(
            DoclingArtifactFileV1(
                relative_path=relative_path,
                size_bytes=path.stat().st_size,
                sha256=_sha256_file(path),
            )
        )
    files.sort(key=lambda item: item.relative_path)
    if not files:
        raise ValueError("Docling artifact tree contains no model files")

    manifest_sha256 = _sha256_file(manifest_path)
    tree_payload = {
        "contract": DOCLING_ARTIFACT_TREE_CONTRACT,
        "provisioning_manifest_sha256": manifest_sha256,
        "files": [item.model_dump(mode="json") for item in files],
    }
    return DoclingModelArtifactsV1(
        contract=DOCLING_ARTIFACT_TREE_CONTRACT,
        provisioning_manifest_sha256=manifest_sha256,
        tree_sha256=_canonical_sha256(tree_payload),
        files=files,
    )


_NATIVE_ITEM_COLLECTIONS = (
    "texts",
    "tables",
    "pictures",
    "key_value_items",
    "form_items",
    "field_regions",
    "field_items",
    "groups",
)


def _native_item_entries(
    native_document: dict[str, Any],
) -> list[tuple[str, str | None]]:
    entries: list[tuple[str, str | None]] = []
    for collection_name in _NATIVE_ITEM_COLLECTIONS:
        collection = native_document.get(collection_name, [])
        if not isinstance(collection, list):
            raise TypeError(f"native {collection_name} must be a list")
        for index, item in enumerate(collection):
            if not isinstance(item, dict):
                raise TypeError(f"native {collection_name} items must be objects")
            native_ref = item.get("self_ref")
            if native_ref is not None and not isinstance(native_ref, str):
                raise ValueError("native self_ref values must be strings")
            entries.append((f"/{collection_name}/{index}", native_ref))
    return entries


def build_native_associations(
    native_document: dict[str, Any],
    parsed_block_ids_by_native_ref: dict[str, list[str]],
) -> list[NativeBlockAssociationV1]:
    """Build a crosswalk from same-conversion native references to blocks.

    No text matching or geometry-derived character offsets are used. A native
    item is exact only when the parser recorded exactly one block while
    projecting that very item.
    """
    entries = _native_item_entries(native_document)
    observed_refs = {native_ref for _, native_ref in entries if native_ref}
    ref_counts: dict[str, int] = {}
    for _, native_ref in entries:
        if native_ref:
            ref_counts[native_ref] = ref_counts.get(native_ref, 0) + 1
    unknown_mapping_refs = set(parsed_block_ids_by_native_ref) - observed_refs
    if unknown_mapping_refs:
        raise ValueError("association mapping references an unknown native item")

    associations: list[NativeBlockAssociationV1] = []
    for native_path, native_ref in entries:
        targets = parsed_block_ids_by_native_ref.get(native_ref or "", [])
        unique_targets = list(dict.fromkeys(targets))
        if native_ref is None or not unique_targets:
            status = "unmapped"
            unique_targets = []
        elif ref_counts.get(native_ref or "", 0) > 1:
            status = "ambiguous"
            ambiguity_reason = "duplicate_native_reference"
        elif len(unique_targets) == 1:
            status = "exact_block_bound"
            ambiguity_reason = None
        else:
            status = "ambiguous"
            ambiguity_reason = "multiple_parsed_block_targets"
        associations.append(
            NativeBlockAssociationV1(
                native_path=native_path,
                native_ref=native_ref,
                parsed_block_ids=unique_targets,
                status=status,
                ambiguity_reason=(
                    None
                    if native_ref is None or not unique_targets
                    else ambiguity_reason
                ),
            )
        )
    return associations


def native_structure_identity(sidecar: DoclingNativeStructureSidecarV1) -> str:
    """Return the deterministic sidecar identity excluding its own ID."""
    payload = sidecar.model_dump(mode="json", exclude={"sidecar_id"})
    return f"docstruct_{_canonical_sha256(payload)}"


def build_docling_native_structure_sidecar(
    *,
    docling_document: Any,
    parsed: ParsedDocument,
    parsed_sha256: str,
    parser_stack: dict[str, str | bool],
    model_artifacts: DoclingModelArtifactsV1,
    parsed_block_ids_by_native_ref: dict[str, list[str]],
) -> DoclingNativeStructureSidecarV1:
    """Create a source-bound sidecar from an already-produced Docling document."""
    parsed_bytes = parsed.model_dump_json().encode("utf-8")
    if hashlib.sha256(parsed_bytes).hexdigest() != parsed_sha256:
        raise ValueError("parsed checksum does not match the current ParsedDocument")
    if not parsed.parsed_artifact_id or not parsed.parse_config_hash:
        raise ValueError("parsed artifact identity and configuration are required")

    native_document = docling_document.model_dump(mode="json")
    if not isinstance(native_document, dict):
        raise TypeError("Docling native serialization must be an object")
    associations = build_native_associations(
        native_document, parsed_block_ids_by_native_ref
    )
    block_ids = {block.id for block in parsed.blocks}
    if any(
        block_id not in block_ids
        for association in associations
        for block_id in association.parsed_block_ids
    ):
        raise ValueError("native association references an unknown parsed block")

    stack = DoclingParserStackV1(
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
        parse_config_hash=parsed.parse_config_hash,
        backend_identity=str(parser_stack["backend_identity"]),
        docling_version=str(parser_stack["docling_version"]),
        docling_core_version=str(parser_stack["docling_core_version"]),
        docling_parse_version=str(parser_stack["docling_parse_version"]),
        ocr_enabled=bool(parser_stack["ocr_enabled"]),
    )
    placeholder = DoclingNativeStructureSidecarV1(
        schema_version=NATIVE_STRUCTURE_SIDECAR_CONTRACT,
        sidecar_id="docstruct_" + ("0" * 64),
        capture_contract=NATIVE_STRUCTURE_CAPTURE_CONTRACT,
        source_identity=source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256),
        parser_stack=stack,
        model_artifacts=model_artifacts,
        native_document_sha256=_canonical_sha256(native_document),
        native_document=native_document,
        associations=associations,
    )
    return placeholder.model_copy(
        update={"sidecar_id": native_structure_identity(placeholder)}
    )


def validate_docling_native_structure_sidecar(
    sidecar: DoclingNativeStructureSidecarV1,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
) -> None:
    """Verify sidecar identity, exact parsed binding, and association custody."""
    expected_source = source_identity_for_parsed(parsed, parsed_sha256=parsed_sha256)
    if sidecar.source_identity != expected_source:
        raise ValueError(
            "native structure source identity does not match parsed source"
        )
    parsed_bytes = parsed.model_dump_json().encode("utf-8")
    if hashlib.sha256(parsed_bytes).hexdigest() != parsed_sha256:
        raise ValueError("parsed checksum does not match the supplied parsed artifact")
    if sidecar.native_document_sha256 != _canonical_sha256(sidecar.native_document):
        raise ValueError("native Docling payload checksum is invalid")
    if sidecar.sidecar_id != native_structure_identity(sidecar):
        raise ValueError("native structure sidecar identity is invalid")
    known_blocks = {block.id for block in parsed.blocks}
    if any(
        block_id not in known_blocks
        for association in sidecar.associations
        for block_id in association.parsed_block_ids
    ):
        raise ValueError("native structure association references an unknown block")
    expected_associations = build_native_associations(
        sidecar.native_document,
        {
            association.native_ref: association.parsed_block_ids
            for association in sidecar.associations
            if association.native_ref and association.parsed_block_ids
        },
    )
    if expected_associations != sidecar.associations:
        raise ValueError("native structure association status is inconsistent")


def write_docling_native_structure_sidecar(
    root: Path,
    sidecar: DoclingNativeStructureSidecarV1,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
) -> tuple[Path, str]:
    """Atomically preserve an immutable sidecar in caller-selected custody."""
    validate_docling_native_structure_sidecar(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    destination_root = Path(root).expanduser().resolve()
    destination = destination_root / f"{sidecar.sidecar_id}.json"
    payload = sidecar.model_dump_json()
    digest = artifact_bytes_hash(payload.encode("utf-8"))
    if destination.is_symlink():
        raise ValueError("native sidecar destination cannot be a symlink")
    if destination.exists():
        existing = destination.read_bytes()
        if artifact_bytes_hash(existing) != digest:
            raise RuntimeError(
                "immutable native structure sidecar path has different bytes"
            )
        return destination, digest
    atomic_write_text(destination, payload)
    if (
        not destination.is_file()
        or artifact_bytes_hash(destination.read_bytes()) != digest
    ):
        raise RuntimeError(
            "native structure sidecar publication failed integrity check"
        )
    return destination, digest


def load_docling_native_structure_sidecar(
    root: Path,
    sidecar_id: str,
    parsed: ParsedDocument,
    *,
    parsed_sha256: str,
) -> DoclingNativeStructureSidecarV1:
    """Load an exact sidecar ID and verify it against its immutable parsed source."""
    if (
        not sidecar_id.startswith("docstruct_")
        or "/" in sidecar_id
        or "\\" in sidecar_id
    ):
        raise ValueError("invalid native structure sidecar ID")
    path = Path(root).expanduser().resolve() / f"{sidecar_id}.json"
    if path.is_symlink():
        raise ValueError("native sidecar cannot be loaded through a symlink")
    sidecar = DoclingNativeStructureSidecarV1.model_validate_json(
        path.read_text(encoding="utf-8")
    )
    if sidecar.sidecar_id != sidecar_id:
        raise ValueError(
            "native structure sidecar filename does not match its identity"
        )
    validate_docling_native_structure_sidecar(
        sidecar, parsed, parsed_sha256=parsed_sha256
    )
    return sidecar

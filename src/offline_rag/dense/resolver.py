"""Resolve canonical chunk content from Slice 2 artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import MappingProxyType

from offline_rag.chunking.persistence import load_chunk_artifact
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.domain.chunking import ChunkSetManifest, DocumentChunkArtifact
from offline_rag.domain.documents import Chunk, ChunkKind


class ChunkResolutionError(LookupError):
    pass


def resolve_chunk_from_artifact(
    artifact: DocumentChunkArtifact,
    chunk_id: str,
) -> Chunk:
    """Return the child chunk identified by ``chunk_id`` from ``artifact``."""
    for chunk in artifact.children:
        if chunk.chunk_id == chunk_id:
            if chunk.kind != ChunkKind.CHILD:
                raise ChunkResolutionError(f"chunk {chunk_id} is not a child")
            return chunk
    raise ChunkResolutionError(
        f"chunk_id {chunk_id} not found in artifact {artifact.chunk_artifact_id}"
    )


def resolve_child_chunk(
    chunks_root: Path,
    *,
    chunk_artifact_id: str,
    chunk_id: str,
) -> Chunk:
    path = Path(chunks_root) / f"{chunk_artifact_id}.json"
    if not path.exists():
        raise ChunkResolutionError(f"missing chunk artifact: {chunk_artifact_id}")
    artifact = load_chunk_artifact(path)
    return resolve_chunk_from_artifact(artifact, chunk_id)


@dataclass(frozen=True)
class PinnedChildResolver:
    """Resolve only children from the admitted immutable chunk manifest."""

    chunks_root: Path
    entries: Mapping[str, tuple[str, str, str]]

    @classmethod
    def from_manifest(cls, chunks_root: Path, manifest: ChunkSetManifest):
        entries = {
            entry.chunk_artifact_id: (
                entry.document_id,
                entry.parsed_artifact_id,
                entry.chunk_artifact_hash,
            )
            for entry in manifest.documents
        }
        if len(entries) != len(manifest.documents):
            raise ChunkResolutionError("duplicate chunk artifact in manifest")
        return cls(chunks_root, MappingProxyType(entries))

    def _verified_artifact(self, chunk_artifact_id: str) -> DocumentChunkArtifact:
        expected = self.entries.get(chunk_artifact_id)
        if expected is None or Path(chunk_artifact_id).name != chunk_artifact_id:
            raise ChunkResolutionError("child is outside the admitted chunk manifest")
        try:
            data = (self.chunks_root / f"{chunk_artifact_id}.json").read_bytes()
            document_id, parsed_id, digest = expected
            if artifact_bytes_hash(data) != digest:
                raise ChunkResolutionError("chunk artifact checksum mismatch")
            artifact = DocumentChunkArtifact.model_validate_json(data)
        except (OSError, ValueError) as exc:
            raise ChunkResolutionError(
                "admitted chunk artifact could not be read"
            ) from exc
        if (
            artifact.chunk_artifact_id,
            artifact.document_id,
            artifact.parsed_artifact_id,
        ) != (
            chunk_artifact_id,
            document_id,
            parsed_id,
        ):
            raise ChunkResolutionError("chunk artifact provenance mismatch")
        return artifact

    @cached_property
    def _legacy_child_ids(self) -> Mapping[str, str]:
        mapping: dict[str, str] = {}
        for artifact_id in self.entries:
            for child in self._verified_artifact(artifact_id).children:
                if child.chunk_id in mapping:
                    raise ChunkResolutionError(
                        "ambiguous child in admitted chunk manifest"
                    )
                mapping[child.chunk_id] = artifact_id
        return MappingProxyType(mapping)

    def legacy_lexical_artifact_id(self, chunk_id: str) -> str:
        """Resolve a historical posting without an artifact hint."""
        artifact_id = self._legacy_child_ids.get(chunk_id)
        if artifact_id is None:
            raise ChunkResolutionError(
                "legacy lexical child is outside the admitted manifest"
            )
        return artifact_id

    def __call__(
        self, chunks_root: Path, *, chunk_artifact_id: str, chunk_id: str
    ) -> Chunk:
        if chunks_root != self.chunks_root:
            raise ChunkResolutionError("chunk root differs from the admitted root")
        artifact = self._verified_artifact(chunk_artifact_id)
        child = resolve_chunk_from_artifact(artifact, chunk_id)
        if child.document_id != artifact.document_id:
            raise ChunkResolutionError(
                "child document differs from the admitted document"
            )
        return child


def load_chunk_lookup(
    chunks_root: Path,
    chunk_artifact_ids: list[str],
) -> dict[str, tuple[Chunk, DocumentChunkArtifact]]:
    """Map child chunk_id -> (Chunk, owning DocumentChunkArtifact)."""
    lookup: dict[str, tuple[Chunk, DocumentChunkArtifact]] = {}
    for artifact_id in chunk_artifact_ids:
        path = Path(chunks_root) / f"{artifact_id}.json"
        artifact = load_chunk_artifact(path)
        for chunk in artifact.children:
            if chunk.kind != ChunkKind.CHILD:
                continue
            if chunk.chunk_id in lookup:
                raise ChunkResolutionError(
                    f"duplicate child chunk_id in chunk set: {chunk.chunk_id}"
                )
            lookup[chunk.chunk_id] = (chunk, artifact)
    return lookup

"""Load canonical parent/child structure for context expansion."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from offline_rag.chunking.persistence import (
    chunk_artifact_path,
    chunk_artifact_relpath,
    chunk_state_path,
    load_chunk_set_manifest,
    load_chunk_state,
)
from offline_rag.chunking.pipeline import build_chunk_config_hash
from offline_rag.chunking.structure_aware import (
    ChunkerBudgets,
    StructureAwareChunker,
    join_blocks,
    split_table_text,
)
from offline_rag.chunking.tokenize import TokenCounter
from offline_rag.config.models import AppSettings
from offline_rag.context.contracts import (
    BINDING_CONTIGUOUS,
    BINDING_PARENT_MEMBERSHIP,
    BINDING_VERIFIED_TABLE,
)
from offline_rag.core.ids import (
    artifact_bytes_hash,
    chunk_set_id_from_entries,
    corpus_id_from_entries,
)
from offline_rag.domain.blocks import ContentType, ParsedDocument
from offline_rag.domain.chunking import ChunkSetManifest, DocumentChunkArtifact
from offline_rag.domain.corpus import CorpusManifest
from offline_rag.domain.documents import Chunk, ChunkKind
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.ingestion.persistence import (
    load_corpus_manifest,
    processed_artifact_path,
)


class ContextStructureError(RuntimeError):
    """Structural integrity failure in chunk artifacts used by context expansion."""


@dataclass(frozen=True)
class ParentChildBinding:
    """Verified parent/child relationship and optional exact character span."""

    kind: str
    start_char: int | None = None
    end_char: int | None = None


class ChunkStructureStore:
    """In-memory lookup over the active corpus ChunkSet."""

    def __init__(
        self,
        *,
        children: dict[str, Chunk],
        parents: dict[str, Chunk],
        chunk_set_id: str,
        corpus_id: str,
        table_binding_verifier: (
            Callable[[Chunk, Chunk, TokenCounter], ParentChildBinding | None] | None
        ) = None,
    ) -> None:
        self.children = children
        self.parents = parents
        self.chunk_set_id = chunk_set_id
        self.corpus_id = corpus_id
        self._table_binding_verifier = table_binding_verifier

    def get_child(self, chunk_id: str) -> Chunk:
        try:
            return self.children[chunk_id]
        except KeyError as exc:
            raise ContextStructureError(f"missing child chunk: {chunk_id}") from exc

    def get_parent(self, parent_chunk_id: str) -> Chunk:
        try:
            parent = self.parents[parent_chunk_id]
        except KeyError as exc:
            raise ContextStructureError(
                f"missing parent chunk: {parent_chunk_id}"
            ) from exc
        if parent.kind != ChunkKind.PARENT:
            raise ContextStructureError(f"chunk {parent_chunk_id} is not a parent")
        return parent

    def resolve_parent_for_child(self, child: Chunk) -> Chunk:
        if not child.parent_chunk_id:
            raise ContextStructureError(
                f"child {child.chunk_id} lacks parent_chunk_id required by strategy"
            )
        parent = self.get_parent(child.parent_chunk_id)
        if parent.document_id != child.document_id:
            raise ContextStructureError(
                f"parent {parent.chunk_id} document mismatch for child {child.chunk_id}"
            )
        return parent

    def verify_structured_table_binding(
        self,
        parent: Chunk,
        child: Chunk,
        *,
        counter: TokenCounter,
    ) -> ParentChildBinding:
        """Verify a non-contiguous table child against its pinned source artifacts."""
        if self.children.get(child.chunk_id) != child:
            raise ContextStructureError(
                "parent_binding_rejected[child_not_in_chunk_set]"
            )
        if self.parents.get(parent.chunk_id) != parent:
            raise ContextStructureError(
                "parent_binding_rejected[parent_not_in_chunk_set]"
            )
        if child.document_id != parent.document_id:
            raise ContextStructureError(
                "parent_binding_rejected[cross_document_parent]"
            )
        if child.parent_chunk_id != parent.chunk_id:
            raise ContextStructureError(
                "parent_binding_rejected[parent_identity_mismatch]"
            )
        if self._table_binding_verifier is None:
            raise ContextStructureError(
                "parent_binding_rejected[unverified_table_derivation]"
            )
        binding = self._table_binding_verifier(parent, child, counter)
        if binding is None:
            raise ContextStructureError(
                "parent_binding_rejected[unverified_table_derivation]"
            )
        return binding


def _index_artifact(
    artifact: DocumentChunkArtifact,
    *,
    children: dict[str, Chunk],
    parents: dict[str, Chunk],
) -> None:
    for parent in artifact.parents:
        if parent.kind != ChunkKind.PARENT:
            raise ContextStructureError(
                f"non-parent in parents list: {parent.chunk_id} "
                f"(artifact {artifact.chunk_artifact_id})"
            )
        if parent.chunk_id in parents:
            raise ContextStructureError(f"duplicate parent chunk_id: {parent.chunk_id}")
        parents[parent.chunk_id] = parent
    for child in artifact.children:
        if child.kind != ChunkKind.CHILD:
            raise ContextStructureError(
                f"non-child in children list: {child.chunk_id} "
                f"(artifact {artifact.chunk_artifact_id})"
            )
        if child.chunk_id in children:
            raise ContextStructureError(f"duplicate child chunk_id: {child.chunk_id}")
        children[child.chunk_id] = child


def load_verified_structure_manifests(
    settings: AppSettings,
    chunk_manifest_name: str,
) -> tuple[ChunkSetManifest, CorpusManifest]:
    """Verify immutable corpus and chunk manifest identities and scope."""
    manifest_path = settings.paths.chunk_manifests / Path(chunk_manifest_name).name
    if not manifest_path.exists():
        raise ContextStructureError(
            f"missing chunk-set manifest: {chunk_manifest_name}"
        )
    manifest = load_chunk_set_manifest(manifest_path)
    if manifest.chunk_set_id != manifest_path.stem:
        raise ContextStructureError("chunk-set manifest filename/identity mismatch")

    corpus_path = settings.paths.manifests / f"{manifest.corpus_id}.json"
    if not corpus_path.exists():
        raise ContextStructureError(f"missing corpus manifest: {manifest.corpus_id}")
    corpus_manifest = load_corpus_manifest(corpus_path)
    _validate_corpus_manifest_identity(corpus_manifest)
    if corpus_manifest.corpus_id != manifest.corpus_id:
        raise ContextStructureError("chunk-set/corpus manifest identity mismatch")

    expected_chunk_set_id = chunk_set_id_from_entries(
        corpus_id=manifest.corpus_id,
        chunk_cfg_hash=manifest.chunk_config_hash,
        chunker_version=manifest.chunker_version,
        document_entries=[
            {
                "document_id": entry.document_id,
                "parsed_artifact_id": entry.parsed_artifact_id,
                "chunk_artifact_id": entry.chunk_artifact_id,
            }
            for entry in manifest.documents
        ],
    )
    if expected_chunk_set_id != manifest.chunk_set_id:
        raise ContextStructureError("chunk-set manifest identity is invalid")

    corpus_ids = {entry.document_id for entry in corpus_manifest.documents}
    chunk_ids = {entry.document_id for entry in manifest.documents}
    if len(chunk_ids) != len(manifest.documents):
        raise ContextStructureError("duplicate document in chunk-set manifest")
    if chunk_ids != corpus_ids:
        raise ContextStructureError("chunk-set document scope differs from corpus")

    return manifest, corpus_manifest


def load_structure_store_for_chunk_manifest(
    settings: AppSettings,
    chunk_manifest_name: str,
) -> ChunkStructureStore:
    """Load structure store for an explicit chunk-set manifest filename.

    Does not read chunk ``state.json``; callers supply the immutable manifest name.
    """
    manifest, corpus_manifest = load_verified_structure_manifests(
        settings, chunk_manifest_name
    )
    corpus_entries = {entry.document_id: entry for entry in corpus_manifest.documents}
    chunk_entries = {entry.document_id: entry for entry in manifest.documents}

    children: dict[str, Chunk] = {}
    parents: dict[str, Chunk] = {}
    artifacts_by_document: dict[str, DocumentChunkArtifact] = {}
    for entry in manifest.documents:
        corpus_entry = corpus_entries[entry.document_id]
        if entry.parsed_artifact_id != corpus_entry.parsed_artifact_id:
            raise ContextStructureError(
                f"parsed artifact binding mismatch for document {entry.document_id}"
            )
        if entry.chunk_artifact != chunk_artifact_relpath(entry.chunk_artifact_id):
            raise ContextStructureError(
                f"chunk artifact path binding mismatch for document {entry.document_id}"
            )
        path = chunk_artifact_path(settings.paths.chunks, entry.chunk_artifact_id)
        if not path.exists():
            raise ContextStructureError(
                f"missing chunk artifact: {entry.chunk_artifact_id}"
            )
        data = path.read_bytes()
        if artifact_bytes_hash(data) != entry.chunk_artifact_hash:
            raise ContextStructureError(
                f"chunk artifact checksum mismatch: {entry.chunk_artifact_id}"
            )
        artifact = DocumentChunkArtifact.model_validate_json(data)
        if (
            artifact.chunk_artifact_id != entry.chunk_artifact_id
            or artifact.parsed_artifact_id != entry.parsed_artifact_id
            or artifact.document_id != entry.document_id
            or artifact.chunk_config_hash != manifest.chunk_config_hash
            or artifact.chunker_version != manifest.chunker_version
            or artifact.tokenizer_name != manifest.tokenizer_name
            or artifact.tokenizer_encoding != manifest.tokenizer_encoding
            or artifact.parent_count != entry.parent_count
            or artifact.child_count != entry.child_count
        ):
            raise ContextStructureError(
                f"chunk artifact binding mismatch: {entry.chunk_artifact_id}"
            )
        artifacts_by_document[entry.document_id] = artifact
        _index_artifact(artifact, children=children, parents=parents)

    if (
        sum(entry.parent_count for entry in manifest.documents)
        != manifest.total_parent_count
    ):
        raise ContextStructureError("chunk-set parent count mismatch")
    if (
        sum(entry.child_count for entry in manifest.documents)
        != manifest.total_child_count
    ):
        raise ContextStructureError("chunk-set child count mismatch")

    replayed_artifacts: dict[tuple[str, str, str, str], DocumentChunkArtifact] = {}
    parsed_documents: dict[str, ParsedDocument] = {}

    def verify_table_binding(
        parent: Chunk,
        child: Chunk,
        counter: TokenCounter,
    ) -> ParentChildBinding | None:
        corpus_entry = corpus_entries[child.document_id]
        artifact = artifacts_by_document[child.document_id]
        if child.content_type != ContentType.TABLE.value:
            return None
        if len(child.source_block_ids) != 1:
            return None
        table_block_id = child.source_block_ids[0]
        if table_block_id not in parent.source_block_ids:
            return None
        parsed = parsed_documents.get(child.document_id)
        if parsed is None:
            parsed_path = processed_artifact_path(
                settings.paths.processed, corpus_entry.parsed_artifact_id
            )
            if not parsed_path.exists():
                raise ContextStructureError(
                    "parent_binding_rejected[missing_pinned_parsed_artifact]"
                )
            parsed_bytes = parsed_path.read_bytes()
            if (
                artifact_bytes_hash(parsed_bytes)
                != corpus_entry.processed_artifact_hash
            ):
                raise ContextStructureError(
                    "parent_binding_rejected[parsed_artifact_checksum_mismatch]"
                )
            try:
                parsed = ParsedDocument.model_validate_json(parsed_bytes)
            except ValidationError as exc:
                raise ContextStructureError(
                    "parent_binding_rejected[parsed_artifact_validation_failed]"
                ) from exc
            if (
                parsed.parsed_artifact_id != corpus_entry.parsed_artifact_id
                or parsed.document.document_id != corpus_entry.document_id
                or parsed.document.content_hash != corpus_entry.source_content_hash
                or parsed.parse_config_hash != corpus_entry.parse_config_hash
            ):
                raise ContextStructureError(
                    "parent_binding_rejected[parsed_artifact_identity_mismatch]"
                )
            parsed_documents[child.document_id] = parsed

        source_blocks = {block.id: block for block in parsed.blocks}
        table_block = source_blocks.get(table_block_id)
        if table_block is None or table_block.content_type != ContentType.TABLE:
            return None
        try:
            parent_blocks = [source_blocks[item] for item in parent.source_block_ids]
        except KeyError:
            return None
        if join_blocks(parent_blocks) != parent.text:
            return None

        # A whole source table is independently verifiable from the
        # checksum-bound parsed artifact. Partial table partitions, even when
        # contiguous, require canonical replay before they are trusted.
        matching_table_children = [
            item
            for item in artifact.children
            if item.content_type == ContentType.TABLE.value
            and item.source_block_ids == [table_block_id]
            and item.text == child.text
        ]
        if child.text == table_block.text.strip() and len(matching_table_children) == 1:
            first = parent.text.find(child.text)
            if first >= 0 and parent.text.find(child.text, first + 1) < 0:
                return ParentChildBinding(
                    kind=BINDING_CONTIGUOUS,
                    start_char=first,
                    end_char=first + len(child.text),
                )
            return ParentChildBinding(kind=BINDING_PARENT_MEMBERSHIP)

        counter_key = (
            child.document_id,
            counter.name,
            counter.encoding,
            counter.version,
        )
        if manifest.chunker_version != StructureAwareChunker.version:
            raise ContextStructureError(
                "parent_binding_rejected[chunker_contract_mismatch]"
            )
        if (
            counter.name != manifest.tokenizer_name
            or counter.encoding != manifest.tokenizer_encoding
        ):
            raise ContextStructureError(
                "parent_binding_rejected[tokenizer_identity_mismatch]"
            )

        effective_chunk_config_hash = build_chunk_config_hash(settings.chunking)
        if effective_chunk_config_hash != manifest.chunk_config_hash:
            raise ContextStructureError(
                "parent_binding_rejected[chunk_config_identity_unavailable]"
            )

        replayed = replayed_artifacts.get(counter_key)
        if replayed is None:
            chunker = StructureAwareChunker(
                counter,
                ChunkerBudgets(
                    child_target=int(settings.chunking.child.target_tokens),
                    child_max=int(settings.chunking.child.max_tokens),
                    parent_target=int(settings.chunking.parent.target_tokens),
                    parent_max=int(settings.chunking.parent.max_tokens),
                    parent_child=settings.chunking.parent_child,
                ),
            )
            replayed = chunker.chunk_document(
                parsed,
                chunk_cfg_hash=manifest.chunk_config_hash,
                parsed_artifact_id=corpus_entry.parsed_artifact_id,
                chunk_artifact_id=chunk_entries[child.document_id].chunk_artifact_id,
            )
            if replayed != artifact:
                raise ContextStructureError(
                    "parent_binding_rejected[canonical_chunk_replay_mismatch]"
                )
            replayed_artifacts[counter_key] = replayed

        if not any(item.chunk_id == parent.chunk_id for item in replayed.parents):
            return None
        if not any(item == child for item in replayed.children):
            return None

        table_start: int | None = None
        cursor = 0
        for block in parent_blocks:
            block_text = block.text.strip()
            if not block_text:
                continue
            if cursor:
                cursor += 2
            if block.id == table_block_id:
                table_start = cursor
            cursor += len(block_text)
        if table_start is None:
            return None

        table_children = [
            item
            for item in replayed.children
            if item.content_type == ContentType.TABLE.value
            and item.source_block_ids == [table_block_id]
        ]
        if not table_children:
            return None

        if counter.count(table_block.text) > int(settings.chunking.child.max_tokens):
            canonical_parts = split_table_text(
                table_block.text,
                counter,
                int(settings.chunking.child.max_tokens),
            )
            if [item.text for item in table_children] != [
                part.strip() for part in canonical_parts
            ]:
                return None
            child_position = next(
                (index for index, item in enumerate(table_children) if item == child),
                None,
            )
            if child_position is None:
                return None
            # Only the first emitted row group has a source-contiguous span.
            if child_position == 0:
                end = table_start + len(child.text)
                if parent.text[table_start:end] == child.text:
                    return ParentChildBinding(
                        kind=BINDING_CONTIGUOUS,
                        start_char=table_start,
                        end_char=end,
                    )
            return ParentChildBinding(kind=BINDING_VERIFIED_TABLE)

        end = table_start + len(child.text)
        if parent.text[table_start:end] == child.text:
            return ParentChildBinding(
                kind=BINDING_CONTIGUOUS,
                start_char=table_start,
                end_char=end,
            )
        return ParentChildBinding(kind=BINDING_VERIFIED_TABLE)

    return ChunkStructureStore(
        children=children,
        parents=parents,
        chunk_set_id=manifest.chunk_set_id,
        corpus_id=manifest.corpus_id,
        table_binding_verifier=verify_table_binding,
    )


def _validate_corpus_manifest_identity(manifest: CorpusManifest) -> None:
    if manifest.corpus_hash != manifest.corpus_id:
        raise ContextStructureError("corpus manifest hash/identity mismatch")
    expected = corpus_id_from_entries(
        schema_version=manifest.schema_version,
        parse_cfg_hash=manifest.config_hash,
        document_identities=[
            {
                "document_id": entry.document_id,
                "source_content_hash": entry.source_content_hash,
                "processed_artifact_hash": entry.processed_artifact_hash,
                "parsed_artifact_id": entry.parsed_artifact_id,
            }
            for entry in manifest.documents
        ],
    )
    if expected != manifest.corpus_id:
        raise ContextStructureError("corpus manifest identity is invalid")


def load_structure_store_for_corpus(
    settings: AppSettings,
    corpus_name: str,
) -> ChunkStructureStore:
    name = validate_corpus_name(corpus_name)
    state = load_chunk_state(chunk_state_path(settings.paths.corpora, name))
    return load_structure_store_for_chunk_manifest(
        settings, Path(state.current_chunk_manifest).name
    )


def validate_neighbor_links(store: ChunkStructureStore) -> list[str]:
    """Return structural neighbor integrity problems (empty if OK)."""
    problems: list[str] = []
    for chunk_id, child in store.children.items():
        for link_name, link_id in (
            ("previous_chunk_id", child.previous_chunk_id),
            ("next_chunk_id", child.next_chunk_id),
        ):
            if link_id is None:
                continue
            neighbor = store.children.get(link_id)
            if neighbor is None:
                problems.append(f"{chunk_id}.{link_name} missing neighbor {link_id}")
                continue
            if neighbor.document_id != child.document_id:
                problems.append(
                    f"{chunk_id}.{link_name} crosses document boundary to {link_id}"
                )
            if neighbor.kind != ChunkKind.CHILD:
                problems.append(f"{chunk_id}.{link_name} points to non-child {link_id}")
        if (
            child.parent_chunk_id is not None
            and child.parent_chunk_id not in store.parents
        ):
            # Parent missing is only a hard problem for parent strategies; still note it.
            problems.append(
                f"{chunk_id}.parent_chunk_id missing parent {child.parent_chunk_id}"
            )
    return problems


def validate_parent_links(store: ChunkStructureStore) -> list[str]:
    problems: list[str] = []
    for chunk_id, child in store.children.items():
        if not child.parent_chunk_id:
            problems.append(f"{chunk_id} lacks parent_chunk_id")
            continue
        parent = store.parents.get(child.parent_chunk_id)
        if parent is None:
            problems.append(
                f"{chunk_id} references missing parent {child.parent_chunk_id}"
            )
            continue
        if parent.document_id != child.document_id:
            problems.append(
                f"{chunk_id} parent {parent.chunk_id} has mismatched document_id"
            )
    return problems

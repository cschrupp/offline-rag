"""Source-bound structured table parent/child context behavior."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest

from offline_rag.chunking.persistence import (
    chunk_artifact_relpath,
    write_chunk_artifact,
    write_chunk_set_manifest,
)
from offline_rag.chunking.pipeline import build_chunk_config_hash
from offline_rag.chunking.structure_aware import ChunkerBudgets, StructureAwareChunker
from offline_rag.chunking.tokenize import FakeTokenCounter
from offline_rag.config.models import AppSettings, ContextSettings, PathSettings
from offline_rag.context.config_hash import (
    build_context_config_hash,
    build_context_semantic_payload,
)
from offline_rag.context.contracts import (
    BINDING_CONTIGUOUS,
    BINDING_VERIFIED_TABLE,
    TABLE_PARENT_BINDING_CONTRACT,
)
from offline_rag.context.expand import ContextExpander, ExpandedContext
from offline_rag.context.store import (
    ChunkStructureStore,
    ContextStructureError,
    load_structure_store_for_chunk_manifest,
)
from offline_rag.core.ids import (
    artifact_bytes_hash,
    chunk_artifact_id,
    chunk_set_id_from_entries,
    content_hash_from_bytes,
    context_config_hash,
    corpus_id_from_entries,
    document_id_from_bytes,
    parsed_artifact_id,
)
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.chunking import (
    ChunkSetDocumentEntry,
    ChunkSetManifest,
    DocumentChunkArtifact,
)
from offline_rag.domain.corpus import CorpusDocumentEntry, CorpusManifest
from offline_rag.domain.documents import Chunk, ChunkKind, Document
from offline_rag.domain.indexing import HybridRerankCandidate, HybridRerankProvenance
from offline_rag.ingestion.persistence import (
    write_corpus_manifest,
    write_parsed_document,
)


@dataclass
class TableFixture:
    settings: AppSettings
    counter: FakeTokenCounter
    parsed: ParsedDocument
    artifact_path: Path
    parsed_path: Path
    chunk_manifest_path: Path
    chunk_manifest: ChunkSetManifest

    def reload_store(self) -> ChunkStructureStore:
        return load_structure_store_for_chunk_manifest(
            self.settings,
            self.chunk_manifest_path.name,
        )

    def mutate_artifact(
        self,
        change: Callable[[DocumentChunkArtifact], DocumentChunkArtifact],
    ) -> None:
        artifact = self._load_artifact()
        changed = change(artifact)
        data = changed.model_dump_json().encode("utf-8")
        self.artifact_path.write_bytes(data)
        entry = self.chunk_manifest.documents[0].model_copy(
            update={"chunk_artifact_hash": artifact_bytes_hash(data)}
        )
        self.chunk_manifest = self.chunk_manifest.model_copy(
            update={"documents": [entry]}
        )
        self.chunk_manifest_path.write_text(
            self.chunk_manifest.model_dump_json(), encoding="utf-8"
        )

    def _load_artifact(self) -> DocumentChunkArtifact:
        from offline_rag.chunking.persistence import load_chunk_artifact

        return load_chunk_artifact(self.artifact_path)


def _fixture(
    tmp_path: Path,
    table_text: str,
    *,
    surrounding_prose: bool = False,
    second_table: bool | str = False,
    child_max: int = 8,
) -> TableFixture:
    paths = PathSettings(
        raw_data=tmp_path / "raw",
        manifests=tmp_path / "manifests",
        processed=tmp_path / "processed",
        corpora=tmp_path / "corpora",
        chunks=tmp_path / "chunks",
        chunk_manifests=tmp_path / "chunk-manifests",
        tokenizer_artifacts=tmp_path / "tokenizers",
    )
    defaults = AppSettings()
    chunking = defaults.chunking.model_copy(
        update={
            "tokenizer": defaults.chunking.tokenizer.model_copy(
                update={"implementation": "fake", "encoding": "whitespace"}
            ),
            "child": defaults.chunking.child.model_copy(
                update={"target_tokens": child_max, "max_tokens": child_max}
            ),
            "parent": defaults.chunking.parent.model_copy(
                update={"target_tokens": 1_000, "max_tokens": 2_000}
            ),
        }
    )
    settings = AppSettings(paths=paths, chunking=chunking)
    counter = FakeTokenCounter()
    source_bytes = b"synthetic source identity for structured table binding"
    document_id = document_id_from_bytes(source_bytes)
    source_hash = content_hash_from_bytes(source_bytes)
    parse_hash = "parsecfg_structured_table_fixture"
    parsed_id = parsed_artifact_id(document_id, parse_hash)

    source_blocks: list[ContentBlock] = []
    if surrounding_prose:
        source_blocks.append(
            ContentBlock(
                id="prose-before",
                document_id=document_id,
                order=len(source_blocks),
                content_type=ContentType.TEXT,
                text="Introductory prose establishes the section context.",
                page_number=3,
                section_path=["Section 4"],
            )
        )
    source_blocks.append(
        ContentBlock(
            id="table-main",
            document_id=document_id,
            order=len(source_blocks),
            content_type=ContentType.TABLE,
            text=table_text,
            page_number=4,
            section_path=["Section 4"],
        )
    )
    if second_table:
        source_blocks.append(
            ContentBlock(
                id="table-secondary",
                document_id=document_id,
                order=len(source_blocks),
                content_type=ContentType.TABLE,
                text=(
                    second_table
                    if isinstance(second_table, str)
                    else "Code Meaning\nA Alpha\nB Beta\nC Gamma"
                ),
                page_number=5,
                section_path=["Section 4"],
            )
        )
    if surrounding_prose:
        source_blocks.append(
            ContentBlock(
                id="prose-after",
                document_id=document_id,
                order=len(source_blocks),
                content_type=ContentType.TEXT,
                text="Following prose describes the table's use.",
                page_number=5,
                section_path=["Section 4"],
            )
        )

    parsed = ParsedDocument(
        document=Document(
            document_id=document_id,
            source_uri="fixture://table-source",
            title="Structured table fixture",
            content_hash=source_hash,
            ingested_at=datetime.now(tz=UTC),
            parser_version="fixture-parser-v1",
        ),
        blocks=source_blocks,
        parser_name="fixture-parser",
        parser_version="fixture-parser-v1",
        parsed_artifact_id=parsed_id,
        parse_config_hash=parse_hash,
    )
    parsed_path, parsed_digest = write_parsed_document(paths.processed, parsed)

    corpus_config_hash = "corpus-parse-config-fixture"
    corpus_id = corpus_id_from_entries(
        schema_version="offline-rag-corpus-manifest-v1",
        parse_cfg_hash=corpus_config_hash,
        document_identities=[
            {
                "document_id": document_id,
                "source_content_hash": source_hash,
                "processed_artifact_hash": parsed_digest,
                "parsed_artifact_id": parsed_id,
            }
        ],
    )
    corpus_entry = CorpusDocumentEntry(
        document_id=document_id,
        source_path="fixture/table-source",
        source_name="table-source",
        source_content_hash=source_hash,
        source_size_bytes=len(source_bytes),
        source_media_type="application/pdf",
        parser_name=parsed.parser_name,
        parser_version=parsed.parser_version,
        block_count=len(parsed.blocks),
        processed_artifact=f"processed/{parsed_id}.json",
        processed_artifact_hash=parsed_digest,
        parsed_artifact_id=parsed_id,
        parse_config_hash=parse_hash,
    )
    corpus_manifest = CorpusManifest(
        corpus_id=corpus_id,
        corpus_hash=corpus_id,
        config_hash=corpus_config_hash,
        created_at=datetime.now(tz=UTC),
        documents=[corpus_entry],
    )
    write_corpus_manifest(paths.manifests, corpus_manifest)

    chunk_config = build_chunk_config_hash(settings.chunking)
    artifact_id = chunk_artifact_id(parsed_id, chunk_config)
    budgets = ChunkerBudgets(
        child_target=child_max,
        child_max=child_max,
        parent_target=1_000,
        parent_max=2_000,
        parent_child=True,
    )
    artifact = StructureAwareChunker(counter, budgets).chunk_document(
        parsed,
        chunk_cfg_hash=chunk_config,
        parsed_artifact_id=parsed_id,
        chunk_artifact_id=artifact_id,
    )
    artifact_path, artifact_digest = write_chunk_artifact(paths.chunks, artifact)
    chunkset_id = chunk_set_id_from_entries(
        corpus_id=corpus_id,
        chunk_cfg_hash=chunk_config,
        chunker_version=artifact.chunker_version,
        document_entries=[
            {
                "document_id": document_id,
                "parsed_artifact_id": parsed_id,
                "chunk_artifact_id": artifact_id,
            }
        ],
    )
    chunk_entry = ChunkSetDocumentEntry(
        document_id=document_id,
        parsed_artifact_id=parsed_id,
        chunk_artifact_id=artifact_id,
        chunk_artifact=chunk_artifact_relpath(artifact_id),
        chunk_artifact_hash=artifact_digest,
        parent_count=artifact.parent_count,
        child_count=artifact.child_count,
    )
    chunk_manifest = ChunkSetManifest(
        chunk_set_id=chunkset_id,
        corpus_id=corpus_id,
        chunk_config_hash=chunk_config,
        chunker_version=artifact.chunker_version,
        tokenizer_name=counter.name,
        tokenizer_encoding=counter.encoding,
        documents=[chunk_entry],
        total_parent_count=artifact.parent_count,
        total_child_count=artifact.child_count,
        created_at=datetime.now(tz=UTC),
    )
    chunk_manifest_path = write_chunk_set_manifest(
        paths.chunk_manifests, chunk_manifest
    )
    return TableFixture(
        settings=settings,
        counter=counter,
        parsed=parsed,
        artifact_path=artifact_path,
        parsed_path=parsed_path,
        chunk_manifest_path=chunk_manifest_path,
        chunk_manifest=chunk_manifest,
    )


def _table_children(
    store: ChunkStructureStore,
    block_id: str = "table-main",
) -> list[Chunk]:
    return sorted(
        (
            child
            for child in store.children.values()
            if child.source_block_ids == [block_id]
            and child.content_type == ContentType.TABLE.value
        ),
        key=lambda child: child.order,
    )


def _candidate(child: Chunk, rank: int = 1) -> HybridRerankCandidate:
    return HybridRerankCandidate(
        rank=rank,
        score=1.0 / rank,
        chunk_id=child.chunk_id,
        document_id=child.document_id,
        text=child.text,
        hybrid_rerank=HybridRerankProvenance(
            reranker_score=1.0 / rank,
            hybrid_rank=rank,
            rrf_score=0.01,
            dense_rank=rank,
            dense_score=0.9,
        ),
    )


def _expand(
    fixture: TableFixture,
    child: Chunk,
    *,
    max_tokens: int,
    strategy: str = "parent",
    neighbor_window: int = 0,
    extra_anchors: list[Chunk] | None = None,
):
    store = fixture.reload_store()
    anchors = [child, *(extra_anchors or [])]
    candidates = [_candidate(item, rank) for rank, item in enumerate(anchors, start=1)]
    context = ContextSettings(
        strategy=strategy,
        anchor_k=max(len(candidates), 1),
        max_context_tokens=max_tokens,
        neighbor_window=neighbor_window,
    )
    return ContextExpander(
        store=store,
        counter=fixture.counter,
        context=context,
    ).expand(candidates)


def _plain_chunk(
    *,
    chunk_id: str,
    text: str,
    counter: FakeTokenCounter,
    kind: ChunkKind,
    parent_chunk_id: str | None = None,
    previous_chunk_id: str | None = None,
    next_chunk_id: str | None = None,
    order: int = 0,
) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        document_id="ordinary-document",
        kind=kind,
        parent_chunk_id=parent_chunk_id,
        text=text,
        order=order,
        token_count=counter.count(text),
        content_type=ContentType.TEXT.value,
        content_hash=f"content-{chunk_id}",
        source_block_ids=[f"block-{chunk_id}"],
        previous_chunk_id=previous_chunk_id,
        next_chunk_id=next_chunk_id,
    )


def _expand_plain_anchor(
    *,
    parent_text: str,
    child_text: str,
    max_tokens: int,
) -> ExpandedContext:
    counter = FakeTokenCounter()
    parent = _plain_chunk(
        chunk_id="ordinary-parent",
        text=parent_text,
        counter=counter,
        kind=ChunkKind.PARENT,
    )
    child = _plain_chunk(
        chunk_id="ordinary-child",
        text=child_text,
        counter=counter,
        kind=ChunkKind.CHILD,
        parent_chunk_id=parent.chunk_id,
    )
    store = ChunkStructureStore(
        children={child.chunk_id: child},
        parents={parent.chunk_id: parent},
        chunk_set_id="ordinary-chunk-set",
        corpus_id="ordinary-corpus",
    )
    result = ContextExpander(
        store=store,
        counter=counter,
        context=ContextSettings(
            strategy="parent",
            anchor_k=1,
            max_context_tokens=max_tokens,
        ),
    ).expand([_candidate(child)])
    return result


TABLE = "Parameter Value Unit\nA 10 m\nB 20 m\nC 30 m\nD 40 m"


def test_first_and_later_table_partitions_have_distinct_verified_bindings(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    store = fixture.reload_store()
    parent = next(iter(store.parents.values()))
    first, later, *_ = _table_children(store)

    first_binding = store.verify_structured_table_binding(
        parent, first, counter=fixture.counter
    )
    later_binding = store.verify_structured_table_binding(
        parent, later, counter=fixture.counter
    )

    assert first_binding.kind == BINDING_CONTIGUOUS
    assert parent.text[first_binding.start_char : first_binding.end_char] == first.text
    assert later_binding.kind == BINDING_VERIFIED_TABLE
    assert later_binding.start_char is None
    assert later_binding.end_char is None


def test_later_partition_emits_unchanged_parent_when_it_fits(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE, surrounding_prose=True)
    store = fixture.reload_store()
    parent = next(iter(store.parents.values()))
    later = _table_children(store)[1]

    result = _expand(fixture, later, max_tokens=100)

    assert len(result.evidence_units) == 1
    assert result.evidence_units[0].kind == "parent"
    assert result.evidence_units[0].text == parent.text
    assert result.diagnostics.structured_table_bindings_verified == 1
    assert result.diagnostics.full_parent_emissions == 1
    assert result.diagnostics.structured_table_child_fallbacks == 0


def test_verified_table_child_fallback_preserves_child_identity_and_locator(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    store = fixture.reload_store()
    later = _table_children(store)[1]

    result = _expand(fixture, later, max_tokens=6)

    assert len(result.evidence_units) == 1
    unit = result.evidence_units[0]
    assert unit.kind == "child"
    assert unit.source_chunk_id == later.chunk_id
    assert unit.document_id == later.document_id
    assert unit.parent_chunk_id == later.parent_chunk_id
    assert unit.page_start == later.page_start == 4
    assert unit.text == later.text
    assert unit.clipped is False
    assert unit.clip is None
    assert unit.relationship == "verified_table_child_fallback"
    assert unit.metadata["parent_child_binding"] == BINDING_VERIFIED_TABLE
    assert result.diagnostics.structured_table_child_fallbacks == 1
    assert result.diagnostics.full_parent_emissions == 0
    assert result.context_token_count <= 6


def test_budget_stop_when_parent_and_verified_child_do_not_fit(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE)
    later = _table_children(fixture.reload_store())[1]

    result = _expand(fixture, later, max_tokens=5)

    assert result.evidence_units == []
    assert result.diagnostics.stop_reason == "anchor_would_not_fit"
    assert result.diagnostics.budget_exhausted is True
    assert result.diagnostics.structured_table_bindings_verified == 1
    assert result.diagnostics.structured_table_child_fallbacks == 0


def test_child_fallback_does_not_suppress_legitimate_neighbor_siblings(
    tmp_path: Path,
) -> None:
    many_rows = "Parameter Value Unit\n" + "\n".join(
        f"R{index} {index} m" for index in range(10)
    )
    fixture = _fixture(tmp_path, many_rows)
    store = fixture.reload_store()
    target = _table_children(store)[4]

    result = _expand(
        fixture,
        target,
        max_tokens=20,
        strategy="parent+neighbors",
        neighbor_window=1,
    )

    assert [unit.kind for unit in result.evidence_units] == ["child"] * 3
    assert target.chunk_id in [unit.source_chunk_id for unit in result.evidence_units]
    assert result.diagnostics.structured_table_child_fallbacks == 1
    assert result.diagnostics.containment_suppressions == 0
    assert result.diagnostics.context_token_count <= 20


def test_repeated_table_anchor_deduplicates_fallback_by_child_identity(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    later = _table_children(fixture.reload_store())[1]

    result = _expand(
        fixture,
        later,
        max_tokens=6,
        extra_anchors=[later],
    )

    assert len(result.evidence_units) == 1
    assert result.evidence_units[0].source_chunk_id == later.chunk_id
    assert result.diagnostics.dedup_hits == 1


@pytest.mark.parametrize(
    "table_text",
    [
        "Parameter Value Unit\r\nA 10 m\r\nB 20 m\r\nC 30 m",
        "Parameter Value Unit\nA 10 m\n\nB 20 m\nC 30 m",
        "| Parameter | Value |\n| --- | --- |\n| μ | 10 Ω |\n| ν | 20 Ω |",
        "Code Meaning\nA first line\ncontinued description\nB second entry",
    ],
)
def test_canonical_table_variants_bind_without_normalization(
    tmp_path: Path,
    table_text: str,
) -> None:
    fixture = _fixture(tmp_path, table_text, surrounding_prose=True)
    store = fixture.reload_store()
    table_children = _table_children(store)
    assert len(table_children) >= 2

    later = table_children[1]
    binding = store.verify_structured_table_binding(
        store.resolve_parent_for_child(later),
        later,
        counter=fixture.counter,
    )

    assert binding.kind == BINDING_VERIFIED_TABLE


def test_identical_later_partition_is_not_misbound_to_first_equal_text(
    tmp_path: Path,
) -> None:
    duplicate_rows = "Parameter Value Unit\n" + "\n".join(["A 10 m"] * 4)
    fixture = _fixture(tmp_path, duplicate_rows)
    store = fixture.reload_store()
    table_children = _table_children(store)
    assert len(table_children) >= 2
    assert table_children[0].text == table_children[1].text
    assert (
        table_children[1].text in store.parents[table_children[1].parent_chunk_id].text
    )

    binding = store.verify_structured_table_binding(
        store.resolve_parent_for_child(table_children[1]),
        table_children[1],
        counter=fixture.counter,
    )

    assert binding.kind == BINDING_VERIFIED_TABLE
    assert binding.start_char is None


@pytest.mark.parametrize(
    "mutation",
    [
        lambda artifact: artifact.model_copy(
            update={
                "children": [
                    artifact.children[0].model_copy(
                        update={
                            "text": artifact.children[0].text.replace(
                                "Parameter", "Metric"
                            )
                        }
                    ),
                    *artifact.children[1:],
                ]
            }
        ),
        lambda artifact: artifact.model_copy(
            update={
                "children": [
                    *artifact.children[:1],
                    artifact.children[1].model_copy(
                        update={
                            "text": artifact.children[1].text.replace("20 m", "99 m")
                        }
                    ),
                    *artifact.children[2:],
                ]
            }
        ),
        lambda artifact: artifact.model_copy(
            update={
                "children": [
                    *artifact.children[:1],
                    artifact.children[1].model_copy(
                        update={
                            "text": artifact.children[1].text.replace(
                                "B 20 m", "C 30 m"
                            )
                        }
                    ),
                    *artifact.children[2:],
                ]
            }
        ),
        lambda artifact: artifact.model_copy(
            update={
                "children": [
                    artifact.children[0],
                    artifact.children[2].model_copy(update={"order": 1}),
                    artifact.children[1].model_copy(update={"order": 2}),
                    *artifact.children[3:],
                ]
            }
        ),
    ],
    ids=[
        "modified-header",
        "modified-cell",
        "omitted-or-replaced-row",
        "reordered-rows",
    ],
)
def test_noncanonical_table_child_content_is_rejected(
    tmp_path: Path,
    mutation: Callable[[DocumentChunkArtifact], DocumentChunkArtifact],
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    fixture.mutate_artifact(mutation)
    store = fixture.reload_store()
    later = _table_children(store)[1]

    with pytest.raises(ContextStructureError, match="canonical_chunk_replay_mismatch"):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(later), later, counter=fixture.counter
        )


def test_child_claiming_block_outside_parent_is_rejected(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE)

    def add_unbound_source_block(artifact):
        children = list(artifact.children)
        child = next(item for item in children if item.order == 1)
        children[children.index(child)] = child.model_copy(
            update={"source_block_ids": ["block-outside-parent"]}
        )
        return artifact.model_copy(update={"children": children})

    fixture.mutate_artifact(add_unbound_source_block)
    store = fixture.reload_store()
    later = next(child for child in store.children.values() if child.order == 1)

    with pytest.raises(ContextStructureError, match="unverified_table_derivation"):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(later), later, counter=fixture.counter
        )


def test_rows_combined_from_different_tables_are_rejected(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE, second_table=True)

    def combine_table_blocks(artifact):
        children = list(artifact.children)
        child = next(
            item
            for item in children
            if item.source_block_ids == ["table-main"] and item.order > 0
        )
        children[children.index(child)] = child.model_copy(
            update={"text": f"{child.text}\nA Alpha"}
        )
        return artifact.model_copy(update={"children": children})

    fixture.mutate_artifact(combine_table_blocks)
    store = fixture.reload_store()
    later = next(
        child
        for child in store.children.values()
        if child.source_block_ids == ["table-main"] and child.order > 0
    )

    with pytest.raises(ContextStructureError, match="canonical_chunk_replay_mismatch"):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(later), later, counter=fixture.counter
        )


@pytest.mark.parametrize(
    "replacement",
    [
        "Parameter Value Unit\nA 10 m\nB 20 m",
        "Parameter Value Unit\nA 10 m\nC 30 m\nD 40 m",
    ],
    ids=["shortened-table-child", "table-child-with-omitted-row"],
)
def test_partial_full_table_substring_requires_canonical_replay(
    tmp_path: Path,
    replacement: str,
) -> None:
    fixture = _fixture(tmp_path, TABLE, child_max=20)

    def shorten_only_table_child(artifact):
        children = list(artifact.children)
        children[0] = children[0].model_copy(update={"text": replacement})
        return artifact.model_copy(update={"children": children})

    fixture.mutate_artifact(shorten_only_table_child)
    store = fixture.reload_store()
    shortened = _table_children(store)[0]

    with pytest.raises(ContextStructureError, match="canonical_chunk_replay_mismatch"):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(shortened),
            shortened,
            counter=fixture.counter,
        )


def test_partial_table_child_without_repeated_header_requires_replay(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE, child_max=8)

    def remove_repeated_header(artifact):
        children = list(artifact.children)
        later_child_index = next(
            index
            for index, item in enumerate(children)
            if item.source_block_ids == ["table-main"] and item.order == 1
        )
        later_child = children[later_child_index]
        children[later_child_index] = later_child.model_copy(
            update={"text": later_child.text.splitlines()[-1]}
        )
        return artifact.model_copy(update={"children": children})

    fixture.mutate_artifact(remove_repeated_header)
    store = fixture.reload_store()
    malformed = next(
        child
        for child in store.children.values()
        if child.source_block_ids == ["table-main"] and child.order == 1
    )

    assert malformed.text in fixture.parsed.blocks[0].text
    with pytest.raises(ContextStructureError, match="canonical_chunk_replay_mismatch"):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(malformed),
            malformed,
            counter=fixture.counter,
        )


def test_table_child_assigned_to_the_wrong_table_block_is_rejected(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE, second_table=True, child_max=8)

    def assign_main_child_to_secondary_table(artifact):
        children = list(artifact.children)
        child_index = next(
            index
            for index, item in enumerate(children)
            if item.source_block_ids == ["table-main"] and item.order == 1
        )
        children[child_index] = children[child_index].model_copy(
            update={"source_block_ids": ["table-secondary"]}
        )
        return artifact.model_copy(update={"children": children})

    fixture.mutate_artifact(assign_main_child_to_secondary_table)
    store = fixture.reload_store()
    misassigned = next(
        child
        for child in store.children.values()
        if child.source_block_ids == ["table-secondary"] and child.order == 1
    )

    with pytest.raises(ContextStructureError, match="canonical_chunk_replay_mismatch"):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(misassigned),
            misassigned,
            counter=fixture.counter,
        )


def test_ambiguous_table_parent_placement_fails_when_clipping_is_required(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE, second_table=TABLE, child_max=20)
    store = fixture.reload_store()
    child = _table_children(store, "table-main")[0]
    parent = store.resolve_parent_for_child(child)
    assert parent.text.count(child.text) == 2

    with pytest.raises(ContextStructureError, match="occurs 2 times"):
        ContextExpander(
            store=store,
            counter=fixture.counter,
            context=ContextSettings(
                strategy="parent",
                max_context_tokens=fixture.counter.count(parent.text) - 1,
            ),
        ).expand([_candidate(child)])


def test_wrong_parent_span_metadata_is_rejected_before_fallback(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE)

    def add_wrong_span(artifact):
        children = list(artifact.children)
        child = children[1]
        children[1] = child.model_copy(
            update={
                "metadata": {"parent_char_start": 0, "parent_char_end": len(child.text)}
            }
        )
        return artifact.model_copy(update={"children": children})

    fixture.mutate_artifact(add_wrong_span)
    store = fixture.reload_store()
    later = _table_children(store)[1]

    with pytest.raises(ContextStructureError, match="canonical_chunk_replay_mismatch"):
        ContextExpander(
            store=store,
            counter=fixture.counter,
            context=ContextSettings(strategy="parent", max_context_tokens=6),
        ).expand([_candidate(later)])


@pytest.mark.parametrize("source_action", ["missing", "tampered"])
def test_missing_or_tampered_pinned_source_fails_closed(
    tmp_path: Path,
    source_action: str,
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    if source_action == "missing":
        fixture.parsed_path.unlink()
    else:
        fixture.parsed_path.write_bytes(fixture.parsed_path.read_bytes() + b" ")
    store = fixture.reload_store()
    later = _table_children(store)[1]

    expected = (
        "missing_pinned_parsed_artifact"
        if source_action == "missing"
        else "parsed_artifact_checksum_mismatch"
    )
    with pytest.raises(ContextStructureError, match=expected):
        store.verify_structured_table_binding(
            store.resolve_parent_for_child(later), later, counter=fixture.counter
        )


def test_cross_document_parent_is_rejected(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE)
    store = fixture.reload_store()
    later = _table_children(store)[1]
    parent = store.resolve_parent_for_child(later)
    wrong_parent = parent.model_copy(update={"document_id": "different-document"})
    store.parents[parent.chunk_id] = wrong_parent

    with pytest.raises(ContextStructureError, match="cross_document_parent"):
        store.verify_structured_table_binding(
            wrong_parent, later, counter=fixture.counter
        )


def test_table_child_without_source_verifier_cannot_use_substring_fallback(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    loaded = fixture.reload_store()
    later = _table_children(loaded)[1]
    store = ChunkStructureStore(
        children=loaded.children,
        parents=loaded.parents,
        chunk_set_id=loaded.chunk_set_id,
        corpus_id=loaded.corpus_id,
    )

    with pytest.raises(ContextStructureError, match="unverified_table_derivation"):
        ContextExpander(
            store=store,
            counter=fixture.counter,
            context=ContextSettings(strategy="parent", max_context_tokens=6),
        ).expand([_candidate(later)])


def test_chunk_artifact_checksum_is_verified_at_load(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE)
    fixture.artifact_path.write_bytes(fixture.artifact_path.read_bytes() + b" ")

    with pytest.raises(ContextStructureError, match="chunk artifact checksum mismatch"):
        fixture.reload_store()


def test_parent_context_contract_changes_but_child_only_does_not() -> None:
    counter = FakeTokenCounter()
    parent = ContextSettings(strategy="parent", max_context_tokens=6_000)
    child = ContextSettings(strategy="child-only", max_context_tokens=6_000)
    current_parent_payload = build_context_semantic_payload(
        parent, token_counter=counter
    )
    current_child_payload = build_context_semantic_payload(child, token_counter=counter)
    old_parent_payload = {
        key: value
        for key, value in current_parent_payload.items()
        if key != "table_parent_binding_contract"
    }

    assert current_parent_payload["table_parent_binding_contract"] == (
        TABLE_PARENT_BINDING_CONTRACT
    )
    assert build_context_config_hash(parent, token_counter=counter) != (
        context_config_hash(old_parent_payload)
    )
    assert "table_parent_binding_contract" not in current_child_payload
    assert build_context_config_hash(child, token_counter=counter) == (
        context_config_hash(current_child_payload)
    )


def test_repeated_ordinary_anchor_emits_fitting_parent_without_unique_span() -> None:
    parent_text = "Repeated paragraph\n\nRepeated paragraph"

    result = _expand_plain_anchor(
        parent_text=parent_text,
        child_text="Repeated paragraph",
        max_tokens=4,
    )

    assert len(result.evidence_units) == 1
    assert result.evidence_units[0].kind == "parent"
    assert result.evidence_units[0].text == parent_text
    assert result.diagnostics.full_parent_emissions == 1
    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.contiguous_bindings_verified == 0


def test_ambiguous_ordinary_anchor_still_requires_span_when_clipping() -> None:
    with pytest.raises(ContextStructureError, match="occurs 2 times"):
        _expand_plain_anchor(
            parent_text="Repeated paragraph\n\nRepeated paragraph",
            child_text="Repeated paragraph",
            max_tokens=2,
        )


def test_whitespace_normalized_ordinary_child_can_emit_fitting_parent() -> None:
    parent_text = "A normalized\nparagraph with whitespace"

    result = _expand_plain_anchor(
        parent_text=parent_text,
        child_text="A normalized paragraph with whitespace",
        max_tokens=6,
    )

    assert len(result.evidence_units) == 1
    assert result.evidence_units[0].kind == "parent"
    assert result.evidence_units[0].text == parent_text
    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.contiguous_bindings_verified == 0


def test_unique_clipped_ordinary_anchor_reports_contiguous_span() -> None:
    result = _expand_plain_anchor(
        parent_text="one two three four five",
        child_text="three",
        max_tokens=3,
    )

    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.contiguous_bindings_verified == 1
    assert result.diagnostics.clipping_occurred


def test_unique_ordinary_span_is_reported_when_anchor_cannot_fit() -> None:
    result = _expand_plain_anchor(
        parent_text="one two three four five",
        child_text="three four",
        max_tokens=1,
    )

    assert result.diagnostics.stop_reason == "anchor_would_not_fit"
    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.contiguous_bindings_verified == 1


def test_contiguous_historical_table_does_not_require_current_chunk_config(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE, child_max=20)
    child = _table_children(fixture.reload_store())[0]
    current_chunking = fixture.settings.chunking.model_copy(
        update={
            "child": fixture.settings.chunking.child.model_copy(
                update={"max_tokens": 21}
            )
        }
    )
    current_settings = fixture.settings.model_copy(
        update={"chunking": current_chunking}
    )
    store = load_structure_store_for_chunk_manifest(
        current_settings,
        fixture.chunk_manifest_path.name,
    )

    result = ContextExpander(
        store=store,
        counter=fixture.counter,
        context=ContextSettings(strategy="parent", max_context_tokens=100),
    ).expand([_candidate(child)])

    assert result.evidence_units[0].kind == "parent"
    assert result.evidence_units[0].text == store.resolve_parent_for_child(child).text
    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.contiguous_bindings_verified == 1
    assert result.diagnostics.structured_table_bindings_verified == 0


def test_partial_contiguous_table_partition_uses_canonical_replay(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE, child_max=8)
    store = fixture.reload_store()
    first_partition = _table_children(store)[0]

    binding = store.verify_structured_table_binding(
        store.resolve_parent_for_child(first_partition),
        first_partition,
        counter=fixture.counter,
    )

    assert binding.kind == BINDING_CONTIGUOUS
    assert binding.start_char is not None
    assert binding.end_char is not None


def test_noncontiguous_table_still_fails_closed_without_historical_config(
    tmp_path: Path,
) -> None:
    fixture = _fixture(tmp_path, TABLE, child_max=8)
    child = _table_children(fixture.reload_store())[1]
    current_chunking = fixture.settings.chunking.model_copy(
        update={
            "child": fixture.settings.chunking.child.model_copy(
                update={"max_tokens": 9}
            )
        }
    )
    current_settings = fixture.settings.model_copy(
        update={"chunking": current_chunking}
    )
    store = load_structure_store_for_chunk_manifest(
        current_settings,
        fixture.chunk_manifest_path.name,
    )

    with pytest.raises(
        ContextStructureError,
        match="chunk_config_identity_unavailable",
    ):
        ContextExpander(
            store=store,
            counter=fixture.counter,
            context=ContextSettings(strategy="parent", max_context_tokens=6),
        ).expand([_candidate(child)])


def test_noncontiguous_table_parses_exact_bytes_that_passed_checksum(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = _fixture(tmp_path, TABLE)
    child = _table_children(fixture.reload_store())[1]
    store = fixture.reload_store()
    original_read_text = Path.read_text

    def reject_parsed_artifact_text_read(path: Path, *args, **kwargs) -> str:
        if path.resolve() == fixture.parsed_path.resolve():
            raise AssertionError("verified parsed bytes must be deserialized directly")
        return original_read_text(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", reject_parsed_artifact_text_read)

    binding = store.verify_structured_table_binding(
        store.resolve_parent_for_child(child),
        child,
        counter=fixture.counter,
    )

    assert binding.kind == BINDING_VERIFIED_TABLE


def test_table_fallback_counters_survive_neighbor_budget_stop(tmp_path: Path) -> None:
    fixture = _fixture(tmp_path, TABLE)
    target = _table_children(fixture.reload_store())[1]
    target_tokens = fixture.counter.count(target.text)

    result = _expand(
        fixture,
        target,
        max_tokens=target_tokens,
        strategy="parent+neighbors",
        neighbor_window=1,
    )

    assert result.diagnostics.stop_reason == "child_would_not_fit"
    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.structured_table_bindings_verified == 1
    assert result.diagnostics.structured_table_child_fallbacks == 1


def test_full_parent_counters_survive_neighbor_budget_stop() -> None:
    counter = FakeTokenCounter()
    parent = _plain_chunk(
        chunk_id="direct-parent",
        text="Direct evidence",
        counter=counter,
        kind=ChunkKind.PARENT,
    )
    neighbor_parent = _plain_chunk(
        chunk_id="neighbor-parent",
        text="Separate neighbor has several words",
        counter=counter,
        kind=ChunkKind.PARENT,
        order=1,
    )
    anchor = _plain_chunk(
        chunk_id="direct-child",
        text="Direct evidence",
        counter=counter,
        kind=ChunkKind.CHILD,
        parent_chunk_id=parent.chunk_id,
        next_chunk_id="neighbor-child",
    )
    neighbor = _plain_chunk(
        chunk_id="neighbor-child",
        text="Separate neighbor has several words",
        counter=counter,
        kind=ChunkKind.CHILD,
        parent_chunk_id=neighbor_parent.chunk_id,
        previous_chunk_id=anchor.chunk_id,
        order=1,
    )
    store = ChunkStructureStore(
        children={anchor.chunk_id: anchor, neighbor.chunk_id: neighbor},
        parents={parent.chunk_id: parent, neighbor_parent.chunk_id: neighbor_parent},
        chunk_set_id="ordinary-neighbor-chunk-set",
        corpus_id="ordinary-neighbor-corpus",
    )

    result = ContextExpander(
        store=store,
        counter=counter,
        context=ContextSettings(
            strategy="parent+neighbors",
            anchor_k=1,
            neighbor_window=1,
            max_context_tokens=counter.count(parent.text),
        ),
    ).expand([_candidate(anchor)])

    assert result.diagnostics.stop_reason == "child_would_not_fit"
    assert result.diagnostics.parent_memberships_verified == 1
    assert result.diagnostics.contiguous_bindings_verified == 0
    assert result.diagnostics.full_parent_emissions == 1

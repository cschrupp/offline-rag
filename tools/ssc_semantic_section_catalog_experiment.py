"""Build and evaluate the isolated SSC semantic section candidate catalog.

The experiment uses the pinned revision-10 artifacts and canonical local
retrieval, fusion, reranking and context-assembly components. It does not call
a generation or query-rewriting provider and does not write to application
data roots.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import uuid
from collections import Counter
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from ssc_enriched_passage_index_experiment import (
    BASE_DENSE_ID,
    BASE_LEXICAL_ID,
    CATALOG_R2_QUERY,
    CHUNK_SET_ID,
    CORPUS_ID,
    ORIGINAL_QUERY,
    SNAPSHOT_ID,
    TARGET_CHUNK_ID,
    TARGET_DOCUMENT_ID,
    WORKSPACE_ID,
    ResourceSampler,
    _canonical_json,
    _directory_size,
    _load_base_vectors,
    _score_to_observation,
    _sha256_file,
    _to_hybrid_candidates,
    _verify_bindings,
    lexical_arm_config_hash,
)

from offline_rag.app.workspace.semantic_catalog import (
    build_scoped_rewrite_catalog_metadata,
)
from offline_rag.chunking.tokenize import TiktokenTokenCounter
from offline_rag.context.expand import ContextExpander
from offline_rag.context.store import load_structure_store_for_chunk_manifest
from offline_rag.core.ids import MODEL_QUERY_PROMPT_V1, RAW_QUERY_V1
from offline_rag.dense.backend import DensePointRecord
from offline_rag.dense.embedder import SentenceTransformersEmbedder
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.dense.query_text import (
    require_registered_query_prompt,
)
from offline_rag.domain.indexing import FusionProvenance, HybridCandidate
from offline_rag.evaluation.ssc_semantic_section_catalog import (
    SECTION_NOMINATION_POLICY,
    SECTION_QUERY_REPRESENTATION,
    SEMANTIC_SECTION_RECORD_CONTRACT,
    RankedSectionRecord,
    SectionRecordBinding,
    SemanticSectionRecord,
    acquire_candidates_with_catalog,
    bind_section_to_children,
    build_semantic_section_records,
    render_section_metadata_value,
)
from offline_rag.hybrid.fusion import RankedBranchHit, ReciprocalRankFusion
from offline_rag.ingestion.semantic_catalog import SemanticCatalogStore
from offline_rag.lexical.analyzer import TechnicalLexicalAnalyzer
from offline_rag.lexical.backend import LexicalDocumentInput, LocalInvertedIndexBackend
from offline_rag.recovery.catalog_token_counting import (
    CATALOG_RESPONSE_FORMAT,
    QWEN4_ENCODING,
    Qwen4ChatTokenCounter,
)
from offline_rag.recovery.rewrite_prompt import (
    build_catalog_conditional_recovery_rewrite_messages,
)
from offline_rag.rerank.cross_encoder import CrossEncoderReranker
from offline_rag.rerank.input_builder import PlainPairInputBuilder

TOP_K = 30
RERANK_INPUT_K = 30
RERANK_OUTPUT_K = 10
ANCHOR_K = 5
SECTION_TOP_K = 30
REWRITE_INPUT_CEILING = 16_384
REWRITE_CONTEXT_TOKENS = 65_536
REWRITE_OUTPUT_RESERVATION = 256
REWRITE_SAFETY_MARGIN = 256
QWEN4_TOKENIZER_PATH = Path("/tmp/ssc-qwen4-base-tokenizer")
PREVIOUS_PASSAGE_EXPERIMENT = Path(
    "/home/user/.local/share/seneca/diagnostics/"
    "ssc-enriched-passage-index-20261213T035052Z"
)
PASSAGE_CLONE_ROOT = PREVIOUS_PASSAGE_EXPERIMENT / "indexes" / "dense-qdrant"
PASSAGE_CLONE_OBSERVATIONS = (
    PREVIOUS_PASSAGE_EXPERIMENT / "experiment-observations.json"
)


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_json(payload) + b"\n")


def _json_sha(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _source_profile_status(profile: dict[str, Any]) -> str:
    coverage = profile.get("coverage")
    if isinstance(coverage, dict):
        status = coverage.get("status")
        if status in {"partial", "complete"}:
            return str(status)
    return "deterministic"


def _section_values(profile: dict[str, Any]) -> list[dict[str, Any]]:
    value = profile.get("fields", {}).get("sections", {}).get("value")
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _heading_values(profile: dict[str, Any]) -> list[dict[str, Any]]:
    value = profile.get("fields", {}).get("headings", {}).get("value")
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def _heading_key(heading: dict[str, Any]) -> tuple[str, str, int] | None:
    text = heading.get("text")
    block_id = heading.get("source_block_id")
    page = heading.get("page")
    if (
        isinstance(text, str)
        and text.strip()
        and isinstance(block_id, str)
        and block_id
        and isinstance(page, int)
        and not isinstance(page, bool)
        and page > 0
    ):
        return text.strip(), block_id, page
    return None


def _make_section_bindings(
    *,
    catalog_sources: list[dict[str, Any]],
    profiles: dict[str, dict[str, Any]],
    profile_paths: dict[str, Path],
    children_by_document: dict[str, list[Any]],
) -> tuple[list[SectionRecordBinding], dict[str, Any]]:
    bindings: list[SectionRecordBinding] = []
    source_coverage: list[dict[str, Any]] = []
    rejection_counts: Counter[str] = Counter()

    for source in catalog_sources:
        document_id = str(source["document_id"])
        profile = profiles[document_id]
        profile_sha = _sha256_file(profile_paths[document_id])
        status = _source_profile_status(profile)
        sections = _section_values(profile)
        headings = _heading_values(profile)
        represented_headings: set[tuple[str, str, int]] = set()
        source_bindings: list[SectionRecordBinding] = []
        description_eligible_count = 0
        description_mapped_child_count = 0
        description_rejected_count = 0
        unmapped_section_count = 0

        for ordinal, original in enumerate(sections):
            section = dict(original)
            section["_section_ordinal"] = ordinal
            heading_path = section.get("heading_path")
            raw_section_blocks = section.get("source_block_ids")
            section_blocks = (
                set(raw_section_blocks)
                if isinstance(raw_section_blocks, list)
                else set()
            )
            page_start = section.get("page_start")
            page_end = section.get("page_end")
            section_heading_keys: set[tuple[str, str, int]] = set()
            if isinstance(heading_path, list) and isinstance(section_blocks, set):
                for heading in headings:
                    key = _heading_key(heading)
                    if key is None:
                        continue
                    text, block_id, page = key
                    if (
                        text in heading_path
                        and block_id in section_blocks
                        and isinstance(page_start, int)
                        and isinstance(page_end, int)
                        and page_start <= page <= page_end
                    ):
                        section_heading_keys.add(key)

            description_present = (
                section.get("summary_status") == "derived"
                and isinstance(section.get("summary"), str)
                and bool(section["summary"].strip())
            )
            if description_present:
                summary_blocks = section.get("summary_source_block_ids")
                if (
                    not isinstance(summary_blocks, list)
                    or not summary_blocks
                    or not set(summary_blocks).issubset(section_blocks)
                ):
                    section["summary"] = None
                    section["summary_status"] = "unavailable"
                    section["summary_source_block_ids"] = []
                    description_rejected_count += 1
                    rejection_counts["description_provenance_invalid"] += 1

            try:
                binding = bind_section_to_children(
                    section=section,
                    source=source,
                    profile=profile,
                    profile_sha256=profile_sha,
                    workspace_id=WORKSPACE_ID,
                    workspace_revision=10,
                    snapshot_id=SNAPSHOT_ID,
                    children=children_by_document[document_id],
                )
            except (TypeError, ValueError, KeyError) as exc:
                rejection_counts[type(exc).__name__ + ":" + str(exc)] += 1
                continue
            represented_headings.update(section_heading_keys)
            source_bindings.append(binding)
            if binding.description is not None:
                description_eligible_count += 1
                if binding.eligible_child_ids:
                    description_mapped_child_count += 1
            if not binding.eligible_child_ids:
                unmapped_section_count += 1

        # Preserve every deterministic heading even if the section extractor
        # did not place it in a section path. Such rows are tightly bound to
        # the exact heading block and page and may have no eligible children.
        standalone_heading_count = 0
        for heading_ordinal, heading in enumerate(headings):
            key = _heading_key(heading)
            if key is None or key in represented_headings:
                continue
            text, block_id, page = key
            standalone_heading_count += 1
            synthetic_section = {
                "heading_path": [text],
                "source_block_ids": [block_id],
                "page_start": page,
                "page_end": page,
                "_section_ordinal": len(sections) + heading_ordinal,
            }
            try:
                binding = bind_section_to_children(
                    section=synthetic_section,
                    source=source,
                    profile=profile,
                    profile_sha256=profile_sha,
                    workspace_id=WORKSPACE_ID,
                    workspace_revision=10,
                    snapshot_id=SNAPSHOT_ID,
                    children=children_by_document[document_id],
                )
            except (TypeError, ValueError, KeyError) as exc:
                rejection_counts[
                    "standalone_" + type(exc).__name__ + ":" + str(exc)
                ] += 1
                continue
            source_bindings.append(binding)
            if not binding.eligible_child_ids:
                unmapped_section_count += 1

        bindings.extend(source_bindings)
        source_coverage.append(
            {
                "document_id": document_id,
                "source_name": source["source_name"],
                "source_version_hash": source["content_hash"],
                "profile_id": source["profile_id"],
                "profile_sha256": profile_sha,
                "profile_coverage_status": status,
                "section_inventory_count": len(sections),
                "deterministic_heading_inventory_count": len(headings),
                "bound_section_heading_count": len(source_bindings),
                "standalone_heading_count": standalone_heading_count,
                "description_available_and_bound_count": description_eligible_count,
                "description_with_eligible_children_count": description_mapped_child_count,
                "description_provenance_rejected_count": description_rejected_count,
                "sections_without_eligible_children": unmapped_section_count,
                "profile_description_inventory_count": sum(
                    1
                    for item in sections
                    if item.get("summary_status") == "derived"
                    and isinstance(item.get("summary"), str)
                    and item["summary"].strip()
                ),
            }
        )

    return bindings, {
        "per_source": source_coverage,
        "binding_rejections": dict(rejection_counts),
        "bound_section_or_heading_count": len(bindings),
        "heading_only_binding_count": sum(
            binding.description is None for binding in bindings
        ),
        "described_binding_count": sum(
            binding.description is not None for binding in bindings
        ),
        "described_binding_with_eligible_children_count": sum(
            binding.description is not None and bool(binding.eligible_child_ids)
            for binding in bindings
        ),
        "distinct_mapped_child_count": len(
            {
                child_id
                for binding in bindings
                for child_id in binding.eligible_child_ids
            }
        ),
        "distinct_unmapped_binding_count": sum(
            not binding.eligible_child_ids for binding in bindings
        ),
    }


def _profile_store_inputs(settings, catalog: dict[str, Any]):
    store = SemanticCatalogStore(settings.paths.processed, settings.paths.workspaces)
    profiles: dict[str, dict[str, Any]] = {}
    paths: dict[str, Path] = {}
    for source in catalog["sources"]:
        document_id = str(source["document_id"])
        profile_id = str(source.get("profile_id") or "")
        profile = store.load_profile(profile_id)
        if profile is None:
            raise ValueError(
                f"catalog profile failed identity validation: {document_id}"
            )
        profile_path = (
            settings.paths.processed / "semantic-profiles" / f"{profile_id}.json"
        )
        if (
            profile.document_id != document_id
            or profile.content_hash != source.get("content_hash")
            or profile.parsed_artifact_id != source.get("parsed_artifact_id")
        ):
            raise ValueError(
                f"catalog profile escaped source version binding: {document_id}"
            )
        profiles[document_id] = profile.model_dump(mode="json")
        paths[document_id] = profile_path
    return profiles, paths


def _build_dense_section_index(
    *,
    output_dir: Path,
    records: tuple[SemanticSectionRecord, ...],
    vectors: np.ndarray,
    identity: dict[str, Any],
    dimension: int,
) -> tuple[QdrantLocalBackend, str, dict[str, Any]]:
    identity_digest = _json_sha(identity)
    collection_name = f"sscsec_{identity_digest[:24]}"
    storage_root = output_dir / "indexes" / "section-dense-qdrant"
    storage_root.mkdir(parents=True, exist_ok=False)
    backend = QdrantLocalBackend(storage_root)
    backend.create_collection(collection_name, dimension=dimension, metric="cosine")
    started = time.perf_counter()
    for start in range(0, len(records), 256):
        points = []
        for index in range(start, min(start + 256, len(records))):
            record = records[index]
            point_id = str(uuid.uuid5(uuid.NAMESPACE_URL, record.record_id))
            points.append(
                DensePointRecord(
                    point_id=point_id,
                    vector=vectors[index].astype(np.float32, copy=False).tolist(),
                    payload={
                        "semantic_section_record_id": record.record_id,
                        "representation_sha256": record.representation_sha256,
                        "source_document_ids": sorted(
                            {binding.source_document_id for binding in record.bindings}
                        ),
                        "snapshot_id": SNAPSHOT_ID,
                    },
                )
            )
        backend.upsert(collection_name, points)
    elapsed_ms = (time.perf_counter() - started) * 1000
    count = backend.count(collection_name)
    if count != len(records):
        raise RuntimeError(
            f"section dense index count mismatch: {count} != {len(records)}"
        )
    manifest = {
        "schema_version": "ssc-semantic-section-dense-index-v1",
        "section_index_identity": identity,
        "section_index_identity_sha256": identity_digest,
        "collection_name": collection_name,
        "record_count": count,
        "dimension": dimension,
        "point_id_contract": "uuid5-url-of-semantic-section-record-id-v1",
        "build_time_ms": elapsed_ms,
        "storage_bytes": _directory_size(storage_root),
    }
    _write_json(storage_root.parent / "dense-index-manifest.json", manifest)
    return backend, collection_name, manifest


def _open_verified_existing_section_indexes(
    *,
    output_dir: Path,
    records: tuple[SemanticSectionRecord, ...],
    vectors: np.ndarray,
    dense_identity: dict[str, Any],
    settings,
    analyzer: TechnicalLexicalAnalyzer,
) -> tuple[
    QdrantLocalBackend,
    str,
    dict[str, Any],
    LocalInvertedIndexBackend,
    dict[str, Any],
    str,
]:
    """Open prior run artifacts only after verifying their complete identity."""
    indexes_root = output_dir / "indexes"
    dense_manifest_path = indexes_root / "dense-index-manifest.json"
    lexical_manifest_path = indexes_root / "lexical-index-manifest.json"
    if not dense_manifest_path.is_file() or not lexical_manifest_path.is_file():
        raise FileNotFoundError("resumable section index manifests are incomplete")

    dense_manifest = json.loads(dense_manifest_path.read_text(encoding="utf-8"))
    dense_identity_digest = _json_sha(dense_identity)
    if (
        dense_manifest.get("schema_version") != "ssc-semantic-section-dense-index-v1"
        or dense_manifest.get("section_index_identity") != dense_identity
        or dense_manifest.get("section_index_identity_sha256") != dense_identity_digest
        or dense_manifest.get("record_count") != len(records)
        or dense_manifest.get("dimension") != vectors.shape[1]
    ):
        raise ValueError("saved section dense index identity does not match this run")

    dense_root = indexes_root / "section-dense-qdrant"
    dense_backend = QdrantLocalBackend(dense_root)
    collection_name = str(dense_manifest["collection_name"])
    if not dense_backend.collection_exists(collection_name) or dense_backend.count(
        collection_name
    ) != len(records):
        dense_backend.close()
        raise ValueError("saved section dense collection is incomplete")

    # Verify every stored vector and payload against the persisted vector matrix
    # and current provenance-bound records before reusing the index.
    expected_by_point_id = {
        str(uuid.uuid5(uuid.NAMESPACE_URL, record.record_id)): (index, record)
        for index, record in enumerate(records)
    }
    seen_record_ids: set[str] = set()
    client = dense_backend._get_client()
    offset = None
    while True:
        page, offset = client.scroll(
            collection_name=collection_name,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        for point in page:
            expected = expected_by_point_id.get(str(point.id))
            if expected is None:
                dense_backend.close()
                raise ValueError("saved section dense index contains an unknown point")
            index, record = expected
            payload = dict(point.payload or {})
            if (
                payload.get("semantic_section_record_id") != record.record_id
                or payload.get("representation_sha256") != record.representation_sha256
                or payload.get("snapshot_id") != SNAPSHOT_ID
                or sorted(payload.get("source_document_ids", []))
                != sorted({binding.source_document_id for binding in record.bindings})
            ):
                dense_backend.close()
                raise ValueError("saved section dense payload binding is invalid")
            stored_vector = point.vector
            if isinstance(stored_vector, dict):
                stored_vector = next(iter(stored_vector.values()), [])
            if not np.allclose(
                np.asarray(stored_vector, dtype=np.float32),
                vectors[index],
                rtol=0.0,
                atol=1e-7,
            ):
                dense_backend.close()
                raise ValueError("saved section dense vector differs from its matrix")
            seen_record_ids.add(record.record_id)
        if offset is None:
            break
    if seen_record_ids != {record.record_id for record in records}:
        dense_backend.close()
        raise ValueError("saved section dense index is missing semantic records")

    lexical_manifest = json.loads(lexical_manifest_path.read_text(encoding="utf-8"))
    lexical_identity = _lexical_identity(settings, records)
    lexical_identity_digest = _json_sha(lexical_identity)
    lexical_index_id = f"ssc_sections_{lexical_identity_digest[:40]}"
    if (
        lexical_manifest.get("schema_version")
        != "ssc-semantic-section-lexical-index-v1"
        or lexical_manifest.get("identity") != lexical_identity
        or lexical_manifest.get("identity_sha256") != lexical_identity_digest
        or lexical_manifest.get("lexical_index_id") != lexical_index_id
        or lexical_manifest.get("record_count") != len(records)
        or lexical_manifest.get("lexically_eligible_record_count") != len(records)
    ):
        dense_backend.close()
        raise ValueError("saved section lexical index identity does not match this run")

    lexical_root = indexes_root / "section-lexical"
    lexical_backend = LocalInvertedIndexBackend(lexical_root)
    if not lexical_backend.index_exists(
        lexical_index_id
    ) or not lexical_backend.validate(lexical_index_id):
        dense_backend.close()
        lexical_backend.close()
        raise ValueError("saved section lexical index failed validation")
    lexical_backend.open(lexical_index_id)
    lexical_metadata = lexical_backend.metadata()
    for key, expected in lexical_manifest["statistics"].items():
        if lexical_metadata.get(key) != expected:
            dense_backend.close()
            lexical_backend.close()
            raise ValueError("saved section lexical statistics do not match manifest")
    return (
        dense_backend,
        collection_name,
        dense_manifest,
        lexical_backend,
        lexical_manifest,
        lexical_index_id,
    )


def _open_verified_passage_clone(
    *,
    chunks: list[Any],
    passage_vectors: np.ndarray,
    selected_document_ids_sha256: str,
) -> tuple[QdrantLocalBackend, str, dict[str, Any]]:
    """Open the isolated E0 clone, never the live application Qdrant root."""
    if not PASSAGE_CLONE_OBSERVATIONS.is_file() or not PASSAGE_CLONE_ROOT.is_dir():
        raise FileNotFoundError("verified isolated base passage clone is unavailable")
    previous = json.loads(PASSAGE_CLONE_OBSERVATIONS.read_text(encoding="utf-8"))
    base = previous.get("base_indexes", {})
    e0 = previous.get("index_identities", {}).get("dense", {}).get("E0", {})
    e0_identity = e0.get("identity", {})
    expected_identity = {
        "arm": "E0",
        "backend_contract": "qdrant-local-v1",
        "base_dense_index_id": BASE_DENSE_ID,
        "base_snapshot_id": SNAPSHOT_ID,
        "chunk_set_id": CHUNK_SET_ID,
        "dimension": 1024,
        "embedding_config_hash": "embcfg_e7861b5986785eba0fb6725a3d1e40f2d461f33e2dcd66d2c75ad3875f9a5d3f",
        "embedding_model_id": "Qwen/Qwen3-Embedding-0.6B",
        "embedding_model_revision": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
        "indexing_configuration": {
            "all_children": True,
            "hnsw_backend_defaults": True,
            "source_scope_document_count": 20,
        },
        "metric": "cosine",
        "normalize": True,
        "profile_artifact_sha256": None,
        "profile_id": None,
        "representation_contract": "plain-v1",
    }
    source_binding = previous.get("source_binding", {})
    if (
        base.get("dense_index_id") != BASE_DENSE_ID
        or base.get("dense_children") != len(chunks)
        or e0_identity != expected_identity
        or source_binding.get("workspace_id") != WORKSPACE_ID
        or source_binding.get("workspace_revision") != 10
        or source_binding.get("snapshot_id") != SNAPSHOT_ID
        or source_binding.get("corpus_id") != CORPUS_ID
        or source_binding.get("chunk_set_id") != CHUNK_SET_ID
        or source_binding.get("selected_document_ids_sha256")
        != selected_document_ids_sha256
    ):
        raise ValueError("isolated passage clone provenance does not match snapshot")
    collection_name = str(e0.get("collection", ""))
    if not collection_name:
        raise ValueError("isolated passage clone has no recorded E0 collection")
    backend = QdrantLocalBackend(PASSAGE_CLONE_ROOT)
    if not backend.collection_exists(collection_name) or backend.count(
        collection_name
    ) != len(chunks):
        backend.close()
        raise ValueError("isolated passage clone collection is incomplete")
    row_by_chunk = {chunk.chunk_id: row for row, chunk in enumerate(chunks)}
    seen_chunk_ids: set[str] = set()
    client = backend._get_client()
    offset = None
    while True:
        page, offset = client.scroll(
            collection_name=collection_name,
            limit=256,
            offset=offset,
            with_payload=True,
            with_vectors=True,
        )
        for point in page:
            payload = dict(point.payload or {})
            chunk_id = payload.get("chunk_id")
            row = row_by_chunk.get(str(chunk_id))
            if row is None or chunk_id in seen_chunk_ids:
                backend.close()
                raise ValueError("isolated passage clone contains an unknown child")
            chunk = chunks[row]
            if (
                payload.get("document_id") != chunk.document_id
                or payload.get("chunk_set_id") != CHUNK_SET_ID
                or payload.get("kind") != "child"
                or payload.get("index_id") != e0.get("index_id")
            ):
                backend.close()
                raise ValueError("isolated passage clone child binding is invalid")
            stored_vector = point.vector
            if isinstance(stored_vector, dict):
                stored_vector = next(iter(stored_vector.values()), [])
            if not np.allclose(
                np.asarray(stored_vector, dtype=np.float32),
                passage_vectors[row],
                rtol=0.0,
                atol=1e-7,
            ):
                backend.close()
                raise ValueError(
                    "isolated passage clone vector differs from source cache"
                )
            seen_chunk_ids.add(str(chunk_id))
        if offset is None:
            break
    if seen_chunk_ids != set(row_by_chunk):
        backend.close()
        raise ValueError("isolated passage clone child inventory is incomplete")
    return (
        backend,
        collection_name,
        {
            "storage_path": str(PASSAGE_CLONE_ROOT),
            "collection_name": collection_name,
            "manifest_path": str(PASSAGE_CLONE_OBSERVATIONS),
            "previous_experiment_index_id": e0.get("index_id"),
            "base_dense_index_id": BASE_DENSE_ID,
            "snapshot_id": SNAPSHOT_ID,
            "chunk_set_id": CHUNK_SET_ID,
            "point_count": len(chunks),
            "all_child_ids_and_cached_vectors_verified": True,
            "selected_document_ids_sha256": selected_document_ids_sha256,
            "opened_live_application_storage": False,
        },
    )


def _lexical_identity(
    settings, records: tuple[SemanticSectionRecord, ...]
) -> dict[str, Any]:
    return {
        "representation_contract": SECTION_QUERY_REPRESENTATION,
        "record_set_sha256": _json_sha(
            [
                {
                    "record_id": record.record_id,
                    "representation_sha256": record.representation_sha256,
                }
                for record in records
            ]
        ),
        "lexical_analyzer_contract": settings.lexical.analyzer.contract_version,
        "bm25_contract": settings.lexical.bm25.contract_version,
        "k1": settings.lexical.bm25.k1,
        "b": settings.lexical.bm25.b,
        "statistics_population": "semantic-section-records-only-v1",
        "value_source": "rendered heading-path and validated description values only",
    }


def _build_lexical_section_index(
    *,
    output_dir: Path,
    records: tuple[SemanticSectionRecord, ...],
    settings,
    analyzer: TechnicalLexicalAnalyzer,
) -> tuple[LocalInvertedIndexBackend, dict[str, Any], str]:
    identity = _lexical_identity(settings, records)
    digest = _json_sha(identity)
    lexical_id = f"ssc_sections_{digest[:40]}"
    section_set_id = f"semantic-section-set_{digest}"
    inputs: list[LexicalDocumentInput] = []
    excluded_zero_term_records: list[str] = []
    for record in records:
        terms = analyzer.analyze(record.representation_text)
        if not terms:
            excluded_zero_term_records.append(record.record_id)
            continue
        inputs.append(
            LexicalDocumentInput(
                chunk_id=record.record_id,
                terms=terms,
                document_id=None,
                metadata={
                    "source_document_ids": sorted(
                        {binding.source_document_id for binding in record.bindings}
                    ),
                    "snapshot_id": SNAPSHOT_ID,
                    "representation_sha256": record.representation_sha256,
                },
            )
        )
    lexical_root = output_dir / "indexes" / "section-lexical"
    lexical_root.mkdir(parents=True, exist_ok=False)
    backend = LocalInvertedIndexBackend(lexical_root)
    started = time.perf_counter()
    metadata = backend.build(
        lexical_id,
        inputs,
        chunk_set_id=section_set_id,
        lexical_config_hash=lexical_arm_config_hash(identity),
        k1=settings.lexical.bm25.k1,
        b=settings.lexical.bm25.b,
        extra_metadata={
            "semantic_section_index_identity_sha256": digest,
            "snapshot_id": SNAPSHOT_ID,
            "scope_document_count": 20,
            "record_count": len(records),
            "lexically_eligible_record_count": len(inputs),
        },
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    backend.open(lexical_id)
    manifest = {
        "schema_version": "ssc-semantic-section-lexical-index-v1",
        "identity": identity,
        "identity_sha256": digest,
        "lexical_index_id": lexical_id,
        "section_record_set_id": section_set_id,
        "record_count": len(records),
        "lexically_eligible_record_count": len(inputs),
        "zero_term_exclusion_count": len(excluded_zero_term_records),
        "zero_term_excluded_record_ids": excluded_zero_term_records,
        "statistics": {
            key: metadata.get(key)
            for key in ("N", "avgdl", "total_tokens", "vocabulary_size")
        },
        "build_time_ms": elapsed_ms,
        "storage_bytes": _directory_size(lexical_root),
    }
    _write_json(lexical_root.parent / "lexical-index-manifest.json", manifest)
    return backend, manifest, lexical_id


def _ranked_dense_hits(hits: list[Any], id_key: str) -> list[RankedBranchHit]:
    result = []
    for rank, hit in enumerate(hits, start=1):
        payload = hit.payload
        result.append(
            RankedBranchHit(
                chunk_id=str(payload[id_key]),
                rank=rank,
                score=float(hit.score),
            )
        )
    return result


def _ranked_lexical_hits(hits: list[Any]) -> list[RankedBranchHit]:
    return [
        RankedBranchHit(chunk_id=hit.chunk_id, rank=rank, score=float(hit.score))
        for rank, hit in enumerate(hits, start=1)
    ]


def _exact_dense_ranks(
    *,
    vectors: np.ndarray,
    ids: list[str],
    query_vector: np.ndarray,
    eligible_ids: frozenset[str] | None = None,
) -> tuple[list[str], np.ndarray]:
    scores = vectors @ query_vector.astype(np.float32, copy=False)
    eligible_indices = [
        index
        for index, candidate_id in enumerate(ids)
        if eligible_ids is None or candidate_id in eligible_ids
    ]
    order = sorted(
        eligible_indices,
        key=lambda index: (-float(scores[index]), ids[index]),
    )
    return [ids[index] for index in order], scores


def _hybrid_candidates(
    *,
    fused_hits: list[Any],
    chunks_by_id: dict[str, Any],
    chunk_artifacts: dict[str, str],
    limit: int,
) -> list[HybridCandidate]:
    return _to_hybrid_candidates(
        fused_hits=fused_hits[:limit],
        chunks_by_id=chunks_by_id,
        chunk_artifacts=chunk_artifacts,
    )


def _candidate_from_chunk(
    *,
    chunk: Any,
    artifact_id: str,
    rank: int,
    fusion: FusionProvenance,
) -> HybridCandidate:
    return HybridCandidate(
        rank=rank,
        score=fusion.rrf_score,
        chunk_id=chunk.chunk_id,
        document_id=chunk.document_id,
        parent_chunk_id=chunk.parent_chunk_id,
        previous_chunk_id=chunk.previous_chunk_id,
        next_chunk_id=chunk.next_chunk_id,
        text=chunk.text,
        section_path=list(chunk.section_path),
        page_start=chunk.page_start,
        page_end=chunk.page_end,
        line_start=chunk.line_start,
        line_end=chunk.line_end,
        token_count=chunk.token_count,
        chunk_artifact_id=artifact_id,
        fusion=fusion,
    )


def _candidate_pool_key(candidates: list[HybridCandidate], reranker) -> str:
    return _json_sha(
        {
            "query_sha256": hashlib.sha256(ORIGINAL_QUERY.encode()).hexdigest(),
            "ordered_passages": [
                {
                    "chunk_id": candidate.chunk_id,
                    "text_sha256": hashlib.sha256(candidate.text.encode()).hexdigest(),
                }
                for candidate in candidates[:RERANK_INPUT_K]
            ],
            "reranker": {
                "model_id": reranker.model_id,
                "revision": reranker.model_revision,
                "adapter_contract": reranker.adapter_contract,
                "input_contract": PlainPairInputBuilder.contract,
                "max_length": reranker.max_length,
                "sequence_contract": reranker.sequence_contract,
                "score_transform": reranker.score_transform,
                "device": reranker.device,
                "batch_size": reranker.batch_size,
                "batching_strategy": reranker.batching_strategy,
            },
        }
    )


def _value_only(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _value_only(item)
            for key, item in value.items()
            if key
            not in {
                "source_block_ids",
                "source_block_id",
                "document_id",
                "profile_id",
                "parsed_artifact_id",
                "index_id",
                "workspace_id",
                "snapshot_id",
            }
        }
    if isinstance(value, list):
        return [_value_only(item) for item in value]
    return value


def _legacy_packer_target_candidate(
    *,
    profiles: dict[str, dict[str, Any]],
    catalog_sources: list[dict[str, Any]],
    target_binding: SectionRecordBinding,
    packed_json: str,
    counter: Qwen4ChatTokenCounter,
) -> dict[str, Any]:
    """Audit the existing selector's exact candidate order after it runs."""
    import re

    field_order = (
        "source_title",
        "domain",
        "executive_summary",
        "detailed_summary",
        "sections",
        "headings",
        "table_of_contents",
        "back_of_book_index",
        "acronyms",
        "technical_identifiers",
        "technical_mnemonics",
        "keywords",
        "key_concepts",
        "named_entities",
        "alternative_terminology",
    )
    terms = {
        term.casefold()
        for term in re.findall(r"[\w/&-]+", ORIGINAL_QUERY, flags=re.UNICODE)
        if len(term) > 1
    }
    candidates_by_source: dict[int, list[tuple[float, int, str, str, Any]]] = {}
    for source_index, source in enumerate(catalog_sources, start=1):
        profile = profiles[source["document_id"]]
        position_counter = 0
        for field_position, field_name in enumerate(field_order):
            field = profile.get("fields", {}).get(field_name, {})
            value = field.get("value") if isinstance(field, dict) else None
            if value is None:
                continue
            values = value if isinstance(value, list) else [value]
            for value_index, raw_value in enumerate(values):
                value_only = _value_only(raw_value)
                match_text = json.dumps(
                    value_only, ensure_ascii=False, sort_keys=True
                ).casefold()
                matched = sum(1 for term in terms if term in match_text)
                exact_phrase = int(ORIGINAL_QUERY.casefold() in match_text)
                score = (matched / max(len(terms), 1)) + (2.0 * exact_phrase)
                position = field_position * 10_000 + value_index
                candidates_by_source.setdefault(source_index, []).append(
                    (
                        score,
                        position,
                        field_name,
                        str(field.get("status", "unknown")),
                        value_only,
                    )
                )
                position_counter += 1
        if source_index not in candidates_by_source:
            candidates_by_source[source_index] = []
    for values in candidates_by_source.values():
        values.sort(key=lambda item: (-item[0], item[1]))

    ordered: list[tuple[float, int, int, str, str, Any]] = []
    maximum = max((len(values) for values in candidates_by_source.values()), default=0)
    for candidate_rank in range(maximum):
        round_candidates = []
        for source_index, values in candidates_by_source.items():
            if candidate_rank < len(values):
                score, position, field_name, status, value = values[candidate_rank]
                round_candidates.append(
                    (score, source_index, position, field_name, status, value)
                )
        round_candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
        ordered.extend(round_candidates)

    target_value = None
    target_profile = profiles[target_binding.source_document_id]
    target_sections = (
        target_profile.get("fields", {}).get("sections", {}).get("value", [])
    )
    if target_binding.section_ordinal < len(target_sections):
        target_value = _value_only(target_sections[target_binding.section_ordinal])
    target_rank = None
    target_status = None
    target_cost = None
    if target_value is not None:
        target_source_index = next(
            index
            for index, source in enumerate(catalog_sources, start=1)
            if source["document_id"] == target_binding.source_document_id
        )
        for rank, (_score, source_index, _pos, field_name, status, value) in enumerate(
            ordered, start=1
        ):
            if (
                source_index == target_source_index
                and field_name == "sections"
                and value == target_value
            ):
                target_rank = rank
                target_status = status
                target_cost = counter.count(
                    json.dumps(
                        {"field": field_name, "status": status, "value": value},
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=False,
                    )
                )
                break

    packed = json.loads(packed_json)
    selected_values = []
    target_source_index = next(
        index
        for index, source in enumerate(catalog_sources, start=1)
        if source["document_id"] == target_binding.source_document_id
    )
    for source_row in packed.get("sources", []):
        if source_row.get("source") != target_source_index:
            continue
        for metadata in source_row.get("metadata", []):
            for value in metadata.get("values", []):
                selected_values.append((metadata.get("field"), value))
    included = any(
        field == "sections" and value == target_value
        for field, value in selected_values
    )
    included_count = sum(
        len(metadata.get("values", []))
        for source_row in packed.get("sources", [])
        for metadata in source_row.get("metadata", [])
    )
    if target_rank is None:
        reason = (
            "target section value is not a candidate in the existing packer's fields"
        )
    elif included:
        reason = None
    else:
        reason = f"candidate ranked {target_rank}; packer admitted {included_count} values before exact budget cutoff"
    return {
        "candidate_rank": target_rank,
        "candidate_status": target_status,
        "metadata_value_token_cost": target_cost,
        "included": included,
        "omission_reason": reason,
        "total_packed_candidate_values": included_count,
    }


def _build_rewrite_packing_comparison(
    *,
    settings,
    catalog: dict[str, Any],
    profiles: dict[str, dict[str, Any]],
    records: tuple[SemanticSectionRecord, ...],
    query_rankings: dict[str, Any],
    target_bindings: list[SectionRecordBinding],
    output_dir: Path,
) -> dict[str, Any]:
    tokenizer = Qwen4ChatTokenCounter(QWEN4_TOKENIZER_PATH)
    source_scope = frozenset(source["document_id"] for source in catalog["sources"])

    # Run the existing packer against a throwaway workspace binding. It can
    # only create/update catalog state below this experiment's own directory.
    isolated_workspaces = output_dir / "existing-packer-workspaces"
    original_catalog_path = (
        settings.paths.workspaces
        / WORKSPACE_ID
        / "product/semantic-catalogs"
        / f"{SNAPSHOT_ID}.json"
    )
    temp_catalog_path = (
        isolated_workspaces
        / WORKSPACE_ID
        / "product/semantic-catalogs"
        / f"{SNAPSHOT_ID}.json"
    )
    temp_catalog_path.parent.mkdir(parents=True, exist_ok=True)
    temp_catalog_path.write_bytes(original_catalog_path.read_bytes())
    rewriter = settings.retrieval_recovery.rewriter.model_copy(
        update={
            "catalog_tokenizer_encoding": QWEN4_ENCODING,
            "catalog_tokenizer_artifacts_path": QWEN4_TOKENIZER_PATH,
            "catalog_input_token_budget": REWRITE_INPUT_CEILING,
            "catalog_model_context_tokens": REWRITE_CONTEXT_TOKENS,
            "catalog_context_safety_margin_tokens": REWRITE_SAFETY_MARGIN,
            "catalog_message_overhead_tokens": 8,
        }
    )
    recovery = settings.retrieval_recovery.model_copy(update={"rewriter": rewriter})
    paths = settings.paths.model_copy(update={"workspaces": isolated_workspaces})
    packer_settings = settings.model_copy(
        update={"paths": paths, "retrieval_recovery": recovery}
    )
    started = time.perf_counter()
    result = build_scoped_rewrite_catalog_metadata(
        packer_settings,
        workspace_id=WORKSPACE_ID,
        corpus_name="wsc_464d92440ba343bf9372216e508e81b4",
        snapshot_id=SNAPSHOT_ID,
        document_ids=source_scope,
        question=ORIGINAL_QUERY,
        token_budget=REWRITE_INPUT_CEILING,
    )
    existing_packer_ms = (time.perf_counter() - started) * 1000
    if result.catalog_id != catalog.get("catalog_id"):
        raise ValueError(
            "existing packer selected a different semantic catalog identity"
        )
    if result.input_tokens > REWRITE_INPUT_CEILING:
        raise ValueError(
            "existing catalog packer exceeded the exact Qwen4 input ceiling"
        )
    if result.tokenizer_identity != "qwen4-official-tokenizer-v1":
        raise ValueError(
            "existing catalog packer did not use the verified Qwen4 tokenizer"
        )

    # Freeze ranked-record selection to the registered prompt-embedding hybrid
    # order for the original question. All 20 compact source rows are retained.
    ranked = query_rankings["original|model-query-prompt-v1"]["catalog"]["rrf_top30"]
    target_profile_sections = (
        profiles[target_bindings[0].source_document_id]
        .get("fields", {})
        .get("sections", {})
        .get("value", [])
    )
    target_binding_for_packing = next(
        (
            binding
            for binding in target_bindings
            if binding.section_ordinal < len(target_profile_sections)
        ),
        target_bindings[0] if target_bindings else None,
    )
    source_order = {
        source["document_id"]: index
        for index, source in enumerate(catalog["sources"], 1)
    }
    rows = [
        {
            "source": index,
            "name": source["source_name"],
            "profile_status": _source_profile_status(profiles[source["document_id"]]),
            "sections": [],
        }
        for index, source in enumerate(catalog["sources"], 1)
    ]
    record_by_id = {record.record_id: record for record in records}
    chosen_record_ids: list[str] = []
    chosen_bindings: list[tuple[str, SectionRecordBinding]] = []
    included_keys: set[tuple[int, str]] = set()
    omissions: list[dict[str, Any]] = []

    def pack_rows() -> str:
        return json.dumps(
            {"sources": rows},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

    def measure_rows() -> Any:
        messages = build_catalog_conditional_recovery_rewrite_messages(
            ORIGINAL_QUERY, pack_rows()
        )
        return tokenizer.measure_prompt(
            messages, response_format=CATALOG_RESPONSE_FORMAT
        )

    initial_measurement = measure_rows()
    if initial_measurement.input_tokens > REWRITE_INPUT_CEILING:
        raise ValueError("twenty compact source rows exceed the Qwen4 input ceiling")
    metadata_token_costs: dict[str, int] = {}
    for ranked_record in ranked[:10]:
        record_id = str(ranked_record["record_id"])
        record = record_by_id[record_id]
        for binding in record.bindings:
            source_index = source_order.get(binding.source_document_id)
            if source_index is None:
                raise ValueError("ranked section binding escaped selected source scope")
            key = (source_index, record.representation_sha256)
            if key in included_keys:
                continue
            value = render_section_metadata_value(binding)
            metadata_token_costs[binding.section_identity] = tokenizer.count(
                json.dumps(
                    value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
                )
            )
            candidate = dict(value)
            rows[source_index - 1]["sections"].append(candidate)
            measured = measure_rows()
            if measured.input_tokens > REWRITE_INPUT_CEILING:
                rows[source_index - 1]["sections"].pop()
                omissions.append(
                    {
                        "record_id": record_id,
                        "section_identity": binding.section_identity,
                        "record_rank": int(ranked_record["rank"]),
                        "reason": "exact Qwen4 input ceiling",
                        "value_token_cost": metadata_token_costs[
                            binding.section_identity
                        ],
                    }
                )
                continue
            included_keys.add(key)
            chosen_record_ids.append(record_id)
            chosen_bindings.append((record_id, binding))

    ranked_metadata_json = pack_rows()
    ranked_messages = build_catalog_conditional_recovery_rewrite_messages(
        ORIGINAL_QUERY, ranked_metadata_json
    )
    ranked_measurement = tokenizer.measure_prompt(
        ranked_messages, response_format=CATALOG_RESPONSE_FORMAT
    )
    if ranked_measurement.input_tokens > REWRITE_INPUT_CEILING:
        raise RuntimeError(
            "ranked record packer final exact measurement exceeded budget"
        )

    target_binding_ids = {item.section_identity for item in target_bindings}
    legacy_target = None
    if target_binding_for_packing is not None:
        legacy_target = _legacy_packer_target_candidate(
            profiles=profiles,
            catalog_sources=catalog["sources"],
            target_binding=target_binding_for_packing,
            packed_json=result.metadata_json,
            counter=tokenizer,
        )
    selected_target_bindings = [
        binding
        for _record_id, binding in chosen_bindings
        if binding.section_identity in target_binding_ids
    ]
    ranked_target = None
    for rank, item in enumerate(ranked, start=1):
        record = record_by_id[str(item["record_id"])]
        if any(
            binding.section_identity in target_binding_ids
            for binding in record.bindings
        ):
            binding = next(
                binding
                for binding in record.bindings
                if binding.section_identity in target_binding_ids
            )
            target_metadata_value = render_section_metadata_value(binding)
            target_metadata_value_token_cost = metadata_token_costs.get(
                binding.section_identity
            )
            if target_metadata_value_token_cost is None:
                target_metadata_value_token_cost = tokenizer.count(
                    json.dumps(
                        target_metadata_value,
                        sort_keys=True,
                        separators=(",", ":"),
                        ensure_ascii=False,
                    )
                )
            ranked_target = {
                "record_id": record.record_id,
                "hybrid_rank": rank,
                "inside_top10_selector_window": rank <= 10,
                "included_in_ranked_record_prompt": any(
                    candidate.section_identity == binding.section_identity
                    for candidate in selected_target_bindings
                ),
                "metadata_value_token_cost": target_metadata_value_token_cost,
                "metadata_value_token_cost_scope": (
                    "canonical compact JSON of headings and validated section "
                    "description; excludes source row and prompt framing"
                ),
                "omission_reason": (
                    None
                    if any(
                        candidate.section_identity == binding.section_identity
                        for candidate in selected_target_bindings
                    )
                    else "outside top-10 selector window"
                    if rank > 10
                    else next(
                        (
                            omission["reason"]
                            for omission in omissions
                            if omission["section_identity"] == binding.section_identity
                        ),
                        "not selected within the frozen top-10 semantic-record list",
                    )
                ),
            }
            break

    comparison = {
        "schema_version": "ssc-semantic-section-rewrite-packing-comparison-v1",
        "scope": {
            "workspace_id": WORKSPACE_ID,
            "snapshot_id": SNAPSHOT_ID,
            "selected_source_count": len(source_scope),
            "selected_document_ids_sha256": _json_sha(sorted(source_scope)),
            "catalog_id": catalog.get("catalog_id"),
        },
        "tokenizer": {
            "identity": tokenizer.version,
            "encoding": tokenizer.encoding,
            "artifact_root": str(tokenizer.artifacts_path),
            "input_ceiling": REWRITE_INPUT_CEILING,
            "effective_model_context": REWRITE_CONTEXT_TOKENS,
            "output_reservation": REWRITE_OUTPUT_RESERVATION,
            "safety_margin": REWRITE_SAFETY_MARGIN,
            "structured_output_tokens": result.structured_output_tokens,
        },
        "existing_packer": {
            "implementation": "build_scoped_rewrite_catalog_metadata",
            "catalog_id": result.catalog_id,
            "source_count": result.source_count,
            "metadata_candidate_count": result.metadata_candidate_count,
            "metadata_included_count": result.metadata_included_count,
            "metadata_omitted_count": result.metadata_omitted_count,
            "input_tokens": result.input_tokens,
            "prompt_sha256": result.prompt_sha256,
            "tokenizer_identity": result.tokenizer_identity,
            "packing_time_ms": existing_packer_ms,
            "included_by_source_field": result.included_by_source_field,
            "omitted_by_source_field": result.omitted_by_source_field,
            "source_profiles": result.source_profiles,
            "target_section": legacy_target,
            "rendered_metadata_json": result.metadata_json,
        },
        "ranked_record_selector": {
            "selector_contract": "original-question-model-query-prompt-rff-v1",
            "section_record_limit": 10,
            "all_selected_sources_retained": len(rows) == 20,
            "compact_source_inventory": [
                {key: value for key, value in row.items() if key != "sections"}
                for row in rows
            ],
            "selected_record_ids": list(dict.fromkeys(chosen_record_ids)),
            "omissions": omissions,
            "target_section": ranked_target,
            "input_tokens": ranked_measurement.input_tokens,
            "structured_output_tokens": ranked_measurement.structured_output_tokens,
            "prompt_sha256": ranked_measurement.prompt_sha256,
            "tokenizer_identity": ranked_measurement.tokenizer_identity,
            "rendered_metadata_json": ranked_metadata_json,
        },
    }
    _write_json(output_dir / "rewrite-packing-comparison.json", comparison)
    return comparison


def _query_branch_results(
    *,
    query_text: str,
    query_vector: np.ndarray,
    contract: str,
    chunks: list[Any],
    chunks_by_id: dict[str, Any],
    chunk_artifacts: dict[str, str],
    passage_vectors: np.ndarray,
    passage_dense: QdrantLocalBackend,
    passage_collection: str,
    passage_lexical: LocalInvertedIndexBackend,
    section_dense: QdrantLocalBackend,
    section_collection: str,
    section_lexical: LocalInvertedIndexBackend,
    section_vectors: np.ndarray,
    records: tuple[SemanticSectionRecord, ...],
    record_by_id: dict[str, SemanticSectionRecord],
    analyzer: TechnicalLexicalAnalyzer,
    rrf: ReciprocalRankFusion,
    document_ids: frozenset[str],
    lexical_cache: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, Any]:
    timing: dict[str, float] = {}
    phase_start = time.perf_counter()
    passage_dense_hits = passage_dense.search(
        passage_collection,
        query_vector=query_vector.tolist(),
        top_k=TOP_K,
        document_ids=document_ids,
    )
    for hit in passage_dense_hits:
        if hit.payload.get("document_id") not in document_ids:
            raise ValueError("passage dense result escaped selected source scope")
    timing["passage_dense_top30_ms"] = (time.perf_counter() - phase_start) * 1000
    query_sha256 = hashlib.sha256(query_text.encode()).hexdigest()
    passage_cache_key = ("passage", query_sha256)
    passage_lexical_cache_hit = passage_cache_key in lexical_cache
    if passage_lexical_cache_hit:
        passage_lexical_observation = lexical_cache[passage_cache_key]
    else:
        phase_start = time.perf_counter()
        passage_all_lexical_hits = passage_lexical.search(
            analyzer.analyze_query_terms(query_text),
            top_k=int(passage_lexical.metadata()["N"]),
            document_ids=document_ids,
        )
        passage_lexical_observation = {
            "all_hits": passage_all_lexical_hits,
            "elapsed_ms": (time.perf_counter() - phase_start) * 1000,
        }
        lexical_cache[passage_cache_key] = passage_lexical_observation
    passage_lexical_hits = passage_lexical_observation["all_hits"][:TOP_K]
    timing["passage_lexical_top30_ms"] = (
        0.0
        if passage_lexical_cache_hit
        else float(passage_lexical_observation["elapsed_ms"])
    )
    for hit in passage_lexical_hits:
        if hit.document_id not in document_ids:
            raise ValueError("passage lexical result escaped selected source scope")
    phase_start = time.perf_counter()
    passage_fused = rrf.fuse(
        dense=_ranked_dense_hits(passage_dense_hits, "chunk_id"),
        lexical=_ranked_lexical_hits(passage_lexical_hits),
    )[:TOP_K]
    timing["passage_rrf_ms"] = (time.perf_counter() - phase_start) * 1000

    phase_start = time.perf_counter()
    section_dense_hits = section_dense.search(
        section_collection,
        query_vector=query_vector.tolist(),
        top_k=SECTION_TOP_K,
    )
    for hit in section_dense_hits:
        record_id = hit.payload.get("semantic_section_record_id")
        record = record_by_id.get(str(record_id))
        if record is None or any(
            binding.source_document_id not in document_ids
            for binding in record.bindings
        ):
            raise ValueError("section dense result escaped snapshot source scope")
    timing["catalog_dense_top30_ms"] = (time.perf_counter() - phase_start) * 1000
    catalog_cache_key = ("catalog", query_sha256)
    catalog_lexical_cache_hit = catalog_cache_key in lexical_cache
    if catalog_lexical_cache_hit:
        catalog_lexical_observation = lexical_cache[catalog_cache_key]
    else:
        phase_start = time.perf_counter()
        catalog_all_lexical_hits = section_lexical.search(
            analyzer.analyze_query_terms(query_text),
            top_k=int(section_lexical.metadata()["N"]),
        )
        catalog_lexical_observation = {
            "all_hits": catalog_all_lexical_hits,
            "elapsed_ms": (time.perf_counter() - phase_start) * 1000,
        }
        lexical_cache[catalog_cache_key] = catalog_lexical_observation
    section_lexical_hits = catalog_lexical_observation["all_hits"][:SECTION_TOP_K]
    timing["catalog_lexical_top30_ms"] = (
        0.0
        if catalog_lexical_cache_hit
        else float(catalog_lexical_observation["elapsed_ms"])
    )
    for hit in section_lexical_hits:
        if hit.chunk_id not in record_by_id:
            raise ValueError(
                "section lexical result is not in the bound section catalog"
            )
    phase_start = time.perf_counter()
    section_fused = rrf.fuse(
        dense=_ranked_dense_hits(section_dense_hits, "semantic_section_record_id"),
        lexical=_ranked_lexical_hits(section_lexical_hits),
    )[:SECTION_TOP_K]
    timing["catalog_rrf_ms"] = (time.perf_counter() - phase_start) * 1000

    phase_start = time.perf_counter()
    passage_order, passage_scores = _exact_dense_ranks(
        vectors=passage_vectors,
        ids=[chunk.chunk_id for chunk in chunks],
        query_vector=query_vector,
        eligible_ids=frozenset(
            chunk.chunk_id for chunk in chunks if chunk.document_id in document_ids
        ),
    )
    section_order, section_scores = _exact_dense_ranks(
        vectors=section_vectors,
        ids=[record.record_id for record in records],
        query_vector=query_vector,
    )
    timing["exact_dense_full_ranks_ms"] = (time.perf_counter() - phase_start) * 1000
    exact_passage_rank_by_id = {
        candidate_id: rank for rank, candidate_id in enumerate(passage_order, start=1)
    }
    exact_passage_score_by_id = {
        candidate_id: float(passage_scores[index])
        for index, candidate_id in enumerate([chunk.chunk_id for chunk in chunks])
    }
    exact_section_rank_by_id = {
        candidate_id: rank for rank, candidate_id in enumerate(section_order, start=1)
    }
    exact_section_score_by_id = {
        candidate_id: float(section_scores[index])
        for index, candidate_id in enumerate([record.record_id for record in records])
    }
    phase_start = time.perf_counter()
    passage_lexical_all = passage_lexical_observation["all_hits"]
    exact_passage_lexical = {
        hit.chunk_id: {"rank": rank, "score": float(hit.score)}
        for rank, hit in enumerate(passage_lexical_all, start=1)
    }
    section_lexical_all = catalog_lexical_observation["all_hits"]
    timing["exact_lexical_full_ranks_ms"] = (time.perf_counter() - phase_start) * 1000
    exact_section_lexical = {
        hit.chunk_id: {"rank": rank, "score": float(hit.score)}
        for rank, hit in enumerate(section_lexical_all, start=1)
    }

    passage_candidates = _hybrid_candidates(
        fused_hits=passage_fused,
        chunks_by_id=chunks_by_id,
        chunk_artifacts=chunk_artifacts,
        limit=TOP_K,
    )
    section_rows = [
        {
            "record_id": hit.chunk_id,
            "rank": rank,
            "rrf_score": hit.rrf_score,
            "dense_rank": hit.dense_rank,
            "dense_score": hit.dense_score,
            "lexical_rank": hit.lexical_rank,
            "lexical_score": hit.lexical_score,
            "representation_sha256": record_by_id[hit.chunk_id].representation_sha256,
            "eligible_child_count": len(record_by_id[hit.chunk_id].eligible_child_ids),
        }
        for rank, hit in enumerate(section_fused, start=1)
    ]
    section_dense_rows = [
        {
            "record_id": hit.payload["semantic_section_record_id"],
            "rank": rank,
            "score": float(hit.score),
        }
        for rank, hit in enumerate(section_dense_hits, start=1)
    ]
    section_lexical_rows = [
        {"record_id": hit.chunk_id, "rank": rank, "score": float(hit.score)}
        for rank, hit in enumerate(section_lexical_hits, start=1)
    ]
    passage_dense_rows = [
        {
            "chunk_id": hit.payload["chunk_id"],
            "rank": rank,
            "score": float(hit.score),
        }
        for rank, hit in enumerate(passage_dense_hits, start=1)
    ]
    passage_lexical_rows = [
        {
            "chunk_id": hit.chunk_id,
            "rank": rank,
            "score": float(hit.score),
        }
        for rank, hit in enumerate(passage_lexical_hits, start=1)
    ]
    return {
        "query_text": query_text,
        "query_sha256": hashlib.sha256(query_text.encode()).hexdigest(),
        "query_text_contract": contract,
        "query_vector_sha256": hashlib.sha256(
            query_vector.astype(np.float32, copy=False).tobytes()
        ).hexdigest(),
        "component_latency_ms": timing,
        "lexical_search_reuse": {
            "passage_index_cache_hit": passage_lexical_cache_hit,
            "catalog_index_cache_hit": catalog_lexical_cache_hit,
            "cache_identity": query_sha256,
        },
        "passage": {
            "dense_top30": passage_dense_rows,
            "lexical_top30": passage_lexical_rows,
            "rrf_top30": [
                {
                    "chunk_id": hit.chunk_id,
                    "rank": rank,
                    "rrf_score": hit.rrf_score,
                    "dense_rank": hit.dense_rank,
                    "dense_score": hit.dense_score,
                    "lexical_rank": hit.lexical_rank,
                    "lexical_score": hit.lexical_score,
                }
                for rank, hit in enumerate(passage_fused, start=1)
            ],
            "exact_dense_rank_by_id": exact_passage_rank_by_id,
            "exact_dense_score_by_id": exact_passage_score_by_id,
            "exact_lexical_rank_by_id": {
                candidate_id: value["rank"]
                for candidate_id, value in exact_passage_lexical.items()
            },
            "exact_lexical_score_by_id": {
                candidate_id: value["score"]
                for candidate_id, value in exact_passage_lexical.items()
            },
            "candidates_internal": passage_candidates,
        },
        "catalog": {
            "dense_top30": section_dense_rows,
            "lexical_top30": section_lexical_rows,
            "rrf_top30": section_rows,
            "exact_dense_rank_by_id": exact_section_rank_by_id,
            "exact_dense_score_by_id": exact_section_score_by_id,
            "exact_lexical_rank_by_id": {
                record_id: value["rank"]
                for record_id, value in exact_section_lexical.items()
            },
            "exact_lexical_score_by_id": {
                record_id: value["score"]
                for record_id, value in exact_section_lexical.items()
            },
        },
    }


def _nomination_observation(
    *,
    direct_candidates: list[HybridCandidate],
    catalog_ranking: list[dict[str, Any]],
    records: tuple[SemanticSectionRecord, ...],
    record_by_id: dict[str, SemanticSectionRecord],
    vectors: np.ndarray,
    row_by_chunk: dict[str, int],
    query_vector: np.ndarray,
    document_ids: frozenset[str],
    chunks_by_id: dict[str, Any],
    chunk_artifacts: dict[str, str],
) -> tuple[list[HybridCandidate], dict[str, Any]]:
    mapping_started = time.perf_counter()
    top_sections = [
        RankedSectionRecord(record_id=row["record_id"], rank=int(row["rank"]))
        for row in catalog_ranking[:10]
    ]
    needed_child_ids = {
        child_id
        for ranked in top_sections
        for binding in record_by_id[ranked.record_id].bindings
        for child_id in binding.eligible_child_ids
    }
    child_vectors = {
        child_id: vectors[row_by_chunk[child_id]] for child_id in needed_child_ids
    }
    acquired = acquire_candidates_with_catalog(
        direct_candidate_ids=[candidate.chunk_id for candidate in direct_candidates],
        ranked_section_records=top_sections,
        records_by_id=record_by_id,
        child_vectors=child_vectors,
        query_vector=query_vector,
        source_scope_document_ids=document_ids,
        direct_candidate_limit=30,
        section_record_limit=10,
        children_per_section=2,
        additional_catalog_limit=6,
    )
    direct_by_id = {candidate.chunk_id: candidate for candidate in direct_candidates}
    candidates: list[HybridCandidate] = []
    paths = []
    for rank, child_id in enumerate(acquired.candidate_ids, start=1):
        if child_id in direct_by_id:
            direct = direct_by_id[child_id]
            candidate = direct.model_copy(update={"rank": rank})
            direct_rank = direct.rank
            acquisition = "direct"
        else:
            candidate = _candidate_from_chunk(
                chunk=chunks_by_id[child_id],
                artifact_id=chunk_artifacts[child_id],
                rank=rank,
                fusion=FusionProvenance(
                    rrf_score=0.0,
                    dense_rank=None,
                    dense_score=None,
                    lexical_rank=None,
                    lexical_score=None,
                ),
            )
            direct_rank = None
            acquisition = "catalog_addition"
        candidates.append(candidate)
        paths.append(
            {
                "chunk_id": child_id,
                "final_candidate_rank": rank,
                "acquisition": acquisition,
                "direct_rank": direct_rank,
                "nominated_by": [
                    {
                        "record_id": nomination.section_record_id,
                        "section_identity": nomination.section_identity,
                        "section_record_rank": nomination.section_record_rank,
                        "child_rank_within_section": nomination.child_rank_within_section,
                        "original_passage_cosine": nomination.original_passage_cosine,
                    }
                    for nomination in acquired.nomination_provenance.get(child_id, ())
                ],
            }
        )
    return candidates, {
        "policy_contract": SECTION_NOMINATION_POLICY,
        "candidate_mapping_latency_ms": (time.perf_counter() - mapping_started) * 1000,
        "section_record_limit": 10,
        "children_per_section": 2,
        "additional_catalog_candidate_limit": 6,
        "final_reranker_candidate_limit": 30,
        "direct_candidates": list(acquired.direct_candidate_ids),
        "final_candidates": paths,
        "additional_catalog_candidate_ids": list(
            acquired.additional_catalog_candidate_ids
        ),
        "displaced_direct_candidate_ids": list(acquired.displaced_direct_candidate_ids),
        "excluded_catalog_nomination_ids": list(acquired.excluded_nomination_ids),
        "nomination_provenance": {
            key: [
                {
                    "record_id": item.section_record_id,
                    "section_identity": item.section_identity,
                    "section_record_rank": item.section_record_rank,
                    "child_rank_within_section": item.child_rank_within_section,
                    "original_passage_cosine": item.original_passage_cosine,
                }
                for item in value
            ]
            for key, value in acquired.nomination_provenance.items()
        },
    }


def _main(args: argparse.Namespace) -> dict[str, Any]:
    settings_path = Path(args.runtime_settings).expanduser().resolve()
    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else Path.home()
        / ".local/share/seneca/diagnostics"
        / f"ssc-semantic-section-catalog-{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    )
    if output_dir.exists():
        if not args.resume_existing:
            raise FileExistsError(f"experiment output already exists: {output_dir}")
        if any(
            (output_dir / name).exists()
            for name in (
                "experiment-observations.json",
                "REPORT.md",
                "rewrite-packing-comparison.json",
            )
        ):
            raise FileExistsError("cannot resume an already finalized experiment")
    else:
        if args.resume_existing:
            raise FileNotFoundError(f"resume directory does not exist: {output_dir}")
        output_dir.mkdir(parents=True, exist_ok=False)
    sampler = ResourceSampler()
    sampler.start()
    phase_ms: dict[str, float] = {}
    dense_backend = None
    section_dense = None
    passage_dense = None
    passage_lexical = None
    section_lexical = None
    reranker = None
    try:
        started = time.perf_counter()
        (
            settings,
            snapshot_binding,
            catalog,
            _target_profile,
            dense_manifest,
            chunks,
            chunk_artifacts,
            _target_profile_path,
            runtime_settings_sha256,
            ignored_settings,
        ) = _verify_bindings(settings_path=settings_path)
        data_root = settings.paths.chunks.parent
        chunk_manifest = json.loads(
            (data_root / "chunk-manifests" / f"{CHUNK_SET_ID}.json").read_text()
        )
        documents = chunk_manifest["documents"]
        document_ids = frozenset(row["document_id"] for row in documents)
        if len(document_ids) != 20:
            raise ValueError("experiment source scope is not the pinned 20 sources")
        chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        chunks_by_document: dict[str, list[Any]] = {}
        for chunk in chunks:
            chunks_by_document.setdefault(chunk.document_id, []).append(chunk)
        phase_ms["snapshot_binding_and_child_load"] = (
            time.perf_counter() - started
        ) * 1000

        # Pin and validate every exact catalog profile before using any metadata.
        started = time.perf_counter()
        profiles, profile_paths = _profile_store_inputs(settings, catalog)
        bindings, coverage = _make_section_bindings(
            catalog_sources=catalog["sources"],
            profiles=profiles,
            profile_paths=profile_paths,
            children_by_document=chunks_by_document,
        )
        records = build_semantic_section_records(bindings)
        record_by_id = {record.record_id: record for record in records}
        if not records:
            raise ValueError("no provenance-bound semantic section records were built")
        profile_digests = {
            document_id: _sha256_file(path)
            for document_id, path in profile_paths.items()
        }
        section_set_identity = {
            "record_contract": SEMANTIC_SECTION_RECORD_CONTRACT,
            "representation_contract": SECTION_QUERY_REPRESENTATION,
            "deduplication_contract": "nfkc-whitespace-exact-case-v1",
            "workspace_id": WORKSPACE_ID,
            "workspace_revision": 10,
            "snapshot_id": SNAPSHOT_ID,
            "corpus_id": CORPUS_ID,
            "chunk_set_id": CHUNK_SET_ID,
            "dense_index_id": BASE_DENSE_ID,
            "lexical_index_id": BASE_LEXICAL_ID,
            "selected_document_ids_sha256": _json_sha(sorted(document_ids)),
            "profile_identities": {
                source["document_id"]: {
                    "profile_id": source["profile_id"],
                    "profile_sha256": profile_digests[source["document_id"]],
                }
                for source in catalog["sources"]
            },
            "record_ids_sha256": _json_sha([record.record_id for record in records]),
        }
        section_set_identity["section_set_id"] = "sectionset_" + _json_sha(
            section_set_identity
        )
        section_set_path = output_dir / "section-set-identity.json"
        records_path = output_dir / "semantic-section-records.json"
        records_payload = {
            "schema_version": SEMANTIC_SECTION_RECORD_CONTRACT,
            "identity": section_set_identity,
            "coverage": coverage,
            "record_count": len(records),
            "records": [
                {
                    "record_id": record.record_id,
                    "representation_text": record.representation_text,
                    "representation_sha256": record.representation_sha256,
                    "eligible_child_ids": record.eligible_child_ids,
                    "bindings": [{**asdict(binding)} for binding in record.bindings],
                }
                for record in records
            ],
        }
        if args.resume_existing:
            if not section_set_path.is_file() or not records_path.is_file():
                raise FileNotFoundError(
                    "saved semantic record artifacts are incomplete"
                )
            if (
                json.loads(section_set_path.read_text(encoding="utf-8"))
                != section_set_identity
            ):
                raise ValueError(
                    "saved section-set identity differs from current inputs"
                )
            if records_path.read_bytes() != _canonical_json(records_payload) + b"\n":
                raise ValueError("saved semantic records differ from current bindings")
        else:
            _write_json(section_set_path, section_set_identity)
            _write_json(records_path, records_payload)
        phase_ms["profile_validation_and_record_binding"] = (
            time.perf_counter() - started
        ) * 1000

        embedding = settings.indexing.embedding
        if (
            embedding.model_id != dense_manifest.get("embedding_model_id")
            or embedding.revision != dense_manifest.get("embedding_model_revision")
            or embedding.dimension != dense_manifest.get("embedding_dimension")
            or not embedding.normalize
        ):
            raise ValueError(
                "embedding adapter identity differs from pinned base index"
            )
        if (
            embedding.query_instruction is not None
            or embedding.document_instruction is not None
        ):
            raise ValueError(
                "pinned embedding adapter has unexpected string instructions"
            )
        embedder = SentenceTransformersEmbedder(
            model_path=settings.dense.model_path,
            model_id=embedding.model_id,
            model_revision=embedding.revision,
            dimension=embedding.dimension,
            normalize=embedding.normalize,
            device="cpu",
            batch_size=embedding.batch_size,
            query_instruction=None,
            document_instruction=None,
            expected_dimension=embedding.dimension,
            query_text_contract=RAW_QUERY_V1,
            configured_device="cpu",
            cuda_available=False,
            device_selection_reason="ssc_semantic_section_experiment_cpu",
        )
        started = time.perf_counter()
        model = embedder.ensure_initialized()
        tokenizer, max_sequence_tokens = embedder._tokenizer_and_max_length(model)
        registered_query_prompt = require_registered_query_prompt(model)
        prompt_sha256 = hashlib.sha256(registered_query_prompt.encode()).hexdigest()
        embedding_model_load_ms = (time.perf_counter() - started) * 1000
        representation_lengths = []
        for record in records:
            encoded = tokenizer(
                record.representation_text,
                add_special_tokens=True,
                truncation=False,
                padding=False,
                return_attention_mask=False,
            )["input_ids"]
            count = len(
                encoded[0] if encoded and isinstance(encoded[0], list) else encoded
            )
            representation_lengths.append(count)
            if count > max_sequence_tokens:
                raise ValueError(
                    "semantic section representation exceeds verified embedding sequence limit"
                )
        section_vectors_path = output_dir / "section-vectors.npy"
        if args.resume_existing:
            if not section_vectors_path.is_file():
                raise FileNotFoundError("saved section vector matrix is unavailable")
            section_vectors = np.load(section_vectors_path, allow_pickle=False)
            phase_ms["section_embedding"] = None
        else:
            started = time.perf_counter()
            section_vectors = np.asarray(
                embedder.embed_documents(
                    [record.representation_text for record in records]
                ),
                dtype=np.float32,
            )
            phase_ms["section_embedding"] = (time.perf_counter() - started) * 1000
            np.save(section_vectors_path, section_vectors, allow_pickle=False)
        if section_vectors.shape != (len(records), embedding.dimension):
            raise ValueError("section embedding matrix has an unexpected shape")
        if not np.isfinite(section_vectors).all():
            raise ValueError("section embedding matrix contains non-finite values")

        passage_vectors, passage_embedding_ids = _load_base_vectors(
            chunks=chunks,
            settings=settings,
            embedding_config_hash_value=dense_manifest["embedding_config_hash"],
        )
        query_identity = {
            "embedding_model_id": embedding.model_id,
            "embedding_model_revision": embedding.revision,
            "embedding_adapter_contract": embedding.adapter_contract,
            "dimension": embedding.dimension,
            "normalized": embedding.normalize,
            "passage_index_embedding_config_hash": dense_manifest[
                "embedding_config_hash"
            ],
            "registered_model_query_prompt_sha256": prompt_sha256,
        }
        query_vectors: dict[str, dict[str, np.ndarray]] = {}
        query_encoding_ms: dict[str, float] = {}
        for query_label, query_text in (
            ("original", ORIGINAL_QUERY),
            ("catalog_r2_rewrite", CATALOG_R2_QUERY),
        ):
            query_vectors[query_label] = {}
            for contract in (RAW_QUERY_V1, MODEL_QUERY_PROMPT_V1):
                embedder.query_text_contract = contract
                start_query = time.perf_counter()
                vector = np.asarray(embedder.embed_query(query_text), dtype=np.float32)
                query_encoding_ms[f"{query_label}|{contract}"] = (
                    time.perf_counter() - start_query
                ) * 1000
                if (
                    vector.shape != (embedding.dimension,)
                    or not np.isfinite(vector).all()
                ):
                    raise ValueError(
                        "query embedding violates pinned dimension/finite contract"
                    )
                query_vectors[query_label][contract] = vector
        phase_ms["embedding_model_load_and_tokenizer"] = embedding_model_load_ms

        dense_identity = {
            **section_set_identity,
            "index_contract": "ssc-semantic-section-dense-index-v1",
            "embedding_model_id": embedding.model_id,
            "embedding_model_revision": embedding.revision,
            "embedding_adapter_contract": embedding.adapter_contract,
            "embedding_dimension": embedding.dimension,
            "normalization": embedding.normalize,
            "embedding_input_contract": "plain section values; no truncation",
            "embedding_config_hash": dense_manifest["embedding_config_hash"],
            "execution_device": "cpu",
        }
        analyzer = TechnicalLexicalAnalyzer()
        index_open_started = time.perf_counter()
        if args.resume_existing:
            (
                section_dense,
                section_collection,
                dense_index_manifest,
                section_lexical,
                lexical_index_manifest,
                _section_lexical_id,
            ) = _open_verified_existing_section_indexes(
                output_dir=output_dir,
                records=records,
                vectors=section_vectors,
                dense_identity=dense_identity,
                settings=settings,
                analyzer=analyzer,
            )
        else:
            section_dense, section_collection, dense_index_manifest = (
                _build_dense_section_index(
                    output_dir=output_dir,
                    records=records,
                    vectors=section_vectors,
                    identity=dense_identity,
                    dimension=embedding.dimension,
                )
            )
            (
                section_lexical,
                lexical_index_manifest,
                _section_lexical_id,
            ) = _build_lexical_section_index(
                output_dir=output_dir,
                records=records,
                settings=settings,
                analyzer=analyzer,
            )
        dense_backend = section_dense
        if args.resume_existing:
            phase_ms["section_index_reuse_validation"] = (
                time.perf_counter() - index_open_started
            ) * 1000
            phase_ms["section_index_materialization_prior_run_ms"] = (
                dense_index_manifest["build_time_ms"]
                + lexical_index_manifest["build_time_ms"]
            )
        else:
            phase_ms["section_index_materialization_this_run_ms"] = (
                dense_index_manifest["build_time_ms"]
                + lexical_index_manifest["build_time_ms"]
            )

        # Search the previously verified E0 clone. Never open the active
        # application's Qdrant root, which is owned by the scientist service.
        started = time.perf_counter()
        passage_dense, passage_collection, passage_clone_binding = (
            _open_verified_passage_clone(
                chunks=chunks,
                passage_vectors=passage_vectors,
                selected_document_ids_sha256=_json_sha(sorted(document_ids)),
            )
        )
        phase_ms["isolated_passage_clone_identity_and_vector_verification"] = (
            time.perf_counter() - started
        ) * 1000
        passage_lexical = LocalInvertedIndexBackend(settings.paths.lexical_indexes)
        passage_lexical.open(BASE_LEXICAL_ID)
        base_lexical_metadata = passage_lexical.metadata()
        if (
            base_lexical_metadata.get("N") != 6768
            or base_lexical_metadata.get("analyzer_contract")
            != settings.lexical.analyzer.contract_version
        ):
            raise ValueError("pinned original lexical index identity changed")

        rrf = ReciprocalRankFusion(rrf_k=settings.fusion.rrf_k)
        context_store = load_structure_store_for_chunk_manifest(
            settings, f"{CHUNK_SET_ID}.json"
        )
        context_counter = TiktokenTokenCounter(
            encoding=settings.chunking.tokenizer.encoding,
            artifacts_path=settings.paths.tokenizer_artifacts,
        )
        _context_expander = ContextExpander(
            store=context_store,
            counter=context_counter,
            context=settings.context,
        )
        target_chunk_for_metrics = chunks_by_id[TARGET_CHUNK_ID]
        _target_siblings = {
            chunk.chunk_id
            for chunk in chunks
            if chunk.document_id == TARGET_DOCUMENT_ID
            and chunk.parent_chunk_id == target_chunk_for_metrics.parent_chunk_id
        }
        query_rankings: dict[str, Any] = {}
        query_internal: dict[str, Any] = {}
        lexical_cache: dict[tuple[str, str], dict[str, Any]] = {}
        row_by_chunk = {chunk.chunk_id: index for index, chunk in enumerate(chunks)}
        started = time.perf_counter()
        for query_label, query_text in (
            ("original", ORIGINAL_QUERY),
            ("catalog_r2_rewrite", CATALOG_R2_QUERY),
        ):
            for contract in (RAW_QUERY_V1, MODEL_QUERY_PROMPT_V1):
                key = f"{query_label}|{contract}"
                ranking = _query_branch_results(
                    query_text=query_text,
                    query_vector=query_vectors[query_label][contract],
                    contract=contract,
                    chunks=chunks,
                    chunks_by_id=chunks_by_id,
                    chunk_artifacts=chunk_artifacts,
                    passage_vectors=passage_vectors,
                    passage_dense=passage_dense,
                    passage_collection=passage_collection,
                    passage_lexical=passage_lexical,
                    section_dense=section_dense,
                    section_collection=section_collection,
                    section_lexical=section_lexical,
                    section_vectors=section_vectors,
                    records=records,
                    record_by_id=record_by_id,
                    analyzer=analyzer,
                    rrf=rrf,
                    document_ids=document_ids,
                    lexical_cache=lexical_cache,
                )
                query_rankings[key] = ranking
                query_internal[key] = {
                    "query_vector": query_vectors[query_label][contract],
                    "direct_candidates": ranking["passage"]["candidates_internal"],
                }
                ranking["passage"].pop("candidates_internal")
        phase_ms["paired_passage_and_catalog_retrieval"] = (
            time.perf_counter() - started
        ) * 1000

        # Make the first-cold/warm measurement on a direct 30-passage pool. It
        # is the same canonical BGE input used for all arm comparisons.
        reranker_settings = settings.reranker
        reranker = CrossEncoderReranker(
            model_path=reranker_settings.model.model_path,
            model_id=reranker_settings.model.model_id,
            model_revision=reranker_settings.model.revision,
            adapter_contract=reranker_settings.model.adapter_contract,
            max_length=reranker_settings.max_length,
            sequence_contract=reranker_settings.sequence_contract,
            score_transform=reranker_settings.score_transform,
            device="cpu",
            batch_size=reranker_settings.batch_size,
            batching_strategy=reranker_settings.batching_strategy,
            local_files_only=True,
            trust_remote_code=False,
        )
        pair_builder = PlainPairInputBuilder()
        bge_score_cache: dict[str, list[float]] = {}
        bge_observations: dict[str, Any] = {}
        bge_latency_ms: dict[str, float] = {}
        bge_cache_hits = 0
        first_pool_label = "original|raw-query-v1|C0"
        first_candidates = query_internal["original|raw-query-v1"]["direct_candidates"]
        first_key = _candidate_pool_key(first_candidates, reranker)
        first_pairs = pair_builder.build(
            query=ORIGINAL_QUERY, candidates=first_candidates
        )
        first_start = time.perf_counter()
        first_scores = [float(score) for score in reranker.score_pairs(first_pairs)]
        first_call_ms = (time.perf_counter() - first_start) * 1000
        warm_start = time.perf_counter()
        warm_scores = [float(score) for score in reranker.score_pairs(first_pairs)]
        warm_repeat_ms = (time.perf_counter() - warm_start) * 1000
        score_delta = max(
            (
                abs(left - right)
                for left, right in zip(first_scores, warm_scores, strict=True)
            ),
            default=0.0,
        )
        if score_delta > 1e-4:
            raise RuntimeError("BGE cold and warm scores differ beyond 1e-4")
        bge_score_cache[first_key] = first_scores
        bge_latency_ms[first_key] = first_call_ms
        bge_observations[first_key] = {
            "pool_label": first_pool_label,
            "pool_key": first_key,
            "cold_call_ms": first_call_ms,
            "warm_repeat_ms": warm_repeat_ms,
            "max_score_abs_diff": score_delta,
            "warm_repeat_is_diagnostic_only": True,
        }

        final_results: dict[str, Any] = {}
        for query_label, query_text in (
            ("original", ORIGINAL_QUERY),
            ("catalog_r2_rewrite", CATALOG_R2_QUERY),
        ):
            for contract in (RAW_QUERY_V1, MODEL_QUERY_PROMPT_V1):
                key = f"{query_label}|{contract}"
                ranking = query_rankings[key]
                internal = query_internal[key]
                for arm in ("C0", "C1", "C2", "C3"):
                    uses_catalog = arm in {"C2", "C3"}
                    if arm in {"C0", "C2"} and contract != RAW_QUERY_V1:
                        continue
                    if arm in {"C1", "C3"} and contract != MODEL_QUERY_PROMPT_V1:
                        continue
                    if uses_catalog:
                        candidates, acquisition = _nomination_observation(
                            direct_candidates=internal["direct_candidates"],
                            catalog_ranking=ranking["catalog"]["rrf_top30"],
                            records=records,
                            record_by_id=record_by_id,
                            vectors=passage_vectors,
                            row_by_chunk=row_by_chunk,
                            query_vector=internal["query_vector"],
                            document_ids=document_ids,
                            chunks_by_id=chunks_by_id,
                            chunk_artifacts=chunk_artifacts,
                        )
                    else:
                        candidates = internal["direct_candidates"]
                        acquisition = {
                            "policy_contract": "catalog-disabled-direct-rank-priority-v1",
                            "direct_candidates": [
                                candidate.chunk_id for candidate in candidates
                            ],
                            "final_candidates": [
                                {
                                    "chunk_id": candidate.chunk_id,
                                    "final_candidate_rank": rank,
                                    "acquisition": "direct",
                                    "direct_rank": candidate.rank,
                                    "nominated_by": [],
                                }
                                for rank, candidate in enumerate(candidates, start=1)
                            ],
                            "additional_catalog_candidate_ids": [],
                            "displaced_direct_candidate_ids": [],
                            "nomination_provenance": {},
                        }
                    pool_key = _candidate_pool_key(candidates, reranker)
                    score_reused = pool_key in bge_score_cache
                    if not score_reused:
                        pairs = pair_builder.build(
                            query=ORIGINAL_QUERY,
                            candidates=candidates[:RERANK_INPUT_K],
                        )
                        bge_start = time.perf_counter()
                        scores = [float(score) for score in reranker.score_pairs(pairs)]
                        bge_score_cache[pool_key] = scores
                        bge_latency_ms[pool_key] = (
                            time.perf_counter() - bge_start
                        ) * 1000
                    else:
                        bge_cache_hits += 1
                    label = f"{arm}:{query_label}:{contract}"
                    rerank_started = time.perf_counter()
                    reranked = _score_to_observation(
                        label=label,
                        query=ORIGINAL_QUERY,
                        candidates=candidates[:RERANK_INPUT_K],
                        scores=bge_score_cache[pool_key],
                        rerank_latency_ms=bge_latency_ms[pool_key],
                        context_expander=_context_expander,
                        target_siblings=_target_siblings,
                    )
                    assembly_elapsed_ms = (time.perf_counter() - rerank_started) * 1000
                    result = {
                        "arm": arm,
                        "retrieval_input": query_label,
                        "query_text_contract": contract,
                        "original_user_question_preserved_for_bge": ORIGINAL_QUERY,
                        "direct_retrieval": ranking["passage"],
                        "catalog_retrieval": ranking["catalog"],
                        "candidate_acquisition": acquisition,
                        "bge_and_assembly": reranked,
                        "assembly_observation_wall_ms_including_local_sort": assembly_elapsed_ms,
                        "bge_score_cache_key": pool_key,
                        "bge_score_reused_from_identical_ordered_input": score_reused,
                    }
                    final_results[label] = result
                    if pool_key not in bge_observations:
                        bge_observations[pool_key] = {
                            "pool_key": pool_key,
                            "call_ms": bge_latency_ms[pool_key],
                            "unique_ordered_pool_size": len(candidates),
                            "first_pool_cold_plus_load": False,
                        }
        phase_ms["BGE_reranking_and_context_assembly"] = sum(
            value.get("call_ms", value.get("cold_call_ms", 0))
            for value in bge_observations.values()
        )

        # Target and sibling identities are inspected only after all record
        # creation, index construction, retrieval and nominee allocation.
        target = chunks_by_id[TARGET_CHUNK_ID]
        target_siblings = {
            chunk.chunk_id
            for chunk in chunks
            if chunk.document_id == TARGET_DOCUMENT_ID
            and chunk.parent_chunk_id == target.parent_chunk_id
        }
        if TARGET_CHUNK_ID not in target_siblings:
            raise ValueError("target parent/sibling binding is inconsistent")
        target_bindings = [
            binding
            for binding in bindings
            if TARGET_CHUNK_ID in binding.eligible_child_ids
        ]
        target_record_ids = {
            record.record_id
            for record in records
            if TARGET_CHUNK_ID in record.eligible_child_ids
        }
        for label, result in final_results.items():
            passage = result["direct_retrieval"]
            catalog_result = result["catalog_retrieval"]
            passage["target_exact_dense"] = {
                "rank": passage["exact_dense_rank_by_id"].get(TARGET_CHUNK_ID),
                "score": passage["exact_dense_score_by_id"].get(TARGET_CHUNK_ID),
            }
            passage["target_exact_lexical"] = {
                "rank": passage["exact_lexical_rank_by_id"].get(TARGET_CHUNK_ID),
                "score": passage["exact_lexical_score_by_id"].get(TARGET_CHUNK_ID),
            }
            passage["target_branch_admission"] = {
                "dense_top30": any(
                    row["chunk_id"] == TARGET_CHUNK_ID for row in passage["dense_top30"]
                ),
                "lexical_top30": any(
                    row["chunk_id"] == TARGET_CHUNK_ID
                    for row in passage["lexical_top30"]
                ),
                "rrf_top30": any(
                    row["chunk_id"] == TARGET_CHUNK_ID for row in passage["rrf_top30"]
                ),
            }
            catalog_result["target_mapped_section_records"] = [
                {
                    "record_id": record_id,
                    "exact_dense_rank": catalog_result["exact_dense_rank_by_id"].get(
                        record_id
                    ),
                    "exact_dense_score": catalog_result["exact_dense_score_by_id"].get(
                        record_id
                    ),
                    "exact_lexical_rank": catalog_result[
                        "exact_lexical_rank_by_id"
                    ].get(record_id),
                    "exact_lexical_score": catalog_result[
                        "exact_lexical_score_by_id"
                    ].get(record_id),
                    "rrf_rank": next(
                        (
                            row["rank"]
                            for row in catalog_result["rrf_top30"]
                            if row["record_id"] == record_id
                        ),
                        None,
                    ),
                    "dense_top30": any(
                        row["record_id"] == record_id
                        for row in catalog_result["dense_top30"]
                    ),
                    "lexical_top30": any(
                        row["record_id"] == record_id
                        for row in catalog_result["lexical_top30"]
                    ),
                }
                for record_id in sorted(target_record_ids)
            ]
            final_ids = [
                row["chunk_id"]
                for row in result["candidate_acquisition"]["final_candidates"]
            ]
            result["candidate_acquisition"]["target_admitted"] = (
                TARGET_CHUNK_ID in final_ids
            )
            result["candidate_acquisition"]["target_final_pool_rank"] = (
                final_ids.index(TARGET_CHUNK_ID) + 1
                if TARGET_CHUNK_ID in final_ids
                else None
            )
            result["bge_and_assembly"]["target_bge_rank"] = next(
                (
                    item["rank"]
                    for item in result["bge_and_assembly"]["reranked_top10"]
                    if item["chunk_id"] == TARGET_CHUNK_ID
                ),
                None,
            )
            result["bge_and_assembly"]["target_assembled"] = any(
                TARGET_CHUNK_ID == unit["source_chunk_id"]
                or TARGET_CHUNK_ID in unit["contributing_anchor_chunk_ids"]
                for unit in result["bge_and_assembly"]["assembly"]["evidence_units"]
            )

        for ranking in query_rankings.values():
            for branch in (ranking["passage"], ranking["catalog"]):
                for field in (
                    "exact_dense_rank_by_id",
                    "exact_dense_score_by_id",
                    "exact_lexical_rank_by_id",
                    "exact_lexical_score_by_id",
                ):
                    branch.pop(field, None)

        packing = _build_rewrite_packing_comparison(
            settings=settings,
            catalog=catalog,
            profiles=profiles,
            records=records,
            query_rankings=query_rankings,
            target_bindings=target_bindings,
            output_dir=output_dir,
        )

        target_binding_rows = [
            {
                "section_identity": binding.section_identity,
                "source_document_id": binding.source_document_id,
                "source_name": binding.source_name,
                "section_ordinal": binding.section_ordinal,
                "heading_path": list(binding.heading_path),
                "page_start": binding.page_start,
                "page_end": binding.page_end,
                "description_status": binding.description_validation_status,
                "description_source_block_ids": list(
                    binding.description_source_block_ids
                ),
            }
            for binding in target_bindings
        ]
        observations = {
            "schema_version": "ssc-semantic-section-catalog-experiment-v1",
            "experiment_id": "ssc-semantic-section-catalog-"
            + _json_sha(
                {
                    "section_set_id": section_set_identity["section_set_id"],
                    "dense_index_identity": dense_index_manifest[
                        "section_index_identity_sha256"
                    ],
                    "lexical_index_identity": lexical_index_manifest["identity_sha256"],
                    "nomination_policy": SECTION_NOMINATION_POLICY,
                    "queries": [ORIGINAL_QUERY, CATALOG_R2_QUERY],
                }
            ),
            "created_at_utc": datetime.now(UTC).isoformat(),
            "source_binding": {
                "workspace_id": WORKSPACE_ID,
                "workspace_revision": 10,
                "snapshot_id": SNAPSHOT_ID,
                "snapshot_sha256": snapshot_binding.get("snapshot_sha256"),
                "corpus_id": CORPUS_ID,
                "chunk_set_id": CHUNK_SET_ID,
                "base_dense_index_id": BASE_DENSE_ID,
                "base_lexical_index_id": BASE_LEXICAL_ID,
                "source_count": 20,
                "document_ids_sha256": _json_sha(sorted(document_ids)),
                "all_catalog_profile_bindings_validated": True,
            },
            "execution_resumption": {
                "resumed_from_precomputed_section_artifacts": bool(
                    args.resume_existing
                ),
                "section_vector_sha256": _sha256_file(section_vectors_path),
                "section_embedding_reused_without_recomputation": bool(
                    args.resume_existing
                ),
                "original_section_embedding_elapsed_ms": None
                if args.resume_existing
                else phase_ms["section_embedding"],
                "original_section_embedding_timing_unavailable_after_interruption": bool(
                    args.resume_existing
                ),
                "section_dense_index_identity_and_all_vectors_reverified": bool(
                    args.resume_existing
                ),
                "section_lexical_index_validated_before_reuse": bool(
                    args.resume_existing
                ),
            },
            "runtime": {
                "runtime_settings_path": str(settings_path),
                "runtime_settings_sha256": runtime_settings_sha256,
                "ignored_later_prototype_settings": ignored_settings,
                "embedding_execution_device": "cpu",
                "embedding_model": {
                    "model_id": embedding.model_id,
                    "revision": embedding.revision,
                    "adapter_contract": embedding.adapter_contract,
                    "dimension": embedding.dimension,
                    "normalized": embedding.normalize,
                    "passage_embedding_config_hash": dense_manifest[
                        "embedding_config_hash"
                    ],
                    "section_document_representation": SECTION_QUERY_REPRESENTATION,
                    "registered_query_prompt_sha256": prompt_sha256,
                    "max_sequence_tokens": max_sequence_tokens,
                    "section_input_token_count": {
                        "min": min(representation_lengths),
                        "median": float(np.median(representation_lengths)),
                        "max": max(representation_lengths),
                        "truncated_count": 0,
                    },
                },
                "query_contracts": [RAW_QUERY_V1, MODEL_QUERY_PROMPT_V1],
                "generation_provider_invoked": False,
                "query_rewriter_invoked": False,
            },
            "semantic_catalog": {
                "catalog_id": catalog.get("catalog_id"),
                "section_record_contract": SEMANTIC_SECTION_RECORD_CONTRACT,
                "section_representation_contract": SECTION_QUERY_REPRESENTATION,
                "section_set_identity": section_set_identity,
                "coverage": coverage,
                "record_count": len(records),
                "unique_searchable_representation_count": len(records),
                "heading_only_coverage": coverage["heading_only_binding_count"],
                "validated_description_coverage": coverage["described_binding_count"],
                "description_status": "schema-validated, source-block-bound, not human reviewed",
                "asymmetric_profile_coverage": {
                    row["profile_coverage_status"]: sum(
                        item["profile_coverage_status"]
                        == row["profile_coverage_status"]
                        for item in coverage["per_source"]
                    )
                    for row in coverage["per_source"]
                },
            },
            "experimental_indexes": {
                "section_dense": dense_index_manifest,
                "section_lexical": lexical_index_manifest,
                "lexical_statistics_are_independent_from_passage_bm25": True,
                "section_dense_collection_isolated": True,
                "section_lexical_root_isolated": True,
            },
            "query_contract_identity": query_identity,
            "queries": {
                "original": ORIGINAL_QUERY,
                "saved_catalog_aware_rewrite": CATALOG_R2_QUERY,
                "encoding_latency_ms": query_encoding_ms,
            },
            "nomination_policy": {
                "contract": SECTION_NOMINATION_POLICY,
                "policy_frozen_before_target_inspection": True,
                "direct_candidate_order_preserved": True,
                "catalog_nomination_candidate_rank": "original passage-vector cosine within each verified section mapping; ties by chunk_id ascending",
                "direct_candidate_reservation": 24,
                "maximum_unique_catalog_additions": 6,
                "overlap_paths_retained_without_slot_charge": True,
                "unused_capacity_backfill": "direct candidates in original ranks 25 through 30, in rank order",
            },
            "reranker": {
                "model_id": reranker.model_id,
                "model_revision": reranker.model_revision,
                "adapter_contract": reranker.adapter_contract,
                "input_contract": pair_builder.contract,
                "query_for_all_BGE_pairs": ORIGINAL_QUERY,
                "passage_content": "original immutable child text",
                "max_length": reranker.max_length,
                "sequence_contract": reranker.sequence_contract,
                "device": reranker.device,
                "batch_size": reranker.batch_size,
                "batching_strategy": reranker.batching_strategy,
                "input_candidate_budget": RERANK_INPUT_K,
                "output_candidate_budget": RERANK_OUTPUT_K,
                "first_call_cold_ms": first_call_ms,
                "warm_repeat_same_pool_ms": warm_repeat_ms,
                "cold_warm_max_score_difference": score_delta,
                "unique_ordered_pools_scored": len(bge_score_cache),
                "reused_identical_reranker_pools": bge_cache_hits,
                "pool_observations": bge_observations,
            },
            "base_passage_indexes": {
                "dense_collection": passage_collection,
                "dense_count": len(chunks),
                "dense_clone_binding": passage_clone_binding,
                "lexical_index_id": BASE_LEXICAL_ID,
                "lexical_metadata": {
                    key: base_lexical_metadata.get(key)
                    for key in (
                        "N",
                        "avgdl",
                        "total_tokens",
                        "vocabulary_size",
                        "analyzer_contract",
                        "bm25_contract",
                    )
                },
                "passage_embedding_ids_loaded": len(passage_embedding_ids),
            },
            "paired_matrix": final_results,
            "target_membership_audit_after_execution": {
                "target_chunk_id": TARGET_CHUNK_ID,
                "target_source_document_id": TARGET_DOCUMENT_ID,
                "mapped_section_bindings": target_binding_rows,
                "target_semantic_record_ids": sorted(target_record_ids),
            },
            "rewrite_packing_comparison_path": str(
                output_dir / "rewrite-packing-comparison.json"
            ),
            "measurements": {
                "phase_latency_ms": phase_ms,
                "query_embedding_latency_ms": query_encoding_ms,
                "resource_samples": sampler.samples,
                "dense_section_index_storage_bytes": dense_index_manifest[
                    "storage_bytes"
                ],
                "lexical_section_index_storage_bytes": lexical_index_manifest[
                    "storage_bytes"
                ],
                "section_vector_storage_bytes": section_vectors_path.stat().st_size,
                "experiment_directory_storage_bytes": _directory_size(output_dir),
                "process_peak_rss_bytes": int(
                    __import__("resource")
                    .getrusage(__import__("resource").RUSAGE_SELF)
                    .ru_maxrss
                    * 1024
                ),
                "cpu_or_gpu_observation": "embedding and BGE explicitly run on CPU; nvidia-smi and host memory samples retained when available",
            },
            "interpretation_limits": [
                "MReX is a known development regression, not an independent qualification case.",
                "Semantic descriptions are schema validated and source block bound but not human reviewed.",
                "No generative inference or rewrite provider call occurred; prompt inclusion does not establish model utilization.",
                "Any retrieval improvement is a candidate acquisition result only and requires an independently reviewed Gold Lab study.",
                "Original passage text, identities, source scope, indexes, workspaces and scientific experiments were not modified.",
                "The previous E0–E3 section-description concatenation result remains a separate negative historical observation.",
            ],
        }
        _write_json(output_dir / "experiment-observations.json", observations)
        _write_report(output_dir / "REPORT.md", observations, packing)
        return {
            "output_dir": str(output_dir),
            "experiment_id": observations["experiment_id"],
            "observations_sha256": _sha256_file(
                output_dir / "experiment-observations.json"
            ),
            "report_sha256": _sha256_file(output_dir / "REPORT.md"),
            "section_count": len(records),
            "heading_only_bindings": coverage["heading_only_binding_count"],
            "description_bindings": coverage["described_binding_count"],
            "retrieval_matrix_runs": len(final_results),
            "target_summary": _target_summary(final_results),
        }
    finally:
        sampler.stop()
        if passage_dense is not None:
            passage_dense.close()
        if dense_backend is not None:
            dense_backend.close()
        if passage_lexical is not None:
            passage_lexical.close()
        if section_lexical is not None:
            section_lexical.close()
        if reranker is not None:
            close = getattr(reranker, "close", None)
            if callable(close):
                close()


def _target_summary(results: dict[str, Any]) -> dict[str, Any]:
    return {
        label: {
            "target_dense_exact": result["direct_retrieval"]["target_exact_dense"],
            "target_lexical_exact": result["direct_retrieval"]["target_exact_lexical"],
            "direct_target_rrf_top30": result["direct_retrieval"][
                "target_branch_admission"
            ]["rrf_top30"],
            "catalog_target_sections": [
                row
                for row in result["catalog_retrieval"]["target_mapped_section_records"]
            ],
            "target_admitted": result["candidate_acquisition"]["target_admitted"],
            "target_final_pool_rank": result["candidate_acquisition"][
                "target_final_pool_rank"
            ],
            "target_bge_rank": result["bge_and_assembly"]["target_bge_rank"],
            "target_assembled": result["bge_and_assembly"]["target_assembled"],
        }
        for label, result in results.items()
    }


def _write_report(
    path: Path, observations: dict[str, Any], packing: dict[str, Any]
) -> None:
    coverage = observations["semantic_catalog"]["coverage"]
    lines = [
        "# SSC semantic section catalog candidate-acquisition experiment",
        "",
        f"Experiment ID: `{observations['experiment_id']}`",
        f"Snapshot: `{SNAPSHOT_ID}` (workspace revision 10, 20 selected sources)",
        f"Base passage indexes: `{BASE_DENSE_ID}` and `{BASE_LEXICAL_ID}`",
        "",
        "## Semantic records",
        "",
        f"- Searchable deduplicated section records: {observations['semantic_catalog']['record_count']}.",
        f"- Heading-only provenance bindings: {coverage['heading_only_binding_count']}.",
        f"- Validated description bindings: {coverage['described_binding_count']} (schema-valid and source-block-bound, not human reviewed).",
        f"- Distinct original child mappings: {coverage['distinct_mapped_child_count']}.",
        f"- Unmapped section bindings retained as searchable metadata: {coverage['distinct_unmapped_binding_count']}.",
        "- The lexical catalog has its own BM25 N, average document length, term frequency and document frequency statistics; it does not modify or reuse passage BM25 statistics.",
        "",
        "## Catalog prompt packing",
        "",
        f"- Existing packer: {packing['existing_packer']['input_tokens']} Qwen4 input tokens; {packing['existing_packer']['metadata_included_count']} metadata values included of {packing['existing_packer']['metadata_candidate_count']} candidates.",
        f"- Ranked-record selector: {packing['ranked_record_selector']['input_tokens']} Qwen4 input tokens; keeps all {len(packing['ranked_record_selector']['compact_source_inventory'])} compact source rows.",
        f"- Target section under existing packer: `{packing['existing_packer']['target_section']}`.",
        f"- Target section under ranked-record selector: `{packing['ranked_record_selector']['target_section']}`.",
        "- No rewriter call was made; prompt inclusion is not evidence the model would use the metadata.",
        "",
        "## Candidate-acquisition matrix",
        "",
        "Each retrieval input is evaluated independently under the raw and registered prompt query contracts. BGE always receives the original user question and immutable original passage text. No answer-generation model was called.",
        "",
        "| Arm | Retrieval input | Query representation | Target direct dense rank | Target direct lexical rank | Target direct RRF top 30 | Target section rank(s) | Target nominated | Final pool | BGE top 10 | Assembled |",
        "|---|---|---|---:|---:|:---:|---|:---:|---:|---:|:---:|",
    ]
    for result in observations["paired_matrix"].values():
        direct = result["direct_retrieval"]
        section_ranks = (
            ", ".join(
                str(item.get("rrf_rank"))
                for item in result["catalog_retrieval"].get(
                    "target_mapped_section_records", []
                )
            )
            or "—"
        )
        lines.append(
            "| {arm} | {query} | {contract} | {dense} | {lexical} | {rrf} | {sections} | {nom} | {pool} | {bge} | {assembled} |".format(
                arm=result["arm"],
                query=result["retrieval_input"],
                contract=result["query_text_contract"],
                dense=(direct["target_exact_dense"].get("rank") or "—"),
                lexical=(direct["target_exact_lexical"].get("rank") or "—"),
                rrf="yes" if direct["target_branch_admission"]["rrf_top30"] else "no",
                sections=section_ranks,
                nom="yes"
                if result["candidate_acquisition"]["target_admitted"]
                else "no",
                pool=result["candidate_acquisition"]["target_final_pool_rank"] or "—",
                bge=result["bge_and_assembly"]["target_bge_rank"] or "—",
                assembled="yes"
                if result["bge_and_assembly"]["target_assembled"]
                else "no",
            )
        )
    lines.extend(
        [
            "",
            "## Interpretation and boundaries",
            "",
            "- Candidate nomination was frozen at top 10 catalog RRF sections, two passage-vector-ranked children per section, six additional unique nominees, 24 protected direct RRF candidates, and direct-rank backfill.",
            "- Catalog overlaps retain direct and section provenance without using an additional slot. Displacement and all nomination paths are recorded in `experiment-observations.json`.",
            "- The original evidence assembler receives only original child chunks and the unchanged context budget.",
            "- This MReX case is a development regression. A promising outcome warrants a small independently reviewed Gold Lab proposal; it is not qualification or a production recommendation.",
            "- Original indexes, source artifacts, workspace data, Knowledge Memory and frozen scientific studies remain unchanged.",
            "",
        ]
    )
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--runtime-settings",
        default=(
            "/home/user/.local/share/seneca/diagnostics/"
            "ssc-enrichment-contract-v3-20261212T070832Z/runtime-settings.json"
        ),
    )
    parser.add_argument("--output-dir", default=None)
    parser.add_argument(
        "--resume-existing",
        action="store_true",
        help="resume from verified section artifacts in --output-dir",
    )
    args = parser.parse_args()
    result = _main(args)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

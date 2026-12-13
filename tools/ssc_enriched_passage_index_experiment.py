"""Build and run the isolated SSC enriched-passage index comparison.

This tool is intentionally offline and retrieval-only. It reads the pinned
revision-10 artifacts, writes experimental indexes under a private diagnostics
directory, and never connects to or mutates the live Qdrant store.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import resource
import subprocess
import threading
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from offline_rag.chunking.tokenize import TiktokenTokenCounter
from offline_rag.config.models import AppSettings
from offline_rag.context.expand import ContextExpander
from offline_rag.context.store import load_structure_store_for_chunk_manifest
from offline_rag.core.ids import (
    artifact_bytes_hash,
    embedding_config_hash,
    embedding_id_from_parts,
    embedding_text_hash,
)
from offline_rag.dense.cache import try_load_reusable_embedding_artifact
from offline_rag.dense.embedder import SentenceTransformersEmbedder
from offline_rag.dense.points import build_dense_point
from offline_rag.dense.qdrant_local import QdrantLocalBackend
from offline_rag.domain.documents import Chunk
from offline_rag.domain.indexing import FusionProvenance, HybridCandidate
from offline_rag.evaluation.ssc_passage_enrichment import (
    PASSAGE_ENRICHMENT_CONTRACT,
    BoundSectionDescription,
    bind_section_descriptions,
    metadata_fits_without_displacing_passage,
    render_enriched_passage,
)
from offline_rag.hybrid.fusion import RankedBranchHit, ReciprocalRankFusion
from offline_rag.lexical.analyzer import TechnicalLexicalAnalyzer
from offline_rag.lexical.backend import LexicalDocumentInput, LocalInvertedIndexBackend
from offline_rag.rerank.cross_encoder import CrossEncoderReranker
from offline_rag.rerank.input_builder import PlainPairInputBuilder
from offline_rag.rerank.retrieve import merge_recovery_pools

WORKSPACE_ID = "ws_464d92440ba343bf9372216e508e81b4"
SNAPSHOT_ID = "snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8"
CHUNK_SET_ID = (
    "chunkset_99f0c5e3603a0cdf9be1781f2b67147e988eaefa6e32aa85d41baa3a1bdcfc0f"
)
CORPUS_ID = "corpus_637fb05a149778894601c05fe990a2a8274c32e60a8989eba82c8a83d88f566d"
BASE_DENSE_ID = (
    "denseindex_e636b40ba9d259827fe459899aafe19883dc7cc1e105288c003eafa18b489f17"
)
BASE_LEXICAL_ID = (
    "lexical_eb183b87e6d02ca29f1c693eebed56734477c162f2312d5458fb446a4530ad13"
)
PROFILE_ID = "semprof_63d614aa38914c54e15e399c659401c10dd2a1ec53d5181480aef8a5962f1bb0"
TARGET_DOCUMENT_ID = (
    "doc_006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b"
)
TARGET_CHUNK_ID = (
    "chunk_474b6c1769f3355209ea5f9c1d189412d04a984726780378e90b2ec5cd90c4fe"
)
ORIGINAL_QUERY = "magnetic resonance noise in saline fluid"
CATALOG_R2_QUERY = (
    "nuclear magnetic resonance NMR noise in saline fluid formation pore fluid "
    "T2 decay measurement signal-to-noise ratio MREX wireline logging tool "
    "hydrogen proton response brine salinity"
)
TOP_K = 30
RERANK_INPUT_K = 30
RERANK_OUTPUT_K = 10
ANCHOR_K = 5


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")


def _sha256_json(value: Any) -> str:
    return hashlib.sha256(_canonical_json(value)).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise TypeError(f"expected JSON object at {path}")
    return value


def _utc_run_dir() -> Path:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    return (
        Path.home()
        / ".local/share/seneca/diagnostics"
        / f"ssc-enriched-passage-index-{stamp}"
    )


class ResourceSampler:
    """Sample process, host and NVIDIA telemetry without controlling devices."""

    def __init__(self) -> None:
        self.samples: list[dict[str, Any]] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._stopped = False

    @staticmethod
    def _memory_snapshot() -> dict[str, int | None]:
        values: dict[str, int | None] = {}
        try:
            for line in Path("/proc/meminfo").read_text().splitlines():
                key, raw = line.split(":", 1)
                if key in {"MemAvailable", "MemTotal", "CommitLimit", "Committed_AS"}:
                    values[key] = int(raw.strip().split()[0]) * 1024
        except OSError, ValueError:
            pass
        try:
            status = Path("/proc/self/status").read_text().splitlines()
            for line in status:
                if line.startswith(("VmRSS:", "VmHWM:")):
                    key, raw = line.split(":", 1)
                    values[key] = int(raw.strip().split()[0]) * 1024
        except OSError, ValueError:
            pass
        return values

    @staticmethod
    def _nvidia_snapshot() -> dict[str, Any] | None:
        command = [
            "nvidia-smi",
            "--query-gpu=name,memory.used,memory.free,utilization.gpu",
            "--format=csv,noheader,nounits",
        ]
        try:
            completed = subprocess.run(
                command, capture_output=True, text=True, timeout=2, check=False
            )
        except OSError, subprocess.TimeoutExpired:
            return None
        if completed.returncode != 0:
            return None
        return {"csv": completed.stdout.strip()}

    def _sample(self) -> None:
        self.samples.append(
            {
                "timestamp_utc": datetime.now(UTC).isoformat(),
                "memory_bytes": self._memory_snapshot(),
                "nvidia_smi": self._nvidia_snapshot(),
                "process_user_cpu_seconds": resource.getrusage(
                    resource.RUSAGE_SELF
                ).ru_utime,
                "process_system_cpu_seconds": resource.getrusage(
                    resource.RUSAGE_SELF
                ).ru_stime,
            }
        )

    def _run(self) -> None:
        while not self._stop.is_set():
            self._sample()
            self._stop.wait(1.0)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        if self._stopped:
            return
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3)
        self._sample()
        self._stopped = True


@dataclass(frozen=True, slots=True)
class Anchor:
    chunk_id: str
    rank: int


def _profile_artifact_path(settings: AppSettings) -> Path:
    return settings.paths.processed / "semantic-profiles" / f"{PROFILE_ID}.json"


def _load_runtime_settings(
    settings_path: Path,
) -> tuple[AppSettings, str, list[str]]:
    """Validate the branch-compatible runtime subset without editing its file.

    The retained isolated settings were written by a later SSC prototype and
    contain experimental catalog and enrichment fields unknown to this branch.
    Those fields are irrelevant to passage-index construction and are removed
    only from the in-memory validation copy; their names and the original file
    digest are retained in the observation manifest.
    """
    raw = _read_json(settings_path)
    settings_digest = _sha256_file(settings_path)
    compatible = json.loads(json.dumps(raw))
    ignored: list[str] = []

    if "semantic_enrichment" in compatible:
        compatible.pop("semantic_enrichment")
        ignored.append("semantic_enrichment")

    recovery = compatible.get("retrieval_recovery")
    if isinstance(recovery, dict):
        if "experimental_strategy" in recovery:
            recovery.pop("experimental_strategy")
            ignored.append("retrieval_recovery.experimental_strategy")
        rewriter = recovery.get("rewriter")
        if isinstance(rewriter, dict):
            for key in (
                "catalog_aware_query_rewrite",
                "catalog_context_safety_margin_tokens",
                "catalog_input_token_budget",
                "catalog_message_overhead_tokens",
                "catalog_model_context_tokens",
                "catalog_tokenizer_encoding",
            ):
                if key in rewriter:
                    rewriter.pop(key)
                    ignored.append(f"retrieval_recovery.rewriter.{key}")

    settings = AppSettings.model_validate(compatible)
    return settings, settings_digest, sorted(ignored)


def _load_chunks(
    *, settings: AppSettings, chunkset_manifest: Mapping[str, Any]
) -> tuple[list[Chunk], dict[str, str]]:
    chunks: list[Chunk] = []
    chunk_artifacts: dict[str, str] = {}
    for entry in chunkset_manifest["documents"]:
        path = settings.paths.chunk_manifests.parent / entry["chunk_artifact"]
        if not path.is_file():
            raise FileNotFoundError(f"missing pinned chunk artifact: {path}")
        raw = _read_json(path)
        if artifact_bytes_hash(path.read_bytes()) != entry["chunk_artifact_hash"]:
            raise ValueError(
                f"chunk artifact digest mismatch: {entry['chunk_artifact_id']}"
            )
        if raw.get("document_id") != entry["document_id"]:
            raise ValueError(f"chunk artifact document mismatch: {path.name}")
        if raw.get("chunk_artifact_id") != entry["chunk_artifact_id"]:
            raise ValueError(f"chunk artifact identity mismatch: {path.name}")
        children = raw.get("children")
        if not isinstance(children, list):
            raise TypeError(f"chunk artifact has no child list: {path.name}")
        for item in children:
            chunk = Chunk.model_validate(item)
            if chunk.document_id != entry["document_id"]:
                raise ValueError(f"child escapes document binding: {chunk.chunk_id}")
            chunks.append(chunk)
            chunk_artifacts[chunk.chunk_id] = entry["chunk_artifact_id"]
    chunks.sort(key=lambda chunk: chunk.chunk_id)
    if len({chunk.chunk_id for chunk in chunks}) != len(chunks):
        raise ValueError("duplicate child chunk ID in pinned chunk set")
    return chunks, chunk_artifacts


def _verify_bindings(
    *, settings_path: Path
) -> tuple[
    AppSettings,
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    dict[str, Any],
    list[Chunk],
    dict[str, str],
    Path,
    str,
    list[str],
]:
    settings, runtime_settings_sha256, ignored_settings = _load_runtime_settings(
        settings_path
    )
    data_root = settings.paths.chunks.parent
    chunk_manifest_path = data_root / "chunk-manifests" / f"{CHUNK_SET_ID}.json"
    chunk_manifest = _read_json(chunk_manifest_path)
    if chunk_manifest.get("chunk_set_id") != CHUNK_SET_ID:
        raise ValueError("chunk-set manifest identity mismatch")
    if chunk_manifest.get("corpus_id") != CORPUS_ID:
        raise ValueError("chunk-set corpus binding mismatch")

    snapshot_binding_path = Path(
        "/home/user/.local/share/seneca/diagnostics/"
        "mrex-r2-final-execution-20261213T0020Z/snapshot-binding.json"
    )
    snapshot_binding = _read_json(snapshot_binding_path)
    if (
        snapshot_binding.get("workspace_id") != WORKSPACE_ID
        or snapshot_binding.get("snapshot_id") != SNAPSHOT_ID
        or snapshot_binding.get("workspace_revision") != 10
        or snapshot_binding.get("chunk_set_id") != CHUNK_SET_ID
        or snapshot_binding.get("dense_index_id") != BASE_DENSE_ID
        or snapshot_binding.get("lexical_index_id") != BASE_LEXICAL_ID
    ):
        raise ValueError(
            "retained revision-10 snapshot binding does not match authority"
        )

    isolated_root = Path(settings.paths.workspaces)
    catalog_path = (
        isolated_root
        / WORKSPACE_ID
        / "product/semantic-catalogs"
        / f"{SNAPSHOT_ID}.json"
    )
    catalog = _read_json(catalog_path)
    if (
        catalog.get("workspace_id") != WORKSPACE_ID
        or catalog.get("snapshot_id") != SNAPSHOT_ID
    ):
        raise ValueError("semantic catalog does not bind to the pinned snapshot")
    catalog_docs = {str(row["document_id"]) for row in catalog.get("sources", [])}
    chunk_docs = {
        str(row["document_id"]) for row in chunk_manifest.get("documents", [])
    }
    snapshot_docs = {
        str(row["document_id"])
        for row in snapshot_binding["binding"]["corpus_manifest"]["documents"]
    }
    if (
        len(catalog_docs) != 20
        or catalog_docs != chunk_docs
        or chunk_docs != snapshot_docs
    ):
        raise ValueError(
            "source inventory mismatch across snapshot, catalog and chunks"
        )

    profile_path = _profile_artifact_path(settings)
    profile = _read_json(profile_path)
    profile_source = next(
        (row for row in catalog["sources"] if row["document_id"] == TARGET_DOCUMENT_ID),
        None,
    )
    parsed_source = next(
        (
            row
            for row in chunk_manifest["documents"]
            if row["document_id"] == TARGET_DOCUMENT_ID
        ),
        None,
    )
    if (
        profile.get("profile_id") != PROFILE_ID
        or profile.get("document_id") != TARGET_DOCUMENT_ID
        or profile_source is None
        or profile_source.get("profile_id") != PROFILE_ID
        or profile_source.get("content_hash") != profile.get("content_hash")
        or parsed_source is None
        or parsed_source.get("parsed_artifact_id") != profile.get("parsed_artifact_id")
    ):
        raise ValueError(
            "semantic profile is not bound to the selected source revision"
        )

    dense_manifest_path = data_root / "index-manifests" / f"{BASE_DENSE_ID}.json"
    dense_manifest = _read_json(dense_manifest_path)
    if (
        dense_manifest.get("index_id") != BASE_DENSE_ID
        or dense_manifest.get("chunk_set_id") != CHUNK_SET_ID
        or dense_manifest.get("expected_child_count") != 6799
        or dense_manifest.get("indexed_child_count") != 6799
        or dense_manifest.get("embedding_text_contract") != "plain-v1"
    ):
        raise ValueError("dense index manifest does not match pinned source index")

    lexical_meta_path = (
        data_root / "lexical-indexes" / BASE_LEXICAL_ID / "metadata.json"
    )
    lexical_manifest = _read_json(lexical_meta_path)
    if (
        lexical_manifest.get("lexical_index_id") != BASE_LEXICAL_ID
        or lexical_manifest.get("chunk_set_id") != CHUNK_SET_ID
        or lexical_manifest.get("N") != 6768
        or lexical_manifest.get("analyzer_contract") != "technical-v1"
        or lexical_manifest.get("bm25_contract") != "bm25-okapi-v1"
    ):
        raise ValueError("lexical index metadata does not match pinned source index")

    chunks, chunk_artifacts = _load_chunks(
        settings=settings,
        chunkset_manifest=chunk_manifest,
    )
    if len(chunks) != 6799 or TARGET_CHUNK_ID not in {
        chunk.chunk_id for chunk in chunks
    }:
        raise ValueError("pinned child set count or target identity mismatch")
    return (
        settings,
        snapshot_binding,
        catalog,
        profile,
        dense_manifest,
        chunks,
        chunk_artifacts,
        profile_path,
        runtime_settings_sha256,
        ignored_settings,
    )


def _load_base_vectors(
    *,
    chunks: Sequence[Chunk],
    settings: AppSettings,
    embedding_config_hash_value: str,
) -> tuple[np.ndarray, dict[str, str]]:
    matrix = np.empty(
        (len(chunks), settings.indexing.embedding.dimension), dtype=np.float32
    )
    embedding_ids: dict[str, str] = {}
    for row, chunk in enumerate(chunks):
        text_digest = embedding_text_hash(chunk.text)
        embedding_id = embedding_id_from_parts(
            chunk.chunk_id,
            embedding_text_digest=text_digest,
            emb_cfg_hash=embedding_config_hash_value,
        )
        artifact = try_load_reusable_embedding_artifact(
            settings.paths.embeddings,
            embedding_id,
            expected_chunk_id=chunk.chunk_id,
            expected_embedding_text_hash=text_digest,
            expected_embedding_config_hash=embedding_config_hash_value,
            expected_dimension=settings.indexing.embedding.dimension,
            expected_normalize=settings.indexing.embedding.normalize,
            expected_model_id=settings.indexing.embedding.model_id,
            expected_model_revision=settings.indexing.embedding.revision,
            expected_adapter_contract=settings.indexing.embedding.adapter_contract,
        )
        if artifact is None:
            raise ValueError(
                f"missing or mismatched base embedding artifact: {chunk.chunk_id}"
            )
        matrix[row] = artifact.vector
        embedding_ids[chunk.chunk_id] = embedding_id
    return matrix, embedding_ids


def _qdrant_points(
    *,
    chunks: Sequence[Chunk],
    vectors: np.ndarray,
    chunk_artifacts: Mapping[str, str],
    embedding_ids: Mapping[str, str],
    index_id: str,
):
    for start in range(0, len(chunks), 256):
        points = []
        for ordinal in range(start, min(start + 256, len(chunks))):
            chunk = chunks[ordinal]
            points.append(
                build_dense_point(
                    chunk,
                    vector=vectors[ordinal].astype(np.float32, copy=False).tolist(),
                    chunk_artifact_id=chunk_artifacts[chunk.chunk_id],
                    chunk_set_id=CHUNK_SET_ID,
                    embedding_id=embedding_ids[chunk.chunk_id],
                    index_id=index_id,
                )
            )
        yield points


def _build_qdrant_collection(
    *,
    backend: QdrantLocalBackend,
    collection: str,
    index_id: str,
    chunks: Sequence[Chunk],
    vectors: np.ndarray,
    chunk_artifacts: Mapping[str, str],
    embedding_ids: Mapping[str, str],
    dimension: int,
) -> dict[str, Any]:
    if backend.collection_exists(collection):
        raise FileExistsError(
            f"experimental dense collection already exists: {collection}"
        )
    started = time.perf_counter()
    backend.create_collection(collection, dimension=dimension, metric="cosine")
    for batch in _qdrant_points(
        chunks=chunks,
        vectors=vectors,
        chunk_artifacts=chunk_artifacts,
        embedding_ids=embedding_ids,
        index_id=index_id,
    ):
        backend.upsert(collection, batch)
    elapsed_ms = (time.perf_counter() - started) * 1000
    count = backend.count(collection)
    if count != len(chunks):
        raise RuntimeError(
            f"dense collection count mismatch: expected {len(chunks)}, got {count}"
        )
    return {"collection": collection, "point_count": count, "build_ms": elapsed_ms}


def _lexical_inputs(
    *,
    chunks: Sequence[Chunk],
    chunk_artifacts: Mapping[str, str],
    analyzer: TechnicalLexicalAnalyzer,
    enriched_texts: Mapping[str, str],
    eligible_chunk_ids: set[str],
) -> list[LexicalDocumentInput]:
    inputs: list[LexicalDocumentInput] = []
    for chunk in chunks:
        if chunk.chunk_id not in eligible_chunk_ids:
            continue
        text = enriched_texts.get(chunk.chunk_id, chunk.text)
        terms = analyzer.analyze(text)
        if not terms:
            raise ValueError(
                f"previously eligible lexical passage became empty: {chunk.chunk_id}"
            )
        inputs.append(
            LexicalDocumentInput(
                chunk_id=chunk.chunk_id,
                terms=terms,
                chunk_artifact_id=chunk_artifacts[chunk.chunk_id],
                document_id=chunk.document_id,
            )
        )
    if len(inputs) != len(eligible_chunk_ids):
        raise ValueError("lexical input count does not preserve original eligibility")
    return inputs


def _build_lexical_index(
    *,
    root: Path,
    index_id: str,
    lexical_config_hash_value: str,
    inputs: list[LexicalDocumentInput],
    extra_metadata: dict[str, Any],
) -> tuple[LocalInvertedIndexBackend, dict[str, Any], float]:
    backend = LocalInvertedIndexBackend(root)
    started = time.perf_counter()
    metadata = backend.build(
        index_id,
        inputs,
        chunk_set_id=CHUNK_SET_ID,
        lexical_config_hash=lexical_config_hash_value,
        k1=1.2,
        b=0.75,
        extra_metadata=extra_metadata,
    )
    elapsed_ms = (time.perf_counter() - started) * 1000
    backend.open(index_id)
    return backend, metadata, elapsed_ms


def _branch_hits(dense_hits, lexical_hits):
    dense = [
        RankedBranchHit(chunk_id=hit.payload["chunk_id"], rank=rank, score=hit.score)
        for rank, hit in enumerate(dense_hits, start=1)
    ]
    lexical = [
        RankedBranchHit(chunk_id=hit.chunk_id, rank=rank, score=hit.score)
        for rank, hit in enumerate(lexical_hits, start=1)
    ]
    return dense, lexical


def _to_hybrid_candidates(
    *, fused_hits, chunks_by_id: Mapping[str, Chunk], chunk_artifacts: Mapping[str, str]
) -> list[HybridCandidate]:
    candidates: list[HybridCandidate] = []
    for rank, hit in enumerate(fused_hits, start=1):
        chunk = chunks_by_id[hit.chunk_id]
        candidates.append(
            HybridCandidate(
                rank=rank,
                score=hit.rrf_score,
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
                chunk_artifact_id=chunk_artifacts[chunk.chunk_id],
                fusion=FusionProvenance(
                    rrf_score=hit.rrf_score,
                    dense_rank=hit.dense_rank,
                    dense_score=hit.dense_score,
                    lexical_rank=hit.lexical_rank,
                    lexical_score=hit.lexical_score,
                ),
            )
        )
    return candidates


def _rank_dense_exact(
    *,
    vectors: np.ndarray,
    query_vector: Sequence[float],
    chunks: Sequence[Chunk],
    ids_of_interest: set[str],
) -> dict[str, dict[str, Any]]:
    scores = vectors @ np.asarray(query_vector, dtype=np.float32)
    order = sorted(
        range(len(chunks)),
        key=lambda i: (-float(scores[i]), chunks[i].chunk_id),
    )
    found: dict[str, dict[str, Any]] = {}
    wanted = ids_of_interest.copy()
    for rank, index in enumerate(order, start=1):
        chunk_id = chunks[index].chunk_id
        if chunk_id in wanted:
            found[chunk_id] = {"rank": rank, "score": float(scores[index])}
            wanted.remove(chunk_id)
            if not wanted:
                break
    return found


def _rank_lexical_full(
    *,
    backend: LocalInvertedIndexBackend,
    analyzer: TechnicalLexicalAnalyzer,
    query: str,
    document_ids: frozenset[str],
    top_k: int,
    ids_of_interest: set[str],
) -> dict[str, dict[str, Any]]:
    hits = backend.search(
        analyzer.analyze_query_terms(query),
        top_k=top_k,
        document_ids=document_ids,
    )
    return {
        hit.chunk_id: {"rank": rank, "score": hit.score}
        for rank, hit in enumerate(hits, start=1)
        if hit.chunk_id in ids_of_interest
    }


def _candidate_record(candidate: HybridCandidate, rank: int) -> dict[str, Any]:
    return {
        "chunk_id": candidate.chunk_id,
        "document_id": candidate.document_id,
        "rank": rank,
        "rrf_score": candidate.fusion.rrf_score,
        "dense_rank": candidate.fusion.dense_rank,
        "dense_score": candidate.fusion.dense_score,
        "lexical_rank": candidate.fusion.lexical_rank,
        "lexical_score": candidate.fusion.lexical_score,
    }


def _rerank_and_assemble(
    *,
    label: str,
    query: str,
    candidates: Sequence[HybridCandidate],
    reranker: CrossEncoderReranker,
    input_builder: PlainPairInputBuilder,
    context_expander: ContextExpander,
    target_siblings: set[str],
) -> tuple[dict[str, Any], list[float]]:
    bounded = list(candidates[:RERANK_INPUT_K])
    pairs = input_builder.build(query=query, candidates=bounded)
    started = time.perf_counter()
    scores = reranker.score_pairs(pairs)
    latency_ms = (time.perf_counter() - started) * 1000
    observation = _score_to_observation(
        label=label,
        query=query,
        candidates=bounded,
        scores=scores,
        rerank_latency_ms=latency_ms,
        context_expander=context_expander,
        target_siblings=target_siblings,
    )
    return observation, scores


def _directory_size(path: Path) -> int:
    return sum(item.stat().st_size for item in path.rglob("*") if item.is_file())


def _main(args: argparse.Namespace) -> dict[str, Any]:
    settings_path = Path(args.runtime_settings).expanduser().resolve()
    output_dir = (
        Path(args.output_dir).expanduser().resolve()
        if args.output_dir
        else _utc_run_dir()
    )
    if output_dir.exists():
        raise FileExistsError(
            f"experiment output directory already exists: {output_dir}"
        )
    output_dir.mkdir(parents=True, exist_ok=False)

    sampler = ResourceSampler()
    sampler.start()
    phase_ms: dict[str, float] = {}
    try:
        start = time.perf_counter()
        (
            settings,
            snapshot_binding,
            catalog,
            profile,
            dense_manifest,
            chunks,
            chunk_artifacts,
            profile_path,
            runtime_settings_sha256,
            ignored_settings,
        ) = _verify_bindings(settings_path=settings_path)
        data_root = settings.paths.chunks.parent
        target = next(chunk for chunk in chunks if chunk.chunk_id == TARGET_CHUNK_ID)
        target_siblings = {
            chunk.chunk_id
            for chunk in chunks
            if chunk.document_id == TARGET_DOCUMENT_ID
            and chunk.parent_chunk_id == target.parent_chunk_id
        }
        if TARGET_CHUNK_ID not in target_siblings:
            raise ValueError("target was not included in its own sibling set")

        chunk_manifest_path = data_root / "chunk-manifests" / f"{CHUNK_SET_ID}.json"
        chunk_manifest = _read_json(chunk_manifest_path)
        doc_ids = frozenset(row["document_id"] for row in chunk_manifest["documents"])
        chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}
        if len(doc_ids) != 20:
            raise ValueError("source scope must contain exactly 20 documents")
        phase_ms["binding_and_chunk_load"] = (time.perf_counter() - start) * 1000

        # Resolve section descriptions using provenance only. The target ID is not
        # passed to the binding or representation functions.
        start = time.perf_counter()
        bindings_by_chunk: dict[str, tuple[BoundSectionDescription, ...]] = {}
        for chunk in chunks:
            bound = bind_section_descriptions(chunk=chunk, profile=profile)
            if bound:
                bindings_by_chunk[chunk.chunk_id] = bound

        embedding = settings.indexing.embedding
        if embedding.model_id != dense_manifest.get("embedding_model_id"):
            raise ValueError("embedding model differs from base dense manifest")
        if embedding.revision != dense_manifest.get("embedding_model_revision"):
            raise ValueError("embedding revision differs from base dense manifest")
        if (
            embedding.query_instruction is not None
            or embedding.document_instruction is not None
        ):
            raise ValueError("pinned embedding contract requires null instructions")
        if settings.dense.query_text.contract_version != "raw-query-v1":
            raise ValueError("pinned query representation is not raw-query-v1")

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
            query_text_contract="raw-query-v1",
            configured_device="cpu",
            cuda_available=False,
            device_selection_reason="experiment_explicit_cpu",
        )
        model_load_start = time.perf_counter()
        model = embedder.ensure_initialized()
        tokenizer, max_sequence_tokens = embedder._tokenizer_and_max_length(model)
        phase_ms["embedding_model_load_and_tokenizer"] = (
            time.perf_counter() - model_load_start
        ) * 1000

        def token_ids(text: str) -> list[int]:
            encoded = tokenizer(
                text,
                add_special_tokens=True,
                truncation=False,
                padding=False,
                return_attention_mask=False,
            )
            result = encoded["input_ids"]
            if result and isinstance(result[0], list):
                result = result[0]
            return [int(value) for value in result]

        enriched_texts: dict[str, str] = {}
        representation_records: list[dict[str, Any]] = []
        token_reject_counts: Counter[str] = Counter()
        for chunk in chunks:
            descriptions = bindings_by_chunk.get(chunk.chunk_id, ())
            if not descriptions:
                continue
            enriched = render_enriched_passage(chunk.text, descriptions)
            original_ids = token_ids(chunk.text)
            enriched_ids = token_ids(enriched)
            fits = metadata_fits_without_displacing_passage(
                original_text=chunk.text,
                enriched_text=enriched,
                original_token_count=len(original_ids),
                enriched_token_count=len(enriched_ids),
                max_sequence_tokens=max_sequence_tokens,
            )
            if not fits:
                if len(original_ids) > max_sequence_tokens:
                    reason = "original_passage_at_or_over_model_limit"
                elif len(enriched_ids) > max_sequence_tokens:
                    reason = "complete_section_context_does_not_fit"
                else:
                    reason = "source_text_prefix_not_preserved"
                token_reject_counts[reason] += 1
            else:
                enriched_texts[chunk.chunk_id] = enriched
            representation_records.append(
                {
                    "chunk_id": chunk.chunk_id,
                    "document_id": chunk.document_id,
                    "base_text_sha256": hashlib.sha256(
                        chunk.text.encode("utf-8")
                    ).hexdigest(),
                    "enriched_text_sha256": hashlib.sha256(
                        enriched.encode("utf-8")
                    ).hexdigest(),
                    "metadata_included": fits,
                    "metadata_omission_reason": None if fits else reason,
                    "original_model_tokens": len(original_ids),
                    "enriched_model_tokens": len(enriched_ids),
                    "added_model_tokens": max(0, len(enriched_ids) - len(original_ids)),
                    "section_bindings": [
                        {
                            "section_index": item.section_index,
                            "identity": item.identity,
                            "page_start": item.page_start,
                            "page_end": item.page_end,
                            "matched_source_block_ids": list(
                                item.matched_source_block_ids
                            ),
                            "summary_source_block_ids": list(
                                item.summary_source_block_ids
                            ),
                            "heading_path": list(item.heading_path),
                            "description_sha256": hashlib.sha256(
                                item.description.encode("utf-8")
                            ).hexdigest(),
                        }
                        for item in descriptions
                    ],
                }
            )
        phase_ms["section_binding_and_model_token_preflight"] = (
            time.perf_counter() - start
        ) * 1000
        enriched_chunk_ids = set(enriched_texts)
        section_pair_count = sum(len(value) for value in bindings_by_chunk.values())

        # Load immutable base vectors and derive only the provenance-qualified
        # enriched vectors. All non-enriched child vectors are reused byte-for-byte.
        start = time.perf_counter()
        base_embedding_config_hash = dense_manifest["embedding_config_hash"]
        base_vectors, base_embedding_ids = _load_base_vectors(
            chunks=chunks,
            settings=settings,
            embedding_config_hash_value=base_embedding_config_hash,
        )
        e0_vectors = base_vectors.copy()
        e1_vectors = base_vectors.copy()
        row_for_chunk = {chunk.chunk_id: i for i, chunk in enumerate(chunks)}
        ordered_changed = [
            chunk for chunk in chunks if chunk.chunk_id in enriched_chunk_ids
        ]
        embedding_batches = []
        for batch_start in range(0, len(ordered_changed), embedding.batch_size):
            batch_chunks = ordered_changed[
                batch_start : batch_start + embedding.batch_size
            ]
            texts = [enriched_texts[chunk.chunk_id] for chunk in batch_chunks]
            vectors = embedder.embed_documents(texts)
            if len(vectors) != len(batch_chunks):
                raise RuntimeError(
                    "embedding output count does not match qualified passages"
                )
            embedding_batches.append(len(batch_chunks))
            for chunk, vector in zip(batch_chunks, vectors, strict=True):
                if len(vector) != embedding.dimension:
                    raise RuntimeError(
                        f"embedding dimension mismatch for {chunk.chunk_id}"
                    )
                vector_array = np.asarray(vector, dtype=np.float32)
                if not np.isfinite(vector_array).all():
                    raise RuntimeError(
                        f"non-finite enriched embedding for {chunk.chunk_id}"
                    )
                e1_vectors[row_for_chunk[chunk.chunk_id]] = vector_array
        phase_ms["enriched_embedding_generation"] = (time.perf_counter() - start) * 1000

        e1_embedding_config_hash = embedding_config_hash(
            {
                "base_embedding_config_hash": base_embedding_config_hash,
                "representation_contract": PASSAGE_ENRICHMENT_CONTRACT,
                "profile_id": PROFILE_ID,
                "profile_artifact_sha256": _sha256_file(profile_path),
                "tokenizer_model_id": embedding.model_id,
                "tokenizer_model_revision": embedding.revision,
                "max_sequence_tokens": max_sequence_tokens,
                "suffix_must_fit_whole": True,
            }
        )
        e1_embedding_ids = dict(base_embedding_ids)
        for chunk_id, enriched_text in enriched_texts.items():
            e1_embedding_ids[chunk_id] = embedding_id_from_parts(
                chunk_id,
                embedding_text_digest=embedding_text_hash(enriched_text),
                emb_cfg_hash=e1_embedding_config_hash,
            )

        # Canonical lexical builder, isolated output root. Keep the original
        # 6,768 lexical-eligible passages; the original 31 zero-term children
        # remain ineligible even if their metadata suffix contains terms.
        analyzer = TechnicalLexicalAnalyzer()
        original_index_reader = LocalInvertedIndexBackend(
            settings.paths.lexical_indexes
        )
        original_index_reader.open(BASE_LEXICAL_ID)
        original_lexical_doc_ids = {
            row["chunk_id"] for row in original_index_reader._documents
        }
        if len(original_lexical_doc_ids) != 6768:
            raise ValueError("original lexical eligibility count changed")
        e0_inputs = _lexical_inputs(
            chunks=chunks,
            chunk_artifacts=chunk_artifacts,
            analyzer=analyzer,
            enriched_texts={},
            eligible_chunk_ids=original_lexical_doc_ids,
        )
        e2_inputs = _lexical_inputs(
            chunks=chunks,
            chunk_artifacts=chunk_artifacts,
            analyzer=analyzer,
            enriched_texts=enriched_texts,
            eligible_chunk_ids=original_lexical_doc_ids,
        )

        artifact_root = output_dir / "indexes"
        artifact_root.mkdir(parents=True, exist_ok=False)
        lexical_root = artifact_root / "lexical"
        lexical_root.mkdir()
        dense_root = artifact_root / "dense-qdrant"
        dense_root.mkdir()
        dense_arm_ids = {}
        for arm, vectors, config_hash_value in (
            ("E0", e0_vectors, base_embedding_config_hash),
            ("E1", e1_vectors, e1_embedding_config_hash),
        ):
            identity = {
                "arm": arm,
                "base_snapshot_id": SNAPSHOT_ID,
                "base_dense_index_id": BASE_DENSE_ID,
                "chunk_set_id": CHUNK_SET_ID,
                "profile_id": PROFILE_ID if arm == "E1" else None,
                "profile_artifact_sha256": _sha256_file(profile_path)
                if arm == "E1"
                else None,
                "representation_contract": PASSAGE_ENRICHMENT_CONTRACT
                if arm == "E1"
                else "plain-v1",
                "embedding_config_hash": config_hash_value,
                "embedding_model_id": embedding.model_id,
                "embedding_model_revision": embedding.revision,
                "dimension": embedding.dimension,
                "normalize": embedding.normalize,
                "metric": "cosine",
                "backend_contract": "qdrant-local-v1",
                "indexing_configuration": {
                    "all_children": True,
                    "hnsw_backend_defaults": True,
                    "source_scope_document_count": len(doc_ids),
                },
            }
            identity_digest = _sha256_json(identity)
            index_id = f"ssc_dense_{identity_digest}"
            collection = f"ssc{arm.lower()}_{identity_digest[:16]}"
            dense_arm_ids[arm] = {
                "index_id": index_id,
                "collection": collection,
                "identity": identity,
            }

        dimension = embedding.dimension
        qdrant_backend = QdrantLocalBackend(dense_root)
        dense_builds = {}
        build_started = time.perf_counter()
        for arm, vectors in (("E0", e0_vectors), ("E1", e1_vectors)):
            info = dense_arm_ids[arm]
            embedding_ids = base_embedding_ids if arm == "E0" else e1_embedding_ids
            dense_builds[arm] = _build_qdrant_collection(
                backend=qdrant_backend,
                collection=info["collection"],
                index_id=info["index_id"],
                chunks=chunks,
                vectors=vectors,
                chunk_artifacts=chunk_artifacts,
                embedding_ids=embedding_ids,
                dimension=dimension,
            )
        phase_ms["dense_index_materialization_both_arms"] = (
            time.perf_counter() - build_started
        ) * 1000

        lexical_arm_ids = {}
        lexical_indexes: dict[str, LocalInvertedIndexBackend] = {}
        lexical_metadata: dict[str, Any] = {}
        lexical_build_ms: dict[str, float] = {}
        for arm, inputs in (("E0", e0_inputs), ("E2", e2_inputs)):
            enriched = arm == "E2"
            identity = {
                "arm": arm,
                "base_snapshot_id": SNAPSHOT_ID,
                "base_lexical_index_id": BASE_LEXICAL_ID,
                "chunk_set_id": CHUNK_SET_ID,
                "profile_id": PROFILE_ID if enriched else None,
                "profile_artifact_sha256": _sha256_file(profile_path)
                if enriched
                else None,
                "representation_contract": PASSAGE_ENRICHMENT_CONTRACT
                if enriched
                else "plain-v1",
                "lexical_analyzer_contract": settings.lexical.analyzer.contract_version,
                "bm25_contract": settings.lexical.bm25.contract_version,
                "k1": settings.lexical.bm25.k1,
                "b": settings.lexical.bm25.b,
                "term_composition": "original terms plus bound section heading and description terms",
                "zero_term_eligibility": "preserved from base lexical index",
            }
            identity_digest = _sha256_json(identity)
            index_id = f"ssc_lexical_{identity_digest}"
            config_hash_value = lexical_arm_config_hash(identity)
            lexical_arm_ids[arm] = {
                "index_id": index_id,
                "lexical_config_hash": config_hash_value,
                "identity": identity,
            }
            backend, metadata, build_ms = _build_lexical_index(
                root=lexical_root,
                index_id=index_id,
                lexical_config_hash_value=config_hash_value,
                inputs=inputs,
                extra_metadata={
                    "experimental_arm_identity": identity_digest,
                    "base_lexical_index_id": BASE_LEXICAL_ID,
                    "profile_id": PROFILE_ID if enriched else None,
                    "representation_contract": identity["representation_contract"],
                },
            )
            lexical_indexes[arm] = backend
            lexical_metadata[arm] = metadata
            lexical_build_ms[arm] = build_ms

        # The isolated E0 lexical rebuild must reproduce the immutable original
        # index's statistics and rankings before it is accepted as the baseline.
        original_meta = original_index_reader.metadata()
        e0_meta = lexical_metadata["E0"]
        for field in ("N", "total_tokens", "vocabulary_size", "indexed_child_count"):
            if e0_meta[field] != original_meta[field]:
                raise ValueError(f"isolated lexical baseline mismatch for {field}")
        for query in (ORIGINAL_QUERY, CATALOG_R2_QUERY):
            terms = analyzer.analyze_query_terms(query)
            old_hits = original_index_reader.search(
                terms, top_k=TOP_K, document_ids=doc_ids
            )
            new_hits = lexical_indexes["E0"].search(
                terms, top_k=TOP_K, document_ids=doc_ids
            )
            if [(hit.chunk_id, hit.score) for hit in old_hits] != [
                (hit.chunk_id, hit.score) for hit in new_hits
            ]:
                raise ValueError(
                    f"isolated lexical baseline does not reproduce query: {query}"
                )

        # Rebuild and verify the canonical parent/child context store against the
        # pinned immutable manifest. It supplies original source content only.
        context_store = load_structure_store_for_chunk_manifest(
            settings, f"{CHUNK_SET_ID}.json"
        )
        counter = TiktokenTokenCounter(
            encoding=settings.chunking.tokenizer.encoding,
            artifacts_path=settings.paths.tokenizer_artifacts,
        )
        context_expander = ContextExpander(
            store=context_store,
            counter=counter,
            context=settings.context,
        )
        rrf = ReciprocalRankFusion(rrf_k=settings.fusion.rrf_k)

        # Pre-encode both exact queries once; all four arms consume the same
        # raw-query-v1 embeddings. No query or generation model is invoked beyond
        # this local, pinned embedding adapter.
        query_vectors: dict[str, list[float]] = {}
        query_embedding_ms: dict[str, float] = {}
        for label, query in (
            ("original", ORIGINAL_QUERY),
            ("catalog_r2_rewrite", CATALOG_R2_QUERY),
        ):
            query_started = time.perf_counter()
            query_vectors[label] = embedder.embed_query(query)
            query_embedding_ms[label] = (time.perf_counter() - query_started) * 1000

        query_records: dict[str, dict[str, Any]] = {}
        retrieval_phase_start = time.perf_counter()
        exact_interest_ids = set(target_siblings)
        # Each arm's dense vectors and lexical backend are fixed by E0-E3.
        arm_backends = {
            "E0": ("E0", "E0", e0_vectors),
            "E1": ("E1", "E0", e1_vectors),
            "E2": ("E0", "E2", e0_vectors),
            "E3": ("E1", "E2", e1_vectors),
        }
        query_tasks = (
            ("original", ORIGINAL_QUERY),
            ("catalog_r2_rewrite", CATALOG_R2_QUERY),
        )
        for arm, (dense_arm, lexical_arm, vectors) in arm_backends.items():
            for query_label, query in query_tasks:
                dense_info = dense_arm_ids[dense_arm]
                dense_vector = query_vectors[query_label]
                exact_dense = _rank_dense_exact(
                    vectors=vectors,
                    query_vector=dense_vector,
                    chunks=chunks,
                    ids_of_interest=exact_interest_ids,
                )
                all_lexical = _rank_lexical_full(
                    backend=lexical_indexes[lexical_arm],
                    analyzer=analyzer,
                    query=query,
                    document_ids=doc_ids,
                    top_k=lexical_metadata[lexical_arm]["N"],
                    ids_of_interest=exact_interest_ids,
                )

                first_dense_start = time.perf_counter()
                dense_hits = qdrant_backend.search(
                    dense_info["collection"],
                    query_vector=dense_vector,
                    top_k=TOP_K,
                    document_ids=doc_ids,
                )
                first_dense_ms = (time.perf_counter() - first_dense_start) * 1000
                warm_dense_start = time.perf_counter()
                warm_dense = qdrant_backend.search(
                    dense_info["collection"],
                    query_vector=dense_vector,
                    top_k=TOP_K,
                    document_ids=doc_ids,
                )
                warm_dense_ms = (time.perf_counter() - warm_dense_start) * 1000
                if [hit.payload["chunk_id"] for hit in dense_hits] != [
                    hit.payload["chunk_id"] for hit in warm_dense
                ]:
                    raise RuntimeError(
                        f"dense first/warm candidate mismatch for {arm}/{query_label}"
                    )

                query_terms = analyzer.analyze_query_terms(query)
                first_lexical_start = time.perf_counter()
                lexical_hits = lexical_indexes[lexical_arm].search(
                    query_terms, top_k=TOP_K, document_ids=doc_ids
                )
                first_lexical_ms = (time.perf_counter() - first_lexical_start) * 1000
                warm_lexical_start = time.perf_counter()
                warm_lexical = lexical_indexes[lexical_arm].search(
                    query_terms, top_k=TOP_K, document_ids=doc_ids
                )
                warm_lexical_ms = (time.perf_counter() - warm_lexical_start) * 1000
                if [hit.chunk_id for hit in lexical_hits] != [
                    hit.chunk_id for hit in warm_lexical
                ]:
                    raise RuntimeError(
                        f"lexical first/warm candidate mismatch for {arm}/{query_label}"
                    )

                dense_branch, lexical_branch = _branch_hits(dense_hits, lexical_hits)
                fused = rrf.fuse(dense=dense_branch, lexical=lexical_branch)
                fused_candidates = _to_hybrid_candidates(
                    fused_hits=fused,
                    chunks_by_id=chunks_by_id,
                    chunk_artifacts=chunk_artifacts,
                )
                candidates = fused_candidates[:TOP_K]
                key = f"{arm}:{query_label}"
                query_records[key] = {
                    "arm": arm,
                    "dense_arm": dense_arm,
                    "lexical_arm": lexical_arm,
                    "query_label": query_label,
                    "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
                    "query_text_contract": "raw-query-v1",
                    "query_embedding_ms_shared": query_embedding_ms[query_label],
                    "branch_retrieval_latency_ms": {
                        "dense_first": first_dense_ms,
                        "dense_warm_repeat": warm_dense_ms,
                        "lexical_first": first_lexical_ms,
                        "lexical_warm_repeat": warm_lexical_ms,
                    },
                    "dense_exact_ranked_target_and_siblings": exact_dense,
                    "lexical_exact_ranked_target_and_siblings": all_lexical,
                    "dense_top30": [
                        {
                            "chunk_id": hit.payload["chunk_id"],
                            "rank": rank,
                            "score": hit.score,
                        }
                        for rank, hit in enumerate(dense_hits, start=1)
                    ],
                    "lexical_top30": [
                        {"chunk_id": hit.chunk_id, "rank": rank, "score": hit.score}
                        for rank, hit in enumerate(lexical_hits, start=1)
                    ],
                    "rrf_top30": [
                        _candidate_record(candidate, rank)
                        for rank, candidate in enumerate(candidates, start=1)
                    ],
                    "rrf_exact_target_and_siblings": {
                        candidate.chunk_id: {
                            "rank_in_branch_union": rank,
                            "score": candidate.fusion.rrf_score,
                            "dense_rank": candidate.fusion.dense_rank,
                            "lexical_rank": candidate.fusion.lexical_rank,
                        }
                        for rank, candidate in enumerate(fused_candidates, start=1)
                        if candidate.chunk_id in exact_interest_ids
                    },
                    "rrf_union_count_before_top30": len(fused),
                    "target_in_dense_top30": TARGET_CHUNK_ID
                    in {hit.payload["chunk_id"] for hit in dense_hits},
                    "target_in_lexical_top30": TARGET_CHUNK_ID
                    in {hit.chunk_id for hit in lexical_hits},
                    "target_in_rrf_top30": TARGET_CHUNK_ID
                    in {candidate.chunk_id for candidate in candidates},
                    "candidates_internal": candidates,
                }

        # Canonical R2 interleaving uses each arm's independently fused top-30
        # list, preserving original/rewrite rank order and exact-chunk dedup.
        r2_candidates: dict[str, list[HybridCandidate]] = {}
        r2_pool_records: dict[str, Any] = {}
        for arm in arm_backends:
            original_candidates = query_records[f"{arm}:original"][
                "candidates_internal"
            ]
            rewrite_candidates = query_records[f"{arm}:catalog_r2_rewrite"][
                "candidates_internal"
            ]
            merged = merge_recovery_pools(
                tuple(original_candidates),
                rewrite_candidates,
                RERANK_INPUT_K,
            )
            original_ids = {candidate.chunk_id for candidate in original_candidates}
            rewrite_ids = {candidate.chunk_id for candidate in rewrite_candidates}
            merged_ids = {candidate.chunk_id for candidate in merged}
            r2_candidates[arm] = merged
            r2_pool_records[arm] = {
                "original_top30_count": len(original_ids),
                "rewrite_top30_count": len(rewrite_ids),
                "shared_candidates": len(original_ids & rewrite_ids),
                "rewrite_only_available": len(rewrite_ids - original_ids),
                "original_only_available": len(original_ids - rewrite_ids),
                "interleaved_input_count": len(merged),
                "selected_rewrite_only": len(merged_ids & (rewrite_ids - original_ids)),
                "selected_original_only": len(
                    merged_ids & (original_ids - rewrite_ids)
                ),
                "available_union_displaced": len(
                    (original_ids | rewrite_ids) - merged_ids
                ),
                "available_union_displaced_chunk_ids": sorted(
                    (original_ids | rewrite_ids) - merged_ids
                ),
                "selected_rewrite_only_chunk_ids": [
                    candidate.chunk_id
                    for candidate in merged
                    if candidate.chunk_id in rewrite_ids - original_ids
                ],
                "target_interleaved_position": next(
                    (
                        i
                        for i, candidate in enumerate(merged, 1)
                        if candidate.chunk_id == TARGET_CHUNK_ID
                    ),
                    None,
                ),
                "input_chunk_ids": [candidate.chunk_id for candidate in merged],
            }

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
        input_builder = PlainPairInputBuilder()
        candidate_sets: list[tuple[str, str, list[HybridCandidate]]] = []
        for arm in arm_backends:
            candidate_sets.append(
                (
                    f"{arm}:original",
                    ORIGINAL_QUERY,
                    query_records[f"{arm}:original"]["candidates_internal"],
                )
            )
            candidate_sets.append(
                (
                    f"{arm}:catalog_r2_rewrite",
                    CATALOG_R2_QUERY,
                    query_records[f"{arm}:catalog_r2_rewrite"]["candidates_internal"],
                )
            )
            candidate_sets.append(
                (f"{arm}:R2_interleaved", CATALOG_R2_QUERY, r2_candidates[arm])
            )

        # Cold model load and first scoring are retained as separate observations.
        cold_label, cold_query, cold_candidates = candidate_sets[0]
        cold_pairs = input_builder.build(
            query=cold_query,
            candidates=cold_candidates[:RERANK_INPUT_K],
        )
        cold_score_start = time.perf_counter()
        cold_scores = reranker.score_pairs(cold_pairs)
        cold_rerank_ms = (time.perf_counter() - cold_score_start) * 1000
        warm_score_start = time.perf_counter()
        warm_repeat_scores = reranker.score_pairs(cold_pairs)
        warm_repeat_ms = (time.perf_counter() - warm_score_start) * 1000
        score_diff = max(
            (
                abs(first - second)
                for first, second in zip(cold_scores, warm_repeat_scores, strict=True)
            ),
            default=0.0,
        )
        if score_diff > 1e-4:
            raise RuntimeError(
                "cold and warm reranker scores differ beyond numeric tolerance"
            )

        reranker_tokenizer, _ = reranker._load()
        candidate_lengths: dict[str, list[int]] = {}
        for label, query, candidates in candidate_sets:
            pairs = input_builder.build(
                query=query, candidates=candidates[:RERANK_INPUT_K]
            )
            encoded = reranker_tokenizer(
                text=[pair.query_text for pair in pairs],
                text_pair=[pair.passage_text for pair in pairs],
                truncation="only_second",
                max_length=reranker.max_length,
                padding=False,
                return_attention_mask=False,
            )["input_ids"]
            candidate_lengths[label] = [len(ids) for ids in encoded]

        # Canonical context store and counter are snapshot-bound. Only original
        # chunk evidence is assembled; enrichment metadata is not exposed as a
        # source citation or answer evidence.
        retrieval_results: dict[str, Any] = {
            cold_label: _score_to_observation(
                label=cold_label,
                query=cold_query,
                candidates=cold_candidates[:RERANK_INPUT_K],
                scores=cold_scores,
                rerank_latency_ms=cold_rerank_ms,
                context_expander=context_expander,
                target_siblings=target_siblings,
            )
        }
        for label, query, candidates in candidate_sets[1:]:
            observation, _scores = _rerank_and_assemble(
                label=label,
                query=query,
                candidates=candidates,
                reranker=reranker,
                input_builder=input_builder,
                context_expander=context_expander,
                target_siblings=target_siblings,
            )
            retrieval_results[label] = observation

        for key, value in query_records.items():
            value.pop("candidates_internal", None)
        phase_ms["paired_retrieval_reranking_and_assembly"] = (
            time.perf_counter() - retrieval_phase_start
        ) * 1000
        qdrant_backend.close()
        original_index_reader.close()
        for backend in lexical_indexes.values():
            backend.close()
        sampler.stop()

        # Matrix arms and source artifacts are sealed separately from observations.
        for key, record in query_records.items():
            record["dense_arm_identity"] = dense_arm_ids[record["dense_arm"]]
            record["lexical_arm_identity"] = lexical_arm_ids[record["lexical_arm"]]
        arm_results: dict[str, Any] = {}
        for arm in arm_backends:
            original_label = f"{arm}:original"
            rewrite_label = f"{arm}:catalog_r2_rewrite"
            r2_label = f"{arm}:R2_interleaved"
            original_result = dict(query_records[original_label])
            original_result.update(retrieval_results[original_label])
            rewrite_result = dict(query_records[rewrite_label])
            rewrite_result.update(retrieval_results[rewrite_label])
            arm_results[arm] = {
                "original": original_result,
                "catalog_r2_rewrite": rewrite_result,
                "interleaving": r2_pool_records[arm],
                "r2_interleaved": retrieval_results[r2_label],
            }

        manifest = {
            "schema_version": "ssc-enriched-passage-index-experiment-v1",
            "experiment_id": "ssc-enriched-passage-index-"
            + _sha256_json(
                {
                    "snapshot_id": SNAPSHOT_ID,
                    "base_dense_index_id": BASE_DENSE_ID,
                    "base_lexical_index_id": BASE_LEXICAL_ID,
                    "profile_id": PROFILE_ID,
                    "profile_sha256": _sha256_file(profile_path),
                    "representation_contract": PASSAGE_ENRICHMENT_CONTRACT,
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
                "selected_document_count": len(doc_ids),
                "selected_document_ids_sha256": _sha256_json(sorted(doc_ids)),
                "selected_source_inventory_matches_snapshot_catalog_chunk_set": True,
            },
            "runtime_settings": {
                "source_path": str(settings_path),
                "source_sha256": runtime_settings_sha256,
                "in_memory_ignored_later_prototype_fields": ignored_settings,
                "validated_branch_compatible_contract": "AppSettings at experiment source revision",
            },
            "base_indexes": {
                "dense_index_id": BASE_DENSE_ID,
                "dense_manifest_sha256": _sha256_file(
                    data_root / "index-manifests" / f"{BASE_DENSE_ID}.json"
                ),
                "lexical_index_id": BASE_LEXICAL_ID,
                "lexical_manifest_sha256": _sha256_file(
                    data_root / "lexical-indexes" / BASE_LEXICAL_ID / "metadata.json"
                ),
                "dense_children": len(chunks),
                "lexical_eligible_children": len(original_lexical_doc_ids),
                "lexical_zero_term_excluded_children": len(chunks)
                - len(original_lexical_doc_ids),
            },
            "semantic_profile": {
                "profile_id": PROFILE_ID,
                "profile_sha256": _sha256_file(profile_path),
                "catalog_id": catalog.get("catalog_id"),
                "profile_status": profile.get("coverage", {}).get("status"),
                "profile_coverage": profile.get("coverage"),
                "indexing_fields": ["section heading path", "section description"],
                "excluded_fields": [
                    "document-level keywords",
                    "document-level concepts",
                    "acronyms",
                    "mnemonics",
                    "technical identifiers",
                    "entities",
                    "TOC/index metadata",
                ],
                "unverified_profile_content_notice": (
                    "Descriptions are model-generated, source-block-bound, and not human verified."
                ),
            },
            "representation_contract": {
                "id": PASSAGE_ENRICHMENT_CONTRACT,
                "dense_text_rule": (
                    "exact original child text followed by the complete section "
                    "suffix; omit the suffix unless the full rendered input, "
                    "including special tokens, fits the model sequence limit"
                ),
                "source_text_prefix_preserved": True,
                "token_ids_at_suffix_boundary_preserved": "not required or asserted",
                "lexical_text_rule": "canonical technical-v1 analysis over original child text plus the same accepted suffix",
                "source_provenance_rule": "exact document and section path, intersecting page spans, child-to-summary source-block overlap, and summary-source subset of section source blocks",
                "original_chunk_text_and_citation_identity_changed": False,
                "reranker_uses_original_chunk_text": True,
                "embedding_model_id": embedding.model_id,
                "embedding_model_revision": embedding.revision,
                "embedding_adapter_contract": embedding.adapter_contract,
                "embedding_dimension": embedding.dimension,
                "embedding_normalized": embedding.normalize,
                "embedding_device": "cpu",
                "query_contract": "raw-query-v1",
                "max_sequence_tokens": max_sequence_tokens,
            },
            "representation_coverage": {
                "section_description_section_count": len(
                    {
                        item.section_index
                        for values in bindings_by_chunk.values()
                        for item in values
                    }
                ),
                "provenance_bound_chunk_count": len(bindings_by_chunk),
                "provenance_bound_section_chunk_pairs": section_pair_count,
                "token_safe_enriched_chunk_count": len(enriched_texts),
                "token_safety_omission_counts": dict(token_reject_counts),
                "unchanged_children_count": len(chunks) - len(enriched_texts),
                "all_children_retained_dense": len(chunks),
                "all_base_eligible_children_retained_lexical": len(e0_inputs),
                "target_chunk_token_safe_enrichment": TARGET_CHUNK_ID
                in enriched_chunk_ids,
            },
            "index_identities": {
                "dense": dense_arm_ids,
                "lexical": lexical_arm_ids,
                "arms": {
                    "E0": {"dense": "E0", "lexical": "E0"},
                    "E1": {"dense": "E1", "lexical": "E0"},
                    "E2": {"dense": "E0", "lexical": "E2"},
                    "E3": {"dense": "E1", "lexical": "E2"},
                },
            },
            "lexical_scoring_semantics": {
                "analyzer": settings.lexical.analyzer.contract_version,
                "bm25": settings.lexical.bm25.contract_version,
                "k1": settings.lexical.bm25.k1,
                "b": settings.lexical.bm25.b,
                "term_frequency": "tokens from appended metadata enter the same per-child term Counter; repeated term occurrences increase that child's tf",
                "document_frequency": "a metadata-only term increases df once for every eligible child containing it, including repeated sibling descriptions",
                "length_normalization": "metadata tokens increase affected child lengths and the corpus avgdl; N and base zero-term eligibility remain fixed",
            },
            "retrieval_contract": {
                "dense_top_k": TOP_K,
                "lexical_top_k": TOP_K,
                "rrf_k": settings.fusion.rrf_k,
                "rrf_output_top_k": TOP_K,
                "reranker_model_id": reranker_settings.model.model_id,
                "reranker_model_revision": reranker_settings.model.revision,
                "reranker_adapter_contract": reranker_settings.model.adapter_contract,
                "reranker_device": "cpu",
                "reranker_sequence_contract": reranker_settings.sequence_contract,
                "reranker_max_length": reranker_settings.max_length,
                "reranker_batching_strategy": reranker.batching_strategy,
                "reranker_configured_batch_size": reranker.batch_size,
                "reranker_effective_batch_size": 8
                if reranker.batching_strategy == "length_sorted_8"
                else reranker.batch_size,
                "reranker_input_k": RERANK_INPUT_K,
                "reranker_output_k": RERANK_OUTPUT_K,
                "context_anchor_k": ANCHOR_K,
                "context_strategy": settings.context.strategy,
                "context_budget_tokens": settings.context.max_context_tokens,
                "r2_interleaving_contract": "canonical merge_recovery_pools: alternate original then rewrite by rank, deduplicate exact chunk IDs, stop at 30",
                "candidate_text_for_reranking_and_assembly": "immutable original passage text",
                "generation_invoked": False,
            },
            "queries": {
                "original": ORIGINAL_QUERY,
                "catalog_r2_rewrite": CATALOG_R2_QUERY,
            },
            "build_measurements": {
                "phase_latency_ms": phase_ms,
                "query_embedding_latency_ms_shared": query_embedding_ms,
                "dense_qdrant_materialization": dense_builds,
                "lexical_build_latency_ms": lexical_build_ms,
                "lexical_build_statistics": {
                    arm: {
                        key: metadata.get(key)
                        for key in (
                            "N",
                            "avgdl",
                            "total_tokens",
                            "vocabulary_size",
                            "indexed_child_count",
                        )
                    }
                    for arm, metadata in lexical_metadata.items()
                },
                "storage_bytes": {
                    "dense_qdrant_experiment": _directory_size(dense_root),
                    "lexical_indexes_experiment": _directory_size(lexical_root),
                    "experiment_total": _directory_size(output_dir),
                },
                "resource_samples": sampler.samples,
                "process_peak_rss_bytes": int(
                    resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
                ),
                "reranker_cold_first_call_ms": cold_rerank_ms,
                "reranker_warm_repeat_same_candidates_ms": warm_repeat_ms,
                "reranker_cold_warm_max_score_abs_diff": score_diff,
                "reranker_pair_input_lengths": {
                    label: {
                        "count": len(lengths),
                        "min": min(lengths, default=0),
                        "median": float(np.median(lengths)) if lengths else 0,
                        "max": max(lengths, default=0),
                        "truncated_at_1024": sum(
                            length >= reranker.max_length for length in lengths
                        ),
                    }
                    for label, lengths in candidate_lengths.items()
                },
            },
            "retrieval_results": arm_results,
            "historical_diagnostic_references": historical_references(),
            "limitations": [
                "One retained development query pair; not an independent scientific qualification population.",
                "No generative inference was performed, so no grounded answer quality or citation validation is claimed.",
                "Only source-bound section headings and descriptions were indexed; other semantic fields were excluded.",
                "The partial semantic profile is model-generated and not independently human verified.",
                "The original indexes and production retrieval configuration were not modified.",
            ],
        }
        report_path = output_dir / "experiment-observations.json"
        report_path.write_bytes(_canonical_json(manifest) + b"\n")
        rep_path = output_dir / "enrichment-representation-manifest.json"
        rep_manifest = {
            "schema_version": "ssc-enriched-passage-representation-manifest-v1",
            "experiment_id": manifest["experiment_id"],
            "representation_contract": PASSAGE_ENRICHMENT_CONTRACT,
            "profile_id": PROFILE_ID,
            "profile_sha256": _sha256_file(profile_path),
            "chunk_set_id": CHUNK_SET_ID,
            "passage_records": representation_records,
            "record_count": len(representation_records),
            "token_safe_enriched_count": len(enriched_texts),
            "token_safety_omission_counts": dict(token_reject_counts),
        }
        rep_path.write_bytes(_canonical_json(rep_manifest) + b"\n")
        report = _render_report(manifest, report_path, rep_path)
        (output_dir / "REPORT.md").write_text(report, encoding="utf-8")
        return {
            "output_dir": str(output_dir),
            "experiment_id": manifest["experiment_id"],
            "observations_sha256": _sha256_file(report_path),
            "representation_manifest_sha256": _sha256_file(rep_path),
            "report_sha256": _sha256_file(output_dir / "REPORT.md"),
            "target_result": summarize_target_results(manifest),
            "phase_latency_ms": phase_ms,
            "resource_samples": len(sampler.samples),
        }
    finally:
        sampler.stop()


def lexical_arm_config_hash(identity: Mapping[str, Any]) -> str:
    """Hash an experimental lexical configuration without touching the base."""
    payload = {"experimental_lexical_index_v1": dict(identity)}
    digest = hashlib.sha256(_canonical_json(payload)).hexdigest()
    return f"lexcfg_{digest}"


def _score_to_observation(
    *,
    label,
    query,
    candidates,
    scores,
    rerank_latency_ms,
    context_expander,
    target_siblings,
):
    ordered = sorted(
        zip(candidates, scores, strict=True),
        key=lambda pair: (-float(pair[1]), pair[0].chunk_id),
    )
    selected = ordered[:RERANK_OUTPUT_K]
    anchors = [
        Anchor(candidate.chunk_id, rank)
        for rank, (candidate, _) in enumerate(selected[:ANCHOR_K], 1)
    ]
    expanded = context_expander.expand(anchors)
    evidence_records = [
        {
            "evidence_unit_id": unit.evidence_unit_id,
            "source_chunk_id": unit.source_chunk_id,
            "kind": unit.kind,
            "document_id": unit.document_id,
            "page_start": unit.page_start,
            "page_end": unit.page_end,
            "clipped": unit.clipped,
            "token_count": unit.token_count,
            "text_sha256": hashlib.sha256(unit.text.encode("utf-8")).hexdigest(),
            "primary_anchor_chunk_id": unit.primary_anchor_chunk_id,
            "contributing_anchor_chunk_ids": unit.contributing_anchor_chunk_ids,
        }
        for unit in expanded.evidence_units
    ]
    return {
        "label": label,
        "query_sha256": hashlib.sha256(query.encode("utf-8")).hexdigest(),
        "input_candidate_count": len(candidates),
        "input_candidates": [
            _candidate_record(candidate, rank)
            for rank, candidate in enumerate(candidates, 1)
        ],
        "rerank_latency_ms": rerank_latency_ms,
        "reranked_top10": [
            {
                **_candidate_record(candidate, rank),
                "reranker_score": float(score),
                "hybrid_rank": candidate.rank,
            }
            for rank, (candidate, score) in enumerate(selected, start=1)
        ],
        "anchor_top5": [candidate.chunk_id for candidate, _ in selected[:ANCHOR_K]],
        "assembly": {
            "evidence_units": evidence_records,
            "context_token_count": expanded.context_token_count,
            "diagnostics": expanded.diagnostics.model_dump(mode="json")
            if expanded.diagnostics
            else None,
            "target_present": any(
                TARGET_CHUNK_ID == unit["source_chunk_id"]
                or TARGET_CHUNK_ID in unit["contributing_anchor_chunk_ids"]
                for unit in evidence_records
            ),
            "target_or_sibling_present": any(
                unit["source_chunk_id"] in target_siblings
                or set(unit["contributing_anchor_chunk_ids"]) & target_siblings
                for unit in evidence_records
            ),
        },
    }


def historical_references() -> dict[str, Any]:
    """Record prior diagnostic references without re-executing their queries."""
    return {
        "generic_rewrite": {
            "query": (
                "magnetic resonance imaging (MRI) noise artifacts in saline solution fluid, "
                "sources of signal interference and noise in saline-based MR acquisitions, "
                "saline conductivity effects on MR signal-to-noise ratio (SNR), phantom "
                "imaging noise in saline-filled samples"
            ),
            "recorded_target_dense_rank": 183,
            "recorded_target_lexical_rank": 44,
            "recorded_top30_admission": False,
            "source": "/home/user/.local/share/seneca/diagnostics/conditional-recovery-mrex-20261210T174137Z/crevalobs_cef6d9082fee40db9fed4713c75e7ef3.json",
        },
        "instruction_aware_query_representation": {
            "literal_query": ORIGINAL_QUERY,
            "query_text_contract": "model-query-prompt-v1",
            "recorded_target_dense_rank": 74,
            "recorded_target_dense_cosine": 0.422577,
            "lexical_contract_unchanged": True,
            "recorded_target_lexical_rank": 141,
            "recorded_top30_admission": False,
            "source": "/home/user/.local/share/seneca/diagnostics/qwen4-well-logging-20261209/retrieval/branch-probes.json",
        },
    }


def summarize_target_results(manifest: Mapping[str, Any]) -> dict[str, Any]:
    results = {}
    for arm, data in manifest["retrieval_results"].items():
        for query_label in ("original", "catalog_r2_rewrite"):
            record = data[query_label]
            results[f"{arm}:{query_label}"] = {
                "dense_exact": record["dense_exact_ranked_target_and_siblings"].get(
                    TARGET_CHUNK_ID
                ),
                "lexical_exact": record["lexical_exact_ranked_target_and_siblings"].get(
                    TARGET_CHUNK_ID
                ),
                "dense_top30": record["target_in_dense_top30"],
                "lexical_top30": record["target_in_lexical_top30"],
                "rrf_top30": record["target_in_rrf_top30"],
                "bge_rank": next(
                    (
                        item["rank"]
                        for item in record["reranked_top10"]
                        if item["chunk_id"] == TARGET_CHUNK_ID
                    ),
                    None,
                ),
                "assembled": record["assembly"]["target_present"],
            }
        r2 = data["r2_interleaved"]
        results[f"{arm}:R2_interleaved"] = {
            "interleaved_position": data["interleaving"]["target_interleaved_position"],
            "bge_rank": next(
                (
                    item["rank"]
                    for item in r2["reranked_top10"]
                    if item["chunk_id"] == TARGET_CHUNK_ID
                ),
                None,
            ),
            "assembled": r2["assembly"]["target_present"],
        }
    return results


def _render_report(manifest, observations_path: Path, representation_path: Path) -> str:
    bindings = manifest["representation_coverage"]
    rows = [
        "# SSC enriched-passage index experiment",
        "",
        f"Experiment: `{manifest['experiment_id']}`",
        f"Snapshot: `{SNAPSHOT_ID}` (workspace revision 10; 20 selected sources)",
        f"Base chunk set: `{CHUNK_SET_ID}` (6,799 child passages)",
        "",
        "## Representation coverage",
        "",
        (
            f"- Provenance-bound: {bindings['provenance_bound_chunk_count']} passages, "
            f"{bindings['provenance_bound_section_chunk_pairs']} passage-section pairs."
        ),
        f"- Token-safe enriched: {bindings['token_safe_enriched_chunk_count']} passages.",
        (
            "- Original child text, IDs and citation locators retained: "
            f"{manifest['representation_contract']['original_chunk_text_and_citation_identity_changed'] is False}."
        ),
        (
            "- Only heading paths and section descriptions were added. Metadata was appended after "
            "the passage and omitted as a whole if it did not fit the pinned embedding tokenizer."
        ),
        "",
        "## Paired retrieval matrix",
        "",
        (
            "The target and same-parent sibling ranks below are exact-scored over all stored vectors / "
            "lexical entries. Candidate admission, RRF, BGE and assembly use the canonical top-30 "
            "branches and top-30 reranker pool."
        ),
        "",
        "| Arm | Query | Target dense exact rank / score | Target lexical rank / score | Dense top 30 | Lexical top 30 | RRF top 30 | BGE top 10 | Context |",
        "|---|---|---:|---:|:---:|:---:|:---:|---:|:---:|",
    ]
    for arm in ("E0", "E1", "E2", "E3"):
        for label, short in (
            ("original", "Original"),
            ("catalog_r2_rewrite", "Catalog rewrite"),
        ):
            record = manifest["retrieval_results"][arm][label]
            d = record["dense_exact_ranked_target_and_siblings"].get(TARGET_CHUNK_ID)
            l = record["lexical_exact_ranked_target_and_siblings"].get(TARGET_CHUNK_ID)
            bge = next(
                (
                    item["rank"]
                    for item in record["reranked_top10"]
                    if item["chunk_id"] == TARGET_CHUNK_ID
                ),
                None,
            )
            rows.append(
                f"| {arm} | {short} | "
                f"{_fmt_rank_score(d)} | {_fmt_rank_score(l)} | "
                f"{_yesno(record['target_in_dense_top30'])} | "
                f"{_yesno(record['target_in_lexical_top30'])} | "
                f"{_yesno(record['target_in_rrf_top30'])} | "
                f"{bge if bge is not None else '—'} | {_yesno(record['assembly']['target_present'])} |"
            )
        r2 = manifest["retrieval_results"][arm]["r2_interleaved"]
        rp = manifest["retrieval_results"][arm]["interleaving"][
            "target_interleaved_position"
        ]
        bge = next(
            (
                item["rank"]
                for item in r2["reranked_top10"]
                if item["chunk_id"] == TARGET_CHUNK_ID
            ),
            None,
        )
        rows.append(
            f"| {arm} | R2 interleaved | — | — | — | — | "
            f"{_yesno(rp is not None)} | {bge if bge is not None else '—'} | "
            f"{_yesno(r2['assembly']['target_present'])} |"
        )
    rows.extend(
        [
            "",
            "R2 interleaving displacements by arm:",
            "",
        ]
    )
    for arm in ("E0", "E1", "E2", "E3"):
        values = manifest["retrieval_results"][arm]["interleaving"]
        rows.append(
            f"- {arm}: {values['shared_candidates']} shared; "
            f"{values['rewrite_only_available']} rewrite-only; "
            f"{values['selected_rewrite_only']} rewrite-only selected; "
            f"{values['available_union_displaced']} of the 60-list union displaced."
        )
    rows.extend(
        [
            "",
            "## Costs and lexical scoring",
            "",
            f"- Dense Qdrant storage: {manifest['build_measurements']['storage_bytes']['dense_qdrant_experiment']:,} bytes.",
            f"- Lexical index storage: {manifest['build_measurements']['storage_bytes']['lexical_indexes_experiment']:,} bytes.",
            (
                f"- Reranker cold first call: {manifest['build_measurements']['reranker_cold_first_call_ms']:.1f} ms; "
                f"same-pairs warm repeat: {manifest['build_measurements']['reranker_warm_repeat_same_candidates_ms']:.1f} ms."
            ),
            (
                "- Enriched lexical tokens share the existing BM25 term field: metadata repetitions affect tf, "
                "metadata-only terms affect df across sibling chunks, and appended token counts affect child "
                "lengths and corpus average length. N and original zero-term exclusions remain fixed."
            ),
            "- CPU retrieval/reranking only. No generative inference was run.",
            "",
            "## Historical diagnostic references",
            "",
            (
                "The prior generic recovery rewrite ranked the target dense 183 and lexical 44; neither "
                "entered its top-30 branch. The historical model-query-prompt-v1 representation ranked "
                "the original question's dense target 74 (cosine 0.422577); lexical remained rank 141. "
                "Both remain outside the top-30 admission boundary."
            ),
            "",
            "## Artifacts",
            "",
            f"- Full machine-readable observations: `{observations_path}`",
            f"- Provenance-bound passage representation manifest: `{representation_path}`",
            "- Passage text is not copied into the observation report.",
            "",
            "This is a one-case development regression, not an independent qualification or production recommendation.",
        ]
    )
    return "\n".join(rows) + "\n"


def _fmt_rank_score(value: Mapping[str, Any] | None) -> str:
    if value is None:
        return "—"
    return f"{value['rank']} / {value['score']:.6f}"


def _yesno(value: bool) -> str:
    return "yes" if value else "no"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runtime-settings",
        default=(
            "/home/user/.local/share/seneca/diagnostics/"
            "ssc-enrichment-contract-v3-20261212T070832Z/runtime-settings.json"
        ),
    )
    parser.add_argument("--output-dir", default=None)
    args = parser.parse_args()
    result = _main(args)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

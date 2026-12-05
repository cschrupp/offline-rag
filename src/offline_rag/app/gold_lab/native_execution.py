"""Offline native context-arm execution using the product snapshot runtime."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from time import perf_counter

from offline_rag.app.gold_lab.experiment import WorkspaceExperiment
from offline_rag.app.gold_lab.experiment_scoring import RecordedRanking
from offline_rag.app.query_runtime import SnapshotQueryRuntimeHandle
from offline_rag.context.assemble import (
    ContextExpansionFailed,
    HybridRerankContextError,
)
from offline_rag.dense.config_hash import build_dense_retrieval_config_hash


def native_arm_fingerprint(handle: SnapshotQueryRuntimeHandle) -> str:
    """Identify the configured representation, reranking and context execution."""
    binding = handle.binding
    settings = handle.settings
    identity = {
        "contract": "gold-lab-native-context-arm-v1",
        "query": build_dense_retrieval_config_hash(settings),
        "embedding": binding.embedding_config_hash,
        "lexical": binding.lexical_config_hash,
        "fusion": binding.fusion_config_hash,
        "reranker": binding.reranker_config_hash,
        "context": binding.context_config_hash,
        "anchor_k": settings.context.anchor_k,
        "batching_strategy": settings.reranker.batching_strategy,
    }
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def execute_native_context_arms(
    experiment: WorkspaceExperiment,
    runtimes: Mapping[str, SnapshotQueryRuntimeHandle],
) -> WorkspaceExperiment:
    """Fill missing native context-arm rankings for an explicitly authorized caller.

    The caller owns the prepared snapshot handles. Admission still validates the
    returned package through the ordinary workspace campaign boundary.
    """
    arms = {arm.arm_id: arm for arm in experiment.arms}
    docs = frozenset(experiment.document_ids)
    for arm_id, handle in runtimes.items():
        settings = handle.settings
        arm = arms[arm_id]
        binding = handle.binding
        if (
            arm.method != "hybrid-rerank"
            or arm.requested_depth != settings.context.anchor_k
            or arm.configuration_sha256 != native_arm_fingerprint(handle)
            or not docs <= binding.source_name_by_document_id().keys()
            or (
                binding.snapshot_id,
                binding.corpus_id,
                binding.chunk_set_id,
                binding.dense_index_id,
                binding.lexical_index_id,
            )
            != (
                experiment.snapshot_id,
                experiment.corpus_id,
                experiment.chunk_set_id,
                experiment.dense_index_id,
                experiment.lexical_index_id,
            )
        ):
            raise ValueError("native execution binding or configuration mismatch")
        experiment.verify_index_manifests(settings)

    queries = []
    for query in experiment.queries:
        rankings = dict(query.rankings)
        for arm_id, handle in runtimes.items():
            if rankings[arm_id].state != "missing":
                continue
            if query.source_record_sha256 is not None:
                raise ValueError(
                    "cannot execute a query with pinned saved observations"
                )
            started = perf_counter()
            try:
                result = handle.assemble_scoped_context(
                    query.literal_query, document_ids=docs
                )
            except ContextExpansionFailed as exc:
                upstream = exc.ranking
                if (
                    upstream.query != query.literal_query
                    or upstream.dense_index_id != experiment.dense_index_id
                    or upstream.lexical_index_id != experiment.lexical_index_id
                    or upstream.metadata.get("chunk_set_id") != experiment.chunk_set_id
                    or upstream.metadata.get("corpus_id") != experiment.corpus_id
                ):
                    raise ValueError(
                        "native partial observation escaped its frozen binding"
                    ) from exc
                rankings[arm_id] = RecordedRanking(
                    state="completed",
                    requested_depth=arms[arm_id].requested_depth,
                    failure_stage="assembly",
                    assembly_state="failed",
                    chunk_ids=tuple(hit.chunk_id for hit in upstream.candidates),
                    scores=tuple(hit.score for hit in upstream.candidates),
                    component_ms={"hybrid_rerank": exc.ranking_ms},
                    cost_ms=(perf_counter() - started) * 1000,
                    cost_provenance="measured",
                    cost_basis="native assembler invocation through failure",
                )
                continue
            except HybridRerankContextError:
                rankings[arm_id] = RecordedRanking(
                    state="failed",
                    requested_depth=arms[arm_id].requested_depth,
                    failure_stage="retrieval",
                    cost_ms=(perf_counter() - started) * 1000,
                    cost_provenance="measured",
                    cost_basis="native assembler invocation through failure",
                )
                continue
            if (
                result.query != query.literal_query
                or result.dense_index_id != experiment.dense_index_id
                or result.lexical_index_id != experiment.lexical_index_id
                or result.metadata["chunk_set_id"] != experiment.chunk_set_id
                or result.metadata["corpus_id"] != experiment.corpus_id
                or result.context_config_hash != handle.binding.context_config_hash
            ):
                raise ValueError("native observation escaped its frozen binding")
            hits = result.metadata["reranked_candidate_scores"]
            rankings[arm_id] = RecordedRanking(
                state="completed",
                requested_depth=arms[arm_id].requested_depth,
                chunk_ids=tuple(hit["chunk_id"] for hit in hits),
                scores=tuple(hit["score"] for hit in hits),
                component_ms={
                    part: result.metadata["latency_ms"][part]
                    for part in ("hybrid_rerank", "context_expand")
                    if part in result.metadata["latency_ms"]
                },
                cost_ms=result.metadata["latency_ms"]["total"],
                cost_provenance="measured",
                cost_basis="canonical hybrid reranking and context assembly wall time",
                assembly_state="completed",
                packed_context_sha256=hashlib.sha256(
                    result.assembled_text.encode()
                ).hexdigest(),
            )
        queries.append(query.model_copy(update={"rankings": rankings}))
    return WorkspaceExperiment.model_validate(
        experiment.model_dump() | {"queries": queries}
    )

"""Bounded source-local acquisition for the C3 evidence policy."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from offline_rag.domain.indexing import HybridCandidate, HybridRetrievalResult
from offline_rag.hybrid.retrieve import HybridRetrievalError
from offline_rag.retrieval.scope import assert_document_scope

if TYPE_CHECKING:
    from offline_rag.hybrid.retrieve import HybridRetriever

COMPLEMENTARY_EVIDENCE_CONTRACT = "source-local-c3-v1"
LOCAL_DEPTH = 30
NOMINEE_LIMIT = 30


def acquire_complements(
    retriever: HybridRetriever,
    direct: HybridRetrievalResult,
    global_options: dict[str, Any],
    checkpoint: Callable[[str], None] | None,
) -> tuple[tuple[HybridCandidate, ...], list[str]]:
    """Take the first local RRF hit per section, interleaved by local rank."""
    assert_document_scope(
        direct.candidates,
        global_options["document_ids"],
        error_cls=HybridRetrievalError,
        stage="complementary-source-selection",
    )
    sources = list(
        dict.fromkeys(c.document_id for c in direct.candidates[:LOCAL_DEPTH])
    )
    local_options = dict(global_options)
    local_options.pop("capture_retrieval", None)
    local_options.update(
        top_k=LOCAL_DEPTH,
        dense_top_k=LOCAL_DEPTH,
        lexical_top_k=LOCAL_DEPTH,
        nomination_contract=None,
    )
    representatives: list[tuple[int, int, str, str, HybridCandidate]] = []
    for source_order, document_id in enumerate(sources):
        if checkpoint is not None:
            checkpoint("before_source_local_retrieval")
        scope = frozenset({document_id})
        result = retriever.retrieve(**(local_options | {"document_ids": scope}))
        if checkpoint is not None:
            checkpoint("after_source_local_retrieval")
        if (
            result.dense_index_id != global_options["dense_index_id"]
            or result.lexical_index_id != global_options["lexical_index_id"]
            or result.metadata.get("chunk_set_id") != global_options["chunk_set_id"]
            or result.metadata.get("corpus_id") != global_options["corpus_id"]
            or result.query != direct.query
        ):
            raise HybridRetrievalError(
                "source-local result escaped query snapshot binding"
            )
        assert_document_scope(
            result.candidates,
            scope,
            error_cls=HybridRetrievalError,
            stage="complementary-source-local",
        )
        sections: set[tuple[str, ...]] = set()
        for candidate in result.candidates[:LOCAL_DEPTH]:
            section = tuple(candidate.section_path)
            if section in sections:
                continue
            sections.add(section)
            representatives.append(
                (
                    candidate.rank,
                    source_order,
                    document_id,
                    candidate.chunk_id,
                    candidate,
                )
            )
    representatives.sort(key=lambda item: item[:4])
    return tuple(item[4] for item in representatives[:NOMINEE_LIMIT]), sources

"""Deterministic identity helpers for durable corpus objects.

Document and chunk IDs are content-derived and stable across re-ingestion when
inputs are unchanged. Runtime execution IDs (query/eval runs) may be random
because they identify an event, not durable corpus content.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

PARSER_SCHEMA_VERSION = "offline-rag-parsed-v1"
TEXT_PARSER_VERSION = "offline-rag-text-v1"
MARKDOWN_PARSER_VERSION = "offline-rag-markdown-v1"
DOCLING_PDF_PARSER_VERSION = "offline-rag-docling-pdf-v2"
STRUCTURE_AWARE_CHUNKER_VERSION = "structure-aware-chunker-v1"
TIKTOKEN_TOKENIZER_CONTRACT = "tiktoken-cl100k-v1"
PLAIN_EMBEDDING_TEXT_CONTRACT = "plain-v1"
TITLE_SECTION_TEXT_V1 = "title-section-text-v1"
DOCUMENT_TITLE_V1 = "document-title-v1"
RAW_QUERY_V1 = "raw-query-v1"
MODEL_QUERY_PROMPT_V1 = "model-query-prompt-v1"
ALL_CHILDREN_V1 = "all-children-v1"
EXCLUDE_HEADING_ONLY_V1 = "exclude-heading-only-v1"
LEXICAL_EXCLUDE_ZERO_TERM_V1 = "exclude-zero-term-v1"
SENTENCE_TRANSFORMERS_ADAPTER_CONTRACT = "sentence-transformers-v1"
DENSE_INDEX_CONTRACT_VERSION = "dense-index-v1"
QWEN3_EMBEDDING_MODEL_ID = "Qwen/Qwen3-Embedding-0.6B"
QWEN3_EMBEDDING_PINNED_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
QWEN3_EMBEDDING_ARTIFACT_CONTRACT = "qwen3-embedding-local-v1"
# Fixed namespace for deterministic UUID5 Qdrant point IDs (must never change).
OFFLINE_RAG_DENSE_POINT_NAMESPACE = uuid.UUID("a01f11e0-7a9d-4c0d-9e51-0ff11e000001")
PLAIN_LEXICAL_TEXT_CONTRACT = "plain-v1"
# Lexical metadata-aware ranking text reuses TITLE_SECTION_TEXT_V1 / DOCUMENT_TITLE_V1.
TECHNICAL_ANALYZER_CONTRACT = "technical-v1"
BM25_OKAPI_CONTRACT = "bm25-okapi-v1"
LOCAL_INVERTED_INDEX_CONTRACT = "local-inverted-index-v1"
RRF_FUSION_CONTRACT = "rrf-v1"
BGE_RERANKER_MODEL_ID = "BAAI/bge-reranker-v2-m3"
BGE_RERANKER_PINNED_REVISION = "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"
SENTENCE_TRANSFORMERS_CROSS_ENCODER_ADAPTER = "sentence-transformers-cross-encoder-v1"
PLAIN_PAIR_INPUT_CONTRACT = "plain-pair-v1"
SEQ_TRUNC_1024_PASSAGE_RIGHT = "seq-trunc-1024-passage-right-v1"
RAW_LOGIT_SCORE_CONTRACT = "raw-logit-v1"
CHUNK_ID_ASC_TIE_BREAK = "chunk-id-asc-v1"
FAKE_RERANK_DIGEST_CONTRACT = "fake-rerank-digest-v1"
BGE_RERANKER_ARTIFACT_CONTRACT = "offline-rag-reranker-artifact-v1"
RANK_PRIORITY_HARD_BUDGET_V1 = "rank-priority-hard-budget-v1"
REQUIREMENT_PRESERVING_ROUND_ROBIN_V1 = "requirement-preserving-round-robin-v1"
ANCHOR_PRESERVING_CLIP_V1 = "anchor-preserving-v1"
FIRST_ANCHOR_OWNS_V1 = "first-anchor-owns-v1"
SUPPRESS_CONTAINED_CHILDREN_V1 = "suppress-contained-children-v1"
NEIGHBOR_WINDOW_V1 = "neighbor-window-v1"
PLAIN_EVIDENCE_V1 = "plain-evidence-v1"
CONTEXT_STRATEGIES = frozenset(
    {"child-only", "parent", "neighbors", "parent+neighbors"}
)
OPENAI_COMPATIBLE_GENERATOR_V1 = "openai-compatible-generator-v1"
PROMPT_GROUNDED_V1 = "prompt-grounded-v1"
PROMPT_GROUNDED_PROVENANCE_V2 = "prompt-grounded-provenance-v2"
GROUNDED_ANSWER_V1 = "grounded-answer-v1"
# Product grounded-answer-v2 (A2-D12): model-facing schema + prompt contract id.
GROUNDED_ANSWER_V2 = "grounded_answer_v2"
# Product conversation-context resolver (A2-D06).
CONVERSATION_CONTEXT_RESOLVER_V1 = "conversation_context_resolver_v1"
CONVERSATION_CONTEXT_RESOLVER_V2 = "conversation_context_resolver_v2"
CONVERSATION_ACTION_EXECUTOR_V1 = "conversation_action_executor_v1"
NO_RETRY_V1 = "no-retry-v1"
DIRECT_OUTPUT_V1 = "direct-output-v1"
FAKE_GENERATOR_CONTRACT = "fake-generator-v1"
STRICT_LOCAL_ENDPOINT_V1 = "strict-local-endpoint-v1"


def _sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def content_hash_from_bytes(content: bytes) -> str:
    """Return hex SHA-256 of source bytes (no prefix)."""
    if not content:
        raise ValueError("content bytes must be non-empty")
    return _sha256_hex(content)


def document_id_from_bytes(content: bytes) -> str:
    """Return ``doc_<sha256>`` derived from canonical source bytes."""
    return f"doc_{content_hash_from_bytes(content)}"


def _validate_chunk_size(chunk_size: int) -> int:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    return chunk_size


def content_hash_from_path(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Return the SHA-256 of a non-empty file using bounded memory."""
    size = _validate_chunk_size(chunk_size)
    digest = hashlib.sha256()
    total = 0
    with Path(path).open("rb") as handle:
        while True:
            chunk = handle.read(size)
            if not chunk:
                break
            digest.update(chunk)
            total += len(chunk)
    if total == 0:
        raise ValueError("content bytes must be non-empty")
    return digest.hexdigest()


def document_id_from_path(path: Path, *, chunk_size: int = 1024 * 1024) -> str:
    """Return ``doc_<sha256>`` for a non-empty file using bounded memory."""
    return f"doc_{content_hash_from_path(path, chunk_size=chunk_size)}"


def chunk_id_from_parts(
    document_id: str,
    chunk_index: int,
    text: str,
    *,
    chunker_version: str | None = None,
) -> str:
    """Return ``chunk_<sha256>`` from document identity, locator, and text.

    Re-ingesting the same document with the same chunking inputs must yield the
    same chunk ID. Changing document ID, index, text, or chunker version changes
    the ID.
    """
    if not document_id.strip():
        raise ValueError("document_id must be a non-empty string")
    if chunk_index < 0:
        raise ValueError("chunk_index must be >= 0")

    normalized_text = text.strip("\n")
    payload = {
        "document_id": document_id,
        "chunk_index": chunk_index,
        "text": normalized_text,
        "chunker_version": chunker_version or "",
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"chunk_{_sha256_hex(encoded.encode('utf-8'))}"


def block_id_from_parts(
    document_id: str,
    order: int,
    content_type: str,
    text: str,
) -> str:
    """Return ``block_<sha256>`` for a structural ContentBlock."""
    if not document_id.strip():
        raise ValueError("document_id must be a non-empty string")
    if order < 0:
        raise ValueError("order must be >= 0")
    payload = {
        "document_id": document_id,
        "order": order,
        "content_type": content_type,
        "text": text.strip("\n"),
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"block_{_sha256_hex(encoded.encode('utf-8'))}"


def canonical_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``cfg_<sha256>`` for normalized configuration mappings.

    Key ordering is canonicalized so semantically identical mappings hash the
    same regardless of insertion order.
    """
    encoded = json.dumps(
        data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return f"cfg_{_sha256_hex(encoded.encode('utf-8'))}"


def parse_config_hash(
    *,
    parser_name: str,
    parser_version: str,
    ocr_enabled: bool = False,
    extra: Mapping[str, Any] | None = None,
) -> str:
    """Hash only settings that can change normalized parser output."""
    payload: dict[str, Any] = {
        "parser_schema_version": PARSER_SCHEMA_VERSION,
        "parser_name": parser_name,
        "parser_version": parser_version,
        "ocr_enabled": ocr_enabled,
    }
    if extra:
        payload["extra"] = dict(extra)
    return canonical_config_hash(payload)


def parsed_artifact_id(
    document_id: str,
    parse_cfg_hash: str,
    *,
    parser_contract_version: str = PARSER_SCHEMA_VERSION,
) -> str:
    """Return ``parsed_<sha256>`` for content-addressed ParsedDocument artifacts."""
    if not document_id.strip():
        raise ValueError("document_id must be a non-empty string")
    if not parse_cfg_hash.strip():
        raise ValueError("parse_config_hash must be a non-empty string")
    payload = {
        "document_id": document_id,
        "parse_config_hash": parse_cfg_hash,
        "parser_contract_version": parser_contract_version,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"parsed_{_sha256_hex(encoded.encode('utf-8'))}"


def corpus_id_from_entries(
    *,
    schema_version: str,
    parse_cfg_hash: str,
    document_identities: Sequence[Mapping[str, str]],
) -> str:
    """Derive deterministic ``corpus_<sha256>`` from sorted content identities.

    ``document_identities`` entries should include document_id and
    source_content_hash (and optionally processed_artifact_hash). Source paths
    must not participate.
    """
    normalized = sorted(
        (
            {
                "document_id": item["document_id"],
                "source_content_hash": item["source_content_hash"],
                "processed_artifact_hash": item.get("processed_artifact_hash", ""),
                "parsed_artifact_id": item.get("parsed_artifact_id", ""),
            }
            for item in document_identities
        ),
        key=lambda row: (
            row["document_id"],
            row["source_content_hash"],
            row["parsed_artifact_id"],
        ),
    )
    payload = {
        "schema_version": schema_version,
        "parse_config_hash": parse_cfg_hash,
        "documents": normalized,
    }
    digest = _sha256_hex(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    )
    return f"corpus_{digest}"


def artifact_bytes_hash(data: bytes) -> str:
    return f"art_{_sha256_hex(data)}"


def chunk_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``chunkcfg_<sha256>`` for chunk-output-affecting configuration."""
    return canonical_config_hash(data).replace("cfg_", "chunkcfg_", 1)


def chunk_artifact_id(
    parsed_artifact_id: str,
    chunk_cfg_hash: str,
    *,
    chunker_version: str = STRUCTURE_AWARE_CHUNKER_VERSION,
) -> str:
    payload = {
        "parsed_artifact_id": parsed_artifact_id,
        "chunk_config_hash": chunk_cfg_hash,
        "chunker_version": chunker_version,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"chunkartifact_{_sha256_hex(encoded.encode('utf-8'))}"


def parent_chunk_id_from_parts(
    document_id: str,
    *,
    chunk_cfg_hash: str,
    source_block_ids: Sequence[str],
    text: str,
    chunker_version: str = STRUCTURE_AWARE_CHUNKER_VERSION,
) -> str:
    payload = {
        "document_id": document_id,
        "chunk_config_hash": chunk_cfg_hash,
        "chunker_version": chunker_version,
        "source_block_ids": list(source_block_ids),
        "text": text.strip("\n"),
        "kind": "parent",
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"parent_{_sha256_hex(encoded.encode('utf-8'))}"


def child_chunk_id_from_parts(
    document_id: str,
    *,
    parent_chunk_id: str | None,
    chunk_cfg_hash: str,
    source_block_ids: Sequence[str],
    text: str,
    chunker_version: str = STRUCTURE_AWARE_CHUNKER_VERSION,
    occurrence: int = 0,
) -> str:
    """Deterministic child chunk ID.

    ``occurrence`` disambiguates repeated children that share the same
    canonical identity basis. ``occurrence=0`` (default) MUST serialize
    exactly the historical payload so legacy IDs are preserved. Only
    ``occurrence > 0`` adds an identity-bearing ``occurrence`` field.
    """
    if occurrence < 0:
        raise ValueError("occurrence must be >= 0")
    payload: dict[str, object] = {
        "document_id": document_id,
        "parent_chunk_id": parent_chunk_id or "",
        "chunk_config_hash": chunk_cfg_hash,
        "chunker_version": chunker_version,
        "source_block_ids": list(source_block_ids),
        "text": text.strip("\n"),
        "kind": "child",
    }
    if occurrence > 0:
        payload["occurrence"] = occurrence
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"chunk_{_sha256_hex(encoded.encode('utf-8'))}"


def chunk_set_id_from_entries(
    *,
    corpus_id: str,
    chunk_cfg_hash: str,
    chunker_version: str,
    document_entries: Sequence[Mapping[str, str]],
) -> str:
    normalized = sorted(
        (
            {
                "document_id": item["document_id"],
                "parsed_artifact_id": item["parsed_artifact_id"],
                "chunk_artifact_id": item["chunk_artifact_id"],
            }
            for item in document_entries
        ),
        key=lambda row: row["document_id"],
    )
    payload = {
        "corpus_id": corpus_id,
        "chunk_config_hash": chunk_cfg_hash,
        "chunker_version": chunker_version,
        "documents": normalized,
    }
    digest = _sha256_hex(
        json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
    )
    return f"chunkset_{digest}"


def new_execution_id(*, prefix: str = "run") -> str:
    """Return a runtime execution ID for query/eval events (not corpus identity)."""
    if not prefix.strip():
        raise ValueError("prefix must be a non-empty string")
    return f"{prefix}_{uuid.uuid4().hex}"


def embedding_config_hash(data: Mapping[str, Any]) -> str:
    return canonical_config_hash(data).replace("cfg_", "embcfg_", 1)


def index_config_hash(data: Mapping[str, Any]) -> str:
    return canonical_config_hash(data).replace("cfg_", "idxcfg_", 1)


def embedding_text_hash(text: str) -> str:
    return f"embtxt_{_sha256_hex(text.encode('utf-8'))}"


def embedding_id_from_parts(
    chunk_id: str,
    *,
    embedding_text_digest: str,
    emb_cfg_hash: str,
) -> str:
    payload = {
        "chunk_id": chunk_id,
        "embedding_text_hash": embedding_text_digest,
        "embedding_config_hash": emb_cfg_hash,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"emb_{_sha256_hex(encoded.encode('utf-8'))}"


def dense_index_id(
    chunk_set_id: str,
    idx_cfg_hash: str,
    *,
    index_contract_version: str = DENSE_INDEX_CONTRACT_VERSION,
) -> str:
    payload = {
        "chunk_set_id": chunk_set_id,
        "index_config_hash": idx_cfg_hash,
        "index_contract_version": index_contract_version,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"denseindex_{_sha256_hex(encoded.encode('utf-8'))}"


def dense_collection_name(index_id: str) -> str:
    digest = index_id.removeprefix("denseindex_")
    return f"dense_{digest[:48]}"


def dense_point_uuid(chunk_id: str) -> str:
    return str(uuid.uuid5(OFFLINE_RAG_DENSE_POINT_NAMESPACE, chunk_id))


def dataset_id_from_bytes(content: bytes) -> str:
    return f"evaldataset_{_sha256_hex(content)}"


def gold_dataset_id_from_payload(payload: Mapping[str, Any]) -> str:
    """Return ``gold_<sha256>`` for a GoldDataset v1 canonical semantic payload."""
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"gold_{_sha256_hex(encoded.encode('utf-8'))}"


def lexical_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``lexcfg_<sha256>`` for lexical-output-affecting configuration."""
    return canonical_config_hash(data).replace("cfg_", "lexcfg_", 1)


def lexical_index_id(
    chunk_set_id: str,
    lex_cfg_hash: str,
    *,
    backend_contract: str = LOCAL_INVERTED_INDEX_CONTRACT,
) -> str:
    """Return ``lexical_<sha256>`` for one durable lexical index derivation."""
    if not chunk_set_id.strip():
        raise ValueError("chunk_set_id must be a non-empty string")
    if not lex_cfg_hash.strip():
        raise ValueError("lexical_config_hash must be a non-empty string")
    payload = {
        "chunk_set_id": chunk_set_id,
        "lexical_config_hash": lex_cfg_hash,
        "backend_contract": backend_contract,
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"lexical_{_sha256_hex(encoded.encode('utf-8'))}"


def fusion_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``fuscfg_<sha256>`` for fusion-policy-affecting configuration."""
    return canonical_config_hash(data).replace("cfg_", "fuscfg_", 1)


def reranker_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``rrkcfg_<sha256>`` for reranker ranking-policy configuration."""
    return canonical_config_hash(data).replace("cfg_", "rrkcfg_", 1)


def context_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``ctxcfg_<sha256>`` for effective context-assembly semantics."""
    return canonical_config_hash(data).replace("cfg_", "ctxcfg_", 1)


def generation_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``gencfg_<sha256>`` for effective answer-generation semantics."""
    return canonical_config_hash(data).replace("cfg_", "gencfg_", 1)


def authoring_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``authorcfg_<sha256>`` for gold-authoring semantics."""
    return canonical_config_hash(data).replace("cfg_", "authorcfg_", 1)


def recovery_rewriter_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``rrwcfg_<sha256>`` for recovery-rewriter semantics."""
    return canonical_config_hash(data).replace("cfg_", "rrwcfg_", 1)


def recovery_eval_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``receval_<sha256>`` for Slice 12C evaluation identity."""
    return canonical_config_hash(data).replace("cfg_", "receval_", 1)


def judge_config_hash(data: Mapping[str, Any]) -> str:
    """Return ``judgecfg_<sha256>`` for generation-semantic judge semantics."""
    return canonical_config_hash(data).replace("cfg_", "judgecfg_", 1)


def evidence_unit_id_from_payload(payload: Mapping[str, Any]) -> str:
    """Return ``ev_<sha256>`` for a deterministic evidence representation identity."""
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"ev_{_sha256_hex(encoded.encode('utf-8'))}"


def generation_evidence_set_id_from_payload(payload: Mapping[str, Any]) -> str:
    """Return ``genevidence_<sha256>`` for a generation evidence-set semantic payload."""
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"genevidence_{_sha256_hex(encoded.encode('utf-8'))}"


def generation_comparison_id_from_payload(payload: Mapping[str, Any]) -> str:
    """Return ``gencompare_<sha256>`` for a directional generation comparison payload."""
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return f"gencompare_{_sha256_hex(encoded.encode('utf-8'))}"


def text_content_hash(text: str) -> str:
    """Return hex SHA-256 of exact UTF-8 text bytes (no prefix)."""
    return _sha256_hex(text.encode("utf-8"))


def security_invariant_registry_hash(data: Mapping[str, Any]) -> str:
    """Return ``secinv_<sha256>`` for Slice 13 invariant-registry identity."""
    return canonical_config_hash(data).replace("cfg_", "secinv_", 1)


def adversarial_fixture_hash(data: Mapping[str, Any]) -> str:
    """Return ``advfx_<sha256>`` for Slice 13 adversarial-fixture identity."""
    return canonical_config_hash(data).replace("cfg_", "advfx_", 1)


def benign_security_control_hash(data: Mapping[str, Any]) -> str:
    """Return ``benc_<sha256>`` for Slice 13B benign-control identity."""
    return canonical_config_hash(data).replace("cfg_", "benc_", 1)


def security_campaign_hash(data: Mapping[str, Any]) -> str:
    """Return ``seccamp_<sha256>`` for Slice 13B campaign identity."""
    return canonical_config_hash(data).replace("cfg_", "seccamp_", 1)

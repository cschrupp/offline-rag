"""Deterministic reranker configuration hash."""

from __future__ import annotations

from offline_rag.config.models import AppSettings, RerankerSettings
from offline_rag.core.ids import reranker_config_hash


def build_reranker_config_hash(
    settings: AppSettings | RerankerSettings,
    *,
    input_construction: str | None = None,
    contextual_metadata_max_tokens: int | None = None,
) -> str:
    """Hash ranking-policy semantics, excluding device and batching strategy."""
    rrk = settings.reranker if isinstance(settings, AppSettings) else settings
    payload = {
        "model_id": rrk.model.model_id,
        "revision": rrk.model.revision,
        "adapter_contract": rrk.model.adapter_contract,
        "input_k": rrk.input_k,
        "input_construction": input_construction or rrk.input_construction,
        "sequence_contract": rrk.sequence_contract,
        "max_length": rrk.max_length,
        "score_transform": rrk.score_transform,
        "tie_break": rrk.tie_break,
    }
    if contextual_metadata_max_tokens is not None:
        payload["contextual_metadata_max_tokens"] = int(
            contextual_metadata_max_tokens
        )
        payload["contextual_metadata_contract"] = "source-title-section-suffix-v1"
    return reranker_config_hash(payload)

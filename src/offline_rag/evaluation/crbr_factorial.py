"""Configuration-only preparation for the sixteen proposed CRBR retrieval cells."""

from __future__ import annotations

from collections.abc import Iterator

from offline_rag.config.models import AppSettings


def factorial_settings(base: AppSettings) -> Iterator[tuple[str, str, AppSettings]]:
    """Build explicit approved factors. This function does not open a corpus."""
    if (
        base.reranker.input_k != 30
        or base.context.anchor_k != 5
        or base.context.strategy != "child-only"
        or base.context.max_context_tokens != 6000
        or base.retrieval_recovery.enabled
        or base.retrieval_quality.candidate_nomination_enabled
        or base.retrieval_quality.contextual_reranking_enabled
    ):
        raise ValueError("base settings differ from the proposed factorial contract")

    for q, encoding, depth in (
        ("Q0", "raw", 30),
        ("Q1", "model_query_prompt", 30),
        ("Q2", "raw", 256),
        ("Q3", "model_query_prompt", 256),
    ):
        for t, c3, terminology in (
            ("T0", False, False),
            ("T1", True, False),
            ("T2", False, True),
            ("T3", True, True),
        ):
            payload = base.model_dump()
            payload["dense"]["query_text"] = {
                "strategy": encoding,
                "contract_version": (
                    "raw-query-v1" if encoding == "raw" else "model-query-prompt-v1"
                ),
            }
            payload["retrieval_quality"].update(
                candidate_depth=depth,
                complementary_evidence_enabled=c3,
                terminology_evidence_enabled=terminology,
            )
            yield q, t, AppSettings.model_validate(payload)

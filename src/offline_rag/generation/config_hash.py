"""Deterministic generation configuration hash."""

from __future__ import annotations

from typing import Any

from offline_rag.config.models import AppSettings, GenerationSettings
from offline_rag.core.ids import generation_config_hash
from offline_rag.generation.contracts import (
    ADAPTER_CONTRACT,
    OUTPUT_CONTRACT,
    OUTPUT_CONTRACT_V2_SCHEMA_R2,
    PROMPT_CONTRACT_GROUNDED_ANSWER_V2,
    REASONING_CONTRACT,
    RECOVERY_CONTRACT,
)


def build_generation_semantic_payload(
    settings: AppSettings | GenerationSettings,
) -> dict[str, Any]:
    gen = settings.generation if isinstance(settings, AppSettings) else settings
    return {
        "provider": gen.provider,
        "adapter_contract": ADAPTER_CONTRACT,
        "model": gen.model,
        "temperature": float(gen.temperature),
        "max_output_tokens": int(gen.max_output_tokens),
        "prompt_contract": gen.prompt.contract_version,
        "output_contract": OUTPUT_CONTRACT,
        "recovery_contract": RECOVERY_CONTRACT,
        "reasoning_contract": REASONING_CONTRACT,
    }


def build_product_v2_generation_semantic_payload(
    settings: AppSettings | GenerationSettings,
) -> dict[str, Any]:
    """Effective product B2 semantics: grounded_answer_v2 regardless of legacy prompt cfg."""
    payload = build_generation_semantic_payload(settings)
    payload["prompt_contract"] = PROMPT_CONTRACT_GROUNDED_ANSWER_V2
    payload["output_contract"] = OUTPUT_CONTRACT_V2_SCHEMA_R2
    gen = settings.generation if isinstance(settings, AppSettings) else settings
    if gen.technical_synthesis_enabled:
        payload["prompt_contract"] = "grounded-answer-v2-gts02-v1"
    if gen.response_repair_enabled:
        payload["response_repair_contract"] = "missing-evidence-handles-repair-v1"
        payload["response_repair_safety_margin_tokens"] = (
            gen.response_repair_safety_margin_tokens
        )
    return payload


def build_generation_config_hash(settings: AppSettings | GenerationSettings) -> str:
    return generation_config_hash(build_generation_semantic_payload(settings))


def build_product_v2_generation_config_hash(
    settings: AppSettings | GenerationSettings,
) -> str:
    return generation_config_hash(
        build_product_v2_generation_semantic_payload(settings)
    )

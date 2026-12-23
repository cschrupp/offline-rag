"""Offline gold-authoring contracts, loaded only when requested."""

from __future__ import annotations

from importlib import import_module
from typing import Any

_EXPORT_MODULES = {
    "ADAPTER_CONTRACT": "contracts",
    "ATTEMPT_CONTRACT": "contracts",
    "AUTHORING_ARTIFACT_CONTRACT": "contracts",
    "BLIND_ORDER_CONTRACT": "contracts",
    "CONTEXT_CONTRACT": "contracts",
    "AuthoringAuthReason": "privacy",
    "AuthoringPrivacyError": "privacy",
    "AuthoringReadiness": "readiness",
    "FinalizePreRunError": "finalize",
    "GoldAuthoringRun": "models",
    "HumanReview": "review_models",
    "HumanReviewStatus": "review_models",
    "JUDGE_CONTEXT_CONTRACT": "contracts",
    "POOLING_CONTRACT": "contracts",
    "PRELABEL_AGREEMENT_CONTRACT": "contracts",
    "PoolPreRunError": "pool",
    "PrelabelPreRunError": "prelabel",
    "ProposalAttempt": "models",
    "ProposalAttemptStatus": "models",
    "ProposePreRunError": "propose",
    "QUALITY_GATE_CONTRACT": "contracts",
    "QUESTION_PROPOSAL_CONTRACT": "contracts",
    "RELEVANCE_PRELABEL_CONTRACT": "contracts",
    "SAMPLING_CONTRACT": "contracts",
    "SilverCase": "models",
    "authorize_authoring_endpoint": "privacy",
    "authoring_status_label": "readiness",
    "build_authoring_config_hash": "config_hash",
    "build_authoring_semantic_payload": "config_hash",
    "evaluate_authoring_readiness": "readiness",
    "run_gold_finalize": "finalize",
    "run_gold_pool": "pool",
    "run_gold_prelabel": "prelabel",
    "run_gold_propose": "propose",
}

__all__ = [
    "ADAPTER_CONTRACT",
    "ATTEMPT_CONTRACT",
    "AUTHORING_ARTIFACT_CONTRACT",
    "BLIND_ORDER_CONTRACT",
    "CONTEXT_CONTRACT",
    "JUDGE_CONTEXT_CONTRACT",
    "POOLING_CONTRACT",
    "PRELABEL_AGREEMENT_CONTRACT",
    "QUALITY_GATE_CONTRACT",
    "QUESTION_PROPOSAL_CONTRACT",
    "RELEVANCE_PRELABEL_CONTRACT",
    "SAMPLING_CONTRACT",
    "AuthoringAuthReason",
    "AuthoringPrivacyError",
    "AuthoringReadiness",
    "FinalizePreRunError",
    "GoldAuthoringRun",
    "HumanReview",
    "HumanReviewStatus",
    "PoolPreRunError",
    "PrelabelPreRunError",
    "ProposalAttempt",
    "ProposalAttemptStatus",
    "ProposePreRunError",
    "SilverCase",
    "authoring_status_label",
    "authorize_authoring_endpoint",
    "build_authoring_config_hash",
    "build_authoring_semantic_payload",
    "evaluate_authoring_readiness",
    "run_gold_finalize",
    "run_gold_pool",
    "run_gold_prelabel",
    "run_gold_propose",
]


def __getattr__(name: str) -> Any:
    """Load an authoring export only when a caller requests it."""
    module_name = _EXPORT_MODULES.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = import_module(f"{__name__}.{module_name}")
    value = getattr(module, name)
    globals()[name] = value
    return value

"""Small deterministic eligibility rules for bounded plan recovery."""

from __future__ import annotations


def standalone_recovery_eligible(
    *,
    enabled: bool,
    resolver_invoked: bool,
    status: str,
    abstention_reason: str | None,
    generation_attempt_count: int,
) -> bool:
    """Allow one plan only after a standalone insufficient-support abstention."""
    return (
        enabled
        and not resolver_invoked
        and status == "model_abstain"
        and abstention_reason == "insufficient_support"
        and generation_attempt_count == 1
    )

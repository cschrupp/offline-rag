"""Explicit, process-local reuse for model work during controlled retrieval runs."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from offline_rag.core.ids import canonical_config_hash


@dataclass(frozen=True)
class ComputationObservation:
    stage: str
    identity: str | None
    inputs: Any
    profile: Mapping[str, Any] | None
    reused: bool


class RetrievalComputations:
    """Bounded by the caller's run. Reuse also requires the same loaded adapter."""

    def __init__(
        self, *, max_entries: int, observe: Callable[[ComputationObservation], None]
    ):
        if max_entries < 0:
            raise ValueError("max_entries must be nonnegative")
        self._max_entries = max_entries
        self._observe = observe
        self._values: dict[tuple[int, str], tuple[object, Any]] = {}

    def record(self, stage: str, *, inputs: Any, profile: Mapping[str, Any]) -> None:
        """Observe a completed stage without implying a reusable computation."""
        self._observe(
            ComputationObservation(
                stage, None, deepcopy(inputs), deepcopy(profile), False
            )
        )

    def compute[T](
        self,
        stage: str,
        adapter: object,
        *,
        inputs: Any,
        profile: Mapping[str, Any] | None,
        work: Callable[[], T],
    ) -> T:
        identity = (
            canonical_config_hash(
                {
                    "contract": "retrieval-computation-v1",
                    "stage": stage,
                    "inputs": inputs,
                    "profile": dict(profile),
                }
            )
            if profile is not None
            else None
        )
        key = (id(adapter), identity) if identity is not None else None
        cached = self._values.get(key) if key is not None else None
        if cached is None:
            result = work()
            if key is not None and len(self._values) < self._max_entries:
                self._values[key] = (adapter, deepcopy(result))
        else:
            result = deepcopy(cached[1])
        self._observe(
            ComputationObservation(
                stage, identity, deepcopy(inputs), deepcopy(profile), cached is not None
            )
        )
        return result


_active: ContextVar[RetrievalComputations | None] = ContextVar(
    "retrieval_computations", default=None
)


@contextmanager
def use_retrieval_computations(
    computations: RetrievalComputations | None,
) -> Iterator[None]:
    token = _active.set(computations)
    try:
        yield
    finally:
        _active.reset(token)


def current_retrieval_computations() -> RetrievalComputations | None:
    return _active.get()

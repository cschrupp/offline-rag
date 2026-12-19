"""Snapshot-bound, opt-in execution for conditional recovery experiments."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from offline_rag.app.errors import AppError
from offline_rag.app.query_runtime import SnapshotQueryRuntimeHandle
from offline_rag.core.ids import new_execution_id
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.evaluation.conditional_recovery_observations import (
    ConditionalRecoveryAttemptCollector,
    ConditionalRecoveryCaseObservationV1,
    EvaluationSnapshotBindingV1,
)
from offline_rag.generation.attempt_observation import (
    ProviderSubmissionBudgetExceeded,
)
from offline_rag.generation.orchestrate import GroundedAnswerError
from offline_rag.ingestion.io import atomic_write_text

MAX_DEVELOPMENT_COMPARISON_PROVIDER_SUBMISSIONS = 24


@dataclass(frozen=True)
class ProviderSubmissionCounts:
    """Provider dispatches admitted during one comparison interval."""

    generation: int = 0
    rewriter: int = 0
    denied: int = 0

    @property
    def total(self) -> int:
        """Return generation and rewrite submissions admitted by the budget."""
        return self.generation + self.rewriter


class ConditionalRecoverySubmissionBudget:
    """One shared submission ceiling for a six-case comparison execution."""

    def __init__(self, *, max_submissions: int = 24) -> None:
        if not 1 <= max_submissions <= MAX_DEVELOPMENT_COMPARISON_PROVIDER_SUBMISSIONS:
            raise ValueError("submission ceiling must be between 1 and 24")
        self._max_submissions = max_submissions
        self._generation = 0
        self._rewriter = 0
        self._denied = 0
        self._lock = threading.Lock()

    def generation_submission_started(self) -> None:
        """Charge one generation provider submission before dispatch."""
        self._charge("generation")

    def rewriter_submission_started(self) -> None:
        """Charge one rewriter HTTP submission immediately before POST."""
        self._charge("rewriter")

    def snapshot(self) -> ProviderSubmissionCounts:
        """Return immutable run-level counts for per-case attribution."""
        with self._lock:
            return ProviderSubmissionCounts(
                generation=self._generation,
                rewriter=self._rewriter,
                denied=self._denied,
            )

    def _charge(self, stage: Literal["generation", "rewriter"]) -> None:
        with self._lock:
            if self._generation + self._rewriter >= self._max_submissions:
                self._denied += 1
                raise ProviderSubmissionBudgetExceeded(stage)
            if stage == "generation":
                self._generation += 1
            else:
                self._rewriter += 1


@dataclass(frozen=True)
class ConditionalRecoveryExecutionResult:
    """Public terminal result and its separate, local attempt record."""

    result: GroundedAnswerResult | None
    observation: ConditionalRecoveryCaseObservationV1 | None
    provider_submissions: ProviderSubmissionCounts
    failure_class: str | None = None


def execute_conditional_recovery_case(
    runtime: SnapshotQueryRuntimeHandle,
    *,
    case_id: str,
    original_question: str,
    bindings: EvaluationSnapshotBindingV1,
    document_ids: frozenset[str],
    checkpoint: Callable[[str], None],
    remaining_seconds: Callable[[], float],
    recovery_strategy: Literal["disabled", "r1", "r2"],
    submission_budget: ConditionalRecoverySubmissionBudget,
) -> ConditionalRecoveryExecutionResult:
    """Execute one explicitly instrumented case against its pinned snapshot.

    The caller must acquire the snapshot runtime from the approved evaluation
    manifest and supply its exact workspace/revision and source-scope binding.
    The function does not persist data or alter the runtime settings.
    """
    if not original_question.strip():
        raise ValueError("evaluation question must be nonblank")
    if not document_ids:
        raise ValueError("evaluation source scope must be nonempty")

    actual = runtime.binding
    expected = {
        "snapshot_id": actual.snapshot_id,
        "corpus_id": actual.corpus_id,
        "chunk_set_id": actual.chunk_set_id,
        "dense_index_id": actual.dense_index_id,
        "lexical_index_id": actual.lexical_index_id,
    }
    declared = bindings.model_dump(include=set(expected))
    if declared != expected:
        raise ValueError("evaluation case does not match acquired snapshot runtime")

    available_documents = set(actual.source_name_by_document_id())
    if not document_ids.issubset(available_documents):
        raise ValueError("evaluation source scope is outside the snapshot")
    if document_ids != set(bindings.selected_document_ids):
        raise ValueError("evaluation source scope differs from frozen case binding")

    settings = runtime.settings.retrieval_recovery
    if recovery_strategy == "disabled":
        if settings.enabled or settings.experimental_strategy is not None:
            raise ValueError("baseline runtime must keep recovery disabled")
    elif not settings.enabled or settings.experimental_strategy != recovery_strategy:
        raise ValueError("runtime recovery mode differs from the selected arm")

    request_id = new_execution_id(prefix="crevalreq")
    before = submission_budget.snapshot()
    collector = ConditionalRecoveryAttemptCollector(
        case_id=case_id,
        original_question=original_question,
        bindings=bindings,
    )
    result = None
    failure_class = None
    try:
        result = runtime.answer(
            retrieval_question=original_question,
            answer_intent=original_question,
            document_ids=document_ids,
            checkpoint=checkpoint,
            remaining_seconds=remaining_seconds,
            provider_submission_started=(
                submission_budget.generation_submission_started
            ),
            recovery_provider_submission_started=(
                submission_budget.rewriter_submission_started
            ),
            provider_correlation_id=request_id,
            attempt_observer=collector.observe,
        )
    except (AppError, GroundedAnswerError, ProviderSubmissionBudgetExceeded) as exc:
        # Preserve any attempt already observed while avoiding exception text,
        # which may contain provider or request details.
        failure_class = type(exc).__name__

    after = submission_budget.snapshot()
    case_submissions = ProviderSubmissionCounts(
        generation=after.generation - before.generation,
        rewriter=after.rewriter - before.rewriter,
        denied=after.denied - before.denied,
    )
    observation = (
        collector.seal(
            generation_provider_submissions=case_submissions.generation,
            rewriter_provider_submissions=case_submissions.rewriter,
            provider_budget_denials=case_submissions.denied,
        )
        if collector.attempts
        else None
    )
    return ConditionalRecoveryExecutionResult(
        result=result,
        observation=observation,
        provider_submissions=case_submissions,
        failure_class=failure_class,
    )


def persist_conditional_recovery_observation(
    observation: ConditionalRecoveryCaseObservationV1,
    output_directory: Path,
) -> Path:
    """Atomically save an explicitly selected, bounded local case artifact."""
    output_directory = Path(output_directory)
    if output_directory.is_symlink():
        raise ValueError("observation output directory must not be a symlink")
    output_directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    if os.stat(output_directory).st_mode & 0o077:
        raise PermissionError("observation output directory must be private")
    record_id = new_execution_id(prefix="crevalobs")
    target = output_directory / f"{record_id}.json"
    if target.exists():
        raise FileExistsError("conditional recovery observation ID collision")
    atomic_write_text(target, observation.model_dump_json())
    return target

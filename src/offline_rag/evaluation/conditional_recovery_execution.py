"""Snapshot-bound, opt-in execution for conditional recovery experiments."""

from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from offline_rag.app.errors import AppError
from offline_rag.app.query_runtime import SnapshotQueryRuntimeHandle
from offline_rag.core.ids import new_execution_id
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.evaluation.conditional_recovery_observations import (
    ConditionalRecoveryAttemptCollector,
    ConditionalRecoveryCaseObservationV1,
    EvaluationSnapshotBindingV1,
)
from offline_rag.generation.orchestrate import GroundedAnswerError
from offline_rag.ingestion.io import atomic_write_text


@dataclass(frozen=True)
class ConditionalRecoveryExecutionResult:
    """Public terminal result and its separate, local attempt record."""

    result: GroundedAnswerResult | None
    observation: ConditionalRecoveryCaseObservationV1 | None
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
    if not settings.enabled or settings.experimental_strategy not in {"r1", "r2"}:
        raise ValueError(
            "conditional recovery experiment is not enabled in this runtime"
        )

    request_id = new_execution_id(prefix="crevalreq")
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
            provider_correlation_id=request_id,
            attempt_observer=collector.observe,
        )
    except (AppError, GroundedAnswerError) as exc:
        # Preserve any attempt already observed while avoiding exception text,
        # which may contain provider or request details.
        failure_class = type(exc).__name__

    observation = collector.seal() if collector.attempts else None
    return ConditionalRecoveryExecutionResult(
        result=result,
        observation=observation,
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

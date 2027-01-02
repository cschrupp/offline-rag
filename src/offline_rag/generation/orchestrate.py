"""GroundedAnswerOrchestrator — public Slice 8 query path."""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Literal

from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import (
    HybridRerankContextAssembler,
    HybridRerankContextError,
)
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.domain.indexing import (
    DenseCandidate,
    HybridCandidate,
    HybridRerankContextResult,
    LexicalCandidate,
)
from offline_rag.generation.attempt_observation import (
    GenerationAttemptEventV1,
    GroundedDispatchObservation,
    ProviderSubmissionBudgetExceeded,
)
from offline_rag.generation.executor import (
    GenerationContextProvenance,
    GroundedGenerationError,
    GroundedGenerationExecutor,
    PromptProvenanceUnavailable,
)
from offline_rag.generation.protocol import Generator
from offline_rag.generation.status import (
    describe_generation_status,
    generation_status_for_corpus,
)
from offline_rag.hybrid.terminology import TerminologyEvidenceRecord
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.recovery.coordinator import RecoveryCoordinator, RecoveryRuntimeError
from offline_rag.recovery.rewrite_config_hash import (
    build_conditional_recovery_rewriter_config_hash,
)
from offline_rag.recovery.rewrite_contracts import (
    CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1,
    RecoveryRewriteError,
    RecoveryRewriter,
)
from offline_rag.recovery.rewrite_provider import OpenAICompatibleRecoveryRewriter
from offline_rag.sufficiency.policy import (
    SufficiencyPolicyError,
    evaluate_runtime_sufficiency,
)

# Re-export for existing imports / tests.
__all__ = [
    "GroundedAnswerError",
    "GroundedAnswerOrchestrator",
    "PromptProvenanceUnavailable",
]


def _context_latency_ms(context: HybridRerankContextResult) -> int:
    """Use the active context's deterministic latency metadata when present."""
    breakdown = (context.metadata or {}).get("latency_ms")
    if isinstance(breakdown, dict) and "total" in breakdown:
        try:
            return int(breakdown["total"])
        except TypeError, ValueError:
            return 0
    return 0


class GroundedAnswerError(RuntimeError):
    def __init__(
        self,
        message: str,
        *,
        recovery_trace: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.recovery_trace = recovery_trace


class GroundedAnswerOrchestrator:
    """Compose context assembly + grounded generation into query results."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        context_assembler: HybridRerankContextAssembler,
        retrieve_context: Callable[..., HybridRerankContextResult] | None = None,
        generator: Generator | None = None,
        executor: GroundedGenerationExecutor | None = None,
        recovery_rewriter: RecoveryRewriter | None = None,
        recovery_coordinator: RecoveryCoordinator | None = None,
    ) -> None:
        self.settings = settings
        self._retrieve_context = retrieve_context or context_assembler.assemble
        if executor is not None:
            if generator is not None:
                raise GroundedAnswerError("pass either generator or executor, not both")
            self._executor = executor
            self._owned_executor = False
        elif generator is not None:
            self._executor = GroundedGenerationExecutor(settings, generator=generator)
            self._owned_executor = True
        else:
            self._executor = GroundedGenerationExecutor(settings)
            self._owned_executor = True
        self._owned_coordinator = recovery_coordinator is None
        self._coordinator = recovery_coordinator or RecoveryCoordinator(
            settings,
            context_assembler=context_assembler,
            rewriter=recovery_rewriter,
        )

    def close(self) -> None:
        if self._owned_coordinator:
            self._coordinator.close()
        if self._owned_executor:
            self._executor.close()

    def _require_ready(self, corpus_name: str) -> None:
        status = generation_status_for_corpus(self.settings, corpus_name)
        if status == "READY":
            return
        details = describe_generation_status(self.settings, corpus_name)
        reasons = details.get("reasons") or []
        reason_text = "; ".join(str(item) for item in reasons) if reasons else "unknown"
        raise GroundedAnswerError(
            "Generation unavailable.\n"
            f"Generation status: {details.get('status')}\n"
            f"Context status:    {details.get('context_status')}\n"
            f"Reasons:           {reason_text}"
        )

    def answer(
        self,
        *,
        query: str,
        corpus_name: str = "default",
        check_ready: bool = True,
        source_name_by_document_id: Mapping[str, str] | None = None,
        allow_recovery: bool = True,
        dense_index_id: str | None = None,
        dense_collection_name: str | None = None,
        lexical_index_id: str | None = None,
        chunk_set_id: str | None = None,
        corpus_id: str | None = None,
        snapshot_id: str | None = None,
        document_ids: frozenset[str] | None = None,
        preferred_document_ids: frozenset[str] = frozenset(),
        extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
        checkpoint: Callable[[str], None] | None = None,
        remaining_seconds: Callable[[], float] | None = None,
        provider_submission_started: Callable[[], None] | None = None,
        recovery_provider_submission_started: Callable[[], None] | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: Callable[[GenerationAttemptEventV1], None] | None = None,
        product_v2: bool = False,
    ) -> GroundedAnswerResult:
        """Legacy single-query entrypoint; delegates to shared core (A2-D05a)."""
        q = (query or "").strip()
        return self.run_grounded_query_core(
            retrieval_question=q,
            answer_intent=q,
            corpus_name=corpus_name,
            check_ready=check_ready,
            source_name_by_document_id=source_name_by_document_id,
            allow_recovery=allow_recovery,
            dense_index_id=dense_index_id,
            dense_collection_name=dense_collection_name,
            lexical_index_id=lexical_index_id,
            chunk_set_id=chunk_set_id,
            corpus_id=corpus_id,
            snapshot_id=snapshot_id,
            document_ids=document_ids,
            extra_terminology_records=extra_terminology_records,
            preferred_document_ids=preferred_document_ids,
            checkpoint=checkpoint,
            remaining_seconds=remaining_seconds,
            provider_submission_started=provider_submission_started,
            recovery_provider_submission_started=(recovery_provider_submission_started),
            provider_correlation_id=provider_correlation_id,
            attempt_observer=attempt_observer,
            product_v2=product_v2,
        )

    def run_grounded_query_core(
        self,
        *,
        retrieval_question: str,
        answer_intent: str,
        corpus_name: str = "default",
        check_ready: bool = True,
        source_name_by_document_id: Mapping[str, str] | None = None,
        allow_recovery: bool = True,
        dense_index_id: str | None = None,
        dense_collection_name: str | None = None,
        lexical_index_id: str | None = None,
        chunk_set_id: str | None = None,
        corpus_id: str | None = None,
        snapshot_id: str | None = None,
        document_ids: frozenset[str] | None = None,
        preferred_document_ids: frozenset[str] = frozenset(),
        extra_terminology_records: tuple[TerminologyEvidenceRecord, ...] = (),
        checkpoint: Callable[[str], None] | None = None,
        remaining_seconds: Callable[[], float] | None = None,
        provider_submission_started: Callable[[], None] | None = None,
        recovery_provider_submission_started: Callable[[], None] | None = None,
        provider_correlation_id: str | None = None,
        attempt_observer: Callable[[GenerationAttemptEventV1], None] | None = None,
        product_v2: bool = False,
    ) -> GroundedAnswerResult:
        """Shared grounded core: retrieval_question for assembly; answer_intent for generation."""
        if not retrieval_question or not retrieval_question.strip():
            raise GroundedAnswerError("retrieval_question must be non-empty")
        if not answer_intent or not answer_intent.strip():
            raise GroundedAnswerError("answer_intent must be non-empty")
        name = validate_corpus_name(corpus_name)
        if check_ready:
            self._require_ready(name)

        gen = self.settings.generation
        if not gen.enabled:
            raise GroundedAnswerError("generation.enabled is false")

        def _cp(where: str) -> None:
            if checkpoint is not None:
                checkpoint(where)

        def recovery_checkpoint(where: str, recovery: dict) -> None:
            try:
                _cp(where)
            except Exception as exc:
                try:
                    exc.recovery_trace = dict(recovery)
                except AttributeError:
                    pass
                raise

        recovery_observation_state: dict | None = None

        grounded_dispatches: list[GroundedDispatchObservation] = []

        def observe_attempt(
            *,
            attempt_id: str,
            role: Literal["initial", "recovery"],
            retrieval_query: str,
            context: HybridRerankContextResult | None,
            result: GroundedAnswerResult | None = None,
            context_latency_ms: int | None = None,
            generation_latency_ms: int | None = None,
            rewrite_latency_ms: int | None = None,
            failure_stage: str | None = None,
            failure_class: str | None = None,
        ) -> None:
            if attempt_observer is None:
                return
            event = GenerationAttemptEventV1(
                request_id=provider_correlation_id,
                attempt_id=attempt_id,
                role=role,
                retrieval_query=retrieval_query,
                context=context,
                result=result,
                input_candidate_chunk_ids=tuple(
                    candidate.chunk_id
                    for candidate in (
                        initial_pool if role == "initial" else current_pool
                    )
                ),
                input_candidates=(initial_pool if role == "initial" else current_pool),
                fused_candidates=(
                    initial_fused_candidates
                    if role == "initial"
                    else current_fused_candidates
                ),
                dense_candidates=(
                    initial_dense_candidates
                    if role == "initial"
                    else current_dense_candidates
                ),
                lexical_candidates=(
                    initial_lexical_candidates
                    if role == "initial"
                    else current_lexical_candidates
                ),
                context_latency_ms=context_latency_ms,
                generation_latency_ms=generation_latency_ms,
                rewrite_latency_ms=rewrite_latency_ms,
                logical_rewrite_call=(
                    recovery_observation_state is not None
                    and recovery_observation_state.get("rewrite_calls", 0) > 0
                ),
                rewriter_config_hash=(
                    build_conditional_recovery_rewriter_config_hash(
                        recovery_settings.rewriter
                    )
                    if role == "recovery"
                    else None
                ),
                rewrite_prompt_contract=(
                    CONDITIONAL_RECOVERY_REWRITE_PROMPT_V1
                    if role == "recovery"
                    else None
                ),
                rewriter_model=(
                    recovery_settings.rewriter.model if role == "recovery" else None
                ),
                failure_stage=failure_stage,
                failure_class=failure_class,
                grounded_dispatches=tuple(grounded_dispatches),
            )
            attempt_observer(event)
            grounded_dispatches.clear()

        retrieval_q = retrieval_question.strip()
        answer_q = answer_intent.strip()
        recovery_settings = self.settings.retrieval_recovery
        strategy = (
            recovery_settings.experimental_strategy
            if product_v2 and recovery_settings.enabled
            else None
        )
        if strategy is not None and (
            checkpoint is None
            or remaining_seconds is None
            or document_ids is None
            or not all(
                (
                    dense_index_id,
                    lexical_index_id,
                    dense_collection_name,
                    chunk_set_id,
                    corpus_id,
                )
            )
        ):
            raise GroundedAnswerError(
                "experimental recovery requires an admitted scope and deadline"
            )

        def assemble(**options):
            _cp("before_context")
            context_t0 = time.perf_counter()
            assemble_args = {
                "query": retrieval_q,
                "corpus_name": name,
                "check_ready": check_ready,
                "dense_index_id": dense_index_id,
                "dense_collection_name": dense_collection_name,
                "lexical_index_id": lexical_index_id,
                "chunk_set_id": chunk_set_id,
                "corpus_id": corpus_id,
                "snapshot_id": snapshot_id,
                "document_ids": document_ids,
                "source_name_by_document_id": source_name_by_document_id,
                "extra_terminology_records": extra_terminology_records,
            }
            if preferred_document_ids:
                assemble_args["preferred_document_ids"] = preferred_document_ids
            if strategy is not None:
                assemble_args.update(options)
            elif attempt_observer is not None and callable(
                options.get("capture_retrieval")
            ):
                # Private evaluation observation is orthogonal to recovery. It
                # records the same canonical retrieval branches for the
                # disabled baseline without enabling rewrite or candidate-pool
                # behavior.
                assemble_args["capture_retrieval"] = options["capture_retrieval"]
                if callable(options.get("capture_pool")):
                    assemble_args["capture_pool"] = options["capture_pool"]
            if (
                self.settings.retrieval_quality.complementary_evidence_enabled
                or self.settings.retrieval_quality.terminology_evidence_enabled
            ):
                assemble_args["checkpoint"] = checkpoint
            try:
                context = self._retrieve_context(**assemble_args)
            except HybridRerankContextError as exc:
                raise GroundedAnswerError(str(exc)) from exc
            if strategy is not None and (
                context.dense_index_id != dense_index_id
                or context.lexical_index_id != lexical_index_id
                or context.metadata.get("corpus_id") != corpus_id
                or context.metadata.get("chunk_set_id") != chunk_set_id
                or any(
                    unit.document_id not in document_ids
                    for unit in context.evidence_units
                )
            ):
                raise GroundedAnswerError(
                    "experimental recovery context binding mismatch"
                )
            return context, int((time.perf_counter() - context_t0) * 1000)

        initial_pool: tuple[HybridCandidate, ...] = ()
        current_pool: tuple[HybridCandidate, ...] = ()
        initial_pool_captured = False
        initial_dense_candidates: tuple[DenseCandidate, ...] = ()
        initial_lexical_candidates: tuple[LexicalCandidate, ...] = ()
        current_dense_candidates: tuple[DenseCandidate, ...] = ()
        current_lexical_candidates: tuple[LexicalCandidate, ...] = ()
        initial_fused_candidates: tuple[HybridCandidate, ...] = ()
        current_fused_candidates: tuple[HybridCandidate, ...] = ()
        initial_retrieval_captured = False

        def capture_pool(pool: tuple[HybridCandidate, ...]) -> None:
            nonlocal initial_pool, current_pool, initial_pool_captured
            current_pool = pool
            if not initial_pool_captured:
                initial_pool = pool
                initial_pool_captured = True

        def capture_retrieval(
            dense: tuple[DenseCandidate, ...],
            lexical: tuple[LexicalCandidate, ...],
            fused: tuple[HybridCandidate, ...],
        ) -> None:
            nonlocal initial_dense_candidates
            nonlocal initial_lexical_candidates
            nonlocal current_dense_candidates
            nonlocal current_lexical_candidates
            nonlocal initial_fused_candidates
            nonlocal current_fused_candidates
            nonlocal initial_retrieval_captured
            current_dense_candidates = dense
            current_lexical_candidates = lexical
            current_fused_candidates = fused
            if not initial_retrieval_captured:
                initial_dense_candidates = dense
                initial_lexical_candidates = lexical
                initial_fused_candidates = fused
                initial_retrieval_captured = True

        initial_context_started = time.perf_counter()
        try:
            initial_assemble_kwargs = {}
            if strategy is not None:
                initial_assemble_kwargs.update(
                    {"capture_pool": capture_pool, "checkpoint": checkpoint}
                )
            if attempt_observer is not None:
                initial_assemble_kwargs["capture_pool"] = capture_pool
                initial_assemble_kwargs["capture_retrieval"] = capture_retrieval
            context, context_ms = assemble(**initial_assemble_kwargs)
        except Exception as exc:
            observe_attempt(
                attempt_id="initial",
                role="initial",
                retrieval_query=retrieval_q,
                context=None,
                context_latency_ms=int(
                    (time.perf_counter() - initial_context_started) * 1000
                ),
                failure_stage="retrieval_or_assembly",
                failure_class=type(exc).__name__,
            )
            raise
        try:
            self._assert_context_invariants(context)
        except Exception as exc:
            observe_attempt(
                attempt_id="initial",
                role="initial",
                retrieval_query=retrieval_q,
                context=context,
                context_latency_ms=context_ms,
                failure_stage="context_validation",
                failure_class=type(exc).__name__,
            )
            raise

        # Slice 11C: formal sufficiency-v1 gate after assembly, before generation.
        try:
            initial_decision = evaluate_runtime_sufficiency(
                self.settings, evidence_units=context.evidence_units
            )
        except SufficiencyPolicyError as exc:
            raise GroundedAnswerError(str(exc)) from exc

        recovery_block: dict | None = None
        active_context = context
        active_context_ms = context_ms

        if (
            strategy is None
            and allow_recovery
            and not initial_decision.sufficient
            and self.settings.retrieval_recovery.enabled
        ):
            try:
                recovery = self._coordinator.run(
                    original_query=retrieval_q,
                    corpus_name=name,
                    initial_context=context,
                    initial_sufficiency=initial_decision,
                )
            except RecoveryRuntimeError as exc:
                raise GroundedAnswerError(
                    f"retrieval recovery failed: {exc}",
                    recovery_trace=(
                        None if exc.trace is None else exc.trace.to_diagnostics_block()
                    ),
                ) from exc
            if recovery.recovery_invoked and recovery.trace is not None:
                recovery_block = recovery.trace.to_diagnostics_block()
                active_context = recovery.context
                self._assert_context_invariants(active_context)
                # Provenance latency must match the active (recovered) context.
                active_context_ms = _context_latency_ms(active_context)

        repair_available = self.settings.generation.response_repair_enabled

        def consume_repair() -> bool:
            nonlocal repair_available
            available = repair_available
            repair_available = False
            return available

        def generate(
            active_context: HybridRerankContextResult,
            active_context_ms: int,
            *,
            attempt_id: str,
            role: str,
            attempt_query: str,
            rewrite_latency_ms: int | None = None,
        ) -> GroundedAnswerResult:
            generation_started = time.perf_counter()
            try:
                _cp("after_context")
            except Exception as exc:
                observe_attempt(
                    attempt_id=attempt_id,
                    role=role,
                    retrieval_query=attempt_query,
                    context=active_context,
                    context_latency_ms=active_context_ms,
                    rewrite_latency_ms=rewrite_latency_ms,
                    failure_stage="context_boundary",
                    failure_class=type(exc).__name__,
                )
                raise
            provenance = GenerationContextProvenance(
                context_config_hash=active_context.context_config_hash,
                dense_index_id=active_context.dense_index_id,
                lexical_index_id=active_context.lexical_index_id,
                fusion_config_hash=active_context.fusion_config_hash,
                reranker_config_hash=active_context.reranker_config_hash,
                chunk_set_id=(active_context.metadata or {}).get("chunk_set_id"),
                context_latency_ms=active_context_ms,
                context_breakdown=(active_context.metadata or {}).get("latency_ms"),
                reranker_execution=(active_context.metadata or {}).get(
                    "reranker_execution"
                ),
                candidate_chunk_ids=(active_context.metadata or {}).get(
                    "input_pool_chunk_ids"
                ),
                reranked_candidate_chunk_ids=(active_context.metadata or {}).get(
                    "reranked_candidate_chunk_ids"
                ),
                reranked_candidate_scores=(active_context.metadata or {}).get(
                    "reranked_candidate_scores"
                ),
            )
            try:
                _cp("before_generation")
            except Exception as exc:
                observe_attempt(
                    attempt_id=attempt_id,
                    role=role,
                    retrieval_query=attempt_query,
                    context=active_context,
                    context_latency_ms=active_context_ms,
                    rewrite_latency_ms=rewrite_latency_ms,
                    failure_stage="before_generation",
                    failure_class=type(exc).__name__,
                )
                raise
            scoped_names = source_name_by_document_id
            if document_ids is not None and source_name_by_document_id is not None:
                scoped_names = {
                    doc_id: name
                    for doc_id, name in source_name_by_document_id.items()
                    if doc_id in document_ids
                }
            try:
                if product_v2:
                    result = self._executor.execute(
                        corpus_name=name,
                        evidence_units=list(active_context.evidence_units),
                        context_provenance=provenance,
                        check_ready=False,
                        source_name_by_document_id=scoped_names,
                        retrieval_question=retrieval_q,
                        answer_intent=answer_q,
                        product_v2=True,
                        **(
                            {"consume_repair": consume_repair}
                            if repair_available
                            else {}
                        ),
                        **(
                            {"observe_dispatch": grounded_dispatches.append}
                            if attempt_observer is not None
                            else {}
                        ),
                        checkpoint=checkpoint,
                        remaining_seconds=remaining_seconds,
                        provider_submission_started=provider_submission_started,
                        provider_correlation_id=provider_correlation_id,
                    )
                else:
                    # Legacy v1: generation answers answer_intent (historically = query).
                    result = self._executor.execute(
                        query=answer_q,
                        corpus_name=name,
                        evidence_units=list(active_context.evidence_units),
                        context_provenance=provenance,
                        check_ready=False,
                        source_name_by_document_id=scoped_names,
                    )
            except ProviderSubmissionBudgetExceeded as exc:
                observe_attempt(
                    attempt_id=attempt_id,
                    role=role,
                    retrieval_query=attempt_query,
                    context=active_context,
                    context_latency_ms=active_context_ms,
                    generation_latency_ms=int(
                        (time.perf_counter() - generation_started) * 1000
                    ),
                    rewrite_latency_ms=rewrite_latency_ms,
                    failure_stage="provider_budget_generation",
                    failure_class=type(exc).__name__,
                )
                raise
            except GroundedGenerationError as exc:
                observe_attempt(
                    attempt_id=attempt_id,
                    role=role,
                    retrieval_query=attempt_query,
                    context=active_context,
                    context_latency_ms=active_context_ms,
                    generation_latency_ms=int(
                        (time.perf_counter() - generation_started) * 1000
                    ),
                    rewrite_latency_ms=rewrite_latency_ms,
                    failure_stage="generation",
                    failure_class=type(exc).__name__,
                )
                raise GroundedAnswerError(str(exc)) from exc
            observe_attempt(
                attempt_id=attempt_id,
                role=role,
                retrieval_query=attempt_query,
                context=active_context,
                result=result,
                context_latency_ms=active_context_ms,
                generation_latency_ms=int(
                    (time.perf_counter() - generation_started) * 1000
                ),
                rewrite_latency_ms=rewrite_latency_ms,
            )
            _cp("after_generation")

            return result

        result = generate(
            active_context,
            active_context_ms,
            attempt_id="initial",
            role="initial",
            attempt_query=retrieval_q,
        )
        eligible = result.abstention_reason == "empty_context" or (
            result.abstention_reason == "model_abstain"
            and result.product_abstention_reason == "insufficient_support"
        )
        if strategy is not None and eligible:
            assert remaining_seconds is not None
            trigger = (
                "empty-context-v1"
                if result.abstention_reason == "empty_context"
                else "validated-insufficient-support-v1"
            )
            recovery_block = {
                "attempt_id": f"rra_{uuid.uuid4().hex}",
                "trigger": trigger,
                "strategy": strategy,
                "rewrite_calls": 0,
                "rewriter_provider_submission_count": 0,
                "rewritten_query": None,
                "rewritten_query_sha256": None,
                "retrieval_attempts": 0,
                "additional_generation_submissions": 0,
            }
            recovery_observation_state = recovery_block
            recovery_block["rewriter_provider"] = "openai_compatible"
            recovery_block["rewriter_model"] = recovery_settings.rewriter.model
            recovery_block["rewriter_config_hash"] = (
                build_conditional_recovery_rewriter_config_hash(
                    recovery_settings.rewriter
                )
            )
            rewrite_started = time.perf_counter()
            try:
                recovery_checkpoint("before_recovery_rewrite", recovery_block)
            except Exception as exc:
                recovery_block["failure_stage"] = "before_rewrite"
                recovery_block["failure_class"] = type(exc).__name__
                recovery_block["rewrite_latency_ms"] = 0
                observe_attempt(
                    attempt_id=recovery_block["attempt_id"],
                    role="recovery",
                    retrieval_query=retrieval_q,
                    context=None,
                    rewrite_latency_ms=0,
                    failure_stage="before_rewrite",
                    failure_class=type(exc).__name__,
                )
                try:
                    exc.recovery_trace = dict(recovery_block)
                except AttributeError:
                    pass
                raise
            budget = remaining_seconds()
            if budget < 10:
                recovery_block["skip_reason"] = "insufficient_remaining_budget"
                recovery_block["rewrite_latency_ms"] = 0
                observe_attempt(
                    attempt_id=recovery_block["attempt_id"],
                    role="recovery",
                    retrieval_query=retrieval_q,
                    context=None,
                    rewrite_latency_ms=0,
                    failure_stage="rewrite_skipped",
                    failure_class="insufficient_remaining_budget",
                )
            else:
                rewriter = OpenAICompatibleRecoveryRewriter(self.settings)

                def rewriter_submission_started() -> None:
                    if recovery_provider_submission_started is not None:
                        recovery_provider_submission_started()
                    recovery_block["rewriter_provider_submission_count"] += 1

                try:
                    recovery_block["rewrite_calls"] = 1
                    rewritten = rewriter.rewrite_bound_query(
                        retrieval_q,
                        budget,
                        attempt_id=recovery_block["attempt_id"],
                        provider_submission_started=rewriter_submission_started,
                    ).strip()
                    recovery_block["rewritten_query"] = (
                        rewritten if len(rewritten) <= 512 else None
                    )
                    recovery_block["rewritten_query_sha256"] = hashlib.sha256(
                        rewritten.encode("utf-8")
                    ).hexdigest()
                    recovery_block["rewrite_latency_ms"] = int(
                        (time.perf_counter() - rewrite_started) * 1000
                    )
                except ProviderSubmissionBudgetExceeded as exc:
                    recovery_block["failure_stage"] = "provider_submission_budget"
                    recovery_block["failure_class"] = type(exc).__name__
                    recovery_block["rewrite_latency_ms"] = int(
                        (time.perf_counter() - rewrite_started) * 1000
                    )
                    observe_attempt(
                        attempt_id=recovery_block["attempt_id"],
                        role="recovery",
                        retrieval_query=retrieval_q,
                        context=None,
                        rewrite_latency_ms=recovery_block["rewrite_latency_ms"],
                        failure_stage="provider_budget_rewriter",
                        failure_class=type(exc).__name__,
                    )
                    raise
                except RecoveryRewriteError as exc:
                    recovery_block["failure_stage"] = "rewrite"
                    recovery_block["failure_class"] = exc.failure_reason
                    if exc.provider_http_status is not None:
                        recovery_block["provider_http_status"] = (
                            exc.provider_http_status
                        )
                    recovery_block["rewrite_latency_ms"] = int(
                        (time.perf_counter() - rewrite_started) * 1000
                    )
                    observe_attempt(
                        attempt_id=recovery_block["attempt_id"],
                        role="recovery",
                        retrieval_query=retrieval_q,
                        context=None,
                        rewrite_latency_ms=recovery_block["rewrite_latency_ms"],
                        failure_stage="rewrite",
                        failure_class=exc.failure_reason,
                    )
                    raise GroundedAnswerError(
                        "experimental recovery rewrite failed",
                        recovery_trace=recovery_block,
                    ) from exc
                finally:
                    rewriter.close()
                try:
                    recovery_checkpoint("after_recovery_rewrite", recovery_block)
                except Exception as exc:
                    recovery_block["failure_stage"] = "after_rewrite"
                    recovery_block["failure_class"] = type(exc).__name__
                    observe_attempt(
                        attempt_id=recovery_block["attempt_id"],
                        role="recovery",
                        retrieval_query=rewritten,
                        context=None,
                        rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                        failure_stage="after_rewrite",
                        failure_class=type(exc).__name__,
                    )
                    try:
                        exc.recovery_trace = dict(recovery_block)
                    except AttributeError:
                        pass
                    raise
                if (
                    not rewritten
                    or len(rewritten) > 512
                    or rewritten.casefold() == retrieval_q.casefold()
                ):
                    recovery_block["skip_reason"] = "invalid_or_unchanged_rewrite"
                    observe_attempt(
                        attempt_id=recovery_block["attempt_id"],
                        role="recovery",
                        retrieval_query=rewritten,
                        context=None,
                        rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                        failure_stage="rewrite_validation",
                        failure_class="invalid_or_unchanged_rewrite",
                    )
                elif remaining_seconds() < 10:
                    recovery_block["skip_reason"] = "insufficient_remaining_budget"
                    observe_attempt(
                        attempt_id=recovery_block["attempt_id"],
                        role="recovery",
                        retrieval_query=rewritten,
                        context=None,
                        rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                        failure_stage="retrieval_skipped",
                        failure_class="insufficient_remaining_budget",
                    )
                else:
                    recovery_block["retrieval_attempts"] = 1
                    current_pool = ()
                    current_dense_candidates = ()
                    current_lexical_candidates = ()
                    current_fused_candidates = ()
                    recovery_context_started = time.perf_counter()
                    try:
                        recovered, recovered_ms = assemble(
                            search_query=rewritten,
                            original_pool=initial_pool if strategy == "r2" else (),
                            checkpoint=checkpoint,
                            capture_pool=capture_pool,
                            capture_retrieval=(
                                capture_retrieval
                                if attempt_observer is not None
                                else None
                            ),
                        )
                    except Exception as exc:
                        recovery_block["failure_stage"] = "retrieval_or_assembly"
                        recovery_block["failure_class"] = type(exc).__name__
                        try:
                            exc.recovery_trace = dict(recovery_block)
                        except AttributeError:
                            pass
                        observe_attempt(
                            attempt_id=recovery_block["attempt_id"],
                            role="recovery",
                            retrieval_query=rewritten,
                            context=None,
                            context_latency_ms=int(
                                (time.perf_counter() - recovery_context_started) * 1000
                            ),
                            rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                            failure_stage="retrieval_or_assembly",
                            failure_class=type(exc).__name__,
                        )
                        raise
                    try:
                        self._assert_context_invariants(recovered)
                    except Exception as exc:
                        observe_attempt(
                            attempt_id=recovery_block["attempt_id"],
                            role="recovery",
                            retrieval_query=rewritten,
                            context=recovered,
                            context_latency_ms=recovered_ms,
                            rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                            failure_stage="context_validation",
                            failure_class=type(exc).__name__,
                        )
                        raise
                    if not recovered.evidence_units:
                        recovery_block["skip_reason"] = "empty_recovered_context"
                        observe_attempt(
                            attempt_id=recovery_block["attempt_id"],
                            role="recovery",
                            retrieval_query=rewritten,
                            context=recovered,
                            rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                            failure_stage="empty_retrieval",
                            failure_class="empty_recovered_context",
                        )
                    elif remaining_seconds() < 10:
                        recovery_block["skip_reason"] = "insufficient_remaining_budget"
                        observe_attempt(
                            attempt_id=recovery_block["attempt_id"],
                            role="recovery",
                            retrieval_query=rewritten,
                            context=recovered,
                            rewrite_latency_ms=recovery_block.get("rewrite_latency_ms"),
                            failure_stage="generation_skipped",
                            failure_class="insufficient_remaining_budget",
                        )
                    else:
                        recovery_block["additional_generation_submissions"] = 1
                        try:
                            second = generate(
                                recovered,
                                recovered_ms,
                                attempt_id=recovery_block["attempt_id"],
                                role="recovery",
                                attempt_query=rewritten,
                                rewrite_latency_ms=recovery_block.get(
                                    "rewrite_latency_ms"
                                ),
                            )
                        except Exception as exc:
                            recovery_block["failure_stage"] = "generation"
                            recovery_block["failure_class"] = type(exc).__name__
                            try:
                                exc.recovery_trace = dict(recovery_block)
                            except AttributeError:
                                pass
                            raise
                        if second.status == "answered":
                            result = second
                            recovery_block["outcome"] = "recovered_answer"
                        elif second.status == "insufficient_evidence":
                            recovery_block["outcome"] = "insufficient_support_remained"
                        else:
                            result = second
                            recovery_block["outcome"] = second.status
                            recovery_block["failure_stage"] = (
                                "generation_validation"
                                if second.status == "citation_invalid"
                                else "generation"
                            )
                            recovery_block["failure_class"] = (
                                second.generation_failure_reason or second.status
                            )
                        second_diagnostics = second.diagnostics or {}
                        second_trace = second_diagnostics.get("trace_diagnostics")
                        if isinstance(second_trace, dict):
                            attempts = second_trace.get("generation_attempts")
                            if isinstance(attempts, list):
                                recovery_block["generation_attempts"] = attempts
                            provider_http_status = second_trace.get(
                                "provider_http_status"
                            )
                            if isinstance(provider_http_status, int):
                                recovery_block["provider_http_status"] = (
                                    provider_http_status
                                )
                            provider_failure = second_trace.get(
                                "provider_failure_class"
                            )
                            if isinstance(provider_failure, str):
                                recovery_block["failure_stage"] = "generation"
                                recovery_block["failure_class"] = provider_failure
                        else:
                            recovery_block["outcome"] = "insufficient_support_remained"

        if recovery_block is not None:
            if recovery_block.get("outcome") is None:
                recovery_block["outcome"] = (
                    "skipped"
                    if recovery_block.get("skip_reason") is not None
                    else "completed_without_replacement"
                )
            diagnostics = dict(result.diagnostics or {})
            diagnostics["retrieval_recovery"] = recovery_block
            if strategy is not None and isinstance(
                diagnostics.get("trace_diagnostics"), dict
            ):
                diagnostics["trace_diagnostics"] = {
                    **diagnostics["trace_diagnostics"],
                    "conditional_recovery": recovery_block,
                }
            result = result.model_copy(update={"diagnostics": diagnostics})
        return result

    def _assert_context_invariants(self, context: HybridRerankContextResult) -> None:
        joined = "\n\n".join(unit.text for unit in context.evidence_units)
        if context.assembled_text != joined:
            raise GroundedAnswerError(
                "Slice 7 context invariant violated: assembled_text does not match evidence units"
            )
        if not context.evidence_units and (
            context.assembled_text != "" or context.context_token_count != 0
        ):
            raise GroundedAnswerError("Slice 7 empty-context invariant violated")

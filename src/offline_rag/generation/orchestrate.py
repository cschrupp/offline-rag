"""GroundedAnswerOrchestrator — public Slice 8 query path."""

from __future__ import annotations

import hashlib
import time
import uuid
from collections.abc import Callable, Mapping

from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import (
    HybridRerankContextAssembler,
    HybridRerankContextError,
)
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.domain.indexing import HybridCandidate, HybridRerankContextResult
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
from offline_rag.ingestion.discovery import validate_corpus_name
from offline_rag.recovery.coordinator import RecoveryCoordinator, RecoveryRuntimeError
from offline_rag.recovery.rewrite_config_hash import (
    build_recovery_rewriter_config_hash,
)
from offline_rag.recovery.rewrite_contracts import (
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
        context_assembler: HybridRerankContextAssembler | None = None,
        generator: Generator | None = None,
        executor: GroundedGenerationExecutor | None = None,
        recovery_rewriter: RecoveryRewriter | None = None,
        recovery_coordinator: RecoveryCoordinator | None = None,
    ) -> None:
        self.settings = settings
        self._assembler = context_assembler or HybridRerankContextAssembler(settings)
        self._owned_assembler = context_assembler is None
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
            context_assembler=self._assembler,
            rewriter=recovery_rewriter,
        )

    def close(self) -> None:
        if self._owned_coordinator:
            self._coordinator.close()
        if self._owned_assembler:
            self._assembler.close()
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
        document_ids: frozenset[str] | None = None,
        checkpoint: Callable[[str], None] | None = None,
        remaining_seconds: Callable[[], float] | None = None,
        provider_invocation_started: Callable[[], None] | None = None,
        provider_correlation_id: str | None = None,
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
            document_ids=document_ids,
            checkpoint=checkpoint,
            remaining_seconds=remaining_seconds,
            provider_invocation_started=provider_invocation_started,
            provider_correlation_id=provider_correlation_id,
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
        document_ids: frozenset[str] | None = None,
        checkpoint: Callable[[str], None] | None = None,
        remaining_seconds: Callable[[], float] | None = None,
        provider_invocation_started: Callable[[], None] | None = None,
        provider_correlation_id: str | None = None,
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
                "document_ids": document_ids,
            }
            if strategy is not None:
                assemble_args.update(options)
            try:
                context = self._assembler.assemble(**assemble_args)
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

        original_pool: tuple[HybridCandidate, ...] = ()

        def capture_pool(pool: tuple[HybridCandidate, ...]) -> None:
            nonlocal original_pool
            original_pool = pool

        context, context_ms = assemble(
            **(
                {"capture_pool": capture_pool, "checkpoint": checkpoint}
                if strategy
                else {}
            )
        )
        self._assert_context_invariants(context)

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

        def generate(
            active_context: HybridRerankContextResult, active_context_ms: int
        ) -> GroundedAnswerResult:
            _cp("after_context")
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
            _cp("before_generation")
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
                        checkpoint=checkpoint,
                        remaining_seconds=remaining_seconds,
                        provider_invocation_started=provider_invocation_started,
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
            except GroundedGenerationError as exc:
                raise GroundedAnswerError(str(exc)) from exc
            _cp("after_generation")

            return result

        result = generate(active_context, active_context_ms)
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
                "retrieval_attempts": 0,
                "additional_generation_submissions": 0,
            }
            recovery_block["rewriter_provider"] = "openai_compatible"
            recovery_block["rewriter_model"] = recovery_settings.rewriter.model
            recovery_block["rewriter_config_hash"] = (
                build_recovery_rewriter_config_hash(recovery_settings.rewriter)
            )
            recovery_checkpoint("before_recovery_rewrite", recovery_block)
            budget = remaining_seconds()
            if budget < 10:
                recovery_block["skip_reason"] = "insufficient_remaining_budget"
            else:
                rewriter = OpenAICompatibleRecoveryRewriter(self.settings)
                try:
                    recovery_block["rewrite_calls"] = 1
                    rewritten = rewriter.rewrite_bound_query(
                        retrieval_q,
                        budget,
                        attempt_id=recovery_block["attempt_id"],
                    ).strip()
                except RecoveryRewriteError as exc:
                    recovery_block["failure_stage"] = "rewrite"
                    recovery_block["failure_class"] = exc.failure_reason
                    if exc.provider_http_status is not None:
                        recovery_block["provider_http_status"] = (
                            exc.provider_http_status
                        )
                    raise GroundedAnswerError(
                        "experimental recovery rewrite failed",
                        recovery_trace=recovery_block,
                    ) from exc
                finally:
                    rewriter.close()
                recovery_checkpoint("after_recovery_rewrite", recovery_block)
                if (
                    not rewritten
                    or len(rewritten) > 512
                    or rewritten.casefold() == retrieval_q.casefold()
                ):
                    recovery_block["skip_reason"] = "invalid_or_unchanged_rewrite"
                elif remaining_seconds() < 10:
                    recovery_block["skip_reason"] = "insufficient_remaining_budget"
                else:
                    recovery_block["rewritten_query_sha256"] = hashlib.sha256(
                        rewritten.encode("utf-8")
                    ).hexdigest()
                    recovery_block["retrieval_attempts"] = 1
                    try:
                        recovered, recovered_ms = assemble(
                            search_query=rewritten,
                            original_pool=original_pool if strategy == "r2" else (),
                            checkpoint=checkpoint,
                        )
                    except Exception as exc:
                        recovery_block["failure_stage"] = "retrieval_or_assembly"
                        recovery_block["failure_class"] = type(exc).__name__
                        try:
                            exc.recovery_trace = dict(recovery_block)
                        except AttributeError:
                            pass
                        raise
                    self._assert_context_invariants(recovered)
                    if not recovered.evidence_units:
                        recovery_block["skip_reason"] = "empty_recovered_context"
                    elif remaining_seconds() < 10:
                        recovery_block["skip_reason"] = "insufficient_remaining_budget"
                    else:
                        recovery_block["additional_generation_submissions"] = 1
                        try:
                            second = generate(recovered, recovered_ms)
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

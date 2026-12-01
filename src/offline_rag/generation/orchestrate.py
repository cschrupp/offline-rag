"""GroundedAnswerOrchestrator — public Slice 8 query path."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping

from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import (
    HybridRerankContextAssembler,
    HybridRerankContextError,
)
from offline_rag.domain.generation import GroundedAnswerResult
from offline_rag.domain.indexing import HybridRerankContextResult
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
from offline_rag.recovery.rewrite_contracts import RecoveryRewriter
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
        product_v2: bool = False,
        context_override: HybridRerankContextResult | None = None,
        required_information: list[tuple[str, str]] | None = None,
        allow_transient_generation_retry: bool = True,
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

        retrieval_q = retrieval_question.strip()
        answer_q = answer_intent.strip()
        if context_override is None:
            _cp("before_context")
            context_t0 = time.perf_counter()
            try:
                context = self._assembler.assemble(
                    query=retrieval_q,
                    corpus_name=name,
                    check_ready=check_ready,
                    dense_index_id=dense_index_id,
                    dense_collection_name=dense_collection_name,
                    lexical_index_id=lexical_index_id,
                    chunk_set_id=chunk_set_id,
                    corpus_id=corpus_id,
                    document_ids=document_ids,
                )
            except HybridRerankContextError as exc:
                raise GroundedAnswerError(str(exc)) from exc
            context_ms = int((time.perf_counter() - context_t0) * 1000)
        else:
            context = context_override
            latency = (context.metadata or {}).get("latency_ms", {})
            context_ms = (
                int(latency.get("total", 0)) if isinstance(latency, dict) else 0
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
            allow_recovery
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
        raw_plan_trace = (active_context.metadata or {}).get("query_plan_trace")
        query_plan_trace = raw_plan_trace if isinstance(raw_plan_trace, dict) else None
        unrepresented_requirement_ids: list[str] = []
        if query_plan_trace is not None:
            raw_unrepresented = query_plan_trace.get("unrepresented_requirement_ids")
            if not isinstance(raw_unrepresented, list) or any(
                not isinstance(item, str) or not item for item in raw_unrepresented
            ):
                raise GroundedAnswerError(
                    "planned context has invalid requirement coverage metadata"
                )
            unrepresented_requirement_ids = list(raw_unrepresented)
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
                    required_information=required_information,
                    unrepresented_requirement_ids=unrepresented_requirement_ids,
                    query_plan_trace=query_plan_trace,
                    allow_transient_generation_retry=allow_transient_generation_retry,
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

        if recovery_block is not None:
            diagnostics = dict(result.diagnostics or {})
            diagnostics["retrieval_recovery"] = recovery_block
            result = result.model_copy(update={"diagnostics": diagnostics})
        if isinstance(query_plan_trace, dict):
            diagnostics = dict(result.diagnostics or {})
            trace = diagnostics.get("trace_diagnostics")
            trace = dict(trace) if isinstance(trace, dict) else {}
            trace["query_plan_trace"] = query_plan_trace
            diagnostics["trace_diagnostics"] = trace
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

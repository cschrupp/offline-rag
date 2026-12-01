"""Conversation turn orchestration (A2-D05 / A2-D05b)."""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import Any, Literal

from offline_rag.app.conversation.prior_turns import PriorTurn, validate_prior_turns
from offline_rag.app.conversation.resolver import (
    RESOLVER_PROMPT_CONTRACT_ID,
    resolve_conversation_context,
)
from offline_rag.app.conversation.traces import (
    ConversationTraceRecord,
    ConversationTraceStore,
    allocate_conversation_trace_id,
)
from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.operations import OperationHandle
from offline_rag.app.query import (
    _enrich_workspace_citations,
    _resolve_workspace_source_scope,
    normalize_product_question,
    run_bound_snapshot_query,
)
from offline_rag.app.runtime import ApplicationRuntime
from offline_rag.app.snapshot import PRODUCT_MODE_GROUNDED_V1, CorpusReadSnapshot
from offline_rag.app.traces import (
    ProductTraceDiagnosticSummary,
    ProductTraceSourceScope,
)
from offline_rag.app.workspace.memory import WorkspaceMemory
from offline_rag.app.workspace.models import (
    WorkspaceRecord,
    WorkspaceRevision,
    WorkspaceStatus,
)
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.query_planning.contracts import (
    QueryPlanningProposalV1,
    QueryPlanV1,
    bind_query_plan,
)
from offline_rag.query_planning.orchestration import standalone_recovery_eligible
from offline_rag.query_planning.planner import (
    QueryPlanningProviderError,
    run_query_planner,
)

logger = logging.getLogger(__name__)

ConversationSuccessStatus = Literal[
    "answered",
    "insufficient_evidence",
    "model_abstain",
    "clarification_required",
]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _bind_query_plan(
    proposal: QueryPlanningProposalV1 | None,
    *,
    original_question: str,
    resolved_context: str,
    prepared: PreparedConversationTurn,
    anchor_budget: int,
) -> QueryPlanV1 | None:
    if proposal is None or proposal.decision == "no_recovery":
        return None
    if len(proposal.requirements) > anchor_budget:
        return None
    scope = prepared.source_scope.model_dump(mode="json")
    return bind_query_plan(
        proposal,
        original_question=original_question,
        resolved_context=resolved_context,
        workspace_id=prepared.record.workspace_id,
        workspace_revision=int(prepared.record.revision),
        snapshot_id=prepared.snapshot.snapshot_id,
        source_scope=scope,
    )


def _plan_has_new_retrieval_path(
    plan: QueryPlanV1 | None, *, current_retrieval_question: str
) -> bool:
    if plan is None:
        return False
    current = " ".join(current_retrieval_question.casefold().split())
    return any(
        " ".join(item.retrieval_query.casefold().split()) != current
        for item in plan.requirements
    )


def _resolver_diagnostic_summary(
    diagnostics: dict[str, Any] | None,
) -> ProductTraceDiagnosticSummary | None:
    if not diagnostics:
        return None
    try:
        return ProductTraceDiagnosticSummary.model_validate(
            {"phase": "conversation_resolution", **diagnostics}
        )
    except TypeError, ValueError:
        return None


@dataclass(frozen=True, slots=True)
class ConversationTurnResponse:
    workspace_id: str
    workspace_revision: WorkspaceRevision
    snapshot_id: str
    product_mode_id: str
    conversation_trace_id: str
    query_trace_id: str | None
    status: ConversationSuccessStatus
    abstention_reason: str | None
    question: str
    retrieval_question: str | None
    context_used: bool
    answer: str | None
    answer_blocks: list[dict[str, Any]]
    citations: list[dict[str, Any]]
    answer_origin: Literal["sources", "conversation"] = "sources"

    recovery_diagnostics: dict[str, int | bool] | None = None
    recovery_notice: str | None = None
    memory_capture_status: (
        Literal["captured", "already_captured", "paused", "not_captured", "unavailable"]
        | None
    ) = None
    bound_evidence_texts: dict[str, str] | None = None
    retrieved_leads: list[dict[str, Any]] | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "workspace_id": self.workspace_id,
            "workspace_revision": self.workspace_revision,
            "snapshot_id": self.snapshot_id,
            "product_mode_id": self.product_mode_id,
            "conversation_trace_id": self.conversation_trace_id,
            "query_trace_id": self.query_trace_id,
            "status": self.status,
            "abstention_reason": self.abstention_reason,
            "question": self.question,
            "retrieval_question": self.retrieval_question,
            "context_used": self.context_used,
            "answer": self.answer,
            "answer_blocks": self.answer_blocks,
            "citations": self.citations,
            "answer_origin": self.answer_origin,
            **(
                {"recovery_diagnostics": self.recovery_diagnostics}
                if self.recovery_diagnostics is not None
                else {}
            ),
            **(
                {"recovery_notice": self.recovery_notice}
                if self.recovery_notice is not None
                else {}
            ),
            **(
                {"memory_capture_status": self.memory_capture_status}
                if self.memory_capture_status is not None
                else {}
            ),
            **(
                {"retrieved_leads": self.retrieved_leads}
                if self.retrieved_leads is not None
                else {}
            ),
        }


def _commit_conversation_trace(
    store: ConversationTraceStore, record: ConversationTraceRecord
) -> None:
    try:
        store.commit(record)
    except AppError:
        logger.warning(
            "conversation trace persistence failed trace=%s",
            record.conversation_trace_id,
        )
        raise AppError(ErrorCode.INTERNAL_ERROR)
    except Exception as exc:
        logger.warning(
            "conversation trace persistence failed trace=%s",
            record.conversation_trace_id,
        )
        raise AppError(ErrorCode.INTERNAL_ERROR) from exc


@dataclass(frozen=True, slots=True)
class PreparedConversationTurn:
    question: str
    prior_turns: tuple[PriorTurn, ...]
    record: WorkspaceRecord
    snapshot: CorpusReadSnapshot
    source_scope: ProductTraceSourceScope
    selected_logical: frozenset[str]
    document_scope: frozenset[str]


def validate_conversation_request(
    question: str, prior_turns: object
) -> tuple[str, tuple[PriorTurn, ...]]:
    validated_prior = validate_prior_turns(prior_turns)
    return normalize_product_question(question), validated_prior


def prepare_conversation_turn(
    runtime: ApplicationRuntime,
    *,
    workspace_id: str,
    validated: tuple[str, tuple[PriorTurn, ...]],
    source_ids: list[str] | None,
    control: OperationHandle | None = None,
) -> PreparedConversationTurn:
    # 3–4. Resolve + validate workspace.
    store = WorkspaceStore(runtime.settings)
    record = store.get(workspace_id)
    if (
        record.status is not WorkspaceStatus.ACTIVE
        or record.current_snapshot_id is None
    ):
        raise AppError(
            ErrorCode.WORKSPACE_NOT_READY,
            details=SafeErrorDetails(
                workspace_id=workspace_id,
                reason="workspace_empty"
                if record.status is WorkspaceStatus.EMPTY
                else "workspace_no_current_publication",
            ),
        )

    # 5–6. Capture admitted revision + snapshot (immutable for this turn).
    admitted_snapshot_id = record.current_snapshot_id

    # 7–8. Resolve logical sources → document scope against admitted record.
    source_scope, selected_logical, document_scope = _resolve_workspace_source_scope(
        record, source_ids=source_ids
    )

    # 9. Bind immutable snapshot (scientific publication identity).
    if control is not None:
        control.checkpoint("pre_resolve")
    snapshot = runtime.publication.resolve_snapshot(
        record.backing_corpus_name, admitted_snapshot_id
    )

    return PreparedConversationTurn(
        *validated, record, snapshot, source_scope, selected_logical, document_scope
    )


def execute_prepared_conversation_turn(
    runtime: ApplicationRuntime,
    prepared: PreparedConversationTurn,
    *,
    control: OperationHandle | None = None,
    owned: bool = False,
    capture_memory: bool = True,
) -> ConversationTurnResponse:
    normalized_question, validated_prior = prepared.question, prepared.prior_turns
    record, snapshot = prepared.record, prepared.snapshot
    workspace_id = record.workspace_id
    admitted_revision = record.revision
    admitted_snapshot_id = snapshot.snapshot_id
    source_scope = prepared.source_scope
    selected_logical = prepared.selected_logical
    document_scope = prepared.document_scope
    # 10. Allocate conversation orchestration trace (admission complete).
    conversation_trace_id = allocate_conversation_trace_id()
    created_at = datetime.now(tz=UTC)
    cstore = ConversationTraceStore(runtime.settings)

    # Intentionally do NOT re-read workspace for conflict after admission.
    # Concurrent mutation may change current revision/snapshot; this turn keeps
    # the admitted binding (A2-D05b Historical semantics).

    # 11. Resolver (after scientific state is bound).
    if control is not None:
        control.checkpoint("pre_resolver")
    try:
        resolver = resolve_conversation_context(
            runtime,
            prior_turns=validated_prior,
            current_question=normalized_question,
            checkpoint=None if control is None else control.checkpoint,
            remaining_seconds=(None if control is None else control.remaining_seconds),
        )
    except AppError as exc:
        raw_diagnostics = getattr(exc, "trace_diagnostics", None)
        diagnostic_summary = None
        if isinstance(raw_diagnostics, dict):
            try:
                diagnostic_summary = ProductTraceDiagnosticSummary.model_validate(
                    raw_diagnostics
                )
            except TypeError, ValueError:
                diagnostic_summary = None
        _commit_conversation_trace(
            cstore,
            ConversationTraceRecord(
                conversation_trace_id=conversation_trace_id,
                created_at=created_at,
                workspace_id=workspace_id,
                workspace_revision=int(admitted_revision),
                snapshot_id=admitted_snapshot_id,
                product_mode_id=PRODUCT_MODE_GROUNDED_V1,
                source_scope=source_scope,
                question_sha256=_sha256(normalized_question),
                question_char_count=len(normalized_question),
                prior_turn_count=len(validated_prior),
                resolver_invoked=True,
                resolver_prompt_contract_id=RESOLVER_PROMPT_CONTRACT_ID,
                resolver_outcome="failed",
                context_used=False,
                status="failed",
                query_trace_id=None,
                failure_code=str(exc.code),
                internal_diagnostics=diagnostic_summary,
            ),
        )
        raise AppError(
            exc.code,
            message=exc.message,
            trace_id=conversation_trace_id,
            retryable_override=exc.retryable,
        ) from exc

    if control is not None:
        control.checkpoint("post_resolver")

    turn_resolver_diagnostics = dict(resolver.diagnostics or {})

    if resolver.outcome == "clarification_required":
        if owned and control is not None:
            runtime.operations.claim_query_terminal(control)
        _commit_conversation_trace(
            cstore,
            ConversationTraceRecord(
                conversation_trace_id=conversation_trace_id,
                created_at=created_at,
                workspace_id=workspace_id,
                workspace_revision=int(admitted_revision),
                snapshot_id=admitted_snapshot_id,
                product_mode_id=PRODUCT_MODE_GROUNDED_V1,
                source_scope=source_scope,
                question_sha256=_sha256(normalized_question),
                question_char_count=len(normalized_question),
                prior_turn_count=len(validated_prior),
                resolver_invoked=resolver.resolver_invoked,
                resolver_prompt_contract_id=RESOLVER_PROMPT_CONTRACT_ID,
                resolver_outcome="clarification_required",
                retrieval_question_sha256=None,
                retrieval_question_char_count=None,
                context_used=resolver.context_used,
                status="clarification_required",
                query_trace_id=None,
                internal_diagnostics=_resolver_diagnostic_summary(resolver.diagnostics),
            ),
        )
        return ConversationTurnResponse(
            workspace_id=workspace_id,
            workspace_revision=admitted_revision,
            snapshot_id=admitted_snapshot_id,
            product_mode_id=PRODUCT_MODE_GROUNDED_V1,
            conversation_trace_id=conversation_trace_id,
            query_trace_id=None,
            status="clarification_required",
            abstention_reason="ambiguous_request",
            recovery_diagnostics={"source_count": len(source_scope.source_ids)},
            question=normalized_question,
            retrieval_question=None,
            context_used=resolver.context_used,
            answer=None,
            answer_blocks=[],
            citations=[],
        )

    assert resolver.retrieval_question is not None
    retrieval_question = resolver.retrieval_question
    answer_intent = normalized_question
    contextual_plan = None
    proposal = resolver.plan_proposal
    if (
        runtime.settings.query_planning.enabled
        and resolver.resolver_invoked
        and proposal is not None
    ):
        turn_resolver_diagnostics["query_plan_decision"] = proposal.decision
    if (
        runtime.settings.query_planning.enabled
        and resolver.resolver_invoked
        and proposal is not None
        and proposal.decision != "no_recovery"
    ):
        if len(proposal.requirements) > int(runtime.settings.context.anchor_k):
            turn_resolver_diagnostics["query_plan_failure"] = (
                "requirement_count_exceeds_anchor_budget"
            )
        else:
            contextual_plan = _bind_query_plan(
                proposal,
                original_question=normalized_question,
                resolved_context=retrieval_question,
                prepared=prepared,
                anchor_budget=int(runtime.settings.context.anchor_k),
            )

    # 12. Shared grounded query core against admitted snapshot/scope.
    if control is not None:
        control.checkpoint("pre_grounded")
    grounded_started = perf_counter()
    try:
        outcome = run_bound_snapshot_query(
            runtime,
            snapshot=snapshot,
            retrieval_question=retrieval_question,
            answer_intent=answer_intent,
            control=control,
            document_ids=document_scope,
            source_scope=source_scope,
            claim_terminal=(owned and not runtime.settings.query_planning.enabled),
            query_plan=contextual_plan,
        )
    except AppError as exc:
        resolver_diagnostics = None
        if resolver.diagnostics:
            try:
                resolver_diagnostics = ProductTraceDiagnosticSummary.model_validate(
                    {"phase": "conversation_resolution", **resolver.diagnostics}
                )
            except TypeError, ValueError:
                resolver_diagnostics = None
        _commit_conversation_trace(
            cstore,
            ConversationTraceRecord(
                conversation_trace_id=conversation_trace_id,
                created_at=created_at,
                workspace_id=workspace_id,
                workspace_revision=int(admitted_revision),
                snapshot_id=admitted_snapshot_id,
                product_mode_id=PRODUCT_MODE_GROUNDED_V1,
                source_scope=source_scope,
                question_sha256=_sha256(normalized_question),
                question_char_count=len(normalized_question),
                prior_turn_count=len(validated_prior),
                resolver_invoked=resolver.resolver_invoked,
                resolver_prompt_contract_id=RESOLVER_PROMPT_CONTRACT_ID,
                resolver_outcome=(
                    "bypassed" if not resolver.resolver_invoked else "resolved"
                ),
                retrieval_question_sha256=_sha256(retrieval_question),
                retrieval_question_char_count=len(retrieval_question),
                context_used=resolver.context_used,
                status="failed",
                query_trace_id=exc.trace_id,
                failure_code=str(exc.code),
                internal_diagnostics=resolver_diagnostics,
            ),
        )
        raise
    grounded_ended = perf_counter()

    if standalone_recovery_eligible(
        enabled=runtime.settings.query_planning.enabled,
        resolver_invoked=resolver.resolver_invoked,
        status=outcome.status,
        abstention_reason=outcome.abstention_reason,
        generation_attempt_count=outcome.generation_attempt_count,
    ):
        initial_outcome = outcome
        plan_started = perf_counter()
        plan_recovery_summary: dict[str, Any] = {
            "query_plan_initial_trace_id": initial_outcome.trace_id
        }
        try:
            resources = runtime.resources
            if resources is None or resources.generator_client is None:
                raise QueryPlanningProviderError("planner_unavailable")
            if control is not None:
                control.checkpoint("pre_semantic_query_planning")
            plan_call = run_query_planner(
                resources.generator_client,
                runtime.settings,
                original_question=normalized_question,
                resolved_context=retrieval_question,
                insufficient_support=True,
                checkpoint=None if control is None else control.checkpoint,
                remaining_seconds=(
                    None if control is None else control.remaining_seconds
                ),
            )
            proposal = plan_call.proposal
            plan_recovery_summary["query_plan_decision"] = proposal.decision
            plan_recovery_summary["query_plan_latency_ms"] = plan_call.latency_ms
            plan = _bind_query_plan(
                proposal,
                original_question=normalized_question,
                resolved_context=retrieval_question,
                prepared=prepared,
                anchor_budget=int(runtime.settings.context.anchor_k),
            )
            if proposal.decision == "no_recovery":
                plan_recovery_summary["query_plan_failure"] = "no_recovery"
            elif len(proposal.requirements) > int(runtime.settings.context.anchor_k):
                plan_recovery_summary["query_plan_failure"] = (
                    "requirement_count_exceeds_anchor_budget"
                )
            elif _plan_has_new_retrieval_path(
                plan, current_retrieval_question=retrieval_question
            ):
                if control is not None:
                    control.checkpoint("pre_planned_retrieval")
                recovery_outcome = run_bound_snapshot_query(
                    runtime,
                    snapshot=snapshot,
                    retrieval_question=retrieval_question,
                    answer_intent=answer_intent,
                    control=control,
                    document_ids=document_scope,
                    source_scope=source_scope,
                    claim_terminal=False,
                    query_plan=plan,
                    allow_transient_generation_retry=False,
                )
                plan_recovery_summary["query_plan_recovery_trace_id"] = (
                    recovery_outcome.trace_id
                )
                if recovery_outcome.status != "insufficient_evidence":
                    outcome = recovery_outcome
            elif plan is not None:
                plan_recovery_summary["query_plan_failure"] = "no_new_retrieval_path"
        except QueryPlanningProviderError as exc:
            plan_recovery_summary["query_plan_failure"] = exc.reason
        except AppError as exc:
            if exc.code in {
                ErrorCode.REQUEST_CANCELLED,
                ErrorCode.REQUEST_TIMEOUT,
                ErrorCode.GENERATION_TIMEOUT,
            }:
                raise
            if exc.trace_id:
                plan_recovery_summary["query_plan_recovery_trace_id"] = exc.trace_id
            plan_recovery_summary["query_plan_failure"] = str(exc.code)
        finally:
            plan_recovery_summary.setdefault(
                "query_plan_latency_ms",
                int((perf_counter() - plan_started) * 1000),
            )
        if control is not None:
            control.checkpoint("post_semantic_query_planning")
        turn_resolver_diagnostics.update(plan_recovery_summary)

    # Query-planning mode holds terminal ownership until the optional bounded
    # recovery has settled, then claims it exactly once before publication.
    if owned and control is not None and runtime.settings.query_planning.enabled:
        runtime.operations.claim_query_terminal(control)

    try:
        citations = _enrich_workspace_citations(
            outcome.citations,
            record=record,
            require_mapping=outcome.status == "answered",
            selected_source_ids=selected_logical,
        )
    except AppError:
        logger.warning(
            "conversation citation projection failed conversation_trace=%s query_trace=%s",
            conversation_trace_id,
            outcome.trace_id,
        )
        raise

    resolver_outcome_status = (
        "bypassed" if not resolver.resolver_invoked else "resolved"
    )
    _commit_conversation_trace(
        cstore,
        ConversationTraceRecord(
            conversation_trace_id=conversation_trace_id,
            created_at=created_at,
            workspace_id=workspace_id,
            workspace_revision=int(admitted_revision),
            snapshot_id=admitted_snapshot_id,
            product_mode_id=outcome.binding.product_mode_id,
            source_scope=source_scope,
            question_sha256=_sha256(normalized_question),
            question_char_count=len(normalized_question),
            prior_turn_count=len(validated_prior),
            resolver_invoked=resolver.resolver_invoked,
            resolver_prompt_contract_id=RESOLVER_PROMPT_CONTRACT_ID,
            resolver_outcome=resolver_outcome_status,
            retrieval_question_sha256=_sha256(retrieval_question),
            retrieval_question_char_count=len(retrieval_question),
            context_used=resolver.context_used,
            status=outcome.status,
            query_trace_id=outcome.trace_id,
            internal_diagnostics=_resolver_diagnostic_summary(
                turn_resolver_diagnostics
            ),
        ),
    )

    memory_capture_status: (
        Literal["captured", "already_captured", "paused", "not_captured", "unavailable"]
        | None
    ) = None
    if capture_memory:
        if outcome.status != "answered" or not outcome.answer or not citations:
            memory_capture_status = "not_captured"
        else:
            try:
                memory_capture_status = WorkspaceMemory(
                    runtime.settings, workspace_id
                ).capture(
                    event_id=conversation_trace_id,
                    question=normalized_question,
                    topic_question=retrieval_question,
                    answer=outcome.answer,
                    provenance={
                        "workspace_revision": int(admitted_revision),
                        "snapshot_id": outcome.binding.snapshot_id,
                        "source_scope": source_scope.model_dump(mode="json"),
                        "query_trace_id": outcome.trace_id,
                        "concept_highlights": list(
                            dict.fromkeys(
                                block["text"][:240]
                                for block in outcome.answer_blocks[:4]
                                if block.get("citation_refs")
                                and isinstance(block.get("text"), str)
                            )
                        )[:4],
                        "citations": [
                            {
                                key: citation.get(key)
                                for key in (
                                    "source_id",
                                    "source_version",
                                    "source_display_name",
                                    "document_id",
                                    "source_chunk_id",
                                    "evidence_unit_id",
                                )
                            }
                            for citation in citations
                        ],
                    },
                )
            except Exception:  # noqa: BLE001 - optional post-commit side effect
                memory_capture_status = "unavailable"
                logger.warning(
                    "workspace memory capture failed trace=%s", conversation_trace_id
                )

    logger.info(
        "workspace turn phases query_trace=%s grounded_ms=%.0f postprocess_ms=%.0f",
        outcome.trace_id,
        (grounded_ended - grounded_started) * 1000,
        (perf_counter() - grounded_ended) * 1000,
    )
    return ConversationTurnResponse(
        workspace_id=workspace_id,
        workspace_revision=admitted_revision,
        snapshot_id=outcome.binding.snapshot_id,
        product_mode_id=outcome.binding.product_mode_id,
        conversation_trace_id=conversation_trace_id,
        query_trace_id=outcome.trace_id,
        status=outcome.status,
        abstention_reason=outcome.abstention_reason,
        recovery_diagnostics=(
            {
                **(outcome.recovery_diagnostics or {}),
                "source_count": len(source_scope.source_ids),
            }
            if outcome.status != "answered"
            else None
        ),
        recovery_notice=(
            "A brief local model connection issue occurred. Seneca retried once "
            "using the same selected-source evidence."
            if outcome.transient_generation_recovered
            else None
        ),
        memory_capture_status=memory_capture_status,
        question=normalized_question,
        retrieval_question=retrieval_question,
        context_used=resolver.context_used,
        answer=outcome.answer,
        answer_blocks=outcome.answer_blocks,
        citations=citations,
        bound_evidence_texts=outcome.evidence_unit_texts,
        retrieved_leads=_bind_retrieved_leads(
            outcome.retrieved_leads,
            record=record,
            selected_document_ids=document_scope,
            workspace_revision=int(admitted_revision),
        ),
    )


def _bind_retrieved_leads(
    leads: list[dict[str, Any]] | None,
    *,
    record: WorkspaceRecord,
    selected_document_ids: frozenset[str],
    workspace_revision: int,
) -> list[dict[str, Any]] | None:
    """Bind transient retrieved excerpts to an unambiguous workspace source."""
    if not leads:
        return None

    sources_by_document: dict[str, list[Any]] = {}
    for source in record.sources:
        if (
            source.active
            and source.document_id is not None
            and source.document_id in selected_document_ids
        ):
            sources_by_document.setdefault(source.document_id, []).append(source)

    bound: list[dict[str, Any]] = []
    for lead in leads:
        document_id = lead.get("document_id")
        excerpt = lead.get("excerpt")
        if (
            not isinstance(document_id, str)
            or document_id not in selected_document_ids
            or not isinstance(excerpt, str)
            or not excerpt.strip()
        ):
            continue
        matching_sources = sources_by_document.get(document_id, [])
        if len(matching_sources) != 1:
            # A content-identical document can belong to multiple logical
            # sources. Do not guess which source version the user should open.
            continue
        source = matching_sources[0]
        bound.append(
            {
                "evidence_unit_id": lead.get("evidence_unit_id"),
                "source_chunk_id": lead.get("source_chunk_id"),
                "document_id": document_id,
                "source_id": source.source_id,
                "source_version": source.version,
                "source_display_name": source.display_name,
                "workspace_revision": workspace_revision,
                "page_start": lead.get("page_start"),
                "page_end": lead.get("page_end"),
                "line_start": lead.get("line_start"),
                "line_end": lead.get("line_end"),
                "section_path": lead.get("section_path", []),
                "clipped": bool(lead.get("clipped")),
                "excerpt": excerpt,
                "excerpt_clipped": bool(lead.get("excerpt_clipped")),
            }
        )
    return bound or None


def run_conversation_turn(
    runtime: ApplicationRuntime,
    *,
    workspace_id: str,
    question: str,
    prior_turns: object = None,
    source_ids: list[str] | None = None,
    control: OperationHandle | None = None,
) -> ConversationTurnResponse:
    """Execute a direct caller's turn using the same preparation and execution."""
    if control is not None:
        control.checkpoint("pre_validate")
    validated = validate_conversation_request(question, prior_turns)
    runtime.require_ready()
    prepared = prepare_conversation_turn(
        runtime,
        workspace_id=workspace_id,
        validated=validated,
        source_ids=source_ids,
        control=control,
    )
    return execute_prepared_conversation_turn(runtime, prepared, control=control)

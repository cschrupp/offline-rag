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
    _apply_workspace_source_preferences,
    _capture_workspace_source_inventory,
    _enrich_workspace_citations,
    _resolve_workspace_source_scope,
    _WorkspaceSourceInventory,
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

logger = logging.getLogger(__name__)

ConversationSuccessStatus = Literal[
    "answered",
    "insufficient_evidence",
    "model_abstain",
    "clarification_required",
]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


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

    recovery_diagnostics: dict[str, Any] | None = None
    recovery_notice: str | None = None
    memory_capture_status: (
        Literal["captured", "already_captured", "paused", "not_captured", "unavailable"]
        | None
    ) = None
    bound_evidence_texts: dict[str, str] | None = None
    retrieved_leads: list[dict[str, Any]] | None = None
    conditional_recovery: dict[str, Any] | None = None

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
            **(
                {"conditional_recovery": self.conditional_recovery}
                if self.conditional_recovery is not None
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
    source_inventory: _WorkspaceSourceInventory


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
    preferred_document_ids: list[str] | None = None,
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
    try:
        snapshot = runtime.publication.resolve_snapshot(
            record.backing_corpus_name, admitted_snapshot_id
        )
    except AppError as exc:
        if (exc.details or {}).get(
            "reason"
        ) == "context_config_stale" and record.inspection_companion_id is not None:
            raise AppError(
                ErrorCode.CORPUS_NOT_READY,
                details=SafeErrorDetails(
                    workspace_id=workspace_id,
                    reason="context_republish_companion_rebinding_required",
                ),
            ) from exc
        raise
    _apply_workspace_source_preferences(
        record,
        source_scope,
        enabled=runtime.settings.retrieval_quality.source_prioritization_enabled,
        question=validated[0],
        explicit=preferred_document_ids,
        published_names={
            entry.document_id: entry.source_name
            for entry in snapshot.corpus_manifest.documents
        }
        if runtime.settings.retrieval_quality.source_prioritization_enabled
        else None,
    )
    source_inventory = _capture_workspace_source_inventory(
        runtime,
        record=record,
        snapshot=snapshot,
        selected_logical=selected_logical,
    )

    return PreparedConversationTurn(
        *validated,
        record,
        snapshot,
        source_scope,
        selected_logical,
        document_scope,
        source_inventory,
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
    source_inventory = prepared.source_inventory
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
            workspace_sources=list(source_inventory.sources),
            workspace_sources_omitted=source_inventory.omitted,
            indexed_parent_chunk_count=source_inventory.indexed_parent_chunk_count,
            indexed_child_chunk_count=source_inventory.indexed_child_chunk_count,
            claim_terminal=owned,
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
            internal_diagnostics=_resolver_diagnostic_summary(resolver.diagnostics),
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
            else (
                "The initial answer was insufficient, so Seneca ran one additional "
                "search within the same selected sources before completing this turn."
                if outcome.conditional_recovery
                and outcome.conditional_recovery.get("retrieval_attempts") == 1
                else None
            )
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
        conditional_recovery=outcome.conditional_recovery,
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

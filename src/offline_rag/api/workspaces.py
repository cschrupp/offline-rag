"""Workspace / source / workspace-query HTTP adapters (Slice 16B)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
from time import perf_counter
from typing import Annotated, Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Body, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    field_validator,
    model_validator,
)
from starlette.concurrency import run_in_threadpool

from offline_rag.api.workers import run_owned_worker
from offline_rag.api.workspace_views import (
    operation_view,
    source_view,
    workspace_view,
)
from offline_rag.app.conversation import (
    run_conversation_action,
)
from offline_rag.app.conversation.actions import (
    ConversationActionOperation,
    TranslationLanguage,
)
from offline_rag.app.conversation.turn import (
    execute_prepared_conversation_turn,
    prepare_conversation_turn,
    validate_conversation_request,
)
from offline_rag.app.errors import (
    AppError,
    ErrorCode,
    SafeErrorDetails,
    is_safe_identity,
)
from offline_rag.app.ingest_upload import validate_ingest_http_envelope
from offline_rag.app.operations import OperationHandle
from offline_rag.app.query import MAX_QUESTION_CHARS, run_workspace_query
from offline_rag.app.runtime import ApplicationRuntime
from offline_rag.app.traces import (
    ProductTraceStore,
    WorkspaceGenerationDiagnostics,
    WorkspaceQueryDiagnosticsResponse,
)
from offline_rag.app.workspace.etag import format_etag, parse_if_match
from offline_rag.app.workspace.inspection_enrollment import (
    enroll_existing_native_sidecar,
)
from offline_rag.app.workspace.lifecycle import SourceUpload, WorkspaceLifecycleService
from offline_rag.app.workspace.memory import MAX_TEXT, SemanticEmbed, WorkspaceMemory
from offline_rag.app.workspace.models import (
    ManagedNativeStructureCapturePolicy,
    ManagedOperationKind,
)
from offline_rag.app.workspace.mutation_ops import ManagedOperationStore
from offline_rag.app.workspace.source_content import (
    SourceContentPayload,
    load_active_source_content,
    load_versioned_source_content,
)
from offline_rag.app.workspace.source_inspection import (
    load_source_inspection,
)
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.app.workspace.study import (
    StudyAidRequest,
    compose_study_aid,
    is_learning_history_request,
    learning_history_response,
    memory_response,
)
from offline_rag.app.workspace.synthesis import (
    SourceMnemonicRequest,
    propose_phrase,
    source_coverage_assessment,
    synthesis_topic,
    synthesize_discussions,
    verified_definitions,
)
from offline_rag.app.workspace.training import (
    TrainingAttemptRequest,
    TrainingCardRequest,
    card_from_answer,
    training_view,
)
from offline_rag.app.workspace.upload_spool import (
    WorkspaceUploadSpool,
    spool_workspace_multipart,
)
from offline_rag.ingestion.source_native_terminology import (
    SourceNativeInspectionV3,
)

router = APIRouter(tags=["workspaces"])
logger = logging.getLogger(__name__)

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _runtime(request: Request) -> ApplicationRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if not isinstance(runtime, ApplicationRuntime):
        raise TypeError("application runtime is not configured")
    return runtime


def _lifecycle(request: Request) -> WorkspaceLifecycleService:
    return _runtime(request).workspace_lifecycle


def _require_idempotency_key(raw: str | None) -> str:
    if raw is None or not str(raw).strip():
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="idempotency_key_required"),
        )
    key = str(raw).strip()
    if len(key) > 256:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="idempotency_key_invalid"),
        )
    return key


def _etag_response(
    body: dict[str, Any], *, revision: int, status_code: int = 200
) -> JSONResponse:
    response = JSONResponse(content=body, status_code=status_code)
    response.headers["ETag"] = format_etag(revision)
    return response


def _safe_content_filename(display_name: str) -> str:
    base = display_name.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].strip() or "source.bin"
    cleaned = _SAFE_FILENAME_RE.sub("_", base).strip("._") or "source.bin"
    return cleaned[:180]


def _source_content_http_response(payload: SourceContentPayload) -> Response:
    filename = _safe_content_filename(payload.display_name)
    safe = quote(filename)
    headers = {
        "Content-Disposition": (
            f"inline; filename=\"{filename}\"; filename*=UTF-8''{safe}"
        ),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
        "ETag": f'"{payload.content_hash}"',
    }
    return Response(
        content=payload.data,
        media_type=payload.content_type,
        headers=headers,
    )


def _accepted_operation_response(operation: Any) -> JSONResponse:
    body = operation_view(operation)
    response = JSONResponse(content=body, status_code=202)
    response.headers["Location"] = f"/v1/operations/{operation.operation_id}"
    if operation.expected_revision is not None:
        response.headers["ETag"] = format_etag(operation.expected_revision)
    return response


def _consume_detached_worker_result(
    future: asyncio.Future[Any], *, operation_id: str
) -> None:
    """Retrieve detached worker exceptions already recorded by the lifecycle."""
    try:
        error = future.exception()
    except asyncio.CancelledError:
        return
    if error is not None:
        logger.warning(
            "Detached managed operation worker failed after terminalization "
            "(operation_id=%s, exception_type=%s)",
            operation_id,
            type(error).__name__,
        )


class WorkspaceCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=256)
    description: str = Field(default="", max_length=4096)


class InspectionEnrollmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str = Field(min_length=1, max_length=256)
    native_structure_sidecar_id: str = Field(pattern=r"^docstruct_[a-f0-9]{64}$")


class InspectionEnrollmentResponse(BaseModel):
    """Versioned result of selecting a verified inspection companion."""

    model_config = ConfigDict(extra="forbid")

    workspace_id: StrictStr
    source_id: StrictStr
    snapshot_id: StrictStr
    inspection_companion_id: StrictStr
    inspection_companion_sha256: StrictStr
    workspace_revision: StrictInt
    provenance_kind: Literal["managed_capture", "qualification_import"]
    idempotent: StrictBool


class WorkspacePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=4096)


class SourcePatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str = Field(min_length=1, max_length=512)


class WorkspaceQueryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    source_ids: list[str] | None = None
    preferred_document_ids: list[str] | None = Field(default=None, max_length=64)

    @field_validator("question")
    @classmethod
    def _trim_question(cls, value: object) -> str:
        if not isinstance(value, str):
            raise TypeError("question must be a string")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("question must be non-empty")
        if len(trimmed) > MAX_QUESTION_CHARS:
            raise ValueError("question exceeds maximum length")
        return trimmed

    @field_validator("source_ids")
    @classmethod
    def _validate_source_ids(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            raise TypeError("source_ids must be a list")
        validated: list[str] = []
        for item in value:
            if not isinstance(item, str) or not is_safe_identity(item):
                raise ValueError("source_ids entries must be safe identity tokens")
            validated.append(item)
        return validated


class ConversationPriorTurnModel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: str
    text: str


class ConversationTurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str
    source_ids: list[str] | None = None
    preferred_document_ids: list[str] | None = Field(default=None, max_length=64)
    prior_turns: list[ConversationPriorTurnModel] = Field(default_factory=list)

    @field_validator("question")
    @classmethod
    def _trim_question(cls, value: object) -> str:
        if not isinstance(value, str):
            raise TypeError("question must be a string")
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("question must be non-empty")
        if len(trimmed) > MAX_QUESTION_CHARS:
            raise ValueError("question exceeds maximum length")
        return trimmed

    @field_validator("source_ids")
    @classmethod
    def _validate_source_ids(cls, value: object) -> list[str] | None:
        if value is None:
            return None
        if not isinstance(value, list):
            raise TypeError("source_ids must be a list")
        validated: list[str] = []
        for item in value:
            if not isinstance(item, str) or not is_safe_identity(item):
                raise ValueError("source_ids entries must be safe identity tokens")
            validated.append(item)
        return validated


class ConversationActionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: ConversationActionOperation
    prior_turns: list[ConversationPriorTurnModel] = Field(default_factory=list)
    target_assistant_index: StrictInt | None = Field(default=None, ge=0)
    target_language: TranslationLanguage | None = None

    @model_validator(mode="after")
    def _validate_action_fields(self) -> ConversationActionRequest:
        if self.operation == "translate_answer":
            if self.target_language not in {"en", "es"}:
                raise ValueError("translation actions require an approved language")
        elif self.target_language is not None:
            raise ValueError("target_language is only valid for translation")

        if self.operation == "summarize_recent_conversation":
            if self.target_assistant_index is not None:
                raise ValueError("recent summary does not take an answer target")
        elif self.target_assistant_index is None:
            raise ValueError("answer actions require an assistant target index")
        return self


def _uploads_from_spool(spool: WorkspaceUploadSpool) -> list[SourceUpload]:
    return [
        SourceUpload(
            display_name=item.display_name,
            content_type=item.content_type,
            spool_path=item.absolute_path,
            content_sha256=item.content_sha256,
        )
        for item in spool.files
    ]


async def _spool_workspace_files(
    request: Request, *, settings: Any, allow_multiple: bool
) -> WorkspaceUploadSpool:
    """Stream multipart ``files`` parts into durable staging before acceptance."""
    boundary = validate_ingest_http_envelope(
        content_type=request.headers.get("content-type"),
        content_length=request.headers.get("content-length"),
        settings=settings,
    )
    return await spool_workspace_multipart(
        settings=settings,
        boundary=boundary,
        body_chunks=request.stream(),
        allow_multiple=allow_multiple,
    )


async def _launch_scientific_mutation(
    *,
    runtime: ApplicationRuntime,
    lifecycle: WorkspaceLifecycleService,
    workspace_id: str,
    idempotency_key: str,
    kind: ManagedOperationKind,
    expected_revision: int,
    payload: dict[str, Any],
    worker_fn: Any,
    spool: WorkspaceUploadSpool | None = None,
    require_source_id: str | None = None,
    uploaded_raw_bytes: int | None = None,
) -> JSONResponse:
    """Reserve durable op (and spool) before capacity; return 202 only then."""
    runtime.require_ready()
    try:
        operation, handle = lifecycle.reserve_and_admit_scientific(
            workspace_id,
            kind=kind,
            idempotency_key=idempotency_key,
            expected_revision=expected_revision,
            payload=payload,
            require_source_id=require_source_id,
            uploaded_raw_bytes=uploaded_raw_bytes,
        )
    except Exception:
        if spool is not None:
            spool.cleanup()
        raise

    if handle is None:
        # Existing matching operation — do not acquire capacity or launch.
        if spool is not None:
            spool.cleanup()
        return _accepted_operation_response(operation)

    loop = asyncio.get_running_loop()

    def _worker() -> None:
        assert handle is not None
        try:
            worker_fn(handle)
        finally:
            runtime.operations.release(handle)
            if spool is not None:
                spool.cleanup()

    # Detached: disconnect must not cancel capacity ownership.
    worker_future = loop.run_in_executor(None, _worker)
    worker_future.add_done_callback(
        lambda future: _consume_detached_worker_result(
            future, operation_id=operation.operation_id
        )
    )
    # Re-read so the 202 body reflects durable state after reservation.
    ops = ManagedOperationStore(runtime.settings)
    fresh = ops.get(workspace_id, operation.operation_id)
    return _accepted_operation_response(fresh)


@router.get("/v1/workspaces")
def list_workspaces(request: Request) -> list[dict[str, Any]]:
    runtime = _runtime(request)
    runtime.require_ready()
    store = WorkspaceStore(runtime.settings)
    return [workspace_view(item) for item in store.list_active()]


@router.post("/v1/workspaces")
def create_workspace(
    request: Request,
    body: WorkspaceCreateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    key = _require_idempotency_key(idempotency_key)
    record = _lifecycle(request).create_workspace(
        idempotency_key=key, title=body.title, description=body.description
    )
    return _etag_response(
        workspace_view(record), revision=record.revision, status_code=201
    )


@router.get("/v1/workspaces/{workspace_id}")
def get_workspace(request: Request, workspace_id: str) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    record = WorkspaceStore(runtime.settings).get(workspace_id)
    return _etag_response(workspace_view(record), revision=record.revision)


@router.patch("/v1/workspaces/{workspace_id}")
def patch_workspace(
    request: Request,
    workspace_id: str,
    body: WorkspacePatchRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    if body.title is None and body.description is None:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="empty_metadata_patch"),
        )
    view, _op = _lifecycle(request).patch_workspace_metadata(
        workspace_id,
        expected_revision=expected,
        idempotency_key=key,
        title=body.title,
        description=body.description,
    )
    return _etag_response(view, revision=int(view["revision"]))


@router.delete("/v1/workspaces/{workspace_id}")
def delete_workspace(
    request: Request,
    workspace_id: str,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    view, _op = _lifecycle(request).tombstone_workspace(
        workspace_id, expected_revision=expected, idempotency_key=key
    )
    return _etag_response(view, revision=int(view["revision"]))


@router.get("/v1/workspaces/{workspace_id}/sources")
def list_sources(request: Request, workspace_id: str) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    record = WorkspaceStore(runtime.settings).get(workspace_id)
    body = {
        "workspace_id": workspace_id,
        "revision": record.revision,
        "sources": [source_view(s) for s in record.sources if s.active],
    }
    return _etag_response(body, revision=record.revision)


@router.get(
    "/v1/workspaces/{workspace_id}/diagnostics/{trace_id}",
    response_model=WorkspaceQueryDiagnosticsResponse,
)
def get_workspace_query_diagnostics(
    request: Request, workspace_id: str, trace_id: str
) -> WorkspaceQueryDiagnosticsResponse:
    """Return bounded diagnostics only for a trace owned by this workspace."""
    runtime = _runtime(request)
    runtime.require_ready()
    trace = ProductTraceStore(runtime.settings).get(trace_id)
    if trace is None:
        raise AppError(ErrorCode.TRACE_UNKNOWN)

    scope = trace.request.source_scope
    if scope is None or scope.workspace_id != workspace_id:
        # Do not reveal whether another workspace owns this trace identity.
        raise AppError(ErrorCode.TRACE_UNKNOWN)

    try:
        WorkspaceStore(runtime.settings).get(workspace_id)
    except AppError as exc:
        raise AppError(ErrorCode.TRACE_UNKNOWN) from exc

    diagnostics = trace.internal_diagnostics
    attempts = [] if diagnostics is None else diagnostics.retrieval_attempts
    available = bool(attempts)
    return WorkspaceQueryDiagnosticsResponse(
        workspace_id=workspace_id,
        trace_id=trace.trace_id,
        workspace_revision=scope.workspace_revision,
        snapshot_id=trace.snapshot_id,
        product_mode_id=trace.product_mode_id,
        created_at=trace.created_at,
        query_sha256=trace.request.question_sha256,
        query_char_count=trace.request.question_char_count,
        source_scope=scope,
        identity=trace.identity,
        status=trace.status,
        error_code=trace.error_code,
        failure=trace.internal_failure,
        diagnostics_available=available,
        missing_reason=(
            None
            if available
            else (
                "observation_not_retained"
                if diagnostics is None
                else "capture_unavailable"
            )
        ),
        effective_configuration=(
            None
            if diagnostics is None
            else diagnostics.effective_retrieval_configuration
        ),
        sources=[] if diagnostics is None else diagnostics.workspace_sources,
        sources_omitted=(
            0 if diagnostics is None else diagnostics.workspace_sources_omitted
        ),
        indexed_parent_chunk_count=(
            None if diagnostics is None else diagnostics.indexed_parent_chunk_count
        ),
        indexed_child_chunk_count=(
            None if diagnostics is None else diagnostics.indexed_child_chunk_count
        ),
        attempts=attempts,
        conditional_recovery=(
            None if diagnostics is None else diagnostics.conditional_recovery
        ),
        citation_evidence_unit_ids=trace.execution.citation_evidence_unit_ids,
        citation_document_ids=trace.execution.citation_document_ids,
        citation_chunk_ids=trace.execution.citation_chunk_ids,
        citation_count=trace.execution.citation_count,
        generation=(
            None
            if diagnostics is None
            else WorkspaceGenerationDiagnostics(
                provider=diagnostics.provider,
                model=diagnostics.model,
                output_contract_id=diagnostics.output_contract_id,
                prompt_tokens=diagnostics.prompt_tokens,
                completion_tokens=diagnostics.completion_tokens,
                total_tokens=diagnostics.total_tokens,
                max_output_tokens=diagnostics.max_output_tokens,
                finish_reason=diagnostics.finish_reason,
                answer_generation_dispatch_count=trace.execution.attempt_count,
                rewriter_dispatch_count=(
                    0
                    if diagnostics.conditional_recovery is None
                    else diagnostics.conditional_recovery.rewriter_provider_submission_count
                ),
                total_latency_ms=trace.execution.total_latency_ms,
            )
        ),
    )


@router.post("/v1/workspaces/{workspace_id}/sources")
async def add_sources(
    request: Request,
    workspace_id: str,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
    native_structure_capture_policy: Annotated[
        ManagedNativeStructureCapturePolicy, Query()
    ] = ManagedNativeStructureCapturePolicy.DISABLED,
) -> JSONResponse:
    runtime = _runtime(request)
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    spool = await _spool_workspace_files(
        request, settings=runtime.settings, allow_multiple=True
    )
    uploads = _uploads_from_spool(spool)
    payload = {
        "files": [
            {
                "display_name": u.display_name,
                "content_type": u.content_type,
                "content_sha256": u.digest(),
            }
            for u in uploads
        ]
    }
    if (
        native_structure_capture_policy
        is not ManagedNativeStructureCapturePolicy.DISABLED
    ):
        payload["native_structure_capture_policy"] = (
            native_structure_capture_policy.value
        )
    lifecycle = _lifecycle(request)

    def worker(handle: OperationHandle) -> None:
        lifecycle.add_sources(
            workspace_id,
            expected_revision=expected,
            idempotency_key=key,
            uploads=uploads,
            native_structure_capture_policy=native_structure_capture_policy,
            control=handle,
        )

    return await _launch_scientific_mutation(
        runtime=runtime,
        lifecycle=lifecycle,
        workspace_id=workspace_id,
        idempotency_key=key,
        kind=ManagedOperationKind.SOURCE_ADD,
        expected_revision=expected,
        payload=payload,
        worker_fn=worker,
        spool=spool,
        uploaded_raw_bytes=sum(item.size_bytes for item in spool.files),
    )


@router.post("/v1/workspaces/{workspace_id}/context-republication")
async def republish_workspace_context(
    request: Request,
    workspace_id: str,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    lifecycle = _lifecycle(request)
    payload = lifecycle.context_republication_payload()

    def worker(handle: OperationHandle) -> None:
        lifecycle.republish_context_binding(
            workspace_id,
            expected_revision=expected,
            idempotency_key=key,
            control=handle,
            target_context_config_hash=payload["target_context_config_hash"],
        )

    return await _launch_scientific_mutation(
        runtime=runtime,
        lifecycle=lifecycle,
        workspace_id=workspace_id,
        idempotency_key=key,
        kind=ManagedOperationKind.WORKSPACE_CONTEXT_REPUBLISH,
        expected_revision=expected,
        payload=payload,
        worker_fn=worker,
    )


@router.get("/v1/workspaces/{workspace_id}/sources/{source_id}")
def get_source(request: Request, workspace_id: str, source_id: str) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    record = WorkspaceStore(runtime.settings).get(workspace_id)
    for item in record.sources:
        if item.active and item.source_id == source_id:
            return _etag_response(source_view(item), revision=record.revision)
    raise AppError(
        ErrorCode.SOURCE_UNKNOWN,
        details=SafeErrorDetails(workspace_id=workspace_id, source_id=source_id),
    )


@router.get(
    "/v1/workspaces/{workspace_id}/sources/{source_id}/inspection",
    response_model=SourceNativeInspectionV3,
)
def get_source_inspection(
    request: Request,
    workspace_id: str,
    source_id: str,
    snapshot_id: str = Query(min_length=1),
) -> SourceNativeInspectionV3:
    """Derive source-native inspection products for the exact publication."""
    runtime = _runtime(request)
    runtime.require_ready()
    inspection = load_source_inspection(
        runtime.settings,
        publication=runtime.publication,
        workspace_id=workspace_id,
        source_id=source_id,
        expected_snapshot_id=snapshot_id,
    )
    return inspection


@router.post(
    "/v1/workspaces/{workspace_id}/sources/{source_id}/inspection-companion",
    response_model=InspectionEnrollmentResponse,
)
def enroll_source_inspection_companion(
    request: Request,
    workspace_id: str,
    source_id: str,
    body: Annotated[InspectionEnrollmentRequest, Body()],
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> InspectionEnrollmentResponse:
    """Enroll an already captured, source-bound sidecar without reingestion."""
    runtime = _runtime(request)
    runtime.require_ready()
    result = enroll_existing_native_sidecar(
        runtime.settings,
        publication=runtime.publication,
        workspace_id=workspace_id,
        source_id=source_id,
        native_structure_sidecar_id=body.native_structure_sidecar_id,
        expected_revision=parse_if_match(if_match),
        expected_snapshot_id=body.snapshot_id,
    )
    return InspectionEnrollmentResponse(
        workspace_id=result.workspace_id,
        source_id=result.source_id,
        snapshot_id=result.snapshot_id,
        inspection_companion_id=result.inspection_companion_id,
        inspection_companion_sha256=result.inspection_companion_sha256,
        workspace_revision=result.workspace_revision,
        provenance_kind=result.provenance_kind,
        idempotent=result.idempotent,
    )


@router.put("/v1/workspaces/{workspace_id}/sources/{source_id}")
async def replace_source(
    request: Request,
    workspace_id: str,
    source_id: str,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
    native_structure_capture_policy: Annotated[
        ManagedNativeStructureCapturePolicy, Query()
    ] = ManagedNativeStructureCapturePolicy.DISABLED,
) -> JSONResponse:
    runtime = _runtime(request)
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    spool = await _spool_workspace_files(
        request, settings=runtime.settings, allow_multiple=False
    )
    uploads = _uploads_from_spool(spool)
    upload = uploads[0]
    payload = {
        "source_id": source_id,
        "display_name": upload.display_name,
        "content_type": upload.content_type,
        "content_sha256": upload.digest(),
    }
    if (
        native_structure_capture_policy
        is not ManagedNativeStructureCapturePolicy.DISABLED
    ):
        payload["native_structure_capture_policy"] = (
            native_structure_capture_policy.value
        )
    lifecycle = _lifecycle(request)

    def worker(handle: OperationHandle) -> None:
        lifecycle.replace_source(
            workspace_id,
            source_id=source_id,
            expected_revision=expected,
            idempotency_key=key,
            upload=upload,
            native_structure_capture_policy=native_structure_capture_policy,
            control=handle,
        )

    return await _launch_scientific_mutation(
        runtime=runtime,
        lifecycle=lifecycle,
        workspace_id=workspace_id,
        idempotency_key=key,
        kind=ManagedOperationKind.SOURCE_REPLACE,
        expected_revision=expected,
        payload=payload,
        worker_fn=worker,
        spool=spool,
        require_source_id=source_id,
        uploaded_raw_bytes=sum(item.size_bytes for item in spool.files),
    )


@router.patch("/v1/workspaces/{workspace_id}/sources/{source_id}")
def patch_source(
    request: Request,
    workspace_id: str,
    source_id: str,
    body: SourcePatchRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> JSONResponse:
    runtime = _runtime(request)
    runtime.require_ready()
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    view, op = _lifecycle(request).patch_source_metadata(
        workspace_id,
        source_id,
        expected_revision=expected,
        idempotency_key=key,
        display_name=body.display_name,
    )
    revision = op.result.workspace_revision if op.result is not None else expected
    return _etag_response(view, revision=int(revision))


@router.delete("/v1/workspaces/{workspace_id}/sources/{source_id}")
async def delete_source(
    request: Request,
    workspace_id: str,
    source_id: str,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> JSONResponse:
    runtime = _runtime(request)
    key = _require_idempotency_key(idempotency_key)
    expected = parse_if_match(if_match)
    lifecycle = _lifecycle(request)
    payload = {"source_id": source_id}

    def worker(handle: OperationHandle) -> None:
        lifecycle.remove_source(
            workspace_id,
            source_id=source_id,
            expected_revision=expected,
            idempotency_key=key,
            control=handle,
        )

    return await _launch_scientific_mutation(
        runtime=runtime,
        lifecycle=lifecycle,
        workspace_id=workspace_id,
        idempotency_key=key,
        kind=ManagedOperationKind.SOURCE_REMOVE,
        expected_revision=expected,
        payload=payload,
        worker_fn=worker,
        spool=None,
        require_source_id=source_id,
        uploaded_raw_bytes=None,
    )


@router.get("/v1/workspaces/{workspace_id}/sources/{source_id}/content")
def get_source_content(request: Request, workspace_id: str, source_id: str) -> Response:
    runtime = _runtime(request)
    runtime.require_ready()
    payload = load_active_source_content(
        runtime.settings, workspace_id=workspace_id, source_id=source_id
    )
    return _source_content_http_response(payload)


@router.get(
    "/v1/workspaces/{workspace_id}/sources/{source_id}/versions/{version}/content"
)
def get_source_version_content(
    request: Request,
    workspace_id: str,
    source_id: str,
    version: int,
    workspace_revision: int,
) -> Response:
    runtime = _runtime(request)
    runtime.require_ready()
    payload = load_versioned_source_content(
        runtime.settings,
        workspace_id=workspace_id,
        source_id=source_id,
        version=version,
        workspace_revision=workspace_revision,
    )
    return _source_content_http_response(payload)


@router.post("/v1/workspaces/{workspace_id}/query")
def workspace_query(
    request: Request, workspace_id: str, body: WorkspaceQueryRequest
) -> dict[str, Any]:
    runtime = _runtime(request)
    runtime.require_ready()
    operation = (
        runtime.operations.admit_query()
        if runtime.settings.generation.response_repair_enabled
        else None
    )
    try:
        result = run_workspace_query(
            runtime,
            workspace_id=workspace_id,
            question=body.question,
            source_ids=body.source_ids,
            preferred_document_ids=body.preferred_document_ids,
            control=operation,
        )
    finally:
        if operation is not None:
            runtime.operations.release(operation)
    return result.as_dict()


@router.post("/v1/workspaces/{workspace_id}/conversation/turn", response_model=None)
async def workspace_conversation_turn(
    request: Request, workspace_id: str, body: ConversationTurnRequest
) -> dict[str, Any] | Response:
    request_started = perf_counter()
    runtime = _runtime(request)
    validated = validate_conversation_request(
        body.question, [turn.model_dump() for turn in body.prior_turns]
    )
    topic = synthesis_topic(validated[0])
    if topic is not None:
        runtime.require_ready()
        operation = runtime.operations.start_query_preflight()

        def synthesis_worker() -> JSONResponse:
            record = WorkspaceStore(runtime.settings).get(workspace_id)
            records = WorkspaceMemory(runtime.settings, workspace_id).recall(
                topic, embed=_memory_embedder(runtime)
            )["records"]
            runtime.operations.promote_query_preflight(operation)
            try:
                answer, contributors = synthesize_discussions(
                    runtime,
                    topic=topic,
                    records=records,
                    current_snapshot=record.current_snapshot_id,
                )
            except AppError as exc:
                if exc.code not in {
                    ErrorCode.GENERATION_FAILED,
                    ErrorCode.GENERATION_UNAVAILABLE,
                }:
                    raise
                operation.checkpoint("post_learning_synthesis")
                recalled = learning_history_response(
                    runtime.settings, workspace_id, f"What did I learn about {topic}?"
                )
                answer = "I couldn't produce a synthesis I could verify against your saved discussions. Here is your saved learning history instead."
                if recalled:
                    answer += "\n\n" + recalled["answer"]
                contributors = []
            operation.checkpoint("post_learning_synthesis")
            return JSONResponse(
                {
                    **memory_response(record, validated[0], answer),
                    "memory_contributors": contributors,
                },
                headers={"Cache-Control": "no-store"},
            )

        try:
            return await run_owned_worker(
                request=request,
                operation=operation,
                worker=synthesis_worker,
                watch_disconnect=True,
                retain_on_repeated_cancel=True,
            )
        finally:
            runtime.operations.release(operation)
    if is_learning_history_request(validated[0]):
        recall = await run_in_threadpool(
            learning_history_response,
            runtime.settings,
            workspace_id,
            validated[0],
            embed=_memory_embedder(runtime),
        )
        return JSONResponse(recall, headers={"Cache-Control": "no-store"})
    runtime.require_ready()
    operation = runtime.operations.start_query_preflight()

    def worker() -> dict[str, Any]:
        worker_started = perf_counter()
        prepared = prepare_conversation_turn(
            runtime,
            workspace_id=workspace_id,
            validated=validated,
            source_ids=body.source_ids,
            preferred_document_ids=body.preferred_document_ids,
            control=operation,
        )
        runtime.operations.promote_query_preflight(operation)
        prepared_at = perf_counter()
        result = execute_prepared_conversation_turn(
            runtime,
            prepared,
            control=operation,
            owned=True,
        )
        logger.info(
            "workspace turn completed operation=%s conversation_trace=%s query_trace=%s queue_ms=%.0f prepare_ms=%.0f execute_ms=%.0f",
            operation.op_id,
            result.conversation_trace_id,
            result.query_trace_id,
            (worker_started - request_started) * 1000,
            (prepared_at - worker_started) * 1000,
            (perf_counter() - prepared_at) * 1000,
        )
        return result.as_dict()

    try:
        return await run_owned_worker(
            request=request,
            operation=operation,
            worker=worker,
            watch_disconnect=True,
            retain_on_repeated_cancel=True,
        )
    except AppError as exc:
        logger.info(
            "workspace turn failed operation=%s code=%s query_trace=%s stage=%s",
            operation.op_id,
            exc.code,
            exc.trace_id,
            (exc.details or {}).get("stage"),
        )
        if exc.code == ErrorCode.REQUEST_CANCELLED and await request.is_disconnected():
            return Response(status_code=204)
        raise
    except asyncio.CancelledError:
        logger.info("workspace turn transport canceled operation=%s", operation.op_id)
        raise
    finally:
        runtime.operations.release(operation)


@router.post("/v1/workspaces/{workspace_id}/conversation/action")
def workspace_conversation_action(
    request: Request, workspace_id: str, body: ConversationActionRequest
) -> dict[str, Any]:
    runtime = _runtime(request)
    result = run_conversation_action(
        runtime,
        workspace_id=workspace_id,
        operation=body.operation,
        prior_turns=[turn.model_dump() for turn in body.prior_turns],
        target_assistant_index=body.target_assistant_index,
        target_language=body.target_language,
    )
    return result.as_dict()


class MemorySettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    enabled: bool


class MemoryNoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    parent_id: str = Field(min_length=1, max_length=128)
    text: str = Field(min_length=1, max_length=MAX_TEXT)


class MemoryChangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    revision: StrictInt = Field(ge=1)
    text: str | None = Field(min_length=1, max_length=MAX_TEXT)


def _memory_embedder(runtime: ApplicationRuntime) -> SemanticEmbed | None:
    resources = runtime.resources
    return resources.embedder.embed_documents if resources is not None else None


@router.get("/v1/workspaces/{workspace_id}/knowledge")
def get_workspace_knowledge(
    request: Request,
    workspace_id: str,
    topic: str = "",
) -> JSONResponse:
    if len(topic) > 256:
        raise AppError(ErrorCode.REQUEST_INVALID)
    runtime = _runtime(request)
    memory = WorkspaceMemory(runtime.settings, workspace_id)
    return JSONResponse(
        memory.recall(topic, embed=_memory_embedder(runtime)),
        headers={"Cache-Control": "no-store"},
    )


@router.get("/v1/workspaces/{workspace_id}/knowledge/library")
def browse_workspace_knowledge(
    request: Request,
    workspace_id: str,
    q: str = "",
    category: str | None = None,
    offset: int = 0,
    limit: int = 30,
) -> JSONResponse:
    if len(q) > 256 or offset < 0 or limit < 1 or limit > 100:
        raise AppError(ErrorCode.REQUEST_INVALID)
    result = WorkspaceMemory(_runtime(request).settings, workspace_id).browse(
        query=q,
        category=category,
        offset=offset,
        limit=limit,
    )
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.put("/v1/workspaces/{workspace_id}/knowledge/settings", status_code=204)
def set_workspace_knowledge(
    request: Request,
    workspace_id: str,
    body: MemorySettingsRequest,
) -> Response:
    WorkspaceMemory(_runtime(request).settings, workspace_id).set_enabled(body.enabled)
    return Response(status_code=204)


@router.post("/v1/workspaces/{workspace_id}/knowledge/notes", status_code=204)
def add_workspace_knowledge_note(
    request: Request,
    workspace_id: str,
    body: MemoryNoteRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Response:
    WorkspaceMemory(_runtime(request).settings, workspace_id).add_note(
        body.parent_id, body.text, _require_idempotency_key(idempotency_key)
    )
    return Response(status_code=204)


@router.patch(
    "/v1/workspaces/{workspace_id}/knowledge/records/{record_id}", status_code=204
)
def change_workspace_knowledge(
    request: Request,
    workspace_id: str,
    record_id: str,
    body: MemoryChangeRequest,
) -> Response:
    WorkspaceMemory(_runtime(request).settings, workspace_id).change(
        record_id, body.revision, body.text
    )
    return Response(status_code=204)


@router.post("/v1/workspaces/{workspace_id}/knowledge/study-aids/preview")
def preview_study_aid(
    request: Request,
    workspace_id: str,
    body: StudyAidRequest,
) -> JSONResponse:
    memory = WorkspaceMemory(_runtime(request).settings, workspace_id)
    aid = memory.preview_study_aid(compose_study_aid(body))
    return JSONResponse(aid, headers={"Cache-Control": "no-store"})


@router.post("/v1/workspaces/{workspace_id}/knowledge/study-aids", status_code=204)
def save_study_aid(
    request: Request,
    workspace_id: str,
    body: StudyAidRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Response:
    WorkspaceMemory(_runtime(request).settings, workspace_id).save_study_aid(
        compose_study_aid(body), _require_idempotency_key(idempotency_key)
    )
    return Response(status_code=204)


class StudyAidRevision(StudyAidRequest):
    revision: StrictInt = Field(ge=1)


@router.put(
    "/v1/workspaces/{workspace_id}/knowledge/study-aids/{record_id}", status_code=204
)
def revise_study_aid(
    request: Request,
    workspace_id: str,
    record_id: str,
    body: StudyAidRevision,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Response:
    WorkspaceMemory(_runtime(request).settings, workspace_id).save_study_aid(
        compose_study_aid(body),
        _require_idempotency_key(idempotency_key),
        record_id=record_id,
        expected_revision=body.revision,
    )
    return Response(status_code=204)


@router.post("/v1/workspaces/{workspace_id}/knowledge/study-aids/from-sources")
async def propose_source_mnemonics(
    request: Request,
    workspace_id: str,
    body: SourceMnemonicRequest,
) -> Response:
    runtime = _runtime(request)
    runtime.require_ready()
    question = body.question()
    operation = runtime.operations.start_query_preflight()

    def worker() -> JSONResponse:
        memory = WorkspaceMemory(runtime.settings, workspace_id)
        if not memory.is_enabled():
            raise AppError(
                ErrorCode.WORKSPACE_CONFLICT,
                message="Enable memory to keep source references for the study aid.",
            )
        prepared = prepare_conversation_turn(
            runtime,
            workspace_id=workspace_id,
            validated=validate_conversation_request(question, []),
            source_ids=body.source_ids,
            control=operation,
        )
        runtime.operations.promote_query_preflight(operation)
        result = execute_prepared_conversation_turn(
            runtime,
            prepared,
            control=operation,
            owned=True,
            capture_memory=False,
        )
        definitions = verified_definitions(
            body.names,
            result.answer_blocks,
            result.citations,
            evidence_unit_texts=result.bound_evidence_texts,
        )
        coverage_assessment = source_coverage_assessment(
            body.names,
            result.answer_blocks,
            definitions,
            result.citations,
            result.bound_evidence_texts,
        )
        reference = None
        if definitions:
            grouped = [
                {
                    "name": name,
                    "concepts": [
                        {"term": row["term"], "definition": row["definition"]}
                        for row in definitions
                        if row["original"] == name
                    ],
                }
                for name in dict.fromkeys(body.names)
            ]
            initial_aid = compose_study_aid(
                StudyAidRequest.model_validate(
                    {
                        "title": "Source study aid",
                        "inputs": grouped,
                    }
                )
            )
            operation.checkpoint("pre_mnemonic_phrase")
            try:
                phrase = propose_phrase(runtime, initial_aid["cue"].split(" · "))
            except AppError:
                phrase = None
            operation.checkpoint("post_mnemonic_phrase")
            memory.capture(
                event_id=result.conversation_trace_id,
                question="Source mnemonic lookup",
                topic_question="mnemonic " + " ".join(body.names),
                require_enabled=True,
                answer="\n".join(
                    [
                        f"{row['term']} — {row['definition']}"
                        if row["definition"]
                        else row["term"]
                        for row in definitions
                    ]
                ),
                provenance={
                    "workspace_revision": result.workspace_revision,
                    "snapshot_id": result.snapshot_id,
                    "query_trace_id": result.query_trace_id,
                    "source_scope": prepared.source_scope.model_dump(mode="json"),
                    "citations": [row["citation"] for row in definitions],
                    "verified_definitions": definitions,
                    "source_concept_coverage": {
                        row["original"]: row for row in coverage_assessment
                    },
                    "verified_initials": initial_aid["cue"],
                    "suggested_phrase": phrase,
                },
            )
            reference = f"{result.conversation_trace_id}-concept"
        inputs = []
        for name in dict.fromkeys(body.names):
            concepts = [
                {"term": row["term"], "definition": row["definition"]}
                for row in definitions
                if row["original"] == name
            ]
            inputs.append(
                {
                    "name": name,
                    "concepts": concepts,
                    "source_record_id": reference if concepts else None,
                    # Verified rows establish those definitions only; total coverage is unknown.
                    "incomplete": True,
                }
            )
        return JSONResponse(
            {
                "inputs": inputs,
                "verified_definitions": definitions,
                "coverage_assessment": coverage_assessment,
            },
            headers={"Cache-Control": "no-store"},
        )

    try:
        return await run_owned_worker(
            request=request,
            operation=operation,
            worker=worker,
            watch_disconnect=True,
            retain_on_repeated_cancel=True,
        )
    finally:
        runtime.operations.release(operation)


@router.get("/v1/workspaces/{workspace_id}/knowledge/training")
def workspace_training_view(
    request: Request, workspace_id: str, topic: str = ""
) -> JSONResponse:
    if len(topic) > 256:
        raise AppError(ErrorCode.REQUEST_INVALID)
    settings = _runtime(request).settings
    workspace = WorkspaceStore(settings).get(workspace_id)
    memory = WorkspaceMemory(settings, workspace_id)
    return JSONResponse(
        training_view(memory, workspace, topic), headers={"Cache-Control": "no-store"}
    )


@router.post("/v1/workspaces/{workspace_id}/knowledge/training/cards", status_code=204)
async def generate_training_card(
    request: Request,
    workspace_id: str,
    body: TrainingCardRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> Response:
    runtime = _runtime(request)
    runtime.require_ready()
    key = _require_idempotency_key(idempotency_key)
    operation = runtime.operations.start_query_preflight()

    def worker() -> Response:
        memory = WorkspaceMemory(runtime.settings, workspace_id)
        if not memory.is_enabled():
            raise AppError(
                ErrorCode.WORKSPACE_CONFLICT,
                message="Enable workspace memory to save training materials.",
            )
        if memory.training_card_saved(key):
            return Response(status_code=204)
        question = (
            "Return one complete sentence quoted verbatim from the selected evidence for this training topic: "
            + json.dumps(body.topic, ensure_ascii=False)
            + ". Cite that sentence. Abstain if no explicit sentence is available."
        )
        prepared = prepare_conversation_turn(
            runtime,
            workspace_id=workspace_id,
            validated=validate_conversation_request(question, []),
            source_ids=body.source_ids,
            control=operation,
        )
        runtime.operations.promote_query_preflight(operation)
        result = execute_prepared_conversation_turn(
            runtime,
            prepared,
            control=operation,
            owned=True,
            capture_memory=False,
        )
        card = card_from_answer(body.topic, result.answer_blocks, result.citations)
        memory.save_training_card(
            card,
            snapshot_id=result.snapshot_id,
            workspace_revision=int(result.workspace_revision),
            query_trace_id=result.query_trace_id,
            operation_id=key,
        )
        return Response(status_code=204)

    try:
        return await run_owned_worker(
            request=request,
            operation=operation,
            worker=worker,
            watch_disconnect=True,
            retain_on_repeated_cancel=True,
        )
    finally:
        runtime.operations.release(operation)


@router.post(
    "/v1/workspaces/{workspace_id}/knowledge/training/cards/{record_id}/attempts"
)
def save_training_attempt(
    request: Request,
    workspace_id: str,
    record_id: str,
    body: TrainingAttemptRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    memory = WorkspaceMemory(_runtime(request).settings, workspace_id)
    result = memory.record_training_attempt(
        record_id,
        mode=body.mode,
        answer=body.answer,
        source_ids=body.source_ids,
        operation_id=_require_idempotency_key(idempotency_key),
    )
    return JSONResponse(result, headers={"Cache-Control": "no-store"})

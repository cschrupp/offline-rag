"""Gold Lab HTTP adapters (16F-D application / API data plane)."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, Strict, field_validator

from offline_rag.api.workspace_views import operation_view
from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.gold_lab.application import GoldLabApplicationService
from offline_rag.app.gold_lab.experiment import (
    HistoricalExperiment,
    WorkspaceExperiment,
)
from offline_rag.app.gold_lab.models import ReviewRunMetadata
from offline_rag.app.gold_lab.quick_play import QuickPlayAction, QuickPlayService
from offline_rag.app.runtime import ApplicationRuntime
from offline_rag.gold_authoring.models import GoldAuthoringRun

router = APIRouter(prefix="/v1/gold-lab", tags=["gold-lab"])


def _runtime(request: Request) -> ApplicationRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if not isinstance(runtime, ApplicationRuntime):
        raise TypeError("application runtime is not configured")
    return runtime


def _gold(request: Request) -> GoldLabApplicationService:
    runtime = _runtime(request)
    runtime.require_ready()
    return runtime.gold_lab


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


class ProjectCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    workspace_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    description: str = ""
    project_type: Literal["benchmark", "improvement"]


class QuickPlayPrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["start", "replenish"]


class HardCallRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    candidate_chunk_id: str = Field(min_length=1)
    reason_code: str = Field(min_length=1)


class CampaignCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_authoring_run_id: str = Field(min_length=1)
    selection_policy_id: str = Field(min_length=1)
    selection_policy_parameters: dict[str, Any] = Field(default_factory=dict)
    hard_calls: list[HardCallRequest] = Field(default_factory=list)


class QuestionCheckAcceptRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept"]
    game_id: str | None = None
    presentation_id: str | None = None


class QuestionCheckRejectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["reject"]
    game_id: str | None = None
    presentation_id: str | None = None


class QuestionCheckEditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["edit"]
    effective_query: str = Field(min_length=1)
    effective_category: str | None
    effective_tags: list[str]
    game_id: str | None = None
    presentation_id: str | None = None


QuestionCheckRequest = Annotated[
    QuestionCheckAcceptRequest | QuestionCheckRejectRequest | QuestionCheckEditRequest,
    Field(discriminator="decision"),
]


class RelevanceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relevance: Annotated[int, Strict()]
    game_id: str | None = None
    presentation_id: str | None = None

    @field_validator("relevance")
    @classmethod
    def _strict_relevance(cls, value: object) -> int:
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("relevance must be integer 0, 1, or 2")
        if value not in (0, 1, 2):
            raise ValueError("relevance must be integer 0, 1, or 2")
        return value


class PreferenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_id: str = Field(min_length=1)
    preferred_chunk_id: str = Field(min_length=1)
    other_chunk_id: str = Field(min_length=1)
    game_id: str | None = None
    presentation_id: str | None = None


@router.get("/projects")
def list_projects(request: Request, workspace_id: str | None = None) -> dict[str, Any]:
    return _gold(request).list_projects(workspace_id=workspace_id)


@router.get("/quick-play/workspaces/{workspace_id}")
def quick_play_state(request: Request, workspace_id: str) -> dict[str, Any]:
    """Read the current Quick Play deck state without mutating Gold Lab."""
    runtime = _runtime(request)
    runtime.require_ready()
    return QuickPlayService(runtime).get_state(workspace_id)


@router.post("/quick-play/workspaces/{workspace_id}/prepare", response_model=None)
def prepare_quick_play(
    request: Request,
    workspace_id: str,
    body: QuickPlayPrepareRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any] | JSONResponse:
    """Start or reconcile Quick Play using existing Gold Lab operations."""
    key = _require_idempotency_key(idempotency_key)
    runtime = _runtime(request)
    runtime.require_ready()
    action: QuickPlayAction = body.action
    result = QuickPlayService(runtime).prepare(
        workspace_id,
        action=action,
        idempotency_key=key,
    )
    operation = result.get("operation")
    if result.get("status") == "generating" and operation:
        response = JSONResponse(content=result, status_code=202)
        response.headers["Location"] = f"/v1/operations/{operation['operation_id']}"
        return response
    return result


@router.post("/projects", status_code=201)
def create_project(request: Request, body: ProjectCreateRequest) -> dict[str, Any]:
    return _gold(request).create_project(
        workspace_id=body.workspace_id,
        title=body.title,
        description=body.description,
        project_type=body.project_type,
    )


@router.get("/projects/{project_id}")
def get_project(request: Request, project_id: str) -> dict[str, Any]:
    return _gold(request).get_project(project_id)


@router.post("/projects/{project_id}/archive")
def archive_project(request: Request, project_id: str) -> dict[str, Any]:
    return _gold(request).archive_project(project_id)


@router.get("/projects/{project_id}/baselines")
def list_baselines(request: Request, project_id: str) -> dict[str, Any]:
    return _gold(request).list_baselines(project_id)


@router.post("/projects/{project_id}/baseline-bootstrap", status_code=202)
async def baseline_bootstrap(
    request: Request,
    project_id: str,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> JSONResponse:
    if idempotency_key is None or not str(idempotency_key).strip():
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="idempotency_key_invalid"),
        )
    key = str(idempotency_key).strip()
    if len(key) > 256:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="idempotency_key_invalid"),
        )
    try:
        payload = await request.json()
    except Exception as exc:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="proposal_count_invalid"),
        ) from exc
    if not isinstance(payload, dict):
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="proposal_count_invalid"),
        )
    allowed = {"proposal_count", "prelabel_enabled"}
    if set(payload.keys()) - allowed:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="proposal_count_invalid"),
        )
    if "proposal_count" not in payload:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="proposal_count_invalid"),
        )
    if "prelabel_enabled" not in payload:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="prelabel_enabled_invalid"),
        )
    operation = _gold(request).start_baseline_bootstrap(
        project_id=project_id,
        proposal_count=payload["proposal_count"],
        prelabel_enabled=payload["prelabel_enabled"],
        idempotency_key=key,
    )
    response = JSONResponse(content=operation_view(operation), status_code=202)
    response.headers["Location"] = f"/v1/operations/{operation.operation_id}"
    return response


@router.get("/projects/{project_id}/campaigns")
def list_campaigns(request: Request, project_id: str) -> dict[str, Any]:
    return _gold(request).list_campaigns(project_id)


@router.post("/projects/{project_id}/campaigns", status_code=201)
def create_campaign(
    request: Request, project_id: str, body: CampaignCreateRequest
) -> dict[str, Any]:
    return _gold(request).create_campaign(
        project_id=project_id,
        baseline_authoring_run_id=body.baseline_authoring_run_id,
        selection_policy_id=body.selection_policy_id,
        selection_policy_parameters=body.selection_policy_parameters,
        hard_calls=[item.model_dump() for item in body.hard_calls],
    )


@router.get("/campaigns/{campaign_id}")
def get_campaign(request: Request, campaign_id: str) -> dict[str, Any]:
    return _gold(request).get_campaign(campaign_id)


@router.post("/campaigns/{campaign_id}/close")
def close_campaign(request: Request, campaign_id: str) -> dict[str, Any]:
    return _gold(request).close_campaign(campaign_id)


@router.get("/campaigns/{campaign_id}/tasks")
def list_tasks(
    request: Request,
    campaign_id: str,
    kind: Literal["question_check", "absolute_relevance"] | None = None,
    state: Literal["pending", "completed"] | None = None,
    active: bool | None = None,
    case_id: str | None = None,
) -> dict[str, Any]:
    return _gold(request).list_tasks(
        campaign_id,
        kind=kind,
        state=state,
        active=active,
        case_id=case_id,
    )


@router.get("/campaigns/{campaign_id}/tasks/{task_id}")
def get_task(request: Request, campaign_id: str, task_id: str) -> dict[str, Any]:
    return _gold(request).get_task(campaign_id, task_id)


@router.post("/campaigns/{campaign_id}/tasks/{task_id}/question-check")
def submit_question_check(
    request: Request,
    campaign_id: str,
    task_id: str,
    body: QuestionCheckRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    key = _require_idempotency_key(idempotency_key)
    if isinstance(body, QuestionCheckEditRequest):
        payload: dict[str, Any] = {
            "decision": "edit",
            "effective_query": body.effective_query,
            "effective_category": body.effective_category,
            "effective_tags": body.effective_tags,
        }
    else:
        payload = {"decision": body.decision}
    return _gold(request).submit_question_check(
        campaign_id=campaign_id,
        task_id=task_id,
        idempotency_key=key,
        payload=payload,
        game_id=body.game_id,
        presentation_id=body.presentation_id,
    )


@router.post("/campaigns/{campaign_id}/tasks/{task_id}/relevance")
def submit_relevance(
    request: Request,
    campaign_id: str,
    task_id: str,
    body: RelevanceRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    key = _require_idempotency_key(idempotency_key)
    return _gold(request).submit_relevance(
        campaign_id=campaign_id,
        task_id=task_id,
        idempotency_key=key,
        relevance=body.relevance,
        game_id=body.game_id,
        presentation_id=body.presentation_id,
    )


@router.post("/campaigns/{campaign_id}/preferences")
def submit_preference(
    request: Request,
    campaign_id: str,
    body: PreferenceRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    key = _require_idempotency_key(idempotency_key)
    return _gold(request).submit_preference(
        campaign_id=campaign_id,
        idempotency_key=key,
        case_id=body.case_id,
        preferred_chunk_id=body.preferred_chunk_id,
        other_chunk_id=body.other_chunk_id,
        game_id=body.game_id,
        presentation_id=body.presentation_id,
    )


@router.get("/campaigns/{campaign_id}/contribution")
def contribution(request: Request, campaign_id: str) -> dict[str, Any]:
    return _gold(request).contribution(campaign_id)


@router.post("/campaigns/{campaign_id}/export")
def export_campaign(request: Request, campaign_id: str) -> JSONResponse:
    body, status = _gold(request).export_campaign(campaign_id)
    return JSONResponse(content=body, status_code=status)


@router.get("/campaigns/{campaign_id}/registrations")
def list_registrations(request: Request, campaign_id: str) -> dict[str, Any]:
    return _gold(request).list_registrations(campaign_id)


@router.get("/campaigns/{campaign_id}/registrations/{dataset_id}/training-package")
def get_training_package(
    request: Request, campaign_id: str, dataset_id: str
) -> dict[str, Any]:
    return _gold(request).get_training_package(campaign_id, dataset_id)


class ExperimentAdmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline_authoring_run_id: str = Field(min_length=1)
    experiment: WorkspaceExperiment


class ExperimentSealRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_watermark: int = Field(ge=0, strict=True)


@router.post("/projects/{project_id}/workspace-experiments", status_code=201)
def admit_experiment(
    request: Request, project_id: str, body: ExperimentAdmissionRequest
) -> dict[str, Any]:
    return _gold(request).admit_workspace_experiment(
        project_id, body.baseline_authoring_run_id, body.experiment
    )


@router.get("/campaigns/{campaign_id}/scientific-seals")
def experiment_readiness(request: Request, campaign_id: str) -> dict[str, Any]:
    return _gold(request).experiment_readiness(campaign_id)


@router.post("/campaigns/{campaign_id}/scientific-seals", status_code=201)
def seal_experiment(
    request: Request, campaign_id: str, body: ExperimentSealRequest
) -> dict[str, Any]:
    return _gold(request).seal_experiment(campaign_id, body.expected_watermark)


@router.get("/campaigns/{campaign_id}/scientific-seals/{seal_id}/results")
def experiment_results(
    request: Request,
    campaign_id: str,
    seal_id: str,
    baseline_arm: str,
    candidate_arm: str,
) -> dict[str, Any]:
    return _gold(request).compare_experiment(
        campaign_id, seal_id, baseline_arm, candidate_arm
    )


class ExperimentDispositionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    baseline_arm: str = Field(min_length=1, max_length=64)
    candidate_arm: str = Field(min_length=1, max_length=64)
    result_id: str = Field(pattern=r"^goldresult_[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1, max_length=128)
    recommendation: Literal["retain_baseline", "qualify_candidate", "inconclusive"]
    rationale: str = Field(min_length=1, max_length=4096)
    compatibility_and_rollback: str = Field(min_length=1, max_length=4096)


@router.post(
    "/campaigns/{campaign_id}/scientific-seals/{seal_id}/dispositions", status_code=201
)
def record_experiment_disposition(
    request: Request, campaign_id: str, seal_id: str, body: ExperimentDispositionRequest
) -> dict[str, Any]:
    return _gold(request).record_experiment_disposition(
        campaign_id,
        seal_id,
        baseline_arm=body.baseline_arm,
        candidate_arm=body.candidate_arm,
        result_id=body.result_id,
        decision=body.model_dump(
            exclude={"baseline_arm", "candidate_arm", "result_id"}
        ),
    )


class HistoricalProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=256)


class HistoricalExperimentAdmissionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    baseline: GoldAuthoringRun
    experiment: HistoricalExperiment


@router.post("/historical-projects", status_code=201)
def create_historical_project(
    request: Request, body: HistoricalProjectRequest
) -> dict[str, Any]:
    return _gold(request).create_historical_project(body.title)


@router.post("/projects/{project_id}/historical-experiments", status_code=201)
def admit_historical_experiment(
    request: Request, project_id: str, body: HistoricalExperimentAdmissionRequest
) -> dict[str, Any]:
    return _gold(request).admit_historical_experiment(
        project_id, body.baseline, body.experiment
    )


class ReviewSealSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    run_id: str
    seal_id: str = Field(pattern=r"^goldseal_[0-9a-f]{64}$")


class ReviewAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["agreement", "consensus", "calibration"]
    runs: list[ReviewSealSelection] = Field(min_length=2, max_length=8)
    adjudicator: ReviewSealSelection | None = None


class ReferenceApprovalRequest(ReviewSealSelection):
    approved_by: str = Field(min_length=1, max_length=128, pattern=r"\S")


@router.get("/campaigns/{campaign_id}/review-runs")
def list_review_runs(request: Request, campaign_id: str) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.review_runs.list, campaign_id)


@router.post("/campaigns/{campaign_id}/review-runs", status_code=201)
def create_review_run(
    request: Request,
    campaign_id: str,
    body: ReviewRunMetadata,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    service = _gold(request)
    run = service._call(
        service.review_runs.create,
        campaign_id,
        body,
        _require_idempotency_key(idempotency_key),
    )
    return service.get_campaign(run.campaign_id)


@router.delete("/campaigns/{campaign_id}/review-run")
def delete_review_run(request: Request, campaign_id: str) -> dict[str, bool]:
    service = _gold(request)
    service._call(service.review_runs.retire, campaign_id, archive=False)
    return {"deleted": True}


@router.post("/campaigns/{campaign_id}/review-run/archive")
def archive_review_run(request: Request, campaign_id: str) -> dict[str, bool]:
    service = _gold(request)
    service._call(service.review_runs.retire, campaign_id, archive=True)
    return {"archived": True}


@router.post("/campaigns/{campaign_id}/review-analysis")
def analyze_review_runs(
    request: Request, campaign_id: str, body: ReviewAnalysisRequest
) -> dict[str, Any]:
    service = _gold(request)
    return service._call(
        service.review_runs.analyze,
        campaign_id,
        body.runs,
        operation=body.operation,
        adjudicator=body.adjudicator,
    )


@router.post("/campaigns/{campaign_id}/review-reference")
def approve_review_reference(
    request: Request, campaign_id: str, body: ReferenceApprovalRequest
) -> dict[str, Any]:
    service = _gold(request)
    return service._call(
        service.review_runs.approve_reference,
        campaign_id,
        body.run_id,
        body.seal_id,
        body.approved_by.strip(),
    )


class ReviewerLabelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=128)


@router.get("/studies")
def list_scientific_studies(request: Request) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.review_runs.studies)


@router.get("/reviewers")
def list_reviewers(request: Request) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.review_runs.reviewers)


@router.post("/reviewers", status_code=201)
def create_reviewer(request: Request, body: ReviewerLabelRequest) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.review_runs.save_reviewer, body.label)


@router.patch("/reviewers/{reviewer_id}")
def rename_reviewer(
    request: Request, reviewer_id: str, body: ReviewerLabelRequest
) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.review_runs.save_reviewer, body.label, reviewer_id)


@router.get("/campaigns/{campaign_id}/review-analysis")
def list_review_analyses(request: Request, campaign_id: str) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.review_runs.saved_analyses, campaign_id)


def _require_portable_json(request: Request) -> None:
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="experiment_package_invalid"),
        )


async def _portable_document(request: Request) -> bytes:
    from offline_rag.app.gold_lab.portable_review import MAX_PACKAGE_BYTES

    _require_portable_json(request)
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_PACKAGE_BYTES:
            raise AppError(
                ErrorCode.REQUEST_INVALID,
                details=SafeErrorDetails(reason="experiment_package_invalid"),
            )
        raw.extend(chunk)
    return bytes(raw)


@router.get("/portable-assignments")
def imported_review_assignments(request: Request) -> dict[str, Any]:
    service = _gold(request)
    return service._call(service.portable.offline_runs) | {
        "review_only": _runtime(request).review_only
    }


@router.post("/portable-assignments")
async def import_review_assignment(request: Request) -> dict[str, Any]:
    from starlette.concurrency import run_in_threadpool

    service = _gold(request)
    raw = await _portable_document(request)
    return await run_in_threadpool(
        service._call, service.portable.import_assignment, raw
    )


@router.post("/campaigns/{campaign_id}/portable-assignment")
def export_review_assignment(request: Request, campaign_id: str):
    from fastapi.responses import Response

    service = _gold(request)
    _require_portable_json(request)
    raw = service._call(service.portable.issue, campaign_id)
    return Response(
        raw,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{campaign_id}-assignment.json"'
        },
    )


@router.get("/campaigns/{campaign_id}/portable-response")
def export_review_response(request: Request, campaign_id: str):
    from fastapi.responses import Response

    service = _gold(request)
    raw = service._call(service.portable.response, campaign_id)
    return Response(
        raw,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{campaign_id}-response.json"'
        },
    )


@router.post("/portable-responses")
async def import_response_for_origin(
    request: Request,
    study_id: str | None = None,
    attested: Annotated[bool, Header()] = False,
) -> dict[str, Any]:
    from starlette.concurrency import run_in_threadpool

    if not attested:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="review_response_attestation_required"),
        )
    service = _gold(request)
    raw = await _portable_document(request)
    return await run_in_threadpool(
        service._call, service.portable.receive_for_origin, raw, study_id
    )


@router.post("/campaigns/{campaign_id}/portable-response")
async def import_review_response(
    request: Request, campaign_id: str, attested: Annotated[bool, Header()] = False
) -> dict[str, Any]:
    from starlette.concurrency import run_in_threadpool

    if not attested:
        raise AppError(
            ErrorCode.REQUEST_INVALID,
            details=SafeErrorDetails(reason="review_response_attestation_required"),
        )
    service = _gold(request)
    raw = await _portable_document(request)
    return await run_in_threadpool(
        service._call, service.portable.receive, campaign_id, raw
    )

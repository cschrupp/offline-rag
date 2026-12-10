"""Manual package exchange over canonical campaigns, tasks and ledger rows."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal
from uuid import uuid4

from offline_rag.app.gold_lab.baseline import (
    validate_ledger_record_against_sealed_authority,
)
from offline_rag.app.gold_lab.effective_state import fold_effective_state
from offline_rag.app.gold_lab.errors import GoldLabError
from offline_rag.app.gold_lab.historical_source import (
    gold_source_context,
    resolve_historical_experiment_chunk,
)
from offline_rag.app.gold_lab.idempotency import normalize_idempotency_key
from offline_rag.app.gold_lab.ids import (
    ABSOLUTE_RELEVANCE_CONTRACT,
    QUESTION_CHECK_CONTRACT,
    absolute_relevance_task_id,
    question_check_task_id,
)
from offline_rag.app.gold_lab.leases import GoldLabCampaignLease, GoldLabProjectLease
from offline_rag.app.gold_lab.models import (
    GoldCampaign,
    GoldCampaignStatus,
    GoldLedgerRecord,
    GoldLedgerRecordType,
    GoldProject,
    HardCallsArtifact,
    QuestionCheckPayload,
    ReviewRunMetadata,
    build_selection_policy,
)
from offline_rag.app.gold_lab.mutations import _require_presentation_eligibility
from offline_rag.app.gold_lab.paths import campaign_dir, project_json_path
from offline_rag.app.gold_lab.portable_review import (
    AssignedPassage,
    AssignedQuestion,
    Assignment,
    Digest,
    PackageModel,
    Response,
    ReviewEvent,
    decode_package,
    encode_package,
    payload_digest,
    validate_response,
)
from offline_rag.app.gold_lab.publish import atomic_publish_nested_directory
from offline_rag.app.gold_lab.question_check import (
    canonical_question_check_request_payload,
)
from offline_rag.app.gold_lab.reviewable import is_reviewable_case
from offline_rag.app.gold_lab.tasks import project_tasks
from offline_rag.app.workspace.models import canonical_request_fingerprint
from offline_rag.gold_authoring.models import GoldAuthoringRun, SilverCase
from offline_rag.gold_authoring.pooling_models import PoolCandidate
from offline_rag.ingestion.io import atomic_write_text

if TYPE_CHECKING:
    from offline_rag.app.gold_lab.review_runs import ReviewRunService

ISSUED_ASSIGNMENT = "issued-assignment.json"
OFFLINE_ASSIGNMENT = "offline-assignment.json"
IMPORTED_RESPONSE = "imported-response.json"
_IMPORTED_PROJECT = "goldproj_00000000000000000000000000000000"


def load_package[Payload: (Assignment, Response)](
    raw: bytes, kind: type[Payload]
) -> Payload:
    try:
        return decode_package(raw, kind)
    except (ValueError, TypeError, RecursionError, GoldLabError) as exc:
        raise GoldLabError(
            "experiment_package_invalid", "Invalid review package."
        ) from exc


class ImportedResponseReceipt(PackageModel):
    contract: Literal["seneca-review-receipt-v1"] = "seneca-review-receipt-v1"
    attestation: Literal["scientist_confirmed"] = "scientist_confirmed"
    received_at: datetime
    response_sha256: Digest
    response: Response


def load_imported_response(path: Path) -> Response:
    try:
        receipt = ImportedResponseReceipt.model_validate_json(path.read_bytes())
        if receipt.response_sha256 != payload_digest(receipt.response):
            raise ValueError("response digest mismatch")
    except (OSError, ValueError, TypeError, GoldLabError) as exc:
        raise GoldLabError(
            "experiment_custody_failed",
            "Imported response receipt is unavailable or invalid.",
        ) from exc
    return receipt.response


def received_records(
    root: Path, campaign: GoldCampaign, baseline: GoldAuthoringRun
) -> list[GoldLedgerRecord]:
    """Read a complete imported ledger snapshot from one atomic publication."""
    assignment = load_package((root / ISSUED_ASSIGNMENT).read_bytes(), Assignment)
    response = load_imported_response(root / IMPORTED_RESPONSE)
    return validate_records(assignment, response, campaign, baseline)


def validate_records(
    assignment: Assignment,
    response: Response,
    campaign: GoldCampaign,
    baseline: GoldAuthoringRun,
    *,
    previous: Response | None = None,
) -> list[GoldLedgerRecord]:
    """Verify wire events and replay the canonical fold against the sealed baseline."""
    try:
        if (
            assignment.run_id != campaign.campaign_id
            or assignment.reviewer_id != campaign.review_run.reviewer_id
            or assignment.experiment_sha256 != campaign.experiment_sha256
        ):
            raise ValueError("assignment no longer matches the issued run")
        validate_response(assignment, response, previous=previous)
        records = []
        ids = set()
        for sequence, event in enumerate(response.events, 1):
            if event.sequence != sequence or event.record_id in ids:
                raise ValueError("invalid record sequence or duplicate record identity")
            ids.add(event.record_id)
            question = isinstance(event.payload, QuestionCheckPayload)
            _require_presentation_eligibility(
                event.game_id, event.presentation_id, absolute=not question
            )
            request = {
                "kind": "question_check" if question else "absolute_relevance",
                "campaign_id": campaign.campaign_id,
                "case_id": event.case_id,
                "game_id": event.game_id,
                "presentation_id": event.presentation_id,
            }
            if question:
                request["payload"] = canonical_question_check_request_payload(
                    event.payload
                )
            else:
                request["candidate_chunk_id"] = event.candidate_chunk_id
                request["relevance"] = event.payload.relevance
            if event.request_fingerprint != canonical_request_fingerprint(
                request
            ) or event.idempotency_key != normalize_idempotency_key(
                event.idempotency_key
            ):
                raise ValueError("review event request identity mismatch")
            record = GoldLedgerRecord(
                **event.model_dump(mode="python", exclude={"payload"}),
                payload=event.payload.model_dump(exclude_none=True),
                record_type=(
                    GoldLedgerRecordType.QUESTION_CHECK
                    if question
                    else GoldLedgerRecordType.ABSOLUTE_RELEVANCE
                ),
                semantic_contract=(
                    QUESTION_CHECK_CONTRACT if question else ABSOLUTE_RELEVANCE_CONTRACT
                ),
                project_id=campaign.project_id,
                campaign_id=campaign.campaign_id,
                workspace_id=campaign.workspace_id,
                snapshot_id=campaign.snapshot_id,
                experiment_sha256=campaign.experiment_sha256,
                chunk_set_id=campaign.chunk_set_id,
                authoring_run_id=campaign.baseline_authoring_run_id,
                selection_policy_id=campaign.selection_policy.selection_policy_id,
                selection_policy_fingerprint=(
                    campaign.selection_policy.selection_policy_fingerprint
                ),
            )
            validate_ledger_record_against_sealed_authority(
                record, campaign=campaign, baseline=baseline
            )
            records.append(record)
        state = fold_effective_state(
            campaign_id=campaign.campaign_id, baseline=baseline, records=records
        )
        if response.completed and any(
            task.active and task.state == "pending" for task in project_tasks(state)
        ):
            raise ValueError("completed response has unfinished assigned work")
        return records
    except (ValueError, TypeError) as exc:
        raise GoldLabError("experiment_package_invalid", str(exc)) from exc


class PortableReviewService:
    def __init__(self, review_runs: ReviewRunService) -> None:
        self.runs = review_runs
        self.settings = review_runs.settings
        self.store = review_runs.store
        self.mutations = review_runs.mutations

    def _root(self, run_id: str) -> Path:
        return campaign_dir(self.settings, run_id)

    def _run(self, run_id: str) -> GoldCampaign:
        run = self.store.get_campaign(run_id)
        if run.review_run is None:
            raise GoldLabError("experiment_binding_mismatch", "Select a Review Run.")
        return run

    def status(self, run_id: str) -> dict[str, bool]:
        root = self._root(run_id)
        portable = root / OFFLINE_ASSIGNMENT
        issued = root / ISSUED_ASSIGNMENT
        receipt = root / IMPORTED_RESPONSE
        response = load_imported_response(receipt) if receipt.is_file() else None
        return {
            "offline": portable.is_file(),
            "issued": issued.is_file(),
            "received": response is not None,
            "response_completed": response.completed if response else False,
        }

    def issue(self, run_id: str) -> bytes:
        probe = self._run(run_id)
        with (
            GoldLabProjectLease(self.settings, probe.project_id),
            GoldLabCampaignLease(self.settings, run_id),
        ):
            run = self._run(run_id)
            path = self._root(run_id) / ISSUED_ASSIGNMENT
            if path.is_file():
                return encode_package(load_package(path.read_bytes(), Assignment))
            if (
                run.portable_assignment_sha256 is not None
                or run.status != GoldCampaignStatus.OPEN
                or run.review_archived
                or run.experiment_review_hold
                or self.mutations.ledger.list_records(run_id)
            ):
                raise GoldLabError(
                    "experiment_binding_mismatch",
                    "Export an open run with no local judgments.",
                )
            baseline = self.mutations._load_baseline(run)
            experiment = self.runs.seals._experiment(run)
            binding = experiment.evidence_binding()
            evidence = {}
            questions = []
            for case in baseline.cases:
                if not is_reviewable_case(case):
                    continue
                passages = []
                # Use identity ordering so candidate position cannot expose ranking.
                for candidate in sorted(
                    case.candidates, key=lambda item: item.chunk_id
                ):
                    if candidate.chunk_id not in evidence:
                        chunk, _, name = resolve_historical_experiment_chunk(
                            self.settings,
                            binding,
                            chunk_id=candidate.chunk_id,
                            expected_document_id=candidate.document_id,
                            expected_section_path=candidate.section_path,
                        )
                        evidence[candidate.chunk_id] = gold_source_context(
                            chunk=chunk,
                            document_title=candidate.document_title,
                            source_name=name,
                        )
                    data = evidence[candidate.chunk_id].copy()
                    passages.append(
                        AssignedPassage(
                            task_id=absolute_relevance_task_id(
                                campaign_id=run_id,
                                case_id=case.draft_case_id,
                                candidate_chunk_id=candidate.chunk_id,
                            ),
                            child_id=data.pop("chunk_id"),
                            excerpt=data.pop("text"),
                            **data,
                        )
                    )
                questions.append(
                    AssignedQuestion(
                        group_id=case.draft_case_id,
                        task_id=question_check_task_id(
                            campaign_id=run_id, case_id=case.draft_case_id
                        ),
                        wording=case.proposed_query,
                        category=case.proposed_category,
                        tags=tuple(case.proposed_tags),
                        passages=tuple(passages),
                    )
                )
            assignment = Assignment(
                contract="seneca-review-assignment-v1",
                assignment_id=f"goldassignment_{uuid4().hex}",
                run_id=run_id,
                reviewer_id=run.review_run.reviewer_id,
                reviewer_label=run.review_run.reviewer_label,
                run_label=run.review_run.run_label,
                experiment_sha256=run.experiment_sha256,
                questions=tuple(questions),
            )
            raw = encode_package(assignment)
            atomic_write_text(path, raw.decode())
            return raw

    def import_assignment(self, raw: bytes) -> dict[str, str | bool]:
        assignment = load_package(raw, Assignment)
        run_id = assignment.run_id
        digest = payload_digest(assignment)
        destination = self._root(run_id)
        with (
            GoldLabProjectLease(self.settings, _IMPORTED_PROJECT),
            GoldLabCampaignLease(self.settings, run_id),
        ):
            if destination.exists():
                existing = self.store.get_campaign(run_id)
                if existing.portable_assignment_sha256 != digest:
                    reason = (
                        "portable_assignment_run_conflict"
                        if existing.portable_assignment_sha256 is None
                        else "experiment_package_invalid"
                    )
                    raise GoldLabError(reason, "Run identity already exists.")
                self.assignment(existing)
                return {"campaign_id": run_id, "already_imported": True}
            if destination.with_name(f".retired-{run_id}").exists():
                raise GoldLabError(
                    "experiment_binding_mismatch", "Run identity is retired."
                )
            self._ensure_offline_project()
            campaign, baseline = self._offline_run(assignment, digest)

            def populate(staged):
                atomic_write_text(staged / "campaign.json", campaign.model_dump_json())
                atomic_write_text(staged / OFFLINE_ASSIGNMENT, raw.decode("utf-8"))
                atomic_write_text(staged / "baseline" / "authoring_run.json", baseline)
                atomic_write_text(
                    staged / "hard_calls.json",
                    HardCallsArtifact(campaign_id=run_id).model_dump_json(),
                )
                (staged / "ledger").mkdir()
                (staged / "projection").mkdir()

            atomic_publish_nested_directory(destination, populate)
            return {"campaign_id": run_id, "already_imported": False}

    def _ensure_offline_project(self) -> None:
        path = project_json_path(self.settings, _IMPORTED_PROJECT)
        if not path.exists():
            project = GoldProject(
                project_id=_IMPORTED_PROJECT,
                workspace_id=None,
                title="Imported review assignments",
                project_type="benchmark",
                created_at=datetime.now(UTC),
            )
            atomic_write_text(path, project.model_dump_json())

    def _offline_run(
        self, assignment: Assignment, digest: str
    ) -> tuple[GoldCampaign, str]:
        created = datetime.now(UTC)
        baseline = GoldAuthoringRun(
            authoring_run_id=f"portable_{digest}",
            authorcfg_id=f"authorcfg_{digest}",
            network_policy="localhost_only",
            corpus_name="Portable review excerpts",
            corpus_id=f"portable_{digest}",
            chunk_set_id=f"portable_{digest}",
            created_at=created,
            cases=[
                SilverCase(
                    draft_case_id=question.group_id,
                    proposed_query=question.wording,
                    proposed_category=question.category,
                    proposed_tags=list(question.tags),
                    candidates=[
                        PoolCandidate(
                            chunk_id=item.child_id,
                            document_id=item.document_id,
                            document_title=item.document_title,
                            section_path=list(item.section_path),
                        )
                        for item in question.passages
                    ],
                )
                for question in assignment.questions
            ],
        )
        raw = baseline.model_dump_json()
        run = GoldCampaign(
            campaign_id=assignment.run_id,
            project_id=_IMPORTED_PROJECT,
            workspace_id=None,
            snapshot_id=None,
            workspace_revision_at_creation=None,
            chunk_set_id=baseline.chunk_set_id,
            corpus_id=baseline.corpus_id,
            corpus_name=baseline.corpus_name,
            baseline_authoring_run_id=baseline.authoring_run_id,
            baseline_sha256=hashlib.sha256(raw.encode()).hexdigest(),
            selection_policy=build_selection_policy(
                selection_policy_id="portable-review-v1", project_type="benchmark"
            ),
            experiment_sha256=assignment.experiment_sha256,
            portable_assignment_sha256=digest,
            created_at=created,
            review_run=ReviewRunMetadata(
                reviewer_id=assignment.reviewer_id,
                reviewer_label=assignment.reviewer_label,
                run_label=assignment.run_label,
                group_ids=tuple(item.group_id for item in assignment.questions),
            ),
        )
        return run, raw

    def assignment(self, run: GoldCampaign) -> Assignment:
        assignment = load_package(
            (self._root(run.campaign_id) / OFFLINE_ASSIGNMENT).read_bytes(), Assignment
        )
        if (
            payload_digest(assignment) != run.portable_assignment_sha256
            or assignment.run_id != run.campaign_id
            or assignment.reviewer_id != run.review_run.reviewer_id
            or assignment.experiment_sha256 != run.experiment_sha256
        ):
            raise GoldLabError(
                "experiment_binding_mismatch", "Imported assignment changed."
            )
        return assignment

    def offline_runs(self) -> dict:
        return {
            "runs": [
                {
                    "campaign_id": run.campaign_id,
                    "status": run.status,
                    "run_label": run.review_run.run_label,
                    "reviewer_label": run.review_run.reviewer_label,
                }
                for run in self.store.list_campaigns(project_id=_IMPORTED_PROJECT)
                if run.portable_assignment_sha256 is not None
            ]
        }

    def response(self, run_id: str) -> bytes:
        with GoldLabCampaignLease(self.settings, run_id):
            run = self._run(run_id)
            if run.portable_assignment_sha256 is None:
                raise GoldLabError(
                    "experiment_binding_mismatch", "Select an imported assignment."
                )
            assignment = self.assignment(run)
            state = self.mutations.load_effective_state(run_id)
            response = Response(
                contract="seneca-review-response-v1",
                assignment_id=assignment.assignment_id,
                assignment_sha256=payload_digest(assignment),
                run_id=run_id,
                reviewer_id=assignment.reviewer_id,
                completed=run.status == GoldCampaignStatus.CLOSED,
                events=tuple(
                    ReviewEvent.from_record(record) for record in state.records
                ),
            )
            validate_records(assignment, response, run, state.baseline)
            return encode_package(response)

    def receive_for_origin(
        self, raw: bytes, study_id: str | None
    ) -> dict[str, bool | str]:
        response = load_package(raw, Response)
        run = self._run(response.run_id)
        origin = run.experiment_campaign_id
        if origin is None or (study_id is not None and origin != study_id):
            raise GoldLabError(
                "portable_response_wrong_study", "Select the originating study."
            )
        result = self.receive(response.run_id, raw)
        return {**result, "campaign_id": response.run_id, "study_id": origin}

    def receive(self, run_id: str, raw: bytes) -> dict[str, bool]:
        response = load_package(raw, Response)
        if response.run_id != run_id:
            raise GoldLabError(
                "portable_response_wrong_study", "Select the originating Review Run."
            )
        probe = self._run(run_id)
        with (
            GoldLabProjectLease(self.settings, probe.project_id),
            GoldLabCampaignLease(self.settings, run_id),
        ):
            run = self._run(run_id)
            root = self._root(run_id)
            issued_path = root / ISSUED_ASSIGNMENT
            receipt = root / IMPORTED_RESPONSE
            if not issued_path.is_file():
                raise GoldLabError(
                    "experiment_binding_mismatch",
                    "No assignment was issued for this run.",
                )
            assignment = load_package(issued_path.read_bytes(), Assignment)
            previous = load_imported_response(receipt) if receipt.is_file() else None
            if previous == response:
                self.mutations.load_effective_state(run_id)
                return {"already_imported": True, "completed": response.completed}
            if run.status != GoldCampaignStatus.OPEN or run.review_archived:
                raise GoldLabError(
                    "experiment_binding_mismatch", "The run is closed or archived."
                )
            self.runs.seals._experiment(run)
            if any((root / "ledger").glob("*.json")):
                raise GoldLabError(
                    "experiment_binding_mismatch", "Run already has local judgments."
                )
            validate_records(
                assignment,
                response,
                run,
                self.mutations._load_baseline(run),
                previous=previous,
            )
            # This file is the only publication of the imported history and its completion claim.
            imported = ImportedResponseReceipt(
                received_at=datetime.now(UTC),
                response_sha256=payload_digest(response),
                response=response,
            )
            atomic_write_text(receipt, imported.model_dump_json())
            return {"already_imported": False, "completed": response.completed}

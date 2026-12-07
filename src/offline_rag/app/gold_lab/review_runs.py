"""Independent Review Runs backed by canonical Gold Lab campaigns."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from datetime import UTC, datetime
from uuid import uuid4

from offline_rag.app.gold_lab.artifact_reads import read_confined_artifact
from offline_rag.app.gold_lab.errors import GoldLabError
from offline_rag.app.gold_lab.experiment_scoring import EffectiveGrade
from offline_rag.app.gold_lab.idempotency import normalize_idempotency_key
from offline_rag.app.gold_lab.ids import new_campaign_id
from offline_rag.app.gold_lab.leases import GoldLabCampaignLease, GoldLabProjectLease
from offline_rag.app.gold_lab.models import (
    GoldCampaign,
    GoldCampaignStatus,
    ReviewRunMetadata,
)
from offline_rag.app.gold_lab.paths import campaign_dir, campaign_json_path, project_dir
from offline_rag.app.gold_lab.publish import atomic_publish_nested_directory
from offline_rag.app.gold_lab.tasks import blind_task_views
from offline_rag.ingestion.io import atomic_write_text


def linear_weighted_kappa(counts: list[list[int]]) -> dict:
    """Use ordinal disagreement weights |i-j| / 2 for grades 0, 1, 2."""
    rows = [sum(row) for row in counts]
    columns = [sum(counts[i][j] for i in range(3)) for j in range(3)]
    total = sum(rows)
    observed = sum(counts[i][j] * abs(i - j) for i in range(3) for j in range(3))
    expected = sum(
        rows[i] * columns[j] * abs(i - j) for i in range(3) for j in range(3)
    )
    reason = (
        None
        if expected
        else "no_joint_judgments"
        if not total
        else "zero_expected_disagreement"
    )
    return {
        "weighting": "linear",
        "value": 1 - observed * total / expected if expected else None,
        "undefined_reason": reason,
    }


_REFERENCE_DIRECTORIES = (
    "scientific-seals",
    "scientific-results",
    "configuration-dispositions",
    "scientific-dependencies",
    "approved-references",
)


class ReviewRunService:
    def __init__(self, seals) -> None:
        self.seals = seals
        self.mutations = seals.mutations
        self.store = self.mutations.store
        self.settings = seals.settings

    def _study(self, study_id: str) -> GoldCampaign:
        study = self.store.get_campaign(study_id)
        if study.experiment_sha256 is None or study.review_run is not None:
            raise GoldLabError("experiment_missing", "select an admitted experiment")
        return study

    def studies(self) -> dict:
        titles = {
            project.project_id: project.title for project in self.store.list_projects()
        }
        return {
            "studies": [
                {
                    "study_id": campaign.campaign_id,
                    "title": titles[campaign.project_id],
                    "source": campaign.corpus_name,
                    "workspace_id": campaign.workspace_id,
                    "held": campaign.experiment_review_hold,
                    "created_at": campaign.created_at,
                }
                for campaign in self.store.list_campaigns()
                if campaign.experiment_sha256 and campaign.review_run is None
            ]
        }

    def reviewers(self) -> dict:
        reviewers = {}
        for campaign in self.store.list_campaigns():
            if campaign.review_run is not None:
                reviewers.setdefault(
                    campaign.review_run.reviewer_id, campaign.review_run.reviewer_label
                )
        directory = self.settings.paths.gold_lab / "reviewers"
        if directory.is_dir():
            for path in sorted(directory.glob("*.json")):
                item = json.loads(path.read_bytes())
                reviewers[item["reviewer_id"]] = item["label"]
        return {
            "reviewers": [
                {"reviewer_id": key, "label": label}
                for key, label in sorted(
                    reviewers.items(), key=lambda item: (item[1], item[0])
                )
            ]
        }

    def save_reviewer(self, label: str, reviewer_id: str | None = None) -> dict:
        if reviewer_id is None:
            reviewer_id = f"reviewer_{uuid4().hex}"
        elif reviewer_id not in {
            row["reviewer_id"] for row in self.reviewers()["reviewers"]
        }:
            raise GoldLabError(
                "experiment_binding_mismatch", "reviewer identity not found"
            )
        item = {"reviewer_id": reviewer_id, "label": label}
        atomic_write_text(
            self.settings.paths.gold_lab
            / "reviewers"
            / f"{hashlib.sha256(reviewer_id.encode()).hexdigest()}.json",
            json.dumps(item),
        )
        return item

    def _referenced(self, run: GoldCampaign) -> bool:
        location = campaign_dir(self.settings, run.campaign_id)
        return any((location / name).exists() for name in _REFERENCE_DIRECTORIES)

    def saved_analyses(self, study_id: str) -> dict:
        study = self._study(study_id)
        analyses = []
        for run in self.store.list_campaigns(project_id=study.project_id):
            if run.experiment_campaign_id != study_id:
                continue
            root = campaign_dir(self.settings, run.campaign_id)
            for path in sorted((root / "scientific-dependencies").glob("*.json")):
                try:
                    raw = read_confined_artifact(
                        root, f"scientific-dependencies/{path.name}"
                    )
                    if hashlib.sha256(raw).hexdigest() != path.stem:
                        raise ValueError("analysis digest mismatch")
                    payload = json.loads(raw)
                    if payload["study_id"] != study_id:
                        raise ValueError("analysis study mismatch")
                    if payload["operation"] == "consensus":
                        self.seals._load_seal(run, payload["seal_id"])
                    for reference in payload["review_sources"]:
                        _, _, actual = self._completed(
                            study_id, reference["run_id"], reference["seal_id"]
                        )
                        if actual != reference:
                            raise ValueError("analysis source projection changed")
                except (OSError, ValueError, KeyError) as exc:
                    raise GoldLabError(
                        "experiment_custody_failed",
                        "saved analysis failed verification",
                    ) from exc
                analyses.append(payload | {"analysis_id": path.stem})
        return {"analyses": analyses}

    def list(self, study_id: str) -> dict:
        from offline_rag.app.gold_lab.portable_service import PortableReviewService

        portable = PortableReviewService(self)
        study = self._study(study_id)
        experiment = self.seals._experiment(study)
        baseline = self.mutations.load_effective_state(study_id).baseline
        runs = []
        labels = {r["reviewer_id"]: r["label"] for r in self.reviewers()["reviewers"]}
        for campaign in self.store.list_campaigns(project_id=study.project_id):
            if campaign.experiment_campaign_id == study_id:
                state = self.mutations.load_effective_state(campaign.campaign_id)
                tasks = blind_task_views(state)
                questions = [
                    task for task in tasks if task.task_kind == "question_check"
                ]
                evidence = [
                    task for task in tasks if task.task_kind == "absolute_relevance"
                ]
                excluded = {
                    case.draft_case_id
                    for case in state.baseline.cases
                    if (decision := state.current_question_for_case(case.draft_case_id))
                    and decision.decision.value == "reject"
                }
                assigned_groups = {case.draft_case_id for case in state.baseline.cases}
                runs.append(
                    {
                        "campaign_id": campaign.campaign_id,
                        "status": campaign.status.value,
                        "archived": campaign.review_archived,
                        **campaign.review_run.model_dump(mode="json"),
                        "reviewer_label": labels[campaign.review_run.reviewer_id],
                        "referenced": self._referenced(campaign),
                        "portable_review": portable.status(campaign.campaign_id),
                        "has_judgments": bool(state.records),
                        "work_complete": not any(
                            task.active and task.state == "pending" for task in tasks
                        ),
                        "progress": {
                            "questions_reviewed": sum(
                                task.state == "completed" for task in questions
                            ),
                            "questions_remaining": sum(
                                task.state == "pending" for task in questions
                            ),
                            "evidence_judged": sum(
                                task.active and task.state == "completed"
                                for task in evidence
                            ),
                            "evidence_ready": sum(
                                task.active and task.state == "pending"
                                for task in evidence
                            ),
                            "evidence_blocked": sum(
                                not task.active and task.case_id not in excluded
                                for task in evidence
                            ),
                        },
                        "assigned": len(tasks),
                        "completed": sum(task.state == "completed" for task in tasks),
                        "unassigned_groups": len(baseline.cases) - len(assigned_groups),
                        "excluded_candidates": sum(
                            task.case_id in excluded
                            and task.task_kind == "absolute_relevance"
                            for task in tasks
                        ),
                        "unjudged_candidates": sum(
                            task.case_id not in excluded
                            and task.task_kind == "absolute_relevance"
                            and task.state == "pending"
                            for task in tasks
                        ),
                    }
                )
        return {
            "study_id": study_id,
            "title": self.store.get_project(study.project_id).title,
            "source": study.corpus_name,
            "held": study.experiment_review_hold,
            "experiment_sha256": study.experiment_sha256,
            "population": {
                "documents": len(experiment.document_ids),
                "families": len({query.family_id for query in experiment.queries}),
                "queries": len(experiment.queries),
                "arms": len(experiment.arms),
                "recorded_rankings": sum(
                    ranking.state == "completed"
                    for query in experiment.queries
                    for ranking in query.rankings.values()
                ),
            },
            "groups": [
                {
                    "id": case.draft_case_id,
                    "question": case.proposed_query,
                    "candidates": len(case.candidates),
                }
                for case in baseline.cases
            ],
            "runs": runs,
        }

    def require_complete(self, campaign: GoldCampaign) -> None:
        if campaign.review_run is None:
            return
        from offline_rag.app.gold_lab.portable_service import (
            IMPORTED_RESPONSE,
            ISSUED_ASSIGNMENT,
            load_imported_response,
        )

        root = campaign_dir(self.settings, campaign.campaign_id)
        if (root / ISSUED_ASSIGNMENT).is_file() and (
            not (root / IMPORTED_RESPONSE).is_file()
            or not load_imported_response(root / IMPORTED_RESPONSE).completed
        ):
            raise GoldLabError(
                "experiment_review_incomplete",
                "Import a completed response before closing.",
            )
        tasks = self.mutations.blind_task_views(campaign.campaign_id)
        if any(task.active and task.state == "pending" for task in tasks):
            raise GoldLabError(
                "experiment_review_incomplete",
                "finish assigned review work before closing",
            )

    def create(
        self, study_id: str, request: ReviewRunMetadata, key: str
    ) -> GoldCampaign:
        study = self._study(study_id)
        if study.experiment_review_hold:
            raise GoldLabError(
                "experiment_review_held", "study is held for qualification"
            )
        fingerprint = hashlib.sha256(request.model_dump_json().encode()).hexdigest()
        token = hashlib.sha256(
            f"{study_id}\0{normalize_idempotency_key(key)}".encode()
        ).hexdigest()
        receipt = (
            project_dir(self.settings, study.project_id)
            / "review-run-requests"
            / f"{token}.json"
        )
        with GoldLabProjectLease(self.settings, study.project_id):
            if self.store.get_project(study.project_id).status.value != "active":
                raise GoldLabError("experiment_binding_mismatch", "project is archived")
            self.seals._experiment(study)
            state = self.mutations.load_effective_state(study_id)
            available = {case.draft_case_id for case in state.baseline.cases}
            chosen = available if request.group_ids is None else set(request.group_ids)
            if (
                not chosen
                or not chosen <= available
                or (
                    request.group_ids is not None
                    and len(chosen) != len(request.group_ids)
                )
            ):
                raise GoldLabError(
                    "experiment_package_invalid", "invalid review group subset"
                )
            if receipt.exists():
                record = json.loads(receipt.read_bytes())
                if record["fingerprint"] != fingerprint or record.get("retired"):
                    raise GoldLabError(
                        "experiment_binding_mismatch",
                        "review run request conflicts or is retired",
                    )
                cid = record["campaign_id"]
            else:
                cid = new_campaign_id()
                atomic_write_text(
                    receipt,
                    json.dumps({"campaign_id": cid, "fingerprint": fingerprint}),
                )
            destination = campaign_dir(self.settings, cid)
            with GoldLabCampaignLease(self.settings, cid):
                if destination.with_name(f".retired-{cid}").exists():
                    raise GoldLabError(
                        "experiment_binding_mismatch", "review run request is retired"
                    )
                if destination.exists():
                    return self.store.get_campaign(cid)
                baseline = state.baseline.model_copy(
                    update={
                        "cases": [
                            case
                            for case in state.baseline.cases
                            if case.draft_case_id in chosen
                        ]
                    }
                )
                baseline_raw = baseline.model_dump_json()
                campaign = GoldCampaign.model_validate(
                    study.model_dump()
                    | {
                        "campaign_id": cid,
                        "status": GoldCampaignStatus.OPEN,
                        "experiment_campaign_id": study_id,
                        "review_run": request,
                        "experiment_review_hold": False,
                        "created_at": datetime.now(UTC),
                        "baseline_sha256": hashlib.sha256(
                            baseline_raw.encode()
                        ).hexdigest(),
                    }
                )
                hard_calls = self.mutations.load_hard_calls(study_id).model_copy(
                    update={"campaign_id": cid, "designations": []}
                )

                def populate(staged):
                    atomic_write_text(
                        staged / "campaign.json", campaign.model_dump_json()
                    )
                    atomic_write_text(
                        staged / "baseline" / "authoring_run.json", baseline_raw
                    )
                    atomic_write_text(
                        staged / "hard_calls.json", hard_calls.model_dump_json()
                    )
                    atomic_write_text(
                        staged / "run-request.json",
                        json.dumps({"receipt": receipt.name}),
                    )
                    for folder in ("ledger", "projection"):
                        (staged / folder).mkdir()

                atomic_publish_nested_directory(destination, populate)
                return campaign

    def retire(self, run_id: str, *, archive: bool) -> None:
        probe = self.store.get_campaign(run_id)
        if probe.review_run is None or probe.portable_assignment_sha256 is not None:
            raise GoldLabError(
                "experiment_missing", "select a scientist-owned review run"
            )
        with (
            GoldLabProjectLease(self.settings, probe.project_id),
            GoldLabCampaignLease(self.settings, run_id),
        ):
            run = self.store.get_campaign(run_id)
            location = campaign_dir(self.settings, run_id)
            if archive:
                if run.status is not GoldCampaignStatus.CLOSED:
                    raise GoldLabError(
                        "experiment_review_incomplete",
                        "complete the run before archiving",
                    )
                updated = run.model_copy(update={"review_archived": True})
                atomic_write_text(
                    campaign_json_path(self.settings, run_id), updated.model_dump_json()
                )
                return
            if self._referenced(run):
                raise GoldLabError(
                    "experiment_binding_mismatch", "referenced run must be archived"
                )
            name = json.loads((location / "run-request.json").read_bytes())["receipt"]
            if re.fullmatch(r"[a-f0-9]{64}\.json", name) is None:
                raise GoldLabError(
                    "experiment_binding_mismatch", "invalid creation receipt identity"
                )
            receipt = (
                project_dir(self.settings, run.project_id)
                / "review-run-requests"
                / name
            )
            record = json.loads(receipt.read_bytes())
            if record["campaign_id"] != run_id:
                raise GoldLabError(
                    "experiment_binding_mismatch",
                    "review run receipt identity mismatch",
                )
            retired = location.with_name(f".retired-{run_id}")
            location.rename(retired)
            atomic_write_text(receipt, json.dumps(record | {"retired": True}))
            shutil.rmtree(retired)

    def _completed(self, study_id, run_id, seal_id):
        run = self.store.get_campaign(run_id)
        if (
            run.experiment_campaign_id != study_id
            or run.status is not GoldCampaignStatus.CLOSED
        ):
            raise GoldLabError(
                "experiment_binding_mismatch", "select a completed run of this study"
            )
        self.seals._experiment(run)
        projection = self.seals._load_seal(run, seal_id)
        if not projection["completed"] or "review_sources" in projection:
            raise GoldLabError(
                "experiment_review_incomplete", "select an individual completed seal"
            )
        reference = {
            "run_id": run_id,
            "seal_id": seal_id,
            "reviewer_id": run.review_run.reviewer_id,
            "ledger_watermark": projection["ledger_watermark"],
        }
        return run, projection, reference

    def approve_reference(self, study_id, run_id, seal_id, authority):
        _, _, ref = self._completed(study_id, run_id, seal_id)
        with GoldLabCampaignLease(self.settings, run_id):
            path = (
                campaign_dir(self.settings, run_id)
                / "approved-references"
                / f"{seal_id}.json"
            )
            if not path.exists():
                atomic_write_text(
                    path, json.dumps({"reference": ref, "approved_by": authority})
                )
            return json.loads(path.read_bytes())

    def analyze(self, study_id, selections, *, operation, adjudicator=None):
        study = self._study(study_id)
        if study.experiment_review_hold:
            raise GoldLabError(
                "experiment_review_held", "study is held for qualification"
            )
        if len({ref.run_id for ref in selections}) != len(selections):
            raise GoldLabError("experiment_binding_mismatch", "select distinct runs")
        if adjudicator and any(ref.run_id == adjudicator.run_id for ref in selections):
            raise GoldLabError(
                "experiment_binding_mismatch", "adjudicator must be a distinct run"
            )
        entries = [
            self._completed(study_id, ref.run_id, ref.seal_id) for ref in selections
        ]
        anchor = entries[0][0]
        projections = [item[1] for item in entries]
        refs = [item[2] for item in entries]
        if operation == "consensus" and len(
            {ref["reviewer_id"] for ref in refs}
        ) != len(refs):
            raise GoldLabError(
                "experiment_binding_mismatch", "select one consensus run per reviewer"
            )
        if operation != "consensus" and len(entries) != 2:
            raise GoldLabError(
                "experiment_package_invalid", "comparison requires two runs"
            )
        approval = None
        if operation == "calibration":
            reference = refs[1]
            approved = (
                campaign_dir(self.settings, reference["run_id"])
                / "approved-references"
                / f"{reference['seal_id']}.json"
            )
            if (
                not approved.exists()
                or json.loads(approved.read_bytes())["reference"] != reference
            ):
                raise GoldLabError(
                    "experiment_review_incomplete",
                    "select an explicitly approved reference",
                )
            approval = json.loads(approved.read_bytes())
        if operation != "consensus":
            projections_by_case = []
            for projection in projections:
                projections_by_case.append(
                    {
                        (group, item["child_id"]): item["grade"]
                        for group, items in projection["grades"].items()
                        for item in items
                    }
                )
            left, right = projections_by_case
            overlap = set(projections[0]["assigned_groups"]) & set(
                projections[1]["assigned_groups"]
            )
            jointly_judged = sorted(set(left) & set(right))
            counts = [[0] * 3 for _ in range(3)]
            for key in jointly_judged:
                counts[left[key]][right[key]] += 1
            baseline = self.mutations.load_effective_state(study_id).baseline
            expected_overlap = {
                (case.draft_case_id, candidate.chunk_id)
                for case in baseline.cases
                if case.draft_case_id in overlap
                for candidate in case.candidates
            }
            excluded = [
                {key for key in expected_overlap if key[0] in p["excluded_groups"]}
                for p in projections
            ]
            matched = sum(counts[i][i] for i in range(3))
            return self._save_analysis(
                anchor,
                {
                    "operation": operation,
                    "study_id": study_id,
                    "review_sources": refs,
                    **(
                        {"reference_approval": approval} if approval is not None else {}
                    ),
                    "kind": "intra_reviewer"
                    if refs[0]["reviewer_id"] == refs[1]["reviewer_id"]
                    else "inter_reviewer",
                    "assigned_overlap_groups": sorted(overlap),
                    "jointly_judged": len(jointly_judged),
                    "known_overlap_candidates": len(expected_overlap),
                    "unjudged_in_overlap": [
                        len(expected_overlap - removed - grades.keys())
                        for grades, removed in zip((left, right), excluded, strict=True)
                    ],
                    "excluded_candidates_in_overlap": [
                        len(items) for items in excluded
                    ],
                    "exact_matches": matched,
                    "agreement": matched / len(jointly_judged)
                    if jointly_judged
                    else None,
                    "grade_matrix": counts,
                    "weighted_kappa": linear_weighted_kappa(counts),
                    "assigned_groups": [len(p["assigned_groups"]) for p in projections],
                    "judged": [len(left), len(right)],
                    "excluded_groups": [p["excluded_groups"] for p in projections],
                    "question_check_disagreements": sorted(
                        overlap
                        & (
                            set(projections[0]["excluded_groups"])
                            ^ set(projections[1]["excluded_groups"])
                        )
                    ),
                },
            )

        adjudication = (
            self._completed(study_id, adjudicator.run_id, adjudicator.seal_id)
            if adjudicator
            else None
        )
        sources = {
            group: [p for p in projections if group in p["assigned_groups"]]
            for group in sorted(
                {group for p in projections for group in p["assigned_groups"]}
            )
        }
        excluded = []
        children = {}
        grades = {}
        resolutions = []
        unresolved = []
        resolution_items = {}
        for group, observations in sources.items():
            decisions = [group in p["excluded_groups"] for p in observations]
            deciding = (
                adjudication[1]
                if adjudication and group in adjudication[1]["assigned_groups"]
                else None
            )
            qc_disputed = len(set(decisions)) != 1
            if qc_disputed and deciding is None:
                unresolved.append(group)
                continue
            is_excluded = (
                group in deciding["excluded_groups"] if qc_disputed else decisions[0]
            )
            if is_excluded:
                excluded.append(group)
                if qc_disputed:
                    resolutions.append(group)
                    resolution_items[group] = {
                        "question_check": "adjudicator",
                        "candidates": [],
                    }
                continue
            accepting = [p for p in observations if group not in p["excluded_groups"]]
            grade_maps = [
                {item["child_id"]: item for item in p["grades"][group]}
                for p in accepting
            ]
            exact_children = accepting[0]["group_children"][group]
            disputed = [
                child
                for child in exact_children
                if len({by_child[child]["grade"] for by_child in grade_maps}) > 1
            ]
            if disputed and (deciding is None or group in deciding["excluded_groups"]):
                unresolved.append(group)
                continue
            if disputed or qc_disputed:
                resolutions.append(group)
                resolution_items[group] = {
                    "question_check": "adjudicator" if qc_disputed else "unanimous",
                    "candidates": disputed,
                }
            overrides = (
                {item["child_id"]: item for item in deciding["grades"][group]}
                if disputed
                else {}
            )
            children[group] = exact_children
            grades[group] = [
                EffectiveGrade(
                    **(overrides[child] if child in disputed else grade_maps[0][child])
                )
                for child in exact_children
            ]
        if unresolved:
            return {"completed": False, "unresolved_groups": unresolved}
        authority = {
            "runs": refs,
            "adjudicator": adjudication[2] if adjudication else None,
            "resolved_groups": resolutions,
            "resolution_items": resolution_items,
            "rule": "unanimous-in-assigned-population-or-explicit-group-adjudication-v1",
        }
        with GoldLabCampaignLease(self.settings, anchor.campaign_id):
            result = self.seals.publish_projection(
                anchor,
                self.seals._experiment(anchor),
                watermark=refs[0]["ledger_watermark"],
                completed=True,
                excluded=excluded,
                group_children=children,
                grades=grades,
                assigned=list(sources),
                projection=json.dumps(authority, sort_keys=True).encode(),
                review_sources=authority,
            )
        return self._save_analysis(
            anchor,
            result
            | {
                "campaign_id": anchor.campaign_id,
                "operation": "consensus",
                "study_id": study_id,
                "review_sources": refs,
                "adjudicator": authority["adjudicator"],
                "resolved_groups": resolutions,
            },
        )

    def _save_analysis(self, campaign, result):
        data = json.dumps(result, sort_keys=True, separators=(",", ":"))
        identity = hashlib.sha256(data.encode()).hexdigest()
        with GoldLabCampaignLease(self.settings, campaign.campaign_id):
            path = (
                campaign_dir(self.settings, campaign.campaign_id)
                / "scientific-dependencies"
                / f"{identity}.json"
            )
            if path.exists() and path.read_text() != data:
                raise GoldLabError(
                    "experiment_custody_failed", "analysis artifact changed"
                )
            if not path.exists():
                atomic_write_text(path, data)
        return result | {"analysis_id": identity}

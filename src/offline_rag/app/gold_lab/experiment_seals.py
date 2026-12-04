"""Immutable scientific seals and saved experiment results for native campaigns."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from typing import Any

from offline_rag.app.gold_lab.artifact_reads import read_confined_artifact
from offline_rag.app.gold_lab.errors import GoldLabError
from offline_rag.app.gold_lab.experiment import WorkspaceExperiment
from offline_rag.app.gold_lab.experiment_scoring import (
    EffectiveGrade,
    QueryJudgmentBasis,
    project_gold_case,
    scientific_seal_id,
    score_saved_pair,
    summarize_paired_metric,
)
from offline_rag.app.gold_lab.historical_source import (
    resolve_historical_experiment_chunk,
)
from offline_rag.app.gold_lab.leases import GoldLabCampaignLease
from offline_rag.app.gold_lab.models import GoldCampaign, GoldCampaignStatus
from offline_rag.app.gold_lab.mutations import GoldLabMutationService
from offline_rag.app.gold_lab.paths import campaign_dir
from offline_rag.app.gold_lab.projection import project_authoring_run, projection_text
from offline_rag.app.gold_lab.publish import atomic_publish_nested_directory
from offline_rag.evaluation.gold import (
    GoldCase,
    GoldDatasetMeta,
    compute_gold_dataset_id,
    load_gold_dataset,
)
from offline_rag.ingestion.io import atomic_write_text

_SEAL_ID = re.compile(r"goldseal_[0-9a-f]{64}")


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _json_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode()


class ExperimentSealService:
    """Read the canonical ledger, publish a scientific seal, and score saved ranks."""

    def __init__(self, mutations: GoldLabMutationService) -> None:
        self.mutations = mutations
        self.settings = mutations.settings

    def _experiment(self, campaign: GoldCampaign) -> WorkspaceExperiment:
        if campaign.experiment_sha256 is None:
            raise GoldLabError(
                "experiment_missing", "this is not an experiment campaign"
            )
        try:
            raw = read_confined_artifact(
                campaign_dir(self.settings, campaign.campaign_id), "experiment.json"
            )
            if _digest(raw) != campaign.experiment_sha256:
                raise ValueError("experiment custody digest mismatch")
            experiment = WorkspaceExperiment.model_validate_json(raw)
            experiment.verify_index_manifests(self.settings)
        except (ValueError, OSError) as exc:
            raise GoldLabError(
                "experiment_custody_failed", "execution custody failed"
            ) from exc
        return experiment

    def seal(self, campaign_id: str, *, expected_watermark: int) -> dict[str, Any]:
        with GoldLabCampaignLease(self.settings, campaign_id):
            campaign = self.mutations.store.get_campaign(campaign_id)
            experiment = self._experiment(campaign)
            state = self.mutations.load_effective_state(campaign_id)
            watermark = state.records[-1].sequence if state.records else 0
            if watermark != expected_watermark:
                raise GoldLabError(
                    "experiment_stale_review", "judgments changed before registration"
                )
            completed = True
            excluded: list[str] = []
            group_children: dict[str, dict[str, str]] = {}
            grades: dict[str, list[EffectiveGrade]] = {}
            evidence_binding = experiment.evidence_binding()
            current_judgments = {
                (entry.record.case_id, entry.record.candidate_chunk_id): entry
                for entry in state.absolute_current_by_task.values()
            }
            for case in state.baseline.cases:
                case_id = case.draft_case_id
                question = state.current_question_for_case(case_id)
                if question is None:
                    completed = False
                    continue
                if question.decision.value == "reject":
                    excluded.append(case_id)
                    continue
                if question.effective_query != case.proposed_query:
                    raise GoldLabError(
                        "experiment_frozen_question", "review query changed"
                    )
                group_children[case_id] = identities = {}
                grades[case_id] = effective = []
                for candidate in case.candidates:
                    chunk, _, _ = resolve_historical_experiment_chunk(
                        self.settings,
                        evidence_binding,
                        chunk_id=candidate.chunk_id,
                        expected_document_id=candidate.document_id,
                    )
                    if chunk.document_id not in experiment.document_ids:
                        raise GoldLabError(
                            "experiment_binding_mismatch",
                            "passage outside source scope",
                        )
                    identities[chunk.chunk_id] = _digest(chunk.text.encode())
                    entry = current_judgments.get((case_id, candidate.chunk_id))
                    if entry is None:
                        completed = False
                        continue
                    effective.append(
                        EffectiveGrade(
                            entry.record.judgment_id,
                            chunk.chunk_id,
                            identities[chunk.chunk_id],
                            entry.relevance,
                        )
                    )
            # Closing the canonical campaign fixes the decision boundary for
            # this vertical slice. Partial observations can still be sealed.
            completed = completed and campaign.status == GoldCampaignStatus.CLOSED
            cases = [
                project_gold_case(
                    QueryJudgmentBasis(
                        query.query_id,
                        query.literal_query,
                        query.answerable,
                        group_children.get(query.review_group_id, {}),
                    ),
                    grades.get(query.review_group_id, []),
                )
                for query in experiment.queries
            ]
            positive = [case for case in cases if case.quality_eligible]
            meta = None
            if positive:
                meta = GoldDatasetMeta(
                    corpus_id=campaign.corpus_id,
                    corpus_name=campaign.corpus_name,
                    chunk_set_id=campaign.chunk_set_id,
                    dataset_id=compute_gold_dataset_id(
                        corpus_id=campaign.corpus_id,
                        corpus_name=campaign.corpus_name,
                        chunk_set_id=campaign.chunk_set_id,
                        cases=positive,
                    ),
                )
            projection = projection_text(project_authoring_run(state)).encode()
            companion = {
                "schema_version": "gold-lab-scientific-seal-v1",
                "campaign_id": campaign_id,
                "experiment_sha256": campaign.experiment_sha256,
                "ledger_watermark": watermark,
                "completed": completed,
                "excluded_groups": excluded,
                "group_children": group_children,
                "grades": {
                    key: [asdict(g) for g in value] for key, value in grades.items()
                },
                "dataset_id": meta.dataset_id if meta is not None else None,
            }
            encoded = _json_bytes(companion)
            seal_id = scientific_seal_id(
                projection_bytes=projection,
                companion_bytes=encoded,
                positive_dataset_id=companion["dataset_id"],
            )
            destination = (
                campaign_dir(self.settings, campaign_id) / "scientific-seals" / seal_id
            )

            def populate(staged: Path) -> None:
                atomic_write_text(staged / "projection.json", projection.decode())
                atomic_write_text(staged / "companion.json", encoded.decode())
                if meta is not None:
                    dataset = staged / "dataset"
                    dataset.mkdir()
                    atomic_write_text(dataset / "meta.json", meta.model_dump_json())
                    atomic_write_text(
                        dataset / "cases.jsonl",
                        "".join(case.model_dump_json() + "\n" for case in positive),
                    )
                    if load_gold_dataset(dataset).dataset_id != meta.dataset_id:
                        raise ValueError("scientific seal dataset failed validation")

            if not destination.exists():
                atomic_publish_nested_directory(destination, populate)
            self._load_seal(campaign, seal_id)
            return {
                "seal_id": seal_id,
                "completed": completed,
                "ledger_watermark": watermark,
                "dataset_id": companion["dataset_id"],
            }

    def readiness(self, campaign_id: str) -> dict[str, Any]:
        campaign = self.mutations.store.get_campaign(campaign_id)
        state = self.mutations.load_effective_state(campaign_id)
        experiment = self._experiment(campaign) if campaign.experiment_sha256 else None
        directory = campaign_dir(self.settings, campaign_id) / "scientific-seals"
        seals = []
        if directory.is_dir():
            for item in sorted(directory.iterdir()):
                if _SEAL_ID.fullmatch(item.name):
                    companion = self._load_seal(campaign, item.name)
                    seals.append(
                        {
                            "seal_id": item.name,
                            "completed": companion["completed"],
                            "ledger_watermark": companion["ledger_watermark"],
                            "dataset_id": companion["dataset_id"],
                        }
                    )
        return {
            "is_experiment": experiment is not None,
            "arm_ids": [arm.arm_id for arm in experiment.arms] if experiment else [],
            "ledger_watermark": state.records[-1].sequence if state.records else 0,
            "seals": seals,
        }

    def _load_seal(self, campaign: GoldCampaign, seal_id: str) -> dict[str, Any]:
        if _SEAL_ID.fullmatch(seal_id) is None:
            raise GoldLabError("experiment_seal_invalid", "invalid seal ID")
        root = campaign_dir(self.settings, campaign.campaign_id)
        relative = f"scientific-seals/{seal_id}"
        try:
            encoded = read_confined_artifact(root, f"{relative}/companion.json")
            projection = read_confined_artifact(root, f"{relative}/projection.json")
            companion = json.loads(encoded)
            if (
                companion["campaign_id"] != campaign.campaign_id
                or companion["experiment_sha256"] != campaign.experiment_sha256
                or scientific_seal_id(
                    projection_bytes=projection,
                    companion_bytes=encoded,
                    positive_dataset_id=companion["dataset_id"],
                )
                != seal_id
            ):
                raise ValueError("seal digest mismatch")
        except (OSError, ValueError, KeyError) as exc:
            raise GoldLabError(
                "experiment_seal_invalid", "scientific seal unavailable"
            ) from exc
        return companion

    def compare(
        self, campaign_id: str, seal_id: str, *, baseline_arm: str, candidate_arm: str
    ) -> dict[str, Any]:
        campaign = self.mutations.store.get_campaign(campaign_id)
        experiment = self._experiment(campaign)
        companion = self._load_seal(campaign, seal_id)
        if not companion["completed"] or campaign.status != GoldCampaignStatus.CLOSED:
            raise GoldLabError(
                "experiment_review_incomplete", "results require a completed seal"
            )
        arms = {arm.arm_id for arm in experiment.arms}
        if baseline_arm == candidate_arm or not {baseline_arm, candidate_arm} <= arms:
            raise GoldLabError(
                "experiment_arm_invalid", "select two distinct recorded arms"
            )

        pairs = []
        for query in experiment.queries:
            if (
                not query.answerable
                or query.review_group_id in companion["excluded_groups"]
            ):
                continue
            group = query.review_group_id
            case: GoldCase = project_gold_case(
                QueryJudgmentBasis(
                    query.query_id,
                    query.literal_query,
                    query.answerable,
                    companion["group_children"].get(group, {}),
                ),
                [EffectiveGrade(**item) for item in companion["grades"].get(group, [])],
            )
            pairs.append(
                score_saved_pair(
                    case,
                    baseline=query.rankings[baseline_arm],
                    candidate=query.rankings[candidate_arm],
                )
            )
        return {
            "seal_id": seal_id,
            "baseline_arm": baseline_arm,
            "candidate_arm": candidate_arm,
            "delta_direction": "candidate_minus_baseline",
            "ndcg_at_1": asdict(
                summarize_paired_metric(pairs, metric="ndcg", cutoff=1)
            ),
            "mrr": asdict(summarize_paired_metric(pairs, metric="mrr")),
        }

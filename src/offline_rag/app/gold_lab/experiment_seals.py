"""Immutable scientific seals and saved experiment results for native campaigns."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import Any

from offline_rag.app.gold_lab.artifact_reads import read_confined_artifact
from offline_rag.app.gold_lab.errors import GoldLabError
from offline_rag.app.gold_lab.experiment import (
    HistoricalExperiment,
    WorkspaceExperiment,
)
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
from offline_rag.app.gold_lab.requirement_evidence import (
    requirement_coverage,
    verify_requirement_evidence,
)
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

    def _experiment(
        self, campaign: GoldCampaign
    ) -> WorkspaceExperiment | HistoricalExperiment:
        if (
            campaign.experiment_sha256 is None
            or campaign.portable_assignment_sha256 is not None
        ):
            raise GoldLabError(
                "experiment_missing", "this is not an experiment campaign"
            )
        try:
            raw = read_confined_artifact(
                campaign_dir(
                    self.settings,
                    campaign.experiment_campaign_id or campaign.campaign_id,
                ),
                "experiment.json",
            )
            if _digest(raw) != campaign.experiment_sha256:
                raise ValueError("experiment custody digest mismatch")
            if campaign.workspace_id is None:
                experiment = HistoricalExperiment.model_validate_json(raw)
                if experiment.corpus_name != campaign.corpus_name:
                    raise ValueError("historical campaign corpus mismatch")
            else:
                experiment = WorkspaceExperiment.model_validate_json(raw)
                if (
                    experiment.workspace_id,
                    experiment.workspace_revision,
                    experiment.snapshot_id,
                ) != (
                    campaign.workspace_id,
                    campaign.workspace_revision_at_creation,
                    campaign.snapshot_id,
                ):
                    raise ValueError("workspace publication mismatch")
            if (experiment.corpus_id, experiment.chunk_set_id) != (
                campaign.corpus_id,
                campaign.chunk_set_id,
            ):
                raise ValueError("experiment corpus lineage mismatch")
            experiment.verify_index_manifests(self.settings)
            experiment.verify_equivalence(self.settings)
            experiment.verify_saved_records(self.settings)
            for query in experiment.queries:
                verify_requirement_evidence(self.settings, experiment, query)
        except (KeyError, TypeError, ValueError, OSError) as exc:
            raise GoldLabError(
                "experiment_custody_failed", "execution custody failed"
            ) from exc
        return experiment

    def seal(self, campaign_id: str, *, expected_watermark: int) -> dict[str, Any]:
        with GoldLabCampaignLease(self.settings, campaign_id):
            campaign = self.mutations.store.get_campaign(campaign_id)
            experiment = self._experiment(campaign)
            if campaign.experiment_review_hold:
                raise GoldLabError(
                    "experiment_review_held",
                    "scientific campaign is held for qualification",
                )
            if (
                campaign.review_run is not None
                and campaign.status is not GoldCampaignStatus.CLOSED
            ):
                raise GoldLabError(
                    "experiment_review_incomplete",
                    "complete the review run before sealing",
                )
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
            assigned = (
                [case.draft_case_id for case in state.baseline.cases]
                if campaign.review_run
                else None
            )
            return self.publish_projection(
                campaign,
                experiment,
                watermark=watermark,
                completed=completed,
                excluded=excluded,
                group_children=group_children,
                grades=grades,
                assigned=assigned,
                projection=projection_text(project_authoring_run(state)).encode(),
            )

    def publish_projection(
        self,
        campaign,
        experiment,
        *,
        watermark,
        completed,
        excluded,
        group_children,
        grades,
        assigned,
        projection,
        review_sources=None,
    ) -> dict[str, Any]:
        """Publish one canonical scientific projection under the campaign lease."""
        campaign_id = campaign.campaign_id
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
        if assigned is not None:
            allowed = {
                q.query_id for q in experiment.queries if q.review_group_id in assigned
            }
            cases = [case for case in cases if case.id in allowed]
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
        dataset_files = None
        if meta is not None:
            dataset_files = {
                "meta.json": meta.model_dump_json().encode(),
                "cases.jsonl": "".join(
                    case.model_dump_json() + "\n" for case in positive
                ).encode(),
            }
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
            "dataset_files": (
                {name: _digest(raw) for name, raw in dataset_files.items()}
                if dataset_files is not None
                else None
            ),
        }
        if assigned is not None:
            companion["assigned_groups"] = assigned
        if review_sources is not None:
            companion["review_sources"] = review_sources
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
            if meta is not None and dataset_files is not None:
                dataset = staged / "dataset"
                dataset.mkdir()
                for name, raw in dataset_files.items():
                    atomic_write_text(dataset / name, raw.decode())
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
                    approval_path = (
                        directory.parent / "approved-references" / f"{item.name}.json"
                    )
                    approval = None
                    if approval_path.is_file() and campaign.review_run is not None:
                        record = json.loads(
                            read_confined_artifact(
                                directory.parent,
                                f"approved-references/{item.name}.json",
                            )
                        )
                        reference = {
                            "run_id": campaign_id,
                            "seal_id": item.name,
                            "reviewer_id": campaign.review_run.reviewer_id,
                            "ledger_watermark": companion["ledger_watermark"],
                        }
                        if record["reference"] == reference:
                            approval = record["approved_by"]
                    seals.append(
                        {
                            "seal_id": item.name,
                            "completed": companion["completed"],
                            **(
                                {"consensus": True}
                                if "review_sources" in companion
                                else {}
                            ),
                            "ledger_watermark": companion["ledger_watermark"],
                            "dataset_id": companion["dataset_id"],
                            **({"approved_by": approval} if approval else {}),
                        }
                    )
        return {
            "is_experiment": experiment is not None,
            "arm_ids": [arm.arm_id for arm in experiment.arms] if experiment else [],
            "ledger_watermark": state.records[-1].sequence if state.records else 0,
            "seals": seals,
        }

    def _load_seal(
        self, campaign: GoldCampaign, seal_id: str, *, individual_only: bool = False
    ) -> dict[str, Any]:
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
            declared = companion["dataset_id"]
            files = companion["dataset_files"]
            if declared is None:
                if files is not None or (root / relative / "dataset").exists():
                    raise ValueError(
                        "seal declares no positive dataset but has dataset artifacts"
                    )
            else:
                if not isinstance(files, dict) or set(files) != {
                    "meta.json",
                    "cases.jsonl",
                }:
                    raise ValueError(
                        "declared positive dataset requires a complete file manifest"
                    )
                raw = {
                    name: read_confined_artifact(root, f"{relative}/dataset/{name}")
                    for name in files
                }
                if any(_digest(data) != files[name] for name, data in raw.items()):
                    raise ValueError("registered dataset byte digest mismatch")
                meta = GoldDatasetMeta.model_validate_json(raw["meta.json"])
                cases = [
                    GoldCase.model_validate_json(line)
                    for line in raw["cases.jsonl"].splitlines()
                ]
                if (
                    not cases
                    or any(not case.quality_eligible for case in cases)
                    or len({case.id for case in cases}) != len(cases)
                    or meta.dataset_id != declared
                    or (meta.corpus_id, meta.corpus_name, meta.chunk_set_id)
                    != (campaign.corpus_id, campaign.corpus_name, campaign.chunk_set_id)
                    or compute_gold_dataset_id(
                        chunk_set_id=meta.chunk_set_id,
                        corpus_id=meta.corpus_id,
                        corpus_name=meta.corpus_name,
                        cases=cases,
                    )
                    != declared
                ):
                    raise ValueError("registered positive dataset identity mismatch")
            lineage = companion.get("review_sources")
            if lineage is not None:
                if individual_only:
                    raise ValueError("expected an individual review seal")
                for reference in (*lineage["runs"], lineage["adjudicator"]):
                    if reference is None:
                        continue
                    run = self.mutations.store.get_campaign(reference["run_id"])
                    if (
                        run.review_run is None
                        or run.experiment_campaign_id != campaign.experiment_campaign_id
                        or run.experiment_sha256 != campaign.experiment_sha256
                        or run.review_run.reviewer_id != reference["reviewer_id"]
                        or run.status is not GoldCampaignStatus.CLOSED
                    ):
                        raise ValueError("consensus review identity changed")
                    source = self._load_seal(
                        run, reference["seal_id"], individual_only=True
                    )
                    if (
                        not source["completed"]
                        or source["ledger_watermark"] != reference["ledger_watermark"]
                    ):
                        raise ValueError("consensus review projection changed")
        except (OSError, ValueError, KeyError) as exc:
            raise GoldLabError(
                "experiment_seal_invalid", "scientific seal unavailable"
            ) from exc
        return companion

    def compare(
        self, campaign_id: str, seal_id: str, *, baseline_arm: str, candidate_arm: str
    ) -> dict[str, Any]:
        with GoldLabCampaignLease(self.settings, campaign_id):
            return self._compare(
                campaign_id,
                seal_id,
                baseline_arm=baseline_arm,
                candidate_arm=candidate_arm,
            )

    def _compare(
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
        families = defaultdict(list)
        clusters = {}
        rows = []
        cost_pairs = defaultdict(list)
        saved_records = experiment.verify_saved_records(self.settings)
        for query in experiment.queries:
            group = query.review_group_id
            if (
                "assigned_groups" in companion
                and group not in companion["assigned_groups"]
            ):
                continue
            excluded = group in companion["excluded_groups"]
            judgments = [
                EffectiveGrade(**item) for item in companion["grades"].get(group, [])
            ]
            judged_ids = {judgment.child_id for judgment in judgments}
            row = {
                "query_id": query.query_id,
                "family_id": query.family_id,
                "excluded": excluded,
                "unsupported": not query.answerable,
                "arms": {},
            }
            evidence = verify_requirement_evidence(self.settings, experiment, query)
            positives = {
                judgment.child_id for judgment in judgments if judgment.grade > 0
            }
            source_record = saved_records.get(query.query_id, {})
            for arm in (baseline_arm, candidate_arm):
                ranking = query.rankings[arm]
                coverage = requirement_coverage(query, arm, evidence, positives)
                raw_timings = source_record.get("timings", {})
                row["arms"][arm] = {
                    "requirements": coverage,
                    "all_requirements_retrieved": bool(coverage)
                    and all(
                        item["retrieved_support"] == "supported" for item in coverage
                    ),
                    "all_requirements_packed": bool(coverage)
                    and all(item["packed_support"] == "supported" for item in coverage),
                    "failure_stage": ranking.failure_stage,
                    "timing_temperature": ranking.timing_temperature,
                    "native_component_ms": ranking.component_ms,
                    "recorded_component_ms": {
                        "retrieval": raw_timings.get(arm, {}).get("latency_ms"),
                        "assembly": raw_timings.get(f"{arm}_assembly_ms"),
                    },
                    "execution": ranking.state,
                    "assembly": ranking.assembly_state,
                    "returned": len(ranking.chunk_ids),
                    "judged": sum(child in judged_ids for child in ranking.chunk_ids),
                    "cost_ms": ranking.cost_ms,
                    "cost_provenance": ranking.cost_provenance,
                    "cost_basis": ranking.cost_basis,
                    "relevance_counts": {
                        "zero": sum(
                            j.grade == 0 and j.child_id in ranking.chunk_ids
                            for j in judgments
                        ),
                        "supporting": sum(
                            j.grade == 1 and j.child_id in ranking.chunk_ids
                            for j in judgments
                        ),
                        "direct": sum(
                            j.grade == 2 and j.child_id in ranking.chunk_ids
                            for j in judgments
                        ),
                        "unjudged": sum(
                            child not in judged_ids for child in ranking.chunk_ids
                        ),
                    },
                }
            left_cost = query.rankings[baseline_arm]
            right_cost = query.rankings[candidate_arm]
            if (
                not excluded
                and left_cost.state == right_cost.state == "completed"
                and left_cost.cost_ms is not None
                and right_cost.cost_ms is not None
                and left_cost.timing_temperature == right_cost.timing_temperature
                and left_cost.cost_provenance == right_cost.cost_provenance
                and left_cost.cost_basis == right_cost.cost_basis
            ):
                key = (
                    left_cost.cost_provenance,
                    left_cost.cost_basis,
                    left_cost.timing_temperature,
                )
                cost_pairs[key].append((left_cost.cost_ms, right_cost.cost_ms))
            rows.append(row)
            if not query.answerable or excluded:
                continue
            case: GoldCase = project_gold_case(
                QueryJudgmentBasis(
                    query.query_id,
                    query.literal_query,
                    query.answerable,
                    companion["group_children"].get(group, {}),
                ),
                judgments,
            )
            pair = score_saved_pair(
                case,
                baseline=query.rankings[baseline_arm],
                candidate=query.rankings[candidate_arm],
            )
            row["ranking_metrics"] = {
                "effective_depth": pair.common_depth,
                "arms": {
                    baseline_arm: asdict(pair.baseline),
                    candidate_arm: asdict(pair.candidate),
                },
            }
            pairs.append(pair)
            families[query.family_id].append(pair)
            clusters[query.family_id] = query.linked_cluster_id

        summaries = {
            family: asdict(summarize_paired_metric(population, metric="ndcg", cutoff=1))
            for family, population in sorted(families.items())
        }

        def sensitivity(
            metric_families, field: str, *, collapse: bool
        ) -> dict[str, Any]:
            values = defaultdict(list)
            for family, summary in metric_families.items():
                delta = summary[field]["delta"]
                if delta is not None:
                    cluster = clusters[family] if collapse else None
                    values[
                        ("cluster", cluster) if cluster else ("family", family)
                    ].append(delta)
            means = [sum(entries) / len(entries) for entries in values.values()]
            return {
                "delta": sum(means) / len(means) if means else None,
                "units": len(means),
            }

        common_cutoffs = pairs[0].common_cutoffs if pairs else ()
        metrics = {}
        for metric in ("ndcg", "recall", "precision", "hit_rate"):
            for cutoff in common_cutoffs:
                metrics[f"{metric}@{cutoff}"] = asdict(
                    summarize_paired_metric(pairs, metric=metric, cutoff=cutoff)
                )

        by_metric = {}
        metric_specs = [
            (metric, cutoff)
            for metric in ("ndcg", "recall", "precision", "hit_rate")
            for cutoff in common_cutoffs
        ] + [("mrr", None)]
        for metric, cutoff in metric_specs:
            name = metric if cutoff is None else f"{metric}@{cutoff}"
            by_family = {
                family: asdict(
                    summarize_paired_metric(population, metric=metric, cutoff=cutoff)
                )
                for family, population in sorted(families.items())
            }
            by_metric[name] = {
                "families": by_family,
                "equal_weight_family": {
                    key: sensitivity(by_family, key, collapse=False)
                    for key in ("successful", "failure_adjusted")
                },
                "linked_cluster": {
                    key: sensitivity(by_family, key, collapse=True)
                    for key in ("successful", "failure_adjusted")
                },
            }

        completeness = {}
        for arm in (baseline_arm, candidate_arm):
            observations = [row["arms"][arm] for row in rows if not row["excluded"]]
            completeness[arm] = {
                field: {
                    state: sum(
                        observation[field] == state for observation in observations
                    )
                    for state in ("completed", "failed", "missing")
                }
                for field in ("execution", "assembly")
            }

        payload = {
            "schema_version": "gold-lab-experiment-comparison-v2",
            "seal_id": seal_id,
            "baseline_arm": baseline_arm,
            "candidate_arm": candidate_arm,
            "delta_direction": "candidate_minus_baseline",
            "ndcg_at_1": asdict(
                summarize_paired_metric(pairs, metric="ndcg", cutoff=1)
            ),
            "mrr": asdict(summarize_paired_metric(pairs, metric="mrr")),
            "metrics": metrics,
            "ndcg_at_1_by_family": summaries,
            "family_metrics": by_metric,
            "family_effect": {
                key: sensitivity(summaries, key, collapse=False)
                for key in ("successful", "failure_adjusted")
            },
            "linked_cluster_effect": {
                key: sensitivity(summaries, key, collapse=True)
                for key in ("successful", "failure_adjusted")
            },
            "population": {
                "queries": len(rows),
                "unsupported": sum(row["unsupported"] for row in rows),
                "excluded": sum(row["excluded"] for row in rows),
            },
            "completeness": completeness,
            "cost_comparisons": [
                {
                    "provenance": provenance,
                    "basis": basis,
                    "temperature": temperature,
                    "pairs": len(times),
                    "baseline_ms": sum(left for left, _ in times) / len(times),
                    "candidate_ms": sum(right for _, right in times) / len(times),
                }
                for (provenance, basis, temperature), times in sorted(
                    cost_pairs.items()
                )
            ],
            "queries": rows,
        }
        payload["result_id"] = f"goldresult_{_digest(_json_bytes(payload))}"
        relative = f"scientific-results/{payload['result_id']}.json"
        root = campaign_dir(self.settings, campaign_id)
        encoded = _json_bytes(payload)
        try:
            try:
                existing = read_confined_artifact(root, relative)
            except FileNotFoundError:
                atomic_write_text(root / relative, encoded.decode())
                existing = read_confined_artifact(root, relative)
            if existing != encoded:
                raise ValueError("persisted result differs")
        except (OSError, ValueError) as exc:
            raise GoldLabError(
                "experiment_custody_failed", "scientific result custody failed"
            ) from exc
        return payload

    def record_disposition(
        self,
        campaign_id: str,
        seal_id: str,
        *,
        baseline_arm: str,
        candidate_arm: str,
        result_id: str,
        decision: dict[str, str],
    ) -> dict[str, Any]:
        """Record an operator's scientific recommendation without applying it."""
        result = self.compare(
            campaign_id, seal_id, baseline_arm=baseline_arm, candidate_arm=candidate_arm
        )
        if result["result_id"] != result_id:
            raise GoldLabError(
                "experiment_binding_mismatch", "comparison identity changed"
            )
        record = {
            "schema_version": "gold-lab-configuration-disposition-v1",
            "result_id": result_id,
            "seal_id": seal_id,
            **decision,
        }
        digest = _digest(_json_bytes(record))
        path = (
            campaign_dir(self.settings, campaign_id)
            / "configuration-dispositions"
            / f"{digest}.json"
        )
        atomic_write_text(path, _json_bytes(record).decode())
        return {**record, "disposition_id": f"golddisposition_{digest}"}

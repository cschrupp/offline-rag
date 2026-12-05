"""Typed saved execution custody for native workspace experiment campaigns."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from offline_rag.app.gold_lab.artifact_reads import read_confined_artifact
from offline_rag.app.gold_lab.experiment_scoring import RecordedRanking
from offline_rag.app.gold_lab.historical_source import HistoricalEvidenceBinding
from offline_rag.config.models import AppSettings
from offline_rag.gold_authoring.models import GoldAuthoringRun

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identity = Annotated[str, Field(min_length=1, max_length=256)]


class FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ExperimentArm(FrozenModel):
    arm_id: Identity
    method: Literal["dense", "lexical", "hybrid", "hybrid-rerank"]
    configuration_sha256: Digest
    requested_depth: int = Field(strict=True, ge=1, le=1000)


class ExperimentQuery(FrozenModel):
    query_id: Identity
    review_group_id: Identity
    family_id: Identity
    linked_cluster_id: Identity | None = None
    requirement_ids: tuple[Identity, ...] = Field(default=(), max_length=24)

    literal_query: str = Field(min_length=1, max_length=8192)
    query_sha256: Digest
    answerable: bool
    information_need_sha256: Digest
    equivalence_receipt_sha256: Digest | None = None
    source_record_sha256: Digest | None = None
    requirement_evidence_sha256: Digest | None = None
    rankings: dict[str, RecordedRanking]

    @model_validator(mode="after")
    def verify_query_bytes(self) -> ExperimentQuery:
        if (
            not self.literal_query.strip()
            or hashlib.sha256(self.literal_query.encode()).hexdigest()
            != self.query_sha256
        ):
            raise ValueError("query digest mismatch")
        if len(set(self.requirement_ids)) != len(self.requirement_ids):
            raise ValueError("duplicate information requirement")
        return self


class EquivalenceReceipt(FrozenModel):
    """Operator-provisioned expert authority; never accepted inline from an import."""

    schema_version: Literal["gold-lab-equivalence-v1"]
    reviewer: Identity
    decision_id: Identity
    scope_sha256: Digest
    review_group_id: Identity
    information_need_sha256: Digest
    query_sha256_by_id: dict[str, Digest]


class SavedExperiment(FrozenModel):
    """Shared custody fields for the supported experiment bindings."""

    review_hold: bool = False
    corpus_id: Identity
    chunk_set_id: Identity
    corpus_manifest_sha256: Digest
    chunk_manifest_sha256: Digest
    dense_index_id: Identity
    lexical_index_id: Identity
    dense_manifest_sha256: Digest
    lexical_manifest_sha256: Digest
    document_ids: tuple[Identity, ...] = Field(min_length=1, max_length=1000)
    arms: tuple[ExperimentArm, ...] = Field(min_length=2, max_length=8)
    queries: tuple[ExperimentQuery, ...] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def verify_population(self) -> SavedExperiment:
        arms = {arm.arm_id: arm for arm in self.arms}
        if len(self.arms) != len(arms) or len(self.document_ids) != len(
            set(self.document_ids)
        ):
            raise ValueError("duplicate arm or document")
        if len(self.queries) != len({query.query_id for query in self.queries}):
            raise ValueError("duplicate query identity")
        clusters: dict[str, str | None] = {}
        for query in self.queries:
            if (
                clusters.setdefault(query.family_id, query.linked_cluster_id)
                != query.linked_cluster_id
            ):
                raise ValueError(
                    "a family must have a consistent linked evidence cluster"
                )
            if query.rankings.keys() != arms.keys():
                raise ValueError("every query must account for every arm")
            for arm_id, ranking in query.rankings.items():
                if ranking.requested_depth != arms[arm_id].requested_depth:
                    raise ValueError("ranking depth does not match arm")
        return self

    def custody_bytes(self) -> bytes:
        return json.dumps(
            self.model_dump(mode="json"),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()

    def evidence_binding(self) -> HistoricalEvidenceBinding:
        return HistoricalEvidenceBinding(
            corpus_id=self.corpus_id,
            chunk_set_id=self.chunk_set_id,
            corpus_manifest_sha256=self.corpus_manifest_sha256,
            chunk_manifest_sha256=self.chunk_manifest_sha256,
            document_ids=frozenset(self.document_ids),
        )

    def verify_index_manifests(self, settings: AppSettings) -> None:
        for root, identity, expected, key in (
            (
                settings.paths.index_manifests,
                self.dense_index_id,
                self.dense_manifest_sha256,
                "index_id",
            ),
            (
                settings.paths.lexical_index_manifests,
                self.lexical_index_id,
                self.lexical_manifest_sha256,
                "lexical_index_id",
            ),
        ):
            if "/" in identity or "\\" in identity or ".." in identity:
                raise ValueError("invalid index identity")
            raw = read_confined_artifact(root, f"{identity}.json")
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("index manifest digest mismatch")
            manifest = json.loads(raw)
            if (
                manifest.get(key) != identity
                or manifest.get("corpus_id") != self.corpus_id
                or manifest.get("chunk_set_id") != self.chunk_set_id
            ):
                raise ValueError("index lineage mismatch")

    def scope_identity(self) -> dict[str, object]:
        return {
            "corpus_id": self.corpus_id,
            "chunk_set_id": self.chunk_set_id,
            "document_ids": sorted(self.document_ids),
        }

    def scope_digest(self) -> str:
        return hashlib.sha256(
            json.dumps(self.scope_identity(), sort_keys=True).encode()
        ).hexdigest()

    def verify_equivalence(self, settings: AppSettings) -> None:
        groups: dict[str, list[ExperimentQuery]] = {}
        for query in self.queries:
            groups.setdefault(query.review_group_id, []).append(query)
        for group, queries in groups.items():
            if len(queries) == 1:
                if queries[0].equivalence_receipt_sha256 is not None:
                    raise ValueError("a singleton group cannot carry a group receipt")
                continue
            expected = queries[0].equivalence_receipt_sha256
            if expected is None or any(
                query.equivalence_receipt_sha256 != expected
                or query.information_need_sha256 != queries[0].information_need_sha256
                for query in queries
            ):
                raise ValueError(
                    "grouped queries require one exact equivalence receipt"
                )
            raw = read_confined_artifact(
                settings.paths.gold_lab, f"equivalence-authority/{expected}.json"
            )
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("equivalence receipt digest mismatch")
            receipt = EquivalenceReceipt.model_validate_json(raw)
            if (
                not receipt.reviewer.strip()
                or not receipt.decision_id.strip()
                or receipt.scope_sha256 != self.scope_digest()
                or receipt.review_group_id != group
                or receipt.information_need_sha256 != queries[0].information_need_sha256
                or receipt.query_sha256_by_id
                != {q.query_id: q.query_sha256 for q in queries}
            ):
                raise ValueError("equivalence receipt does not authorize this group")

    def verify_saved_records(self, settings: AppSettings) -> dict[str, dict]:
        """Compare a normalized study package with content-addressed original runs."""
        verified = {}
        methods = {arm.arm_id: arm.method for arm in self.arms}
        for query in self.queries:
            digest = query.source_record_sha256
            if digest is None:
                continue
            raw = read_confined_artifact(
                settings.paths.gold_lab, f"execution-authority/{digest}.json"
            )
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("saved execution digest mismatch")
            record = json.loads(raw)
            if (
                record["query"] != query.literal_query
                or record["chunk_set_id"] != self.chunk_set_id
                or any(arm not in query.rankings for arm in record["arms"])
            ):
                raise ValueError("saved execution binding mismatch")
            failures = record.get("failures", {})
            timings = record.get("timings", {})
            for arm, ranking in query.rankings.items():
                hits = record["arms"].get(arm)
                expected = (
                    "completed"
                    if hits is not None
                    else "failed"
                    if arm in failures
                    else "missing"
                )
                if expected != ranking.state or (hits is not None and arm in failures):
                    raise ValueError("saved execution status mismatch")
                if hits is not None and (
                    any(
                        hit["rank"] != i or hit["retriever"] != arm
                        for i, hit in enumerate(hits, 1)
                    )
                    or tuple(hit["chunk_id"] for hit in hits) != ranking.chunk_ids
                    or tuple(hit["score"] for hit in hits) != ranking.scores
                ):
                    raise ValueError(
                        "saved ranking does not match the original occurrences"
                    )
                context = record.get("contexts", {}).get(arm)
                assembly_expected = (
                    "completed"
                    if context is not None
                    else "failed"
                    if f"{arm}_assembly" in failures
                    else "missing"
                )
                if assembly_expected != ranking.assembly_state or (
                    context is not None and f"{arm}_assembly" in failures
                ):
                    raise ValueError("saved assembly status mismatch")
                if (
                    context is not None
                    and context["packed_sha256"] != ranking.packed_context_sha256
                ):
                    raise ValueError(
                        "packed context digest does not match original execution"
                    )
                if (
                    ranking.component_ms is not None
                    or ranking.timing_temperature != "unknown"
                    or ranking.failure_stage is not None
                ):
                    raise ValueError(
                        "legacy execution does not attest extended timing or failure fields"
                    )
                if ranking.cost_ms is not None and (
                    ranking.cost_provenance != "measured"
                    or ranking.cost_basis != "recorded dense branch wall time"
                    or methods[arm] != "dense"
                    or timings.get(arm, {}).get("latency_ms", {}).get("total")
                    != ranking.cost_ms
                ):
                    raise ValueError(
                        "saved cost does not match its recorded measurement"
                    )
            verified[query.query_id] = record
        return verified

    def validate_baseline(
        self, baseline: GoldAuthoringRun, children: dict[str, str]
    ) -> None:
        cases = {case.draft_case_id: case for case in baseline.cases}
        groups: dict[str, list[ExperimentQuery]] = {}
        for query in self.queries:
            groups.setdefault(query.review_group_id, []).append(query)
        if groups.keys() != cases.keys() or len(cases) != len(baseline.cases):
            raise ValueError("experiment groups do not match the baseline cases")
        for group, queries in groups.items():
            case = cases[group]
            if case.proposed_query != queries[0].literal_query:
                raise ValueError(
                    "the canonical review question differs from the frozen query"
                )
            if (
                case.source_seed is not None
                or case.model_judgments
                or case.prelabel_summary
            ):
                raise ValueError("scientific baseline must be blinded")
            if any(query.answerable != queries[0].answerable for query in queries):
                raise ValueError("grouped queries must have the same answerability")
            union = {
                child
                for query in queries
                for ranking in query.rankings.values()
                for child in ranking.chunk_ids
            }
            candidate_ids = {item.chunk_id for item in case.candidates}
            if candidate_ids != union or len(case.candidates) != len(union):
                raise ValueError(
                    "review candidates must match the actual saved arm union"
                )
            for item in case.candidates:
                if children.get(item.chunk_id) not in self.document_ids:
                    raise ValueError("candidate outside the frozen scope")
                if item.retrieval_hits:
                    raise ValueError("rank and score must not enter the blind baseline")


class WorkspaceExperiment(SavedExperiment):
    schema_version: Literal["gold-lab-workspace-experiment-v1"] = (
        "gold-lab-workspace-experiment-v1"
    )
    workspace_id: Identity
    workspace_revision: int = Field(strict=True, ge=1)
    snapshot_id: Identity

    def scope_identity(self) -> dict[str, object]:
        return {
            **super().scope_identity(),
            "workspace_id": self.workspace_id,
            "workspace_revision": self.workspace_revision,
            "snapshot_id": self.snapshot_id,
        }


class HistoricalExperiment(SavedExperiment):
    schema_version: Literal["gold-lab-historical-experiment-v1"] = (
        "gold-lab-historical-experiment-v1"
    )
    corpus_name: Identity

    def scope_identity(self) -> dict[str, object]:
        return {
            **super().scope_identity(),
            "binding_kind": "historical",
            "corpus_name": self.corpus_name,
            "corpus_manifest_sha256": self.corpus_manifest_sha256,
            "chunk_manifest_sha256": self.chunk_manifest_sha256,
        }

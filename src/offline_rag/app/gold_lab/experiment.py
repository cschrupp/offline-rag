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
    literal_query: str = Field(min_length=1, max_length=8192)
    query_sha256: Digest
    answerable: bool
    equivalence_authority: str | None = Field(
        default=None, min_length=1, max_length=1024
    )
    rankings: dict[str, RecordedRanking]

    @model_validator(mode="after")
    def verify_query_bytes(self) -> ExperimentQuery:
        if (
            not self.literal_query.strip()
            or hashlib.sha256(self.literal_query.encode()).hexdigest()
            != self.query_sha256
        ):
            raise ValueError("query digest mismatch")
        return self


class WorkspaceExperiment(FrozenModel):
    """Study definition and captured ranks bound to one immutable publication."""

    schema_version: Literal["gold-lab-workspace-experiment-v1"] = (
        "gold-lab-workspace-experiment-v1"
    )
    workspace_id: Identity
    workspace_revision: int = Field(strict=True, ge=1)
    snapshot_id: Identity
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
    def verify_population(self) -> WorkspaceExperiment:
        arms = {arm.arm_id: arm for arm in self.arms}
        if len(self.arms) != len(arms) or len(self.document_ids) != len(
            set(self.document_ids)
        ):
            raise ValueError("duplicate arm or document")
        if len(self.queries) != len({query.query_id for query in self.queries}):
            raise ValueError("duplicate query identity")
        for query in self.queries:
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
            if any(
                query.answerable != queries[0].answerable
                or (
                    query.literal_query != queries[0].literal_query
                    and not query.equivalence_authority
                )
                for query in queries
            ):
                raise ValueError(
                    "grouped queries require explicit equivalence authority"
                )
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

"""Deterministic scoring of a registered experiment's saved rankings."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from offline_rag.evaluation.gold import CANONICAL_CUTOFFS, ChunkJudgment, GoldCase
from offline_rag.evaluation.metrics import RankingScore, score_ranking

ExecutionState = Literal["completed", "failed", "missing"]


class RecordedRanking(BaseModel):
    """A saved observation, distinct from the judgment basis."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    state: ExecutionState
    requested_depth: int = Field(strict=True, ge=1)
    chunk_ids: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _check_population(self) -> RecordedRanking:
        if self.state != "completed" and self.chunk_ids:
            raise ValueError("only a completed ranking can contain ranked hits")
        if any(not chunk or chunk.strip() != chunk for chunk in self.chunk_ids):
            raise ValueError("invalid ranked child identity")
        if len(self.chunk_ids) > self.requested_depth:
            raise ValueError("ranking exceeds its requested depth")
        if len(set(self.chunk_ids)) != len(self.chunk_ids):
            raise ValueError("ranking contains duplicate candidates")
        return self


@dataclass(frozen=True, slots=True)
class EffectiveGrade:
    """An effective ledger decision with immutable child identity."""

    judgment_id: str
    child_id: str
    content_sha256: str
    grade: Literal[0, 1, 2]


@dataclass(frozen=True, slots=True)
class QueryJudgmentBasis:
    """Applicability validated from the sealed equivalence and scope table.

    The candidate occurrences of this query are kept separately. Applicable
    judgments can include positives discovered only by equivalent queries.
    """

    query_id: str
    literal_query: str
    answerable: bool
    applicable_children: Mapping[str, str]


def project_gold_case(
    basis: QueryJudgmentBasis,
    effective_grades: Sequence[EffectiveGrade],
) -> GoldCase:
    """Project shared ledger grades onto the query's fixed scientific basis."""
    seen: set[str] = set()
    positive: list[ChunkJudgment] = []
    for item in effective_grades:
        expected_hash = basis.applicable_children.get(item.child_id)
        if expected_hash is None:
            continue
        if expected_hash != item.content_sha256:
            raise ValueError("judgment child content does not match the sealed basis")
        if item.child_id in seen:
            raise ValueError("more than one effective judgment for a child")
        seen.add(item.child_id)
        if basis.answerable and item.grade in (1, 2):
            positive.append(ChunkJudgment(chunk_id=item.child_id, relevance=item.grade))
    return GoldCase(
        id=basis.query_id,
        query=basis.literal_query,
        judgments=tuple(sorted(positive, key=lambda judgment: judgment.chunk_id)),
    )


@dataclass(frozen=True, slots=True)
class ArmScore:
    state: ExecutionState
    score: RankingScore | None
    failure_adjusted: RankingScore | None


@dataclass(frozen=True, slots=True)
class PairedScores:
    """A fixed-depth pair over one shared relevance population."""

    common_depth: int
    common_cutoffs: tuple[int, ...]
    baseline: ArmScore
    candidate: ArmScore


def score_saved_pair(
    case: GoldCase,
    *,
    baseline: RecordedRanking,
    candidate: RecordedRanking,
) -> PairedScores:
    """Use canonical metrics at a common depth without inventing missing executions."""
    depth = min(baseline.requested_depth, candidate.requested_depth)

    def score_arm(ranking: RecordedRanking) -> ArmScore:
        if ranking.state == "missing":
            return ArmScore(state="missing", score=None, failure_adjusted=None)
        if ranking.state == "failed":
            adjustment = score_ranking(
                case, [], requested_depth=depth, hit_rate_30_applicable=depth >= 30
            )
            return ArmScore(state="failed", score=None, failure_adjusted=adjustment)
        score = score_ranking(
            case,
            list(ranking.chunk_ids[:depth]),
            requested_depth=depth,
            hit_rate_30_applicable=depth >= 30,
        )
        return ArmScore(state="completed", score=score, failure_adjusted=score)

    return PairedScores(
        common_depth=depth,
        common_cutoffs=tuple(k for k in CANONICAL_CUTOFFS if k <= depth),
        baseline=score_arm(baseline),
        candidate=score_arm(candidate),
    )


def scientific_seal_id(
    *,
    projection_bytes: bytes,
    companion_bytes: bytes,
    positive_dataset_id: str | None,
) -> str:
    """Bind exact scientific artifacts even if the positive export is absent."""
    digest = hashlib.sha256(b"gold-lab-scientific-seal-v1\0")
    for part in (
        projection_bytes,
        companion_bytes,
        (positive_dataset_id or "").encode(),
    ):
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return f"goldseal_{digest.hexdigest()}"

"""Deterministic scoring of a registered experiment's saved rankings."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from math import isfinite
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
    scores: tuple[float, ...] | None = None
    failure_stage: Literal["retrieval", "assembly"] | None = None
    component_ms: dict[str, float] | None = None
    timing_temperature: Literal["cold", "warm", "unknown"] = "unknown"
    cost_ms: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    cost_provenance: Literal["measured", "derived"] | None = None
    cost_basis: str | None = Field(default=None, max_length=1024)
    packed_context_sha256: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    assembly_state: Literal["completed", "failed", "missing"] = "missing"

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
        if self.scores is not None and (
            self.state != "completed"
            or len(self.scores) != len(self.chunk_ids)
            or not all(isfinite(score) for score in self.scores)
        ):
            raise ValueError("scores must align with completed ranking identities")
        if self.failure_stage == "retrieval" and self.state != "failed":
            raise ValueError("retrieval failure requires a failed ranking")
        if self.failure_stage == "assembly" and self.assembly_state != "failed":
            raise ValueError("assembly failure requires failed assembly")
        if self.component_ms is not None and any(
            not isfinite(value) or value < 0 for value in self.component_ms.values()
        ):
            raise ValueError("component timings must be finite and nonnegative")
        if self.cost_ms is None:
            if self.cost_provenance is not None or self.cost_basis is not None:
                raise ValueError("missing cost cannot have measurement provenance")
        elif (
            not self.cost_provenance
            or not self.cost_basis
            or not self.cost_basis.strip()
        ):
            raise ValueError(
                "cost requires explicit measurement or derivation provenance"
            )
        if (self.assembly_state == "completed") != (
            self.packed_context_sha256 is not None
        ):
            raise ValueError("completed assembly requires a packed-context digest")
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

    def score_supported(chunk_ids: list[str]) -> RankingScore:
        score = score_ranking(
            case, chunk_ids, requested_depth=depth, hit_rate_30_applicable=depth >= 30
        )
        return replace(
            score,
            recall={k: score.recall[k] for k in score.recall if k <= depth},
            precision={k: score.precision[k] for k in score.precision if k <= depth},
            hit_rate={k: score.hit_rate[k] for k in score.hit_rate if k <= depth},
            ndcg={k: score.ndcg[k] for k in score.ndcg if k <= depth},
        )

    def score_arm(ranking: RecordedRanking) -> ArmScore:
        if ranking.state == "missing":
            return ArmScore(state="missing", score=None, failure_adjusted=None)
        if ranking.state == "failed":
            return ArmScore(
                state="failed", score=None, failure_adjusted=score_supported([])
            )
        score = score_supported(list(ranking.chunk_ids[:depth]))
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


@dataclass(frozen=True, slots=True)
class PairedEffect:
    """Candidate minus baseline on an explicitly counted paired population."""

    baseline_mean: float | None
    candidate_mean: float | None
    delta: float | None
    count: int


@dataclass(frozen=True, slots=True)
class ExperimentMetricSummary:
    successful: PairedEffect
    failure_adjusted: PairedEffect
    population: int
    missing_pairs: int
    failed_pairs: int
    metric_ineligible_pairs: int


def summarize_paired_metric(
    pairs: Sequence[PairedScores],
    *,
    metric: Literal["recall", "precision", "hit_rate", "ndcg", "mrr"],
    cutoff: int | None = None,
) -> ExperimentMetricSummary:
    """Summarize successful and attempted pairs without treating missing as failure.

    The caller supplies the fixed comparison population. Reject unsupported
    cutoffs instead of calculating a summary from only the deeper rows.
    """
    if metric == "mrr":
        if cutoff is not None:
            raise ValueError(
                "MRR uses the common effective depth, not a cutoff override"
            )
        if len({pair.common_depth for pair in pairs}) > 1:
            raise ValueError("paired MRR requires a consistent common effective depth")
    elif cutoff is None or any(cutoff not in pair.common_cutoffs for pair in pairs):
        raise ValueError("unsupported cutoff for the comparison population")

    def value(score: RankingScore | None) -> float | None:
        if score is None:
            return None
        if metric == "mrr":
            return score.mrr
        return getattr(score, metric).get(cutoff)

    successful: list[tuple[float, float]] = []
    attempted: list[tuple[float, float]] = []
    missing = failed = ineligible = 0
    for pair in pairs:
        states = {pair.baseline.state, pair.candidate.state}
        if "missing" in states:
            missing += 1
        if "failed" in states:
            failed += 1
        adjusted_a = value(pair.baseline.failure_adjusted)
        adjusted_b = value(pair.candidate.failure_adjusted)
        if adjusted_a is None or adjusted_b is None:
            if "missing" not in states:
                ineligible += 1
            continue
        attempted.append((adjusted_a, adjusted_b))
        if states == {"completed"}:
            successful.append((adjusted_a, adjusted_b))

    def summarize(rows: list[tuple[float, float]]) -> PairedEffect:
        if not rows:
            return PairedEffect(None, None, None, 0)
        a = sum(baseline for baseline, _ in rows) / len(rows)
        b = sum(candidate for _, candidate in rows) / len(rows)
        return PairedEffect(a, b, b - a, len(rows))

    return ExperimentMetricSummary(
        successful=summarize(successful),
        failure_adjusted=summarize(attempted),
        population=len(pairs),
        missing_pairs=missing,
        failed_pairs=failed,
        metric_ineligible_pairs=ineligible,
    )

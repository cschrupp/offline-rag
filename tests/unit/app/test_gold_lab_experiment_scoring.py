from __future__ import annotations

import json
from dataclasses import asdict

import pytest

from offline_rag.app.gold_lab.experiment_scoring import (
    EffectiveGrade,
    QueryJudgmentBasis,
    RecordedRanking,
    project_gold_case,
    scientific_seal_id,
    score_saved_pair,
    summarize_paired_metric,
)


def test_equivalent_query_positive_counts_when_absent_from_both_rankings() -> None:
    basis = QueryJudgmentBasis("q", "What does X mean?", True, {"a": "ha", "b": "hb"})
    case = project_gold_case(
        basis, [EffectiveGrade("j1", "a", "ha", 1), EffectiveGrade("j2", "b", "hb", 2)]
    )
    pair = score_saved_pair(
        case,
        baseline=RecordedRanking(
            state="completed", requested_depth=10, chunk_ids=("a",)
        ),
        candidate=RecordedRanking(
            state="completed", requested_depth=30, chunk_ids=("a",)
        ),
    )
    assert case.positive_chunk_ids() == {"a", "b"}
    assert pair.baseline.score is not None and pair.candidate.score is not None
    assert pair.baseline.score.recall[1] == pair.candidate.score.recall[1] == 0.5
    assert pair.baseline.score.ndcg[1] == pair.candidate.score.ndcg[1] == 1 / 3


def test_common_depth_limits_paired_mrr() -> None:
    case = project_gold_case(
        QueryJudgmentBasis("q", "X?", True, {"a": "ha"}),
        [EffectiveGrade("j", "a", "ha", 2)],
    )
    pair = score_saved_pair(
        case,
        baseline=RecordedRanking(
            state="completed", requested_depth=1, chunk_ids=("a",)
        ),
        candidate=RecordedRanking(
            state="completed", requested_depth=2, chunk_ids=("irrelevant", "a")
        ),
    )
    assert pair.common_cutoffs == (1,)
    assert pair.baseline.score is not None and pair.candidate.score is not None
    assert pair.baseline.score.mrr == 1
    assert pair.candidate.score.mrr == 0

    serialized = json.loads(json.dumps(asdict(pair)))
    for arm in ("baseline", "candidate"):
        for metric in ("recall", "precision", "hit_rate", "ndcg"):
            assert set(serialized[arm]["score"][metric]) == {"1"}
            assert set(serialized[arm]["failure_adjusted"][metric]) == {"1"}
        assert serialized[arm]["score"]["hit_rate_30"] is None


def test_empty_failure_and_missing_states_are_distinct() -> None:
    case = project_gold_case(
        QueryJudgmentBasis("q", "X?", True, {"a": "ha"}),
        [EffectiveGrade("j", "a", "ha", 2)],
    )
    pair = score_saved_pair(
        case,
        baseline=RecordedRanking(state="completed", requested_depth=10),
        candidate=RecordedRanking(state="failed", requested_depth=10),
    )
    assert pair.baseline.score is not None and pair.baseline.score.mrr == 0
    assert pair.candidate.score is None
    assert pair.candidate.failure_adjusted is not None
    assert pair.candidate.failure_adjusted.mrr == 0
    missing = score_saved_pair(
        case,
        baseline=RecordedRanking(state="completed", requested_depth=10),
        candidate=RecordedRanking(state="missing", requested_depth=10),
    )
    assert (
        missing.candidate.score is None and missing.candidate.failure_adjusted is None
    )


def test_unsupported_and_corrupt_evidence() -> None:
    basis = QueryJudgmentBasis("q", "X?", False, {"a": "ha"})
    assert not project_gold_case(
        basis, [EffectiveGrade("j", "a", "ha", 1)]
    ).quality_eligible
    with pytest.raises(ValueError, match="content"):
        project_gold_case(basis, [EffectiveGrade("j", "a", "different", 1)])
    with pytest.raises(ValueError, match="duplicate"):
        RecordedRanking(state="completed", requested_depth=2, chunk_ids=("a", "a"))


def test_seals_distinguish_same_positive_export_and_accept_no_export() -> None:
    def seal(companion: bytes, dataset_id: str | None) -> str:
        return scientific_seal_id(
            projection_bytes=b"projection",
            companion_bytes=companion,
            positive_dataset_id=dataset_id,
        )

    assert seal(b"a", "gold_x") == seal(b"a", "gold_x")
    assert len({seal(b"a", "gold_x"), seal(b"b", "gold_x"), seal(b"a", None)}) == 3


def test_aggregate_keeps_failures_separate_and_rejects_unsupported_cutoffs() -> None:
    case = project_gold_case(
        QueryJudgmentBasis("q", "X?", True, {"a": "ha"}),
        [EffectiveGrade("j", "a", "ha", 2)],
    )
    positive = RecordedRanking(state="completed", requested_depth=1, chunk_ids=("a",))
    empty = RecordedRanking(state="completed", requested_depth=1)
    failed = RecordedRanking(state="failed", requested_depth=1)
    missing = RecordedRanking(state="missing", requested_depth=1)
    pairs = [
        score_saved_pair(case, baseline=positive, candidate=ranking)
        for ranking in (empty, positive, failed, missing)
    ]
    summary = summarize_paired_metric(pairs, metric="recall", cutoff=1)
    assert summary.population == 4
    assert summary.successful.count == 2
    assert summary.successful.delta == -0.5
    assert summary.failure_adjusted.count == 3
    assert summary.failure_adjusted.delta == pytest.approx(-2 / 3)
    assert summary.failed_pairs == summary.missing_pairs == 1
    with pytest.raises(ValueError, match="unsupported cutoff"):
        summarize_paired_metric(pairs, metric="recall", cutoff=5)

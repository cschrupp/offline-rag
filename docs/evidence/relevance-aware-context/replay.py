"""Screen score-only selectors against labeled fixtures and retained local traces."""

import argparse
import hashlib
import json
from collections import Counter
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

from offline_rag.chunking.pipeline import make_token_counter
from offline_rag.config import load_settings
from offline_rag.context.config_hash import build_context_config_hash
from offline_rag.context.expand import ContextExpander
from offline_rag.context.store import load_structure_store_for_chunk_manifest


def selection_lengths(scores: list[float]) -> dict[str, int]:
    """Return retained prefix lengths for three fixed screening rules."""
    gaps = [a - b for a, b in pairwise(scores)]
    dominant = len(gaps) >= 2 and gaps[0] >= 4 and gaps[0] > 2 * max(gaps[1:])
    return {
        "rank_priority": len(scores),
        "positive_floor": sum(score >= 0 for score in scores) or len(scores),
        "top_margin_4": sum(score >= scores[0] - 4 for score in scores),
        "dominant_top_gap": 1 if dominant else len(scores),
    }


def controlled_cases() -> dict:
    # Ranks refer to independent evidence units in this selection-only check.
    # Labels describe fixture intent, rather than being inferred from scores.
    fixtures = {
        "direct_single_passage": ([3, -3, -4, -5, -6], {1}),
        "distractor_heavy": ([6, 4, -1, -2, -3], {1, 2}),
        "multi_document_synthesis": ([6, 5, 3, 0.5, -4], {1, 2, 4}),
        "unequal_complementary_evidence": ([6, -1, -2, -3, -4], {1, 2}),
        "conflicting_sources": ([5, 3, 1, -1, -2], {1, 4}),
        "exact_acronym": ([2, -4, -5, -6, -7], {2}),
        "unsupported_question": ([1, -2, -3, -4, -5], set()),
        "uniformly_low_scores": ([-6, -6.3, -6.5, -7, -7.2], {2}),
    }
    return {
        case: {
            name: {
                "retained": count,
                "precision": len(required & set(range(1, count + 1))) / count,
                "recall": (
                    len(required & set(range(1, count + 1))) / len(required)
                    if required
                    else None
                ),
            }
            for name, count in selection_lengths(scores).items()
        }
        for case, (scores, required) in fixtures.items()
    }


def replay(data: Path, models: Path, config: Path, workspace: str) -> dict:
    settings = load_settings(
        yaml_paths=[config],
        environ={
            "OFFLINE_RAG_DATA_DIR": str(data),
            "OFFLINE_RAG_MODELS_DIR": str(models),
        },
    )
    counter = make_token_counter(settings)
    context_hash = build_context_config_hash(settings, token_counter=counter)
    wallace_hash = hashlib.sha256(b"What does WALLACE WAS HOT stand for?").hexdigest()
    seen = set()
    stores = {}
    skipped = Counter()
    cases = []
    for path in sorted((data / "traces").glob("trace_*.json")):
        trace = json.loads(path.read_text())
        request = trace.get("request") or {}
        scope = request.get("source_scope") or {}
        if (
            scope.get("workspace_id") != workspace
            or scope.get("workspace_revision") != 20
            or scope.get("mode") != "all_active"
            or len(scope["source_ids"]) != 21
        ):
            continue
        diag = trace.get("internal_diagnostics") or {}
        if diag.get("model") != "seneca-qwen35-4b-8k":
            skipped["other_or_unrecorded_model"] += 1
            continue
        status = trace.get("status")
        if status not in {"answered", "model_abstain", "insufficient_evidence"}:
            skipped["failed_or_other_outcome"] += 1
            continue
        scores = diag.get("reranked_candidate_scores") or []
        identity = trace["identity"]
        if not scores or identity["context_config_hash"] != context_hash:
            skipped["missing_scores_or_context_mismatch"] += 1
            continue
        citation_ids = tuple(trace["execution"]["citation_evidence_unit_ids"])
        chunkset = identity["chunk_set_id"]
        key = (
            trace["snapshot_id"],
            request["question_sha256"],
            tuple((item["chunk_id"], item["score"]) for item in scores),
            status,
            citation_ids,
        )
        if key in seen:
            skipped["duplicate_observation"] += 1
            continue
        seen.add(key)
        if chunkset not in stores:
            stores[chunkset] = load_structure_store_for_chunk_manifest(
                settings, chunkset + ".json"
            )
        expander = ContextExpander(
            store=stores[chunkset], counter=counter, context=settings.context
        )
        anchors = [SimpleNamespace(**item) for item in scores]
        baseline = expander.expand(anchors)
        baseline_ids = [unit.evidence_unit_id for unit in baseline.evidence_units]
        if baseline_ids != diag["evidence_unit_ids"]:
            skipped["baseline_binding_mismatch"] += 1
            continue
        raw_scores = [anchor.score for anchor in anchors]
        policies = {}
        for name, length in selection_lengths(raw_scores).items():
            result = expander.expand(anchors[:length])
            ids = {unit.evidence_unit_id for unit in result.evidence_units}
            policies[name] = {
                "units": len(ids),
                "tokens": result.context_token_count,
                "lost_cited_units": len(set(citation_ids) - ids),
                "evidence_changed": ids != set(baseline_ids),
            }
        cases.append(
            {
                "trace_id": trace["trace_id"],
                "wallace": request["question_sha256"] == wallace_hash,
                "status": status,
                "scores": raw_scores,
                "policies": policies,
            }
        )
    return {"skipped": dict(skipped), "controlled": controlled_cases(), "traces": cases}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    result = replay(args.data, args.models, args.config, args.workspace)
    if not result["traces"]:
        raise SystemExit(
            "No matching retained traces with reproducible baseline evidence."
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

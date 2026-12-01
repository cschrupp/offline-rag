"""Requirement-aware anchor allocation over independently ranked candidates."""

from __future__ import annotations

from dataclasses import dataclass

from offline_rag.chunking.tokenize import TokenCounter
from offline_rag.config.models import ContextSettings
from offline_rag.context.expand import ContextExpander, ExpandedContext
from offline_rag.context.render import render_plain_evidence
from offline_rag.context.store import ChunkStructureStore
from offline_rag.domain.indexing import (
    ContextAssemblyDiagnostics,
    EvidenceUnit,
    HybridRerankCandidate,
)
from offline_rag.query_planning.contracts import QueryPlanV1


@dataclass(frozen=True, slots=True)
class RequirementExpansion:
    """Expanded evidence plus candidate/evidence requirement associations."""

    expanded: ExpandedContext
    selected_anchors: tuple[HybridRerankCandidate, ...]
    anchor_requirement_ids: dict[str, tuple[str, ...]]
    anchor_requirement_ranks: dict[str, dict[str, int]]
    evidence_requirement_ids: dict[str, tuple[str, ...]]
    unrepresented_requirement_ids: tuple[str, ...]
    skipped_candidate_ids: tuple[str, ...]


def expand_plan_requirements(
    *,
    plan: QueryPlanV1,
    ranked_by_requirement: dict[str, list[HybridRerankCandidate]],
    store: ChunkStructureStore,
    counter: TokenCounter,
    context: ContextSettings,
) -> RequirementExpansion:
    """Round-robin each ranking and expand through the canonical expander.

    Each requirement receives a first-pass token share before optional anchors
    use remaining shared budget. An oversized/clipped first candidate is
    retained as a clipped unit under the existing policy; it cannot consume
    another requirement's initial share. Failed-to-fit anchors are skipped so
    the scheduler can consider the next requirement/candidate.
    """
    requirement_ids = [item.requirement_id for item in plan.requirements]
    if len(requirement_ids) > int(context.anchor_k):
        raise ValueError("planned requirement count exceeds context anchor budget")
    if set(ranked_by_requirement) != set(requirement_ids):
        raise ValueError("ranked candidates do not match the plan requirements")

    ranked = {key: list(value) for key, value in ranked_by_requirement.items()}
    positions = dict.fromkeys(requirement_ids, 0)
    initial_share = int(context.max_context_tokens) // len(requirement_ids)
    units: list[EvidenceUnit] = []
    selected: list[HybridRerankCandidate] = []
    anchor_requirements: dict[str, set[str]] = {}
    anchor_requirement_ranks: dict[str, dict[str, int]] = {}
    evidence_requirements: dict[str, set[str]] = {}
    anchor_evidence: dict[str, set[str]] = {}
    skipped: list[str] = []
    attempted = 0
    dedup_hits = 0
    clipped = False
    first_pass_done: set[str] = set()

    while len(selected) < int(context.anchor_k):
        advanced = False
        for requirement_id in requirement_ids:
            candidates = ranked[requirement_id]
            position = positions[requirement_id]
            while (
                position < len(candidates)
                and candidates[position].chunk_id in anchor_requirements
            ):
                duplicate_id = candidates[position].chunk_id
                anchor_requirements[duplicate_id].add(requirement_id)
                anchor_requirement_ranks.setdefault(duplicate_id, {})[
                    requirement_id
                ] = int(candidates[position].rank)
                for evidence_id in anchor_evidence.get(duplicate_id, set()):
                    evidence_requirements.setdefault(evidence_id, set()).add(
                        requirement_id
                    )
                positions[requirement_id] = position + 1
                position += 1
                dedup_hits += 1
            if position >= len(candidates) or len(selected) >= int(context.anchor_k):
                continue

            candidate = candidates[position]
            positions[requirement_id] = position + 1
            advanced = True
            remaining = int(context.max_context_tokens) - counter.count(
                render_plain_evidence(units)
            )
            if requirement_id not in first_pass_done:
                budget = min(initial_share, remaining)
            else:
                budget = remaining
            if budget < 1:
                skipped.append(candidate.chunk_id)
                continue

            local_context = context.model_copy(update={"max_context_tokens": budget})
            local = ContextExpander(
                store=store, counter=counter, context=local_context
            ).expand([candidate])
            attempted += 1
            if not local.evidence_units:
                skipped.append(candidate.chunk_id)
                continue

            candidate_units = list(local.evidence_units)
            merged = _merge_evidence_units(units, candidate_units)
            rendered = render_plain_evidence(merged)
            if counter.count(rendered) > int(context.max_context_tokens):
                skipped.append(candidate.chunk_id)
                continue

            if local.context_token_count > budget:
                skipped.append(candidate.chunk_id)
                continue

            selected.append(candidate)
            anchor_requirements.setdefault(candidate.chunk_id, set()).add(
                requirement_id
            )
            anchor_requirement_ranks.setdefault(candidate.chunk_id, {})[
                requirement_id
            ] = int(candidate.rank)
            anchor_evidence.setdefault(candidate.chunk_id, set()).update(
                unit.evidence_unit_id for unit in candidate_units
            )
            for unit in candidate_units:
                evidence_requirements.setdefault(unit.evidence_unit_id, set()).add(
                    requirement_id
                )
            units = merged
            clipped = clipped or local.diagnostics.clipping_occurred
            dedup_hits += local.diagnostics.dedup_hits
            first_pass_done.add(requirement_id)
            if len(selected) >= int(context.anchor_k):
                break
        if not advanced:
            break

    assembled = render_plain_evidence(units)
    token_count = counter.count(assembled) if assembled else 0
    if token_count > int(context.max_context_tokens):
        raise ValueError("planned context exceeds the shared token budget")
    unrepresented = tuple(
        requirement_id
        for requirement_id in requirement_ids
        if not any(
            requirement_id in associated
            for associated in evidence_requirements.values()
        )
    )
    diagnostics = ContextAssemblyDiagnostics(
        requested_anchor_k=int(context.anchor_k),
        actual_anchor_count=len(selected),
        anchors_processed=attempted,
        evidence_unit_count=len(units),
        context_token_count=token_count,
        budget_exhausted=bool(skipped),
        stop_reason="planned_budget_or_rank_exhausted" if skipped else "completed",
        clipping_occurred=clipped,
        dedup_hits=dedup_hits,
    )
    return RequirementExpansion(
        expanded=ExpandedContext(
            evidence_units=units,
            assembled_text=assembled,
            context_token_count=token_count,
            diagnostics=diagnostics,
        ),
        selected_anchors=tuple(selected),
        anchor_requirement_ids={
            key: tuple(sorted(value)) for key, value in anchor_requirements.items()
        },
        anchor_requirement_ranks=anchor_requirement_ranks,
        evidence_requirement_ids={
            key: tuple(sorted(value)) for key, value in evidence_requirements.items()
        },
        unrepresented_requirement_ids=unrepresented,
        skipped_candidate_ids=tuple(skipped),
    )


def _merge_evidence_units(
    existing: list[EvidenceUnit], incoming: list[EvidenceUnit]
) -> list[EvidenceUnit]:
    """Deduplicate identical structural units while retaining anchor lineage."""
    merged = list(existing)
    by_id = {unit.evidence_unit_id: unit for unit in merged}
    for unit in incoming:
        current = by_id.get(unit.evidence_unit_id)
        if current is None:
            copied = unit.model_copy(deep=True)
            merged.append(copied)
            by_id[copied.evidence_unit_id] = copied
            continue
        anchors = list(current.contributing_anchor_chunk_ids)
        for anchor_id in unit.contributing_anchor_chunk_ids:
            if anchor_id not in anchors:
                anchors.append(anchor_id)
        current.contributing_anchor_chunk_ids = anchors
    return merged

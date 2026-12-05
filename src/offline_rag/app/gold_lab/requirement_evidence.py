"""Requirement-level credit from exact source and packed evidence bytes."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import Field, model_validator

from offline_rag.app.gold_lab.artifact_reads import read_confined_artifact
from offline_rag.app.gold_lab.experiment import (
    Digest,
    ExperimentQuery,
    FrozenModel,
    Identity,
    SavedExperiment,
)
from offline_rag.app.gold_lab.historical_source import (
    resolve_historical_experiment_chunk,
)
from offline_rag.config.models import AppSettings

Offset = Annotated[int, Field(strict=True, ge=0)]


class ByteSpan(FrozenModel):
    start: Offset
    end: Offset
    sha256: Digest

    def extract(self, data: bytes) -> bytes:
        if not self.start < self.end <= len(data):
            raise ValueError("invalid evidence byte offsets")
        content = data[self.start : self.end]
        content.decode()
        if hashlib.sha256(content).hexdigest() != self.sha256:
            raise ValueError("evidence span digest mismatch")
        return content


class RequirementSpan(FrozenModel):
    requirement_id: Identity
    child_id: Identity
    document_id: Identity
    source: ByteSpan


class PackedOccurrence(FrozenModel):
    support_index: Offset
    span: ByteSpan


class ReviewedUnit(FrozenModel):
    requirement_id: Identity
    document_id: Identity
    child_id: Identity
    source: ByteSpan
    packed: ByteSpan
    reviewer: Identity
    decision_id: Identity


class PackedArmEvidence(FrozenModel):
    clipping_uncertain: bool
    occurrences: tuple[PackedOccurrence, ...] = ()
    reviewed_units: tuple[ReviewedUnit, ...] = ()


class RequirementEvidenceReceipt(FrozenModel):
    schema_version: Literal["gold-lab-requirement-evidence-v1"]
    query_id: Identity
    query_sha256: Digest
    information_need_sha256: Digest
    scope_sha256: Digest
    reviewer: Identity
    decision_id: Identity
    spans: tuple[RequirementSpan, ...] = ()
    arms: dict[str, PackedArmEvidence] = Field(default_factory=dict)

    @model_validator(mode="after")
    def verify_review_identity(self):
        identities = [self.reviewer, self.decision_id]
        for arm in self.arms.values():
            for unit in arm.reviewed_units:
                identities.extend((unit.reviewer, unit.decision_id))
        if any(not identity.strip() for identity in identities):
            raise ValueError("missing evidence review identity")
        return self


@dataclass(frozen=True, slots=True)
class VerifiedRequirementEvidence:
    receipt: RequirementEvidenceReceipt
    source_spans: tuple[bytes, ...]
    packed_by_arm: dict[str, bytes]


def verify_requirement_evidence(
    settings: AppSettings, experiment: SavedExperiment, query: ExperimentQuery
) -> VerifiedRequirementEvidence | None:
    """Revalidate the operator-provisioned evidence receipt and its referenced bytes."""
    identity = query.requirement_evidence_sha256
    if identity is None:
        return None
    root = settings.paths.gold_lab
    raw = read_confined_artifact(root, f"requirement-authority/{identity}.json")
    if hashlib.sha256(raw).hexdigest() != identity:
        raise ValueError("requirement evidence digest mismatch")
    receipt = RequirementEvidenceReceipt.model_validate_json(raw)
    if (
        receipt.query_id,
        receipt.query_sha256,
        receipt.information_need_sha256,
        receipt.scope_sha256,
    ) != (
        query.query_id,
        query.query_sha256,
        query.information_need_sha256,
        experiment.scope_digest(),
    ) or not set(receipt.arms) <= query.rankings.keys():
        raise ValueError("requirement evidence binding mismatch")

    def source_bytes(child_id: str, document_id: str, span: ByteSpan) -> bytes:
        chunk, _, _ = resolve_historical_experiment_chunk(
            settings,
            experiment.evidence_binding(),
            chunk_id=child_id,
            expected_document_id=document_id,
        )
        return span.extract(chunk.text.encode())

    values = []
    for support in receipt.spans:
        if support.requirement_id not in query.requirement_ids:
            raise ValueError("unknown reviewed requirement")
        values.append(
            source_bytes(support.child_id, support.document_id, support.source)
        )
    packed_by_arm = {}
    for arm, evidence in receipt.arms.items():
        digest = query.rankings[arm].packed_context_sha256
        if digest is None:
            raise ValueError("reviewed arm lacks completed packed content")
        packed = read_confined_artifact(root, f"packed-authority/{digest}.txt")
        if hashlib.sha256(packed).hexdigest() != digest:
            raise ValueError("packed evidence digest mismatch")
        packed_by_arm[arm] = packed
        for occurrence in evidence.occurrences:
            if (
                occurrence.support_index >= len(values)
                or occurrence.span.extract(packed) != values[occurrence.support_index]
            ):
                raise ValueError("packed occurrence does not match its source span")
        for unit in evidence.reviewed_units:
            if unit.requirement_id not in query.requirement_ids or (
                unit.packed.extract(packed)
                != source_bytes(unit.child_id, unit.document_id, unit.source)
            ):
                raise ValueError("reviewed packed unit does not match its source")
    return VerifiedRequirementEvidence(receipt, tuple(values), packed_by_arm)


def requirement_coverage(
    query: ExperimentQuery,
    arm: str,
    verified: VerifiedRequirementEvidence | None,
    positive_children: set[str],
) -> list[dict[str, object]]:
    """Credit reviewed source spans or independently reviewed packed units."""
    ranking = query.rankings[arm]
    receipt = verified.receipt if verified else None
    evidence = receipt.arms.get(arm) if receipt else None
    rows = []
    for requirement in query.requirement_ids:
        supporting = {
            i
            for i, span in enumerate(receipt.spans if receipt else ())
            if span.requirement_id == requirement and span.child_id in positive_children
        }
        retrieved = packed = "unknown"
        retrieved_ids = []
        packed_matches = []
        if receipt is not None:
            matching_ids = {receipt.spans[i].child_id for i in supporting}
            if supporting and ranking.state == "completed":
                retrieved_ids = [
                    child for child in ranking.chunk_ids if child in matching_ids
                ]
                retrieved = "supported" if retrieved_ids else "omitted_known_support"
        if evidence is not None and receipt is not None:
            for occurrence in evidence.occurrences:
                if occurrence.support_index in supporting:
                    span = receipt.spans[occurrence.support_index]
                    packed_matches.append(
                        {
                            "child_id": span.child_id,
                            "document_id": span.document_id,
                            "span": occurrence.span.model_dump(),
                            "authority": "exact_source_span",
                        }
                    )
            for unit in evidence.reviewed_units:
                if unit.requirement_id == requirement:
                    packed_matches.append(
                        {
                            "child_id": unit.child_id,
                            "document_id": unit.document_id,
                            "span": unit.packed.model_dump(),
                            "authority": "separate_unit_review",
                            "decision_id": unit.decision_id,
                        }
                    )
            if packed_matches:
                packed = "supported"
            elif (
                supporting
                and verified is not None
                and not evidence.clipping_uncertain
                and not any(
                    verified.source_spans[i] in verified.packed_by_arm[arm]
                    for i in supporting
                )
            ):
                packed = "omitted_known_support"
        rows.append(
            {
                "requirement_id": requirement,
                "retrieved_support": retrieved,
                "packed_support": packed,
                "retrieved_child_ids": retrieved_ids,
                "packed_matches": packed_matches,
            }
        )
    return rows

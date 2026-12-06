"""Versioned, single-document contracts for manually exchanged reviews."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from offline_rag.app.gold_lab.ids import (
    absolute_relevance_task_id,
    question_check_task_id,
)

Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Identity = Annotated[str, Field(min_length=1, max_length=256)]
MAX_PACKAGE_BYTES = 64 * 1024 * 1024


class PackageModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class AssignedPassage(PackageModel):
    task_id: Identity
    child_id: Identity
    document_id: Identity
    source_name: Identity
    page: int | None = Field(default=None, ge=1)
    excerpt: str = Field(min_length=1, max_length=100_000)


class AssignedQuestion(PackageModel):
    group_id: Identity
    task_id: Identity
    wording: str = Field(min_length=1, max_length=8192)
    passages: tuple[AssignedPassage, ...] = Field(max_length=4000)


class Assignment(PackageModel):
    contract: Literal["seneca-review-assignment-v1"]
    assignment_id: Identity
    run_id: Identity
    reviewer_id: Identity
    reviewer_label: Identity
    experiment_sha256: Digest
    questions: tuple[AssignedQuestion, ...] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_scope(self):
        if len({question.group_id for question in self.questions}) != len(
            self.questions
        ):
            raise ValueError("duplicate review group")
        for question in self.questions:
            if question.task_id != question_check_task_id(
                campaign_id=self.run_id, case_id=question.group_id
            ):
                raise ValueError("invalid question task identity")
            if len({item.child_id for item in question.passages}) != len(
                question.passages
            ):
                raise ValueError("duplicate candidate")
            for item in question.passages:
                if item.task_id != absolute_relevance_task_id(
                    campaign_id=self.run_id,
                    case_id=question.group_id,
                    candidate_chunk_id=item.child_id,
                ):
                    raise ValueError("invalid relevance task identity")
        return self


class ReviewEvent(PackageModel):
    event_id: Identity
    task_id: Identity
    supersedes: Identity | None = None
    decision: Literal["accept", "reject"] | None = None
    grade: Annotated[int, Field(strict=True, ge=0, le=2)] | None = None


class Response(PackageModel):
    contract: Literal["seneca-review-response-v1"]
    assignment_id: Identity
    assignment_sha256: Digest
    run_id: Identity
    reviewer_id: Identity
    events: tuple[ReviewEvent, ...] = Field(max_length=20_000)
    completed: bool = Field(strict=True)


def payload_digest(payload: Assignment | Response) -> str:
    data = json.dumps(
        payload.model_dump(mode="json"),
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()
    return hashlib.sha256(data).hexdigest()


def encode_package(payload: Assignment | Response) -> bytes:
    return json.dumps(
        {
            "payload": payload.model_dump(mode="json"),
            "manifest": {"sha256": payload_digest(payload)},
        },
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def decode_package(
    raw: bytes, kind: type[Assignment | Response]
) -> Assignment | Response:
    if len(raw) > MAX_PACKAGE_BYTES:
        raise ValueError("review package exceeds the size limit")

    def unique_keys(pairs):
        obj = {}
        for name, value in pairs:
            if name in obj:
                raise ValueError("duplicate package key")
            obj[name] = value
        return obj

    envelope = json.loads(raw, object_pairs_hook=unique_keys)
    if not isinstance(envelope, dict) or set(envelope) != {"payload", "manifest"}:
        raise ValueError("invalid review package envelope")
    payload = kind.model_validate(envelope["payload"])
    if envelope["manifest"] != {"sha256": payload_digest(payload)}:
        raise ValueError("review package digest mismatch")
    return payload


def validate_response(
    assignment: Assignment, returned: Response, *, previous: Response | None = None
) -> None:
    """Check exact binding and extension before handing events to the canonical ledger."""
    if (
        returned.assignment_id != assignment.assignment_id
        or returned.assignment_sha256 != payload_digest(assignment)
        or returned.run_id != assignment.run_id
        or returned.reviewer_id != assignment.reviewer_id
    ):
        raise ValueError("response belongs to a different issued assignment")
    if previous is not None:
        if previous.completed and returned != previous:
            raise ValueError("completed response cannot be extended")
        if returned.events[: len(previous.events)] != previous.events:
            raise ValueError("response diverges from the imported history")
    questions = {q.task_id: q for q in assignment.questions}
    candidate_parents = {
        item.task_id: q.task_id for q in assignment.questions for item in q.passages
    }
    current: dict[str, ReviewEvent] = {}
    current_basis: dict[str, str] = {}
    events: set[str] = set()
    for event in returned.events:
        if event.event_id in events:
            raise ValueError("duplicate event identity")
        events.add(event.event_id)
        prior = current.get(event.task_id)
        if event.task_id in questions:
            if event.decision is None or event.grade is not None:
                raise ValueError("invalid frozen question decision")
        else:
            basis = current.get(candidate_parents.get(event.task_id, ""))
            if (
                basis is None
                or basis.decision != "accept"
                or event.grade is None
                or event.decision is not None
            ):
                raise ValueError("relevance event is outside active assigned scope")
            prior = (
                prior if current_basis.get(event.task_id) == basis.event_id else None
            )
            current_basis[event.task_id] = basis.event_id
        if event.supersedes != (prior.event_id if prior else None):
            raise ValueError("invalid correction reference")
        current[event.task_id] = event
    if returned.completed:
        for q in assignment.questions:
            decision = current.get(q.task_id)
            if decision is None or (
                decision.decision == "accept"
                and any(
                    current_basis.get(item.task_id) != decision.event_id
                    for item in q.passages
                )
            ):
                raise ValueError("completed response has unfinished assigned work")

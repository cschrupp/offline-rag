"""Versioned, single-document contracts for manually exchanged reviews."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from offline_rag.app.gold_lab.ids import (
    absolute_relevance_task_id,
    question_check_task_id,
    validate_campaign_id,
)
from offline_rag.app.gold_lab.models import (
    AbsoluteRelevancePayload,
    GoldLedgerRecord,
    QuestionCheckPayload,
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
    source_name: Identity | None = None
    document_title: str | None = None
    section_path: tuple[str, ...] = ()
    page_start: int | None = None
    page_end: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    content_type: str | None = None

    def source_context(self) -> dict:
        return self.model_dump(
            mode="json", exclude={"task_id", "child_id", "excerpt"}
        ) | {"chunk_id": self.child_id, "text": self.excerpt}

    excerpt: str = Field(min_length=1, max_length=100_000)


class AssignedQuestion(PackageModel):
    group_id: Identity
    task_id: Identity
    wording: str = Field(min_length=1, max_length=8192)
    category: str | None = None
    tags: tuple[str, ...] = ()
    passages: tuple[AssignedPassage, ...] = Field(min_length=1, max_length=4000)


class Assignment(PackageModel):
    contract: Literal["seneca-review-assignment-v1"]
    assignment_id: Identity
    run_id: Identity
    reviewer_id: Identity
    reviewer_label: Identity
    run_label: Identity
    experiment_sha256: Digest
    instructions: Literal[
        "Review questions as written. Keep intentionally unsupported controls. "
        "Grade each passage: 0 irrelevant, 1 supporting, 2 direct evidence."
    ] = (
        "Review questions as written. Keep intentionally unsupported controls. "
        "Grade each passage: 0 irrelevant, 1 supporting, 2 direct evidence."
    )
    questions: tuple[AssignedQuestion, ...] = Field(min_length=1, max_length=1000)

    @model_validator(mode="after")
    def validate_scope(self):
        validate_campaign_id(self.run_id)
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
    sequence: Annotated[int, Field(strict=True, ge=1)]
    record_id: Identity
    judgment_id: Identity
    task_id: Identity
    case_id: Identity
    candidate_chunk_id: Identity | None = None
    query_fingerprint: Identity | None = None
    supersedes_judgment_id: Identity | None = None
    game_id: Identity | None = None
    presentation_id: Identity | None = None
    idempotency_key: Identity
    request_fingerprint: Identity
    created_at: datetime
    payload: QuestionCheckPayload | AbsoluteRelevancePayload

    @classmethod
    def from_record(cls, record: GoldLedgerRecord) -> ReviewEvent:
        return cls.model_validate(record.model_dump(include=set(cls.model_fields)))

    @model_validator(mode="after")
    def validate_frozen_event(self):
        if isinstance(self.payload, QuestionCheckPayload):
            if self.payload.decision == "edit" or self.candidate_chunk_id is not None:
                raise ValueError("invalid frozen question decision")
        elif self.candidate_chunk_id is None:
            raise ValueError("relevance event has no candidate identity")
        return self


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
    raw = json.dumps(
        {
            "payload": payload.model_dump(mode="json"),
            "manifest": {"sha256": payload_digest(payload)},
        },
        ensure_ascii=False,
        allow_nan=False,
    ).encode()
    if len(raw) > MAX_PACKAGE_BYTES:
        raise ValueError("review package exceeds the size limit")
    return raw


def decode_package[Payload: (Assignment, Response)](
    raw: bytes, kind: type[Payload]
) -> Payload:
    if len(raw) > MAX_PACKAGE_BYTES:
        raise ValueError("review package exceeds the size limit")

    def unique_keys(pairs):
        obj = {}
        for name, value in pairs:
            if name in obj:
                raise ValueError("duplicate package key")
            obj[name] = value
        return obj

    envelope = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_keys)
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

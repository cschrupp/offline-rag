"""Portable package custody primitives."""

import pytest

from offline_rag.app.gold_lab.ids import (
    absolute_relevance_task_id,
    question_check_task_id,
)
from offline_rag.app.gold_lab.portable_review import (
    AssignedPassage,
    AssignedQuestion,
    Assignment,
    Response,
    ReviewEvent,
    decode_package,
    encode_package,
    payload_digest,
    validate_response,
)


def test_round_trip_contract_and_prefix_custody():
    run = "goldcamp_" + "a" * 32
    question = question_check_task_id(campaign_id=run, case_id="g")
    candidate = absolute_relevance_task_id(
        campaign_id=run, case_id="g", candidate_chunk_id="child"
    )
    assignment = Assignment(
        contract="seneca-review-assignment-v1",
        assignment_id="issued",
        run_id=run,
        reviewer_id="reviewer",
        reviewer_label="Reviewer",
        experiment_sha256="b" * 64,
        questions=(
            AssignedQuestion(
                group_id="g",
                task_id=question,
                wording="What is supported?",
                passages=(
                    AssignedPassage(
                        task_id=candidate,
                        child_id="child",
                        document_id="doc",
                        source_name="fixture",
                        excerpt="An example.",
                    ),
                ),
            ),
        ),
    )
    raw = encode_package(assignment)
    assert decode_package(raw, Assignment) == assignment
    with pytest.raises(ValueError, match="digest mismatch"):
        decode_package(raw.replace(b"An example.", b"A different example."), Assignment)
    first = Response(
        contract="seneca-review-response-v1",
        assignment_id=assignment.assignment_id,
        assignment_sha256=payload_digest(assignment),
        run_id=run,
        reviewer_id="reviewer",
        events=(ReviewEvent(event_id="one", task_id=question, decision="accept"),),
        completed=False,
    )
    zero = ReviewEvent(event_id="two", task_id=candidate, grade=0)
    correction = ReviewEvent(
        event_id="three", task_id=candidate, grade=2, supersedes="two"
    )
    completed = first.model_copy(
        update={"events": (*first.events, zero, correction), "completed": True}
    )
    validate_response(
        assignment, decode_package(encode_package(completed), Response), previous=first
    )
    validate_response(assignment, completed, previous=completed)
    with pytest.raises(ValueError, match="diverges"):
        validate_response(
            assignment, first.model_copy(update={"events": ()}), previous=first
        )
    with pytest.raises(ValueError, match="different issued assignment"):
        validate_response(
            assignment, completed.model_copy(update={"reviewer_id": "other"})
        )
    with pytest.raises(ValueError, match="unfinished"):
        validate_response(assignment, first.model_copy(update={"completed": True}))

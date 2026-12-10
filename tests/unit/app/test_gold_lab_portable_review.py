"""Portable exchange uses the canonical API and effective judgment fold."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from test_slice16f_d_gold_lab_api import (
    CHUNK_A,
    _admit_review_run_fixture,
    _integrity_settings,
    _ready_client,
)

from offline_rag.api.app import create_app
from offline_rag.app.gold_lab import portable_service
from offline_rag.app.gold_lab.portable_review import (
    Assignment,
    Response,
    decode_package,
    encode_package,
)


def test_portable_exchange(tmp_path, monkeypatch):
    with _ready_client(tmp_path / "scientist") as (scientist, ctx):
        study_id = _admit_review_run_fixture(scientist, ctx)
        root = "/v1/gold-lab"
        created = scientist.post(
            f"{root}/campaigns/{study_id}/review-runs",
            json={
                "reviewer_id": "alice",
                "reviewer_label": "Alice",
                "run_label": "Portable pilot",
                "group_ids": ["left"],
            },
            headers={"Idempotency-Key": "portable"},
        )
        assert created.status_code == 201, created.text
        run_id = created.json()["campaign_id"]
        endpoint = f"{root}/campaigns/{run_id}"
        exported = scientist.post(endpoint + "/portable-assignment", json={})
        assert exported.status_code == 200, exported.text
        assert (
            scientist.post(endpoint + "/portable-assignment", json={}).content
            == exported.content
        )
        conflict = scientist.post(
            root + "/portable-assignments",
            content=exported.content,
            headers={"Content-Type": "application/json"},
        )
        assert conflict.status_code == 409
        assert (
            conflict.json()["details"]["reason"] == "portable_assignment_run_conflict"
        )
        assignment = decode_package(exported.content, Assignment)
        assert len(assignment.questions) == 1
        question = assignment.questions[0]
        forbidden = {"rank", "score", "retrieval_hits", "arms", "judgments"}
        pending = [json.loads(exported.content)]
        while pending:
            value = pending.pop()
            if isinstance(value, dict):
                assert not forbidden.intersection(value)
                pending.extend(value.values())
            elif isinstance(value, list):
                pending.extend(value)
        assert (
            scientist.post(
                f"{endpoint}/tasks/{question.task_id}/question-check",
                json={"decision": "accept"},
                headers={"Idempotency-Key": "local"},
            ).status_code
            >= 400
        )

        settings = _integrity_settings(tmp_path / "offline")
        offline = create_app(settings=settings, review_only=True)
        headers = {"attested": "true", "Content-Type": "application/json"}

        def send(client, task, action, key, **payload):
            reply = client.post(
                f"{endpoint}/tasks/{task}/{action}",
                json=payload,
                headers={"Idempotency-Key": key},
            )
            assert reply.status_code == 200, reply.text

        def judgment_state(client):
            tasks = client.get(endpoint + "/tasks").json()["tasks"]
            return {
                item["task_id"]: client.get(
                    f"{endpoint}/tasks/{item['task_id']}"
                ).json()["current_result"]
                for item in tasks
            }

        with TestClient(offline) as reviewer:
            assert reviewer.get("/health/ready").status_code == 200
            assert reviewer.get("/v1/workspaces").status_code == 404
            imported = reviewer.post(
                root + "/portable-assignments",
                content=exported.content,
                headers={"Content-Type": "application/json"},
            )
            assert imported.status_code == 200, imported.text
            assert reviewer.post(
                root + "/portable-assignments",
                content=exported.content,
                headers={"Content-Type": "application/json"},
            ).json()["already_imported"]
            assert not (settings.paths.manifests / f"{ctx['corpus_id']}.json").exists()
            changed = assignment.model_copy(update={"reviewer_label": "Substitution"})
            assert (
                reviewer.post(
                    root + "/portable-assignments",
                    content=encode_package(changed),
                    headers={"Content-Type": "application/json"},
                ).status_code
                >= 400
            )
            traversal = assignment.model_copy(update={"run_id": "../../outside"})
            assert (
                reviewer.post(
                    root + "/portable-assignments",
                    content=encode_package(traversal),
                    headers={"Content-Type": "application/json"},
                ).status_code
                >= 400
            )

            qid = question.task_id
            left = next(p.task_id for p in question.passages if p.child_id == CHUNK_A)
            right = next(p.task_id for p in question.passages if p.task_id != left)
            send(reviewer, qid, "question-check", "accept1", decision="accept")
            send(reviewer, left, "relevance", "grade1", relevance=0)
            send(reviewer, qid, "question-check", "accept2", decision="accept")
            assert judgment_state(reviewer)[left]["relevance"] == 0
            send(reviewer, left, "relevance", "change1", relevance=2)
            send(reviewer, qid, "question-check", "reject1", decision="reject")
            assert judgment_state(reviewer)[left] is None
            partial = reviewer.get(endpoint + "/portable-response")
            assert partial.status_code == 200, partial.text
            assert (
                scientist.post(
                    endpoint + "/portable-response", content=partial.content
                ).status_code
                == 422
            )
            received = scientist.post(
                endpoint + "/portable-response",
                content=partial.content,
                headers=headers,
            )
            assert received.status_code == 200, received.text
            assert judgment_state(scientist) == judgment_state(reviewer)
            assert scientist.post(endpoint + "/close").status_code >= 400

        with TestClient(offline) as reviewer:
            send(reviewer, qid, "question-check", "accept3", decision="accept")
            assert judgment_state(reviewer)[left]["relevance"] == 2
            send(reviewer, right, "relevance", "grade2", relevance=0)
            closed = reviewer.post(endpoint + "/close")
            assert closed.status_code == 200, closed.text
            final = reviewer.get(endpoint + "/portable-response")
            assert final.status_code == 200, final.text
            completed = decode_package(final.content, Response)
            assert completed.completed
            assert completed.events[1].payload.relevance == 0
            assert (
                completed.events[3].supersedes_judgment_id
                == completed.events[1].judgment_id
            )

            current = judgment_state(scientist)
            substitutions = [
                completed.model_copy(update={"reviewer_id": "substitution"}),
                completed.model_copy(update={"assignment_sha256": "0" * 64}),
                completed.model_copy(update={"events": completed.events[:-1]}),
                completed.model_copy(
                    update={
                        "events": (
                            *completed.events[:-1],
                            completed.events[-1].model_copy(
                                update={"case_id": "right"}
                            ),
                        )
                    }
                ),
            ]
            for invalid in substitutions:
                assert (
                    scientist.post(
                        endpoint + "/portable-response",
                        content=encode_package(invalid),
                        headers=headers,
                    ).status_code
                    >= 400
                )
                assert judgment_state(scientist) == current

            original_write = portable_service.atomic_write_text

            def fail_publish(path, text):
                if path.name == portable_service.IMPORTED_RESPONSE:
                    raise OSError("injected response publication failure")
                return original_write(path, text)

            with monkeypatch.context() as patcher:
                patcher.setattr(portable_service, "atomic_write_text", fail_publish)
                with pytest.raises(
                    OSError, match="injected response publication failure"
                ):
                    scientist.post(
                        endpoint + "/portable-response",
                        content=final.content,
                        headers=headers,
                    )
            assert judgment_state(scientist) == current
            wrong_study = scientist.post(
                root + "/portable-responses",
                params={"study_id": "another-study"},
                content=final.content,
                headers=headers,
            )
            assert wrong_study.status_code == 409
            assert (
                wrong_study.json()["details"]["reason"]
                == "portable_response_wrong_study"
            )
            wrong_run = scientist.post(
                f"{root}/campaigns/{study_id}/portable-response",
                content=final.content,
                headers=headers,
            )
            assert wrong_run.status_code == 409
            assert (
                wrong_run.json()["details"]["reason"] == "portable_response_wrong_study"
            )
            assert judgment_state(scientist) == current
            receipt = scientist.post(
                root + "/portable-responses", content=final.content, headers=headers
            )
            assert receipt.json()["campaign_id"] == run_id
            assert receipt.json()["study_id"] == study_id
            assert receipt.status_code == 200, receipt.text
            assert judgment_state(reviewer) == judgment_state(scientist)
            assert scientist.post(
                endpoint + "/portable-response", content=final.content, headers=headers
            ).json()["already_imported"]
            conflict = scientist.post(
                endpoint + "/portable-response",
                content=partial.content,
                headers=headers,
            )
            assert conflict.status_code >= 400
            assert judgment_state(reviewer) == judgment_state(scientist)

        assert scientist.post(endpoint + "/close").status_code == 200
        seal = scientist.post(
            endpoint + "/scientific-seals", json={"expected_watermark": 7}
        )
        assert seal.status_code == 201, seal.text
        result = scientist.get(
            endpoint + f"/scientific-seals/{seal.json()['seal_id']}/results",
            params={"baseline_arm": "A", "candidate_arm": "B"},
        )
        assert result.status_code == 200, result.text
        assert result.json()["ndcg_at_1"]["successful"]["delta"] == -1

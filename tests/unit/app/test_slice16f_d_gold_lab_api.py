"""Slice 16F-D — Gold Lab application API data plane."""

from __future__ import annotations

import hashlib
import json
import sys
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

_APP_TEST_DIR = Path(__file__).resolve().parent
if str(_APP_TEST_DIR) not in sys.path:
    sys.path.insert(0, str(_APP_TEST_DIR))

from test_slice16f_d_gold_lab_historical_source import (
    CHUNK_A,
    CHUNK_B,
    CORPUS_NAME,
    DOC_ID,
    _FakeQdrant,
    _publish_integrity,
)
from test_slice16f_d_gold_lab_historical_source import (
    _settings as _integrity_settings,
)

from offline_rag.api.app import create_app
from offline_rag.app.errors import ErrorCode, SafeErrorDetails
from offline_rag.app.gold_lab.application import (
    GOLD_LAB_REASON_TO_ERROR_CODE,
    translate_gold_lab_error,
)
from offline_rag.app.gold_lab.errors import GoldLabError
from offline_rag.app.gold_lab.experiment import (
    HistoricalExperiment,
    WorkspaceExperiment,
)
from offline_rag.app.gold_lab.models import GoldProjectType
from offline_rag.app.gold_lab.native_execution import (
    execute_native_context_arms,
    native_arm_fingerprint,
)
from offline_rag.app.gold_lab.store import GoldLabStore
from offline_rag.app.runtime import ApplicationRuntime, ResourceFactories
from offline_rag.app.workspace.models import (
    SourceVersionRecord,
    WorkspaceStatus,
    new_empty_workspace,
    new_source_id,
)
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.config.models import AppSettings
from offline_rag.context.assemble import (
    ContextExpansionFailed,
    HybridRerankContextError,
)
from offline_rag.dense.embedder import FakeEmbedder
from offline_rag.gold_authoring.models import GoldAuthoringRun, SilverCase, SourceSeed
from offline_rag.gold_authoring.persist import (
    default_authoring_run_path,
    write_authoring_run,
)
from offline_rag.gold_authoring.pooling_models import PoolCandidate
from offline_rag.gold_authoring.review_models import HumanReview, HumanReviewStatus

EXPECTED_ROUTES = {
    ("GET", "/v1/gold-lab/projects"),
    ("POST", "/v1/gold-lab/projects"),
    ("GET", "/v1/gold-lab/projects/{project_id}"),
    ("POST", "/v1/gold-lab/projects/{project_id}/archive"),
    ("GET", "/v1/gold-lab/projects/{project_id}/baselines"),
    ("POST", "/v1/gold-lab/projects/{project_id}/baseline-bootstrap"),
    ("GET", "/v1/gold-lab/projects/{project_id}/campaigns"),
    ("POST", "/v1/gold-lab/projects/{project_id}/campaigns"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/close"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/tasks"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/tasks/{task_id}"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/tasks/{task_id}/question-check"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/tasks/{task_id}/relevance"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/preferences"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/contribution"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/export"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/registrations"),
    (
        "GET",
        "/v1/gold-lab/campaigns/{campaign_id}/registrations/{dataset_id}/training-package",
    ),
}

EXPERIMENT_ROUTES = {
    ("GET", "/v1/gold-lab/portable-assignments"),
    ("POST", "/v1/gold-lab/portable-assignments"),
    ("POST", "/v1/gold-lab/portable-responses"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/portable-assignment"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/portable-response"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/portable-response"),
    ("GET", "/v1/gold-lab/studies"),
    ("GET", "/v1/gold-lab/reviewers"),
    ("POST", "/v1/gold-lab/reviewers"),
    ("PATCH", "/v1/gold-lab/reviewers/{reviewer_id}"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/review-analysis"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/review-runs"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/review-runs"),
    ("DELETE", "/v1/gold-lab/campaigns/{campaign_id}/review-run"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/review-run/archive"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/review-analysis"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/review-reference"),
    (
        "POST",
        "/v1/gold-lab/campaigns/{campaign_id}/scientific-seals/{seal_id}/dispositions",
    ),
    ("POST", "/v1/gold-lab/historical-projects"),
    ("POST", "/v1/gold-lab/projects/{project_id}/historical-experiments"),
    ("POST", "/v1/gold-lab/projects/{project_id}/workspace-experiments"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/scientific-seals"),
    ("POST", "/v1/gold-lab/campaigns/{campaign_id}/scientific-seals"),
    ("GET", "/v1/gold-lab/campaigns/{campaign_id}/scientific-seals/{seal_id}/results"),
}

ADDITIVE_QUICK_PLAY_ROUTES = {
    ("GET", "/v1/gold-lab/quick-play/workspaces/{workspace_id}"),
    ("POST", "/v1/gold-lab/quick-play/workspaces/{workspace_id}/prepare"),
}


class _Closeable:
    def close(self) -> None:
        return None


def _runtime(
    settings: AppSettings, *, qdrant: _FakeQdrant | None = None
) -> ApplicationRuntime:
    embedder = FakeEmbedder(dimension=8, normalize=True)
    q = qdrant or _FakeQdrant()

    def _qdrant(_s: AppSettings) -> _FakeQdrant:
        return q

    return ApplicationRuntime(
        settings=settings,
        factories=ResourceFactories(
            embedder=lambda _s: embedder,
            reranker=lambda _s: None,
            generator_client=lambda _s: _Closeable(),
            qdrant=_qdrant,
        ),
    )


def _baseline(
    *,
    corpus_id: str,
    chunk_set_id: str,
    authoring_run_id: str = "authorrun_16fd",
    with_human: bool = False,
    drop_identity: bool = False,
) -> GoldAuthoringRun:
    cases = [
        SilverCase(
            draft_case_id="draft_reviewable",
            proposed_query="What is offline RAG?",
            source_seed=SourceSeed(
                chunk_id=CHUNK_A,
                document_id=DOC_ID,
                document_title="Spec Title",
            ),
            candidates=[
                PoolCandidate(
                    chunk_id=CHUNK_A,
                    document_id=DOC_ID,
                    document_title="Cand A",
                ),
                PoolCandidate(
                    chunk_id=CHUNK_B,
                    document_id=DOC_ID,
                    document_title="Cand B",
                ),
            ],
        ),
        SilverCase(
            draft_case_id="draft_inert",
            proposed_query="ignored",
            candidates=[],
        ),
    ]
    if with_human:
        cases[0] = cases[0].model_copy(
            update={
                "human_review": HumanReview(
                    status=HumanReviewStatus.PENDING,
                    query_override="human altered query",
                )
            }
        )
    return GoldAuthoringRun(
        authoring_run_id=authoring_run_id,
        authorcfg_id="authorcfg_" + ("a" * 64),
        network_policy="localhost_only",
        created_at=datetime.now(tz=UTC),
        corpus_name=None if drop_identity else CORPUS_NAME,
        corpus_id=None if drop_identity else corpus_id,
        chunk_set_id=None if drop_identity else chunk_set_id,
        cases=cases,
    )


def _write_baseline(settings: AppSettings, run: GoldAuthoringRun) -> Path:
    path = default_authoring_run_path(
        settings, corpus_name=CORPUS_NAME, authoring_run_id=run.authoring_run_id
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_authoring_run(path, run)
    return path


def _active_workspace(settings: AppSettings, snapshot_id: str):
    store = WorkspaceStore(settings)
    empty = store.create(
        new_empty_workspace(title="16FD Desk").model_copy(
            update={"backing_corpus_name": CORPUS_NAME}
        )
    )
    active = empty.model_copy(
        update={
            "status": WorkspaceStatus.ACTIVE,
            "current_snapshot_id": snapshot_id,
            "sources": [
                SourceVersionRecord(
                    source_id=new_source_id(),
                    version=1,
                    display_name="spec.pdf",
                    document_id=DOC_ID,
                    vault_object_id="vobj_" + "c" * 32,
                    created_at=datetime.now(tz=UTC),
                    active_from_revision=1,
                    active_from_snapshot_id=snapshot_id,
                )
            ],
            "revision": 1,
        }
    )
    return store.save(active)


@contextmanager
def _ready_client(tmp_path: Path) -> Iterator[tuple[TestClient, dict]]:
    settings = _integrity_settings(tmp_path)
    snapshot_id, corpus_id, chunk_set_id, art_id = _publish_integrity(settings)
    q = _FakeQdrant()
    q.counts["col_16fd"] = 2
    runtime = _runtime(settings, qdrant=q)
    ws = _active_workspace(settings, snapshot_id)
    run = _baseline(corpus_id=corpus_id, chunk_set_id=chunk_set_id)
    _write_baseline(settings, run)
    store = GoldLabStore(settings)
    project = store.create_project(
        workspace_id=ws.workspace_id,
        title="16FD",
        project_type=GoldProjectType.BENCHMARK,
    )
    app = create_app(runtime=runtime)
    with TestClient(app) as client:
        # Campaign create resolves CURRENT snapshot via publication + qdrant.
        runtime.publication.qdrant = q
        yield (
            client,
            {
                "settings": settings,
                "runtime": runtime,
                "project_id": project.project_id,
                "workspace_id": ws.workspace_id,
                "corpus_id": corpus_id,
                "chunk_set_id": chunk_set_id,
                "snapshot_id": snapshot_id,
                "authoring_run_id": run.authoring_run_id,
                "art_id": art_id,
            },
        )


def test_exact_route_surface() -> None:
    from offline_rag.api.gold_lab import router

    found = set()
    for route in router.routes:
        methods = getattr(route, "methods", None) or set()
        path = getattr(route, "path", None)
        if not path:
            continue
        for method in methods:
            if method in {"HEAD", "OPTIONS"}:
                continue
            found.add((method, path))
    assert found == EXPECTED_ROUTES | ADDITIVE_QUICK_PLAY_ROUTES | EXPERIMENT_ROUTES


def test_router_before_spa_and_runtime_lazy(tmp_path: Path) -> None:
    settings = _integrity_settings(tmp_path)
    runtime = _runtime(settings)
    assert runtime._gold_lab is None
    first = runtime.gold_lab
    second = runtime.gold_lab
    assert first is second
    assert first.settings is settings
    assert runtime.resources is None
    create_app(runtime=runtime)
    # Included gold router paths (prefix may be on APIRouter).
    from offline_rag.api import gold_lab as gold_mod

    assert any(
        str(getattr(r, "path", "")).endswith("/projects")
        for r in gold_mod.router.routes
    )
    # create_app registers gold router before SPA fallback mount.
    src = Path(create_app.__code__.co_filename).read_text(encoding="utf-8")
    assert src.index("include_router(gold_lab_router)") < src.index(
        "mount_frontend(app)"
    )


def test_error_translator_table_and_unknown() -> None:
    samples = {
        "project_not_found": ErrorCode.GOLD_PROJECT_UNKNOWN,
        "campaign_not_found": ErrorCode.GOLD_CAMPAIGN_UNKNOWN,
        "baseline_missing": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "gold_lab_lease_held": ErrorCode.GOLD_BUSY,
        "idempotency_conflict": ErrorCode.IDEMPOTENCY_CONFLICT,
        "idempotency_catalog_corrupt": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "question_check_edit_not_semantic": ErrorCode.REQUEST_INVALID,
        "effective_state_qc_edit_not_semantic": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "task_identity_mismatch": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "registration_unknown_exported_case": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "gold_finalize_failed": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "idempotency_command_kind_invalid": ErrorCode.INTERNAL_ERROR,
        "ledger_case_not_found": ErrorCode.GOLD_STATE_UNAVAILABLE,
        "hard_call_designation_id_mismatch": ErrorCode.GOLD_STATE_UNAVAILABLE,
    }
    for reason, code in samples.items():
        err = translate_gold_lab_error(GoldLabError(reason, "secret prose PATH=/x"))
        assert err.code is code
        assert err.message != "secret prose PATH=/x"
        assert err.details is not None
        assert err.details["reason"] == reason
    unknown = translate_gold_lab_error(GoldLabError("future_reason_xyz"))
    assert unknown.code is ErrorCode.INTERNAL_ERROR
    assert unknown.details["reason"] == "gold_lab_unmapped_error"
    assert len(GOLD_LAB_REASON_TO_ERROR_CODE) >= 160


def test_project_campaign_task_mutations_export(tmp_path: Path) -> None:
    with _ready_client(tmp_path) as (client, ctx):
        pid = ctx["project_id"]
        # project get / list
        r = client.get("/v1/gold-lab/projects")
        assert r.status_code == 200
        assert r.json()["projects"][0]["project_id"] == pid
        assert set(r.json()["projects"][0]) == {
            "project_id",
            "workspace_id",
            "title",
            "description",
            "project_type",
            "status",
            "created_at",
        }
        assert not any(
            "/" in str(v) and "data" in str(v) for v in r.json()["projects"][0].values()
        )

        r = client.get(f"/v1/gold-lab/projects/{pid}/baselines")
        assert r.status_code == 200
        assert len(r.json()["baselines"]) == 1
        assert r.json()["baselines"][0]["authoring_run_id"] == ctx["authoring_run_id"]

        r = client.post(
            f"/v1/gold-lab/projects/{pid}/campaigns",
            json={
                "baseline_authoring_run_id": ctx["authoring_run_id"],
                "selection_policy_id": "default",
            },
        )
        assert r.status_code == 201, r.text
        campaign = r.json()
        cid = campaign["campaign_id"]
        assert campaign["project_type"] == "benchmark"
        assert campaign["snapshot_id"] == ctx["snapshot_id"]
        assert set(campaign) == {
            "campaign_id",
            "project_id",
            "workspace_id",
            "project_type",
            "snapshot_id",
            "chunk_set_id",
            "corpus_id",
            "corpus_name",
            "baseline_authoring_run_id",
            "workspace_revision_at_creation",
            "status",
            "created_at",
        }

        r = client.get(f"/v1/gold-lab/campaigns/{cid}/tasks")
        assert r.status_code == 200
        tasks = r.json()["tasks"]
        assert tasks[0]["task_kind"] == "question_check"
        assert tasks[0]["case_id"] == "draft_reviewable"
        assert not any(t["case_id"] == "draft_inert" for t in tasks)
        forbidden = {"rank", "score", "model_judgments", "reason_code", "prelabel"}
        for t in tasks:
            assert forbidden.isdisjoint(t)

        qc_id = tasks[0]["task_id"]
        r = client.get(f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}")
        assert r.status_code == 200, r.text
        detail = r.json()
        assert detail["presentation"]["kind"] == "question_check"
        assert detail["presentation"]["source"]["chunk_id"] == CHUNK_A
        assert detail["presentation"]["source"]["document_title"] == "Spec Title"
        assert detail["presentation"]["source"]["text"]
        assert "rank" not in detail["presentation"]["source"]

        # accept without effective fields
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}/question-check",
            headers={"Idempotency-Key": "qc1"},
            json={"decision": "accept"},
        )
        assert r.status_code == 200
        assert r.json()["replayed"] is False
        receipt_keys = {
            "campaign_id",
            "record_id",
            "judgment_id",
            "task_id",
            "record_type",
            "sequence",
            "created_at",
            "replayed",
        }
        assert set(r.json()) == receipt_keys

        # exact replay
        r2 = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}/question-check",
            headers={"Idempotency-Key": "qc1"},
            json={"decision": "accept"},
        )
        assert r2.status_code == 200
        assert r2.json()["replayed"] is True

        # accept + explicit null effective field invalid
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}/question-check",
            headers={"Idempotency-Key": "qc_bad"},
            json={"decision": "accept", "effective_query": None},
        )
        assert r.status_code == 422

        # missing idempotency
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}/question-check",
            json={"decision": "accept"},
        )
        assert r.status_code == 422

        # absolute relevance after accept
        abs_tasks = [
            t
            for t in client.get(f"/v1/gold-lab/campaigns/{cid}/tasks").json()["tasks"]
            if t["task_kind"] == "absolute_relevance" and t["active"]
        ]
        assert abs_tasks
        abs_id = abs_tasks[0]["task_id"]
        r = client.get(f"/v1/gold-lab/campaigns/{cid}/tasks/{abs_id}")
        assert r.status_code == 200
        assert r.json()["presentation"]["kind"] == "absolute_relevance"
        assert r.json()["presentation"]["candidate"]["chunk_id"] in {CHUNK_A, CHUNK_B}

        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{abs_id}/relevance",
            headers={"Idempotency-Key": "rel1"},
            json={"relevance": True},
        )
        assert r.status_code == 422

        # Complete both active absolute tasks for positive export eligibility.
        for index, task in enumerate(abs_tasks):
            r = client.post(
                f"/v1/gold-lab/campaigns/{cid}/tasks/{task['task_id']}/relevance",
                headers={"Idempotency-Key": f"rel_{index}"},
                json={"relevance": 2 if index == 0 else 0},
            )
            assert r.status_code == 200, r.text

        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/preferences",
            headers={"Idempotency-Key": "pref1"},
            json={
                "case_id": "draft_reviewable",
                "preferred_chunk_id": CHUNK_A,
                "other_chunk_id": CHUNK_B,
            },
        )
        assert r.status_code == 200

        r = client.get(f"/v1/gold-lab/campaigns/{cid}/contribution")
        assert r.status_code == 200
        assert r.json()["contract"] == "gold-contribution-v1"
        assert "leaderboard" not in r.json()

        r = client.post(f"/v1/gold-lab/campaigns/{cid}/export")
        assert r.status_code == 201, r.text
        export_body = r.json()
        assert export_body["dataset_path"].startswith("datasets/")
        assert ".." not in export_body["dataset_path"]
        r = client.post(f"/v1/gold-lab/campaigns/{cid}/export")
        assert r.status_code == 200
        assert r.json()["registration_replayed"] is True

        r = client.get(f"/v1/gold-lab/campaigns/{cid}/registrations")
        assert r.status_code == 200
        assert len(r.json()["registrations"]) == 1

        r = client.post(f"/v1/gold-lab/campaigns/{cid}/close")
        assert r.status_code == 200
        r = client.post(f"/v1/gold-lab/campaigns/{cid}/close")
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "gold_conflict"

        # replay after close
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}/question-check",
            headers={"Idempotency-Key": "qc1"},
            json={"decision": "accept"},
        )
        assert r.status_code == 200
        assert r.json()["replayed"] is True

        # new key after close
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc_id}/question-check",
            headers={"Idempotency-Key": "qc_after_close"},
            json={"decision": "reject"},
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "gold_conflict"

        r = client.post(f"/v1/gold-lab/projects/{pid}/archive")
        assert r.status_code == 200
        r = client.post(f"/v1/gold-lab/projects/{pid}/archive")
        assert r.status_code == 409


def test_baseline_class_d_and_discovery_suppress(tmp_path: Path) -> None:
    settings = _integrity_settings(tmp_path)
    snapshot_id, corpus_id, chunk_set_id, _ = _publish_integrity(settings)
    q = _FakeQdrant()
    q.counts["col_16fd"] = 2
    runtime = _runtime(settings, qdrant=q)
    ws = _active_workspace(settings, snapshot_id)
    good = _baseline(corpus_id=corpus_id, chunk_set_id=chunk_set_id)
    _write_baseline(settings, good)
    human = _baseline(
        corpus_id=corpus_id,
        chunk_set_id=chunk_set_id,
        authoring_run_id="authorrun_human",
        with_human=True,
    )
    _write_baseline(settings, human)
    missing = _baseline(
        corpus_id=corpus_id,
        chunk_set_id=chunk_set_id,
        authoring_run_id="authorrun_noid",
        drop_identity=True,
    )
    path = default_authoring_run_path(
        settings, corpus_name=CORPUS_NAME, authoring_run_id=missing.authoring_run_id
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_authoring_run(path, missing)

    store = GoldLabStore(settings)
    project = store.create_project(
        workspace_id=ws.workspace_id,
        title="D",
        project_type=GoldProjectType.BENCHMARK,
    )
    app = create_app(runtime=runtime)
    with TestClient(app) as client:
        runtime.publication.qdrant = q
        r = client.get(f"/v1/gold-lab/projects/{project.project_id}/baselines")
        assert r.status_code == 200
        ids = {b["authoring_run_id"] for b in r.json()["baselines"]}
        assert ids == {"authorrun_16fd"}

        r = client.post(
            f"/v1/gold-lab/projects/{project.project_id}/campaigns",
            json={
                "baseline_authoring_run_id": "authorrun_human",
                "selection_policy_id": "default",
            },
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "gold_conflict"
        assert r.json()["details"]["reason"] == "baseline_human_state_present"

        r = client.post(
            f"/v1/gold-lab/projects/{project.project_id}/campaigns",
            json={
                "baseline_authoring_run_id": "authorrun_noid",
                "selection_policy_id": "default",
            },
        )
        assert r.status_code == 409
        assert r.json()["error"]["code"] == "gold_conflict"
        assert r.json()["details"]["reason"] == "baseline_identity_missing"

        r = client.post(
            f"/v1/gold-lab/projects/{project.project_id}/campaigns",
            json={
                "baseline_authoring_run_id": "authorrun_absent",
                "selection_policy_id": "default",
            },
        )
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "gold_baseline_unknown"


def test_noop_edit_and_kind_mismatch(tmp_path: Path) -> None:
    with _ready_client(tmp_path) as (client, ctx):
        pid = ctx["project_id"]
        r = client.post(
            f"/v1/gold-lab/projects/{pid}/campaigns",
            json={
                "baseline_authoring_run_id": ctx["authoring_run_id"],
                "selection_policy_id": "default",
            },
        )
        cid = r.json()["campaign_id"]
        tasks = client.get(f"/v1/gold-lab/campaigns/{cid}/tasks").json()["tasks"]
        qc = next(t for t in tasks if t["task_kind"] == "question_check")
        abs_pending = next(t for t in tasks if t["task_kind"] == "absolute_relevance")
        # kind mismatch
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{abs_pending['task_id']}/question-check",
            headers={"Idempotency-Key": "km"},
            json={"decision": "accept"},
        )
        assert r.status_code == 422
        assert r.json()["details"]["reason"] == "gold_task_kind_mismatch"

        # accept then no-op edit
        client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc['task_id']}/question-check",
            headers={"Idempotency-Key": "a1"},
            json={"decision": "accept"},
        )
        r = client.post(
            f"/v1/gold-lab/campaigns/{cid}/tasks/{qc['task_id']}/question-check",
            headers={"Idempotency-Key": "edit_noop"},
            json={
                "decision": "edit",
                "effective_query": "What is offline RAG?",
                "effective_category": None,
                "effective_tags": [],
            },
        )
        assert r.status_code == 422
        assert r.json()["details"]["reason"] == "question_check_edit_not_semantic"


def test_safe_error_details_gold_ids() -> None:
    details = SafeErrorDetails(
        project_id="goldproj_" + ("a" * 32),
        campaign_id="goldcamp_" + ("b" * 32),
        task_id="goldtask_" + ("c" * 64),
        dataset_id="gold_" + ("d" * 64),
        case_id="draft_reviewable",
        reason="baseline_missing",
    )
    assert details.project_id is not None


def test_question_check_discriminated_union_openapi_and_reject_shape(
    tmp_path: Path,
) -> None:
    from pydantic import TypeAdapter, ValidationError

    from offline_rag.api.gold_lab import (
        QuestionCheckAcceptRequest,
        QuestionCheckEditRequest,
        QuestionCheckRejectRequest,
        QuestionCheckRequest,
    )

    adapter = TypeAdapter(QuestionCheckRequest)
    assert isinstance(
        adapter.validate_python({"decision": "accept"}), QuestionCheckAcceptRequest
    )
    assert isinstance(
        adapter.validate_python({"decision": "reject"}), QuestionCheckRejectRequest
    )
    assert isinstance(
        adapter.validate_python(
            {
                "decision": "edit",
                "effective_query": "revised?",
                "effective_category": None,
                "effective_tags": ["t"],
            }
        ),
        QuestionCheckEditRequest,
    )
    with pytest.raises(ValidationError):
        adapter.validate_python({"decision": "accept", "effective_query": None})
    with pytest.raises(ValidationError):
        adapter.validate_python({"decision": "reject", "effective_tags": []})
    with pytest.raises(ValidationError):
        adapter.validate_python(
            {"decision": "edit", "effective_query": "x", "effective_tags": []}
        )

    with _ready_client(tmp_path) as (client, _ctx):
        schema = client.app.openapi()
        qc_path = "/v1/gold-lab/campaigns/{campaign_id}/tasks/{task_id}/question-check"
        body_schema = schema["paths"][qc_path]["post"]["requestBody"]["content"][
            "application/json"
        ]["schema"]
        # Discriminated union must surface as oneOf / discriminator, not a single
        # flat model with optional effective_* fields.
        dumped = json.dumps(body_schema)
        assert "oneOf" in dumped or "discriminator" in dumped or "$ref" in dumped
        # Resolve $ref if present and assert accept variant forbids effective_*.
        resolved = body_schema
        if "$ref" in body_schema:
            name = body_schema["$ref"].rsplit("/", 1)[-1]
            resolved = schema["components"]["schemas"][name]
        text = json.dumps(resolved) + json.dumps(schema.get("components", {}))
        assert "QuestionCheckAcceptRequest" in text
        assert "QuestionCheckEditRequest" in text
        assert "QuestionCheckRejectRequest" in text


def test_rfc3339_z_normalizes_non_utc_aware_datetime() -> None:
    from datetime import datetime, timedelta, timezone

    from offline_rag.app.gold_lab.views import rfc3339_z

    eastern = timezone(timedelta(hours=-4))
    value = datetime(2024, 6, 15, 12, 30, 0, tzinfo=eastern)
    assert rfc3339_z(value) == "2024-06-15T16:30:00Z"
    assert rfc3339_z(value).endswith("Z")
    assert "-04:00" not in rfc3339_z(value)


@pytest.mark.parametrize(
    ("historical", "last_grade"), [(False, 2), (True, 2), (True, 0)]
)
def test_saved_experiment_can_resume_and_score_its_completed_seal(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    historical: bool,
    last_grade: int,
) -> None:
    with _ready_client(tmp_path) as (client, ctx):
        settings = ctx["settings"]
        baseline = _baseline(
            corpus_id=ctx["corpus_id"], chunk_set_id=ctx["chunk_set_id"]
        )
        baseline.cases = baseline.cases[:1]
        baseline.cases[0].source_seed = None
        _write_baseline(settings, baseline)
        arms = [
            {
                "arm_id": arm,
                "method": method,
                "configuration_sha256": "a" * 64,
                "requested_depth": 1,
            }
            for arm, method in (("A", "dense"), ("B", "hybrid"))
        ]

        def query(case_id: str, text: str, left: str, right: str):
            return {
                "query_id": case_id,
                "review_group_id": "draft_reviewable",
                "family_id": "family_1",
                "literal_query": text,
                "query_sha256": hashlib.sha256(text.encode()).hexdigest(),
                "answerable": True,
                "information_need_sha256": hashlib.sha256(
                    b"fixture offline RAG definition"
                ).hexdigest(),
                "rankings": {
                    arm: {
                        "state": "completed",
                        "requested_depth": 1,
                        "chunk_ids": [chunk],
                    }
                    for arm, chunk in (("A", left), ("B", right))
                },
            }

        paths = settings.paths
        experiment = {
            "workspace_id": ctx["workspace_id"],
            "workspace_revision": 1,
            "snapshot_id": ctx["snapshot_id"],
            "corpus_id": ctx["corpus_id"],
            "chunk_set_id": ctx["chunk_set_id"],
            "dense_index_id": "denseindex_16fd",
            "lexical_index_id": "lexical_16fd",
            "document_ids": [DOC_ID],
            "arms": arms,
            "corpus_manifest_sha256": hashlib.sha256(
                (paths.manifests / f"{ctx['corpus_id']}.json").read_bytes()
            ).hexdigest(),
            "chunk_manifest_sha256": hashlib.sha256(
                (paths.chunk_manifests / f"{ctx['chunk_set_id']}.json").read_bytes()
            ).hexdigest(),
            "dense_manifest_sha256": hashlib.sha256(
                (paths.index_manifests / "denseindex_16fd.json").read_bytes()
            ).hexdigest(),
            "lexical_manifest_sha256": hashlib.sha256(
                (paths.lexical_index_manifests / "lexical_16fd.json").read_bytes()
            ).hexdigest(),
            "queries": [
                query("q1", "What is offline RAG?", CHUNK_B, CHUNK_A),
                query("q2", "what is offline rag?", CHUNK_B, CHUNK_B),
            ],
        }
        url = f"/v1/gold-lab/projects/{ctx['project_id']}/workspace-experiments"
        body = {
            "baseline_authoring_run_id": baseline.authoring_run_id,
            "experiment": experiment,
        }
        pid = ctx["project_id"]
        if historical:
            created = client.post(
                "/v1/gold-lab/historical-projects", json={"title": "Historical fixture"}
            )
            assert created.status_code == 201, created.text
            pid = created.json()["project_id"]
            for part in ("workspace_id", "workspace_revision", "snapshot_id"):
                del experiment[part]
            experiment["corpus_name"] = ctx.get("corpus_name", CORPUS_NAME)
            experiment["schema_version"] = "gold-lab-historical-experiment-v1"
            url = f"/v1/gold-lab/projects/{pid}/historical-experiments"
            body = {
                "baseline": baseline.model_dump(mode="json"),
                "experiment": experiment,
            }
        else:
            invalid = client.post(
                url,
                json={**body, "experiment": {**experiment, "workspace_revision": 9}},
            )
            assert invalid.status_code == 409
        assert client.post(url, json=body).status_code == 422
        draft = (
            HistoricalExperiment if historical else WorkspaceExperiment
        ).model_validate(experiment)
        if not historical:
            runtime_calls = []
            binding = SimpleNamespace(
                snapshot_id=draft.snapshot_id,
                corpus_id=draft.corpus_id,
                chunk_set_id=draft.chunk_set_id,
                dense_index_id=draft.dense_index_id,
                lexical_index_id=draft.lexical_index_id,
                embedding_config_hash="embedding",
                lexical_config_hash="lexical",
                fusion_config_hash="fusion",
                reranker_config_hash="reranker",
                context_config_hash="context",
                source_name_by_document_id=lambda: {DOC_ID: "fixture.pdf"},
            )

            def assemble(query, *, document_ids):
                runtime_calls.append((query, document_ids))
                return SimpleNamespace(
                    query=query,
                    dense_index_id=binding.dense_index_id,
                    lexical_index_id=binding.lexical_index_id,
                    context_config_hash="context",
                    assembled_text="Fixture context",
                    metadata={
                        "chunk_set_id": binding.chunk_set_id,
                        "corpus_id": binding.corpus_id,
                        "latency_ms": {"total": 12},
                        "reranked_candidate_scores": [
                            {"chunk_id": CHUNK_B, "score": 0.4}
                        ],
                    },
                )

            handle = SimpleNamespace(
                settings=settings, binding=binding, assemble_scoped_context=assemble
            )
            native = draft.model_dump()
            native["arms"][0].update(
                method="hybrid-rerank",
                configuration_sha256=native_arm_fingerprint(handle),
                requested_depth=settings.context.anchor_k,
            )
            for entry in native["queries"]:
                entry["rankings"]["A"] = {
                    "state": "missing",
                    "requested_depth": settings.context.anchor_k,
                }
            native_package = WorkspaceExperiment.model_validate(native)
            with pytest.raises(ValueError, match="binding or configuration"):
                execute_native_context_arms(
                    native_package.model_copy(update={"snapshot_id": "different"}),
                    {"A": handle},
                )
            assert runtime_calls == []
            executed = execute_native_context_arms(native_package, {"A": handle})
            assert runtime_calls == [
                (entry.literal_query, frozenset({DOC_ID})) for entry in draft.queries
            ]
            assert executed.queries[0].rankings["A"].scores == (0.4,)
            assert executed.queries[0].rankings["A"].packed_context_sha256 == (
                hashlib.sha256(b"Fixture context").hexdigest()
            )
            execute_native_context_arms(executed, {"A": handle})
            assert len(runtime_calls) == 2

            def fail(query, *, document_ids):
                if query == draft.queries[1].literal_query:
                    raise HybridRerankContextError("fixture retrieval failure")
                upstream = SimpleNamespace(
                    query=query,
                    dense_index_id=binding.dense_index_id,
                    lexical_index_id=binding.lexical_index_id,
                    metadata={
                        "corpus_id": binding.corpus_id,
                        "chunk_set_id": binding.chunk_set_id,
                    },
                    candidates=[SimpleNamespace(chunk_id=CHUNK_B, score=0.4)],
                )
                raise ContextExpansionFailed(upstream, 7)

            handle.assemble_scoped_context = fail
            failed = execute_native_context_arms(native_package, {"A": handle})
            packed_failure, retrieval_failure = (
                q.rankings["A"] for q in failed.queries
            )
            assert packed_failure.state == "completed"
            assert packed_failure.assembly_state == "failed"
            assert packed_failure.chunk_ids == (CHUNK_B,)
            assert packed_failure.component_ms == {"hybrid_rerank": 7}
            assert retrieval_failure.state == "failed"
            assert retrieval_failure.assembly_state == "missing"

        if not historical:
            authority_record = {
                "query": draft.queries[0].literal_query,
                "chunk_set_id": draft.chunk_set_id,
                "arms": {},
                "failures": {"A": "fixture search failure"},
            }
            raw_record = json.dumps(authority_record).encode()
            record_digest = hashlib.sha256(raw_record).hexdigest()
            execution_root = paths.gold_lab / "execution-authority"
            execution_root.mkdir()
            (execution_root / f"{record_digest}.json").write_bytes(raw_record)
            audit = draft.model_dump()
            audit_query = audit["queries"][0]
            audit_query["source_record_sha256"] = record_digest
            audit_query["rankings"] = {
                "A": {"state": "failed", "requested_depth": 1},
                "B": {"state": "missing", "requested_depth": 1},
            }
            WorkspaceExperiment.model_validate(audit).verify_saved_records(settings)
            audit_query["rankings"]["A"]["state"] = "missing"
            with pytest.raises(ValueError, match="status mismatch"):
                WorkspaceExperiment.model_validate(audit).verify_saved_records(settings)

        receipt = {
            "schema_version": "gold-lab-equivalence-v1",
            "reviewer": "Fixture expert",
            "decision_id": "fixture-review-1",
            "scope_sha256": draft.scope_digest(),
            "review_group_id": "draft_reviewable",
            "information_need_sha256": draft.queries[0].information_need_sha256,
            "query_sha256_by_id": {q.query_id: q.query_sha256 for q in draft.queries},
        }
        authority = paths.gold_lab / "equivalence-authority"
        authority.mkdir()
        raw = json.dumps(receipt).encode()
        receipt_id = hashlib.sha256(raw).hexdigest()
        for q in experiment["queries"]:
            q["equivalence_receipt_sha256"] = receipt_id
        if historical:

            def receipt_file(directory, raw, suffix):
                digest = hashlib.sha256(raw).hexdigest()
                root = paths.gold_lab / directory
                root.mkdir(exist_ok=True)
                (root / f"{digest}.{suffix}").write_bytes(raw)
                return digest

            def span(value):
                return {
                    "start": 0,
                    "end": len(value),
                    "sha256": hashlib.sha256(value).hexdigest(),
                }

            alpha = b"alpha candidate text for gold lab"
            beta = b"beta candidate text for gold lab"
            for query in experiment["queries"]:
                query["requirement_ids"] = ["R1", "R2"]
                for arm, value in (("A", beta), ("B", alpha)):
                    query["rankings"][arm].update(
                        assembly_state="completed",
                        packed_context_sha256=receipt_file(
                            "packed-authority", value, "txt"
                        ),
                    )
                evidence = {
                    "schema_version": "gold-lab-requirement-evidence-v1",
                    "query_id": query["query_id"],
                    "query_sha256": query["query_sha256"],
                    "information_need_sha256": query["information_need_sha256"],
                    "scope_sha256": draft.scope_digest(),
                    "reviewer": "Fixture requirements reviewer",
                    "decision_id": "fixture requirement review",
                    "spans": [
                        {
                            "requirement_id": "R1",
                            "child_id": CHUNK_A,
                            "document_id": DOC_ID,
                            "source": span(alpha),
                        }
                    ],
                    "arms": {
                        "A": {
                            "clipping_uncertain": query["query_id"] == "q2",
                            "reviewed_units": [
                                {
                                    "requirement_id": "R2",
                                    "child_id": CHUNK_B,
                                    "document_id": DOC_ID,
                                    "source": span(beta),
                                    "packed": span(beta),
                                    "reviewer": "Fixture unit reviewer",
                                    "decision_id": "fixture unit review",
                                }
                            ],
                        },
                        "B": {
                            "clipping_uncertain": False,
                            "occurrences": [{"support_index": 0, "span": span(alpha)}],
                        },
                    },
                }
                if query["query_id"] == "q2":
                    combined = alpha + b"\n" + beta
                    query["rankings"]["B"]["packed_context_sha256"] = receipt_file(
                        "packed-authority", combined, "txt"
                    )
                    unit = evidence["arms"]["A"]["reviewed_units"][0]
                    evidence["arms"]["B"]["reviewed_units"] = [
                        {
                            **unit,
                            "packed": {
                                **span(beta),
                                "start": len(alpha) + 1,
                                "end": len(combined),
                            },
                        }
                    ]
                query["requirement_evidence_sha256"] = receipt_file(
                    "requirement-authority", json.dumps(evidence).encode(), "json"
                )
        assert (
            client.post(url, json=body).status_code == 422
        )  # client named an unprovisioned receipt
        (authority / f"{receipt_id}.json").write_bytes(raw)
        experiment["queries"][1]["information_need_sha256"] = "b" * 64
        assert client.post(url, json=body).status_code == 422
        experiment["queries"][1]["information_need_sha256"] = draft.queries[
            0
        ].information_need_sha256

        service = ctx["runtime"].gold_lab.campaigns
        original_create = service.create_campaign
        manifest_path = paths.index_manifests / "denseindex_16fd.json"
        original = manifest_path.read_bytes()

        def create_during_drift(**kwargs):
            return original_create(
                **kwargs,
                after_stage=lambda: manifest_path.write_bytes(original + b"\n"),
            )

        with monkeypatch.context() as patch:
            patch.setattr(service, "create_campaign", create_during_drift)
            assert client.post(url, json=body).status_code == 422
        manifest_path.write_bytes(original)
        assert (
            client.get(f"/v1/gold-lab/projects/{pid}/campaigns").json()["campaigns"]
            == []
        )
        admission = client.post(url, json=body)
        assert admission.status_code == 201, admission.text
        cid = admission.json()["campaign_id"]
        if historical:
            assert admission.json()["workspace_id"] is None
            assert admission.json()["snapshot_id"] is None
        assert client.post(url, json=body).json()["campaign_id"] == cid
        endpoint = f"/v1/gold-lab/campaigns/{cid}"
        assert client.post(f"{endpoint}/export").status_code == 409
        task, *_ = client.get(f"{endpoint}/tasks").json()["tasks"]
        decision = client.post(
            f"{endpoint}/tasks/{task['task_id']}/question-check",
            headers={"Idempotency-Key": "accept"},
            json={"decision": "accept"},
        )
        assert decision.status_code == 200, decision.text
        tasks = {
            task["candidate_chunk_id"]: task["task_id"]
            for task in client.get(f"{endpoint}/tasks").json()["tasks"]
            if task["task_kind"] == "absolute_relevance"
        }
        zero = client.post(
            f"{endpoint}/tasks/{tasks[CHUNK_B]}/relevance",
            json={"relevance": 0},
            headers={"Idempotency-Key": "grade-zero"},
        )
        assert zero.status_code == 200, zero.text
        partial = client.post(
            f"{endpoint}/scientific-seals", json={"expected_watermark": 2}
        )
        assert partial.status_code == 201, partial.text
        seal_id = partial.json()["seal_id"]
        assert not partial.json()["completed"]
        assert partial.json()["dataset_id"] is None
        seal_dir = settings.paths.gold_lab / "campaigns" / cid / "scientific-seals"
        companion = json.loads((seal_dir / seal_id / "companion.json").read_text())
        assert set(companion["group_children"]["draft_reviewable"]) == {
            CHUNK_A,
            CHUNK_B,
        }
        assert [
            (item["child_id"], item["grade"])
            for item in companion["grades"]["draft_reviewable"]
        ] == [(CHUNK_B, 0)]
        assert (
            client.get(
                f"{endpoint}/scientific-seals/{seal_id}/results?baseline_arm=A&candidate_arm=B"
            ).status_code
            == 409
        )

    qdrant = _FakeQdrant()
    qdrant.counts["col_16fd"] = 2
    runtime = _runtime(settings, qdrant=qdrant)
    with TestClient(create_app(runtime=runtime)) as resumed:
        task_rows = resumed.get(f"{endpoint}/tasks").json()["tasks"]
        assert (
            next(t for t in task_rows if t["task_id"] == tasks[CHUNK_A])["state"]
            == "pending"
        )
        assert (
            next(t for t in task_rows if t["task_id"] == tasks[CHUNK_B])["state"]
            == "completed"
        )
        grade = resumed.post(
            f"{endpoint}/tasks/{tasks[CHUNK_A]}/relevance",
            json={"relevance": last_grade},
            headers={"Idempotency-Key": "final-grade"},
        )
        assert grade.status_code == 200, grade.text
        assert resumed.post(f"{endpoint}/close").status_code == 200
        sealed = resumed.post(
            f"{endpoint}/scientific-seals", json={"expected_watermark": 3}
        )
        assert sealed.status_code == 201, sealed.text
        completed = sealed.json()
        assert completed["completed"]
        assert bool(completed["dataset_id"]) == bool(last_grade)
        result = resumed.get(
            f"{endpoint}/scientific-seals/{completed['seal_id']}/results?baseline_arm=A&candidate_arm=B"
        )
        assert result.status_code == 200, result.text
        successful = result.json()["ndcg_at_1"]["successful"]
        if not last_grade:
            assert successful["count"] == 0
            assert successful["delta"] is None
            assert result.json()["ndcg_at_1"]["metric_ineligible_pairs"] == 2
            assert not (seal_dir / completed["seal_id"] / "dataset").exists()
            return
        assert successful == {
            "baseline_mean": 0,
            "candidate_mean": 0.5,
            "delta": 0.5,
            "count": 2,
        }

        if historical:
            first, second = result.json()["queries"]
            left = first["arms"]["A"]["requirements"]
            right = first["arms"]["B"]["requirements"]
            assert left[0]["packed_support"] == "omitted_known_support"
            assert left[1]["packed_support"] == "supported"
            assert (
                right[0]["retrieved_support"]
                == right[0]["packed_support"]
                == "supported"
            )
            assert right[1]["packed_support"] == "unknown"
            assert not first["arms"]["B"]["all_requirements_packed"]
            assert second["arms"]["B"]["all_requirements_packed"]
            assert not second["arms"]["B"]["all_requirements_retrieved"]
            assert right[0]["packed_matches"][0]["child_id"] == CHUNK_A
            assert left[1]["packed_matches"][0]["authority"] == "separate_unit_review"
            assert second["arms"]["A"]["requirements"][0]["packed_support"] == "unknown"
            packed_file = (
                paths.gold_lab
                / "packed-authority"
                / f"{hashlib.sha256(alpha).hexdigest()}.txt"
            )
            packed_file.write_bytes(alpha + b"!")
            assert resumed.get(str(result.request.url)).status_code != 200
            packed_file.write_bytes(alpha)
            assert resumed.get(str(result.request.url)).json() == result.json()
        assert "ndcg@5" not in result.json()["metrics"]
        assert result.json()["family_effect"]["successful"]["delta"] == 0.5
        disposition_url = (
            f"{endpoint}/scientific-seals/{completed['seal_id']}/dispositions"
        )
        disposition = {
            "baseline_arm": "A",
            "candidate_arm": "B",
            "result_id": result.json()["result_id"],
            "reviewer": "Fixture scientist",
            "recommendation": "inconclusive",
            "rationale": "Two synthetic queries",
            "compatibility_and_rollback": "Keep the existing policy",
        }
        assert (
            resumed.post(
                disposition_url,
                json={**disposition, "result_id": "goldresult_" + "0" * 64},
            ).status_code
            == 409
        )
        recorded = resumed.post(disposition_url, json=disposition)
        assert recorded.status_code == 201, recorded.text
        assert resumed.post(disposition_url, json=disposition).json() == recorded.json()

        result_file = (
            seal_dir.parent
            / "scientific-results"
            / f"{result.json()['result_id']}.json"
        )
        assert json.loads(result_file.read_bytes()) == result.json()
        stored = result_file.read_bytes()
        result_file.write_bytes(stored + b" ")
        assert resumed.get(str(result.request.url)).status_code != 200
        result_file.write_bytes(stored)

        positive_file = seal_dir / completed["seal_id"] / "dataset" / "cases.jsonl"
        content = positive_file.read_bytes()
        positive_file.unlink()
        result_url = f"{endpoint}/scientific-seals/{completed['seal_id']}/results?baseline_arm=A&candidate_arm=B"
        assert resumed.get(result_url).status_code != 200
        positive_file.write_bytes(content + b"\n")
        assert resumed.get(result_url).status_code != 200
        positive_file.write_bytes(content)
        assert resumed.get(result_url).status_code == 200

        # The ranking adapter cannot consume a redirected or changed dependency.
        idx = settings.paths.index_manifests / "denseindex_16fd.json"
        idx.write_bytes(idx.read_bytes() + b"\n")
        denied = resumed.get(
            f"{endpoint}/scientific-seals/{completed['seal_id']}/results?baseline_arm=A&candidate_arm=B"
        )
        assert denied.status_code != 200
        assert "ndcg_at_1" not in denied.json()


def test_evidence_sweep_allows_exact_production_pair_and_blinds_tasks(
    tmp_path: Path,
) -> None:
    with _ready_client(tmp_path) as (client, ctx):
        campaign = client.post(
            f"/v1/gold-lab/projects/{ctx['project_id']}/campaigns",
            json={
                "baseline_authoring_run_id": ctx["authoring_run_id"],
                "selection_policy_id": "default",
            },
        )
        assert campaign.status_code == 201
        cid = campaign.json()["campaign_id"]
        url = f"/v1/gold-lab/campaigns/{cid}/tasks"
        qc = next(
            row
            for row in client.get(url).json()["tasks"]
            if row["task_kind"] == "question_check"
        )
        assert (
            client.post(
                f"{url}/{qc['task_id']}/question-check",
                json={"decision": "accept"},
                headers={"Idempotency-Key": "fixture-question"},
            ).status_code
            == 200
        )
        candidates = [
            row
            for row in client.get(url).json()["tasks"]
            if row["task_kind"] == "absolute_relevance"
        ]
        path = f"{url}/{candidates[0]['task_id']}"
        detail = client.get(path)
        assert detail.status_code == 200
        for forbidden in (
            '"rank"',
            '"score"',
            '"retriever"',
            '"retrieval_hits"',
            '"arm_id"',
        ):
            assert forbidden not in detail.text
        body = {
            "relevance": 0,
            "game_id": "goldgame_evidence_sweep_v1",
            "presentation_id": "goldpres_evidence_sweep_spatial_grid_5_v1",
        }
        for invalid in (
            {**body, "presentation_id": "goldpres_evidence_sweep_linear_list_5_v1"},
            {
                **body,
                "game_id": "goldgame_chunk_duel_v1",
                "presentation_id": "goldpres_chunk_duel_side_by_side_v1",
            },
        ):
            denied = client.post(
                f"{path}/relevance",
                json=invalid,
                headers={"Idempotency-Key": "invalid-presentation"},
            )
            assert denied.status_code == 409
            assert denied.json()["details"]["reason"] == "presentation_unapproved"
        headers = {"Idempotency-Key": "fixture-sweep"}
        saved = client.post(f"{path}/relevance", json=body, headers=headers)
        replay = client.post(f"{path}/relevance", json=body, headers=headers)
        assert saved.status_code == replay.status_code == 200
        assert replay.json()["replayed"]
        ledger = ctx["runtime"].gold_lab.mutations.ledger.list_records(cid)
        grades = [
            row for row in ledger if row.record_type.value == "absolute_relevance"
        ]
        assert len(grades) == 1
        assert grades[0].payload["relevance"] == 0
        assert grades[0].presentation_id == body["presentation_id"]


def _admit_review_run_fixture(client, ctx):
    settings = ctx["settings"]
    paths = settings.paths
    baseline = _baseline(corpus_id=ctx["corpus_id"], chunk_set_id=ctx["chunk_set_id"])
    templates = baseline.cases[0].candidates
    groups = ("left", "overlap", "right")
    baseline.cases = [
        SilverCase(
            draft_case_id=group,
            proposed_query=f"Question about {group}?",
            candidates=templates,
        )
        for group in groups
    ]

    def digest(path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest()

    experiment = {
        "schema_version": "gold-lab-historical-experiment-v1",
        "corpus_name": CORPUS_NAME,
        "corpus_id": ctx["corpus_id"],
        "chunk_set_id": ctx["chunk_set_id"],
        "dense_index_id": "denseindex_16fd",
        "lexical_index_id": "lexical_16fd",
        "document_ids": [DOC_ID],
        "corpus_manifest_sha256": digest(paths.manifests / f"{ctx['corpus_id']}.json"),
        "chunk_manifest_sha256": digest(
            paths.chunk_manifests / f"{ctx['chunk_set_id']}.json"
        ),
        "dense_manifest_sha256": digest(paths.index_manifests / "denseindex_16fd.json"),
        "lexical_manifest_sha256": digest(
            paths.lexical_index_manifests / "lexical_16fd.json"
        ),
        "arms": [
            {
                "arm_id": arm,
                "method": method,
                "configuration_sha256": "a" * 64,
                "requested_depth": 1,
            }
            for arm, method in (("A", "dense"), ("B", "hybrid"))
        ],
        "queries": [
            {
                "query_id": group,
                "review_group_id": group,
                "family_id": group,
                "literal_query": f"Question about {group}?",
                "query_sha256": hashlib.sha256(
                    f"Question about {group}?".encode()
                ).hexdigest(),
                "information_need_sha256": "c" * 64,
                "answerable": group != "right",
                "rankings": {
                    arm: {
                        "state": "completed",
                        "requested_depth": 1,
                        "chunk_ids": [child],
                    }
                    for arm, child in (("A", CHUNK_A), ("B", CHUNK_B))
                },
            }
            for group in groups
        ],
    }
    project = client.post(
        "/v1/gold-lab/historical-projects",
        json={"title": "Review fidelity fixture"},
    )
    assert project.status_code == 201
    url = f"/v1/gold-lab/projects/{project.json()['project_id']}/historical-experiments"
    request = {
        "baseline": baseline.model_dump(mode="json"),
        "experiment": experiment,
    }
    response = client.post(url, json=request)
    assert response.status_code == 201, response.text
    study_id = response.json()["campaign_id"]
    assert client.post(url, json=request).json()["campaign_id"] == study_id

    return study_id


def test_review_run_progress_follows_effective_question_decisions(tmp_path: Path):
    with _ready_client(tmp_path) as (client, ctx):
        study_id = _admit_review_run_fixture(client, ctx)
        runs = f"/v1/gold-lab/campaigns/{study_id}/review-runs"
        created = client.post(
            runs,
            json={
                "reviewer_id": "alice",
                "reviewer_label": "Alice",
                "run_label": "Rehearsal",
                "group_ids": ["overlap"],
            },
            headers={"Idempotency-Key": "progress-run"},
        )
        assert created.status_code == 201, created.text
        run = f"/v1/gold-lab/campaigns/{created.json()['campaign_id']}"
        tasks = client.get(run + "/tasks").json()["tasks"]
        question = next(t for t in tasks if t["task_kind"] == "question_check")
        passage = next(t for t in tasks if t["task_kind"] == "absolute_relevance")

        def assert_progress(reviewed, remaining, judged, ready, blocked, excluded):
            progress = client.get(runs).json()["runs"][0]
            assert progress["progress"] == {
                "questions_reviewed": reviewed,
                "questions_remaining": remaining,
                "evidence_judged": judged,
                "evidence_ready": ready,
                "evidence_blocked": blocked,
            }
            assert progress["excluded_candidates"] == excluded

        def decide(decision, key):
            response = client.post(
                f"{run}/tasks/{question['task_id']}/question-check",
                json={"decision": decision},
                headers={"Idempotency-Key": key},
            )
            assert response.status_code == 200, response.text

        assert_progress(0, 1, 0, 0, 2, 0)
        decide("accept", "accept-first")
        assert_progress(1, 0, 0, 2, 0, 0)
        response = client.post(
            f"{run}/tasks/{passage['task_id']}/relevance",
            json={"relevance": 0},
            headers={"Idempotency-Key": "explicit-zero"},
        )
        assert response.status_code == 200, response.text
        assert_progress(1, 0, 1, 1, 0, 0)
        decide("reject", "reject-correction")
        assert_progress(1, 0, 0, 0, 0, 2)
        decide("accept", "accept-correction")
        assert_progress(1, 0, 1, 1, 0, 0)


def test_independent_review_runs_and_scientific_custody(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _ready_client(tmp_path) as (client, ctx):
        settings = ctx["settings"]
        paths = settings.paths
        study_id = _admit_review_run_fixture(client, ctx)
        study = f"/v1/gold-lab/campaigns/{study_id}"

        def create(reviewer, scope, key):
            body = {
                "reviewer_id": reviewer,
                "reviewer_label": reviewer.title(),
                "run_label": f"Run {reviewer}",
                "group_ids": scope,
            }
            created = client.post(
                study + "/review-runs", json=body, headers={"Idempotency-Key": key}
            )
            assert created.status_code == 201, created.text
            return created.json()["campaign_id"], body

        left, left_body = create("alice", ["left", "overlap"], "left")
        right, _ = create("bob", ["overlap", "right"], "right")
        rehearsal, rehearsal_body = create("alice", ["left"], "rehearsal")
        assert len({left, right, rehearsal}) == 3
        assert (
            client.post(
                study + "/review-runs",
                json=left_body,
                headers={"Idempotency-Key": "left"},
            ).json()["campaign_id"]
            == left
        )
        assert not (paths.gold_lab / "campaigns" / left / "experiment.json").exists()

        def review(http, run, grades, *, correct=False):
            endpoint = f"/v1/gold-lab/campaigns/{run}"
            tasks = http.get(endpoint + "/tasks").json()["tasks"]
            assert set(grades) == {task["case_id"] for task in tasks}
            for task in tasks:
                if task["task_kind"] != "question_check":
                    continue
                path = f"{endpoint}/tasks/{task['task_id']}"
                view = http.get(path).json()
                assert view["presentation"]["frozen"]
                assert view["presentation"]["source"] is None
                assert (
                    http.post(
                        path + "/question-check",
                        json={"decision": "accept"},
                        headers={"Idempotency-Key": task["task_id"]},
                    ).status_code
                    == 200
                )
            for task in tasks:
                if task["task_kind"] == "question_check":
                    continue
                path = f"{endpoint}/tasks/{task['task_id']}/relevance"
                grade = grades[task["case_id"]][task["candidate_chunk_id"] == CHUNK_B]
                first = (
                    2
                    if correct and task["case_id"] == "overlap" and grade == 0
                    else grade
                )
                assert (
                    http.post(
                        path,
                        json={"relevance": first},
                        headers={"Idempotency-Key": task["task_id"]},
                    ).status_code
                    == 200
                )
                if first != grade:
                    assert (
                        http.post(
                            path,
                            json={"relevance": grade},
                            headers={"Idempotency-Key": "correction"},
                        ).status_code
                        == 200
                    )

        review(client, left, {"left": (2, 0), "overlap": (0, 2)}, correct=True)
        pending = client.post(f"/v1/gold-lab/campaigns/{rehearsal}/close")
        assert pending.status_code == 409
        rehearse_path = f"/v1/gold-lab/campaigns/{rehearsal}/review-run"
        assert client.delete(rehearse_path).status_code == 200
        assert (
            client.post(
                study + "/review-runs",
                json=rehearsal_body,
                headers={"Idempotency-Key": "rehearsal"},
            ).status_code
            == 409
        )
        adjudicator, _ = create("adjudicator", ["overlap"], "adjudication")
        review(client, adjudicator, {"overlap": (0, 2)})

    qdrant = _FakeQdrant()
    with TestClient(create_app(runtime=_runtime(settings, qdrant=qdrant))) as resumed:
        review(resumed, right, {"overlap": (1, 2), "right": (2, 0)})

        def complete(run):
            endpoint = f"/v1/gold-lab/campaigns/{run}"
            assert resumed.post(endpoint + "/close").status_code == 200
            ready = resumed.get(endpoint + "/scientific-seals").json()
            result = resumed.post(
                endpoint + "/scientific-seals",
                json={"expected_watermark": ready["ledger_watermark"]},
            )
            assert result.status_code == 201, result.text
            assert result.json()["completed"]
            return {"run_id": run, "seal_id": result.json()["seal_id"]}

        a = complete(left)
        seals = resumed.app.state.runtime.gold_lab.experiment_seals
        original_publish = seals.publish_projection
        publishing = Event()
        proceed = Event()
        deleting = Event()

        def delayed_publish(campaign, *args, **kwargs):
            if campaign.campaign_id == right:
                publishing.set()
                assert proceed.wait(5)
            return original_publish(campaign, *args, **kwargs)

        def delete_right():
            deleting.set()
            return resumed.delete(f"/v1/gold-lab/campaigns/{right}/review-run")

        with monkeypatch.context() as patch, ThreadPoolExecutor(max_workers=2) as pool:
            patch.setattr(seals, "publish_projection", delayed_publish)
            registering = pool.submit(complete, right)
            try:
                assert publishing.wait(5)
                deleting_run = pool.submit(delete_right)
                assert deleting.wait(5)
            finally:
                proceed.set()
            b = registering.result(timeout=10)
            assert deleting_run.result(timeout=10).status_code == 409
        decisions = complete(adjudicator)
        runs = {"runs": [a, b]}
        analysis = resumed.post(
            study + "/review-analysis", json=runs | {"operation": "agreement"}
        )
        assert analysis.status_code == 200, analysis.text
        assert analysis.json()["jointly_judged"] == 2
        assert analysis.json()["assigned_overlap_groups"] == ["overlap"]
        assert analysis.json()["grade_matrix"] == [[0, 1, 0], [0, 0, 0], [0, 0, 1]]
        assert analysis.json()["agreement"] == 0.5
        calibration = runs | {"operation": "calibration"}
        assert (
            resumed.post(study + "/review-analysis", json=calibration).status_code
            == 409
        )
        assert (
            resumed.post(
                study + "/review-reference",
                json=b | {"approved_by": "Fixture operator"},
            ).status_code
            == 200
        )
        assert (
            resumed.post(study + "/review-analysis", json=calibration).json()[
                "agreement"
            ]
            == 0.5
        )

        left_endpoint = f"/v1/gold-lab/campaigns/{left}"
        result_url = f"{left_endpoint}/scientific-seals/{a['seal_id']}/results?baseline_arm=A&candidate_arm=B"
        individual = resumed.get(result_url)
        assert individual.status_code == 200, individual.text
        assert individual.json()["population"]["queries"] == 2
        assert individual.json()["ndcg_at_1"]["successful"]["delta"] == 0
        consensus = runs | {"operation": "consensus"}
        assert resumed.post(study + "/review-analysis", json=consensus).json()[
            "unresolved_groups"
        ] == ["overlap"]
        registered = resumed.post(
            study + "/review-analysis", json=consensus | {"adjudicator": decisions}
        )
        assert registered.status_code == 200, registered.text
        seal = registered.json()["seal_id"]
        result = resumed.get(
            f"{left_endpoint}/scientific-seals/{seal}/results?baseline_arm=A&candidate_arm=B"
        )
        assert result.status_code == 200, result.text
        assert result.json()["population"]["queries"] == 3
        assert result.json()["population"]["unsupported"] == 1
        assert resumed.delete(left_endpoint + "/review-run").status_code == 409
        assert resumed.post(left_endpoint + "/review-run/archive").status_code == 200
        assert (
            resumed.get(result_url).json()["result_id"]
            == individual.json()["result_id"]
        )
        companion = (
            paths.gold_lab
            / "campaigns"
            / left
            / "scientific-seals"
            / seal
            / "companion.json"
        )
        lineage = json.loads(companion.read_text())["review_sources"]
        assert [entry["run_id"] for entry in lineage["runs"]] == [left, right]
        assert lineage["adjudicator"]["run_id"] == adjudicator
        assert lineage["resolved_groups"] == ["overlap"]
        assert not list((paths.gold_lab / "campaigns" / study_id / "ledger").iterdir())
        repeat = resumed.post(
            study + "/review-runs",
            json=left_body | {"group_ids": ["overlap"], "run_label": "Alice repeat"},
            headers={"Idempotency-Key": "repeat"},
        )
        assert repeat.status_code == 201
        repeat_id = repeat.json()["campaign_id"]
        repeat_endpoint = f"/v1/gold-lab/campaigns/{repeat_id}"
        task = next(
            t
            for t in resumed.get(repeat_endpoint + "/tasks").json()["tasks"]
            if t["task_kind"] == "question_check"
        )
        assert (
            resumed.post(
                f"{repeat_endpoint}/tasks/{task['task_id']}/question-check",
                json={"decision": "reject"},
                headers={"Idempotency-Key": "exclude-overlap"},
            ).status_code
            == 200
        )
        repeated = complete(repeat_id)
        paired = {"runs": [a, repeated]}
        result = resumed.post(
            study + "/review-analysis", json=paired | {"operation": "agreement"}
        )
        assert result.status_code == 200
        assert result.json()["kind"] == "intra_reviewer"
        assert result.json()["jointly_judged"] == 0
        assert result.json()["known_overlap_candidates"] == 2
        assert result.json()["excluded_candidates_in_overlap"] == [0, 2]
        assert result.json()["unjudged_in_overlap"] == [0, 0]
        assert result.json()["question_check_disagreements"] == ["overlap"]
        assert (
            result.json()["weighted_kappa"]["undefined_reason"] == "no_joint_judgments"
        )
        assert analysis.json()["weighted_kappa"] == {
            "value": 0.5,
            "weighting": "linear",
            "undefined_reason": None,
        }
        renamed = resumed.patch(
            "/v1/gold-lab/reviewers/alice", json={"label": "Alice updated"}
        )
        assert renamed.status_code == 200
        assert resumed.get(left_endpoint).json()["reviewer_label"] == "Alice updated"
        new = resumed.post(
            "/v1/gold-lab/reviewers", json={"label": "Independent expert"}
        )
        assert new.status_code == 201
        author = new.json()["reviewer_id"]
        assert author.startswith("reviewer_")
        assert (
            resumed.post(
                study + "/review-analysis",
                json=paired
                | {
                    "operation": "consensus",
                    "adjudicator": decisions,
                },
            ).status_code
            == 409
        )

        def exclusion_run(reviewer_id, key):
            created = resumed.post(
                study + "/review-runs",
                json=left_body
                | {
                    "group_ids": ["overlap"],
                    "reviewer_id": reviewer_id,
                    "reviewer_label": key,
                    "run_label": key,
                },
                headers={"Idempotency-Key": key},
            )
            assert created.status_code == 201, created.text
            cid = created.json()["campaign_id"]
            endpoint = f"/v1/gold-lab/campaigns/{cid}"
            task = next(
                t
                for t in resumed.get(endpoint + "/tasks").json()["tasks"]
                if t["task_kind"] == "question_check"
            )
            assert (
                resumed.post(
                    f"{endpoint}/tasks/{task['task_id']}/question-check",
                    json={"decision": "reject"},
                    headers={"Idempotency-Key": key},
                ).status_code
                == 200
            )
            return complete(cid)

        independent = exclusion_run(author, "independent")
        exclusion = exclusion_run("adjudicator", "exclude")
        paired = {"runs": [a, independent], "operation": "consensus"}
        for adjudication_ref, excluded in ((decisions, []), (exclusion, ["overlap"])):
            resolved = resumed.post(
                study + "/review-analysis",
                json=paired | {"adjudicator": adjudication_ref},
            )
            assert resolved.status_code == 200, resolved.text
            frozen = json.loads(
                (
                    companion.parent.parent
                    / resolved.json()["seal_id"]
                    / "companion.json"
                ).read_text()
            )
            assert frozen["excluded_groups"] == excluded
            assert (
                frozen["review_sources"]["resolution_items"]["overlap"][
                    "question_check"
                ]
                == "adjudicator"
            )
            assert (
                frozen["review_sources"]["adjudicator"]["seal_id"]
                == adjudication_ref["seal_id"]
            )
        discovered = resumed.get("/v1/gold-lab/studies").json()["studies"]
        assert any(
            item["study_id"] == study_id and item["workspace_id"] is None
            for item in discovered
        )
        saved = resumed.get(study + "/review-analysis")
        assert saved.status_code == 200, saved.text
        assert any(
            item["analysis_id"] == analysis.json()["analysis_id"]
            for item in saved.json()["analyses"]
        )


def test_linear_weighted_kappa_is_undefined_for_constant_grades() -> None:
    from offline_rag.app.gold_lab.review_runs import linear_weighted_kappa

    count = [[0, 0, 0], [0, 2, 0], [0, 0, 0]]
    assert linear_weighted_kappa(count) == {
        "value": None,
        "weighting": "linear",
        "undefined_reason": "zero_expected_disagreement",
    }

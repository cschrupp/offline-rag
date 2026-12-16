from __future__ import annotations

from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from offline_rag.api import workspaces


def test_source_inspection_route_uses_application_publication_registry(
    monkeypatch,
) -> None:
    publication = object()
    runtime = SimpleNamespace(
        settings=object(),
        publication=publication,
        require_ready=lambda: None,
    )
    captured: dict[str, object] = {}

    def fake_load_source_inspection(settings, **kwargs):
        captured["settings"] = settings
        captured.update(kwargs)
        return SimpleNamespace(
            model_dump=lambda *, mode: {
                "schema_version": "source-native-inspection-v1",
                "mode": mode,
            }
        )

    monkeypatch.setattr(workspaces, "_runtime", lambda _request: runtime)
    monkeypatch.setattr(
        workspaces, "load_source_inspection", fake_load_source_inspection
    )
    app = FastAPI()
    app.include_router(workspaces.router)

    response = TestClient(app).get(
        "/v1/workspaces/ws_1/sources/src_1/inspection?snapshot_id=snap_1"
    )

    assert response.status_code == 200
    assert response.json() == {
        "schema_version": "source-native-inspection-v1",
        "mode": "json",
    }
    assert captured == {
        "settings": runtime.settings,
        "publication": publication,
        "workspace_id": "ws_1",
        "source_id": "src_1",
        "expected_snapshot_id": "snap_1",
    }

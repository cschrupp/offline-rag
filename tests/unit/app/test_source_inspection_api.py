from __future__ import annotations

import hashlib
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient

from offline_rag.api import workspaces
from offline_rag.domain.blocks import ContentBlock, ContentType, ParsedDocument
from offline_rag.domain.documents import Document
from offline_rag.ingestion.semantic_profile_discovery import source_identity_for_parsed
from offline_rag.ingestion.source_native_navigation import (
    NavigationSourceBindingV1,
    build_source_native_navigation_projection,
)
from offline_rag.ingestion.source_native_terminology import (
    build_source_native_inspection_v3,
    build_source_native_terminology_projection,
)


def _inspection_fixture():
    source_bytes = b"api inspection fixture"
    source_sha256 = hashlib.sha256(source_bytes).hexdigest()
    parsed = ParsedDocument(
        document=Document(
            document_id="doc_" + "a" * 64,
            source_uri="fixture://api-inspection.pdf",
            title="API inspection fixture",
            content_hash=source_sha256,
            ingested_at="2026-12-17T00:00:00Z",
            parser_version="fixture-1",
        ),
        blocks=[
            ContentBlock(
                id="heading_1",
                document_id="doc_" + "a" * 64,
                order=0,
                content_type=ContentType.HEADING,
                text="1 Scope",
                page_number=1,
                section_path=["1 Scope"],
            )
        ],
        parser_name="fixture-parser",
        parser_version="1.0",
        parsed_artifact_id="parsed_" + "b" * 64,
        parse_config_hash="cfg_" + "c" * 64,
    )
    binding = NavigationSourceBindingV1(
        workspace_id="ws_1",
        workspace_revision=1,
        snapshot_id="snap_1",
        source_id="src_1",
        source_version=1,
        source=source_identity_for_parsed(
            parsed,
            parsed_sha256=hashlib.sha256(parsed.model_dump_json().encode()).hexdigest(),
        ),
        native_structure_sidecar_id=None,
        native_structure_sidecar_sha256=None,
    )
    navigation = build_source_native_navigation_projection(
        source_binding=binding,
        parsed=parsed,
        page_count=1,
        outline_entries=(),
    )
    terminology = build_source_native_terminology_projection(
        source_binding=binding,
        parsed=parsed,
        native_analysis=None,
        navigation=navigation,
        native_structure_status="unavailable",
    )
    return build_source_native_inspection_v3(
        navigation,
        terminology,
        inspection_companion_id=None,
        inspection_companion_status="unavailable",
    )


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
        return _inspection_fixture()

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
    assert response.json()["schema_version"] == "source-native-inspection-v3"
    assert response.json()["inspection_companion_status"] == "unavailable"
    assert captured == {
        "settings": runtime.settings,
        "publication": publication,
        "workspace_id": "ws_1",
        "source_id": "src_1",
        "expected_snapshot_id": "snap_1",
    }

    openapi = app.openapi()
    operation = openapi["paths"][
        "/v1/workspaces/{workspace_id}/sources/{source_id}/inspection"
    ]["get"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/SourceNativeInspectionV3")
    schema = openapi["components"]["schemas"]["SourceNativeInspectionV3"]
    assert (
        schema["properties"]["inspection_companion_id"]["anyOf"][0]["type"] == "string"
    )


def test_enrollment_api_has_strict_versioned_contract(monkeypatch) -> None:
    runtime = SimpleNamespace(
        settings=object(),
        publication=object(),
        require_ready=lambda: None,
    )
    monkeypatch.setattr(workspaces, "_runtime", lambda _request: runtime)
    monkeypatch.setattr(
        workspaces,
        "enroll_existing_native_sidecar",
        lambda *_args, **_kwargs: SimpleNamespace(
            workspace_id="ws_1",
            source_id="src_1",
            snapshot_id="snap_1",
            inspection_companion_id="inspcomp_" + "a" * 64,
            inspection_companion_sha256="b" * 64,
            workspace_revision=2,
            provenance_kind="qualification_import",
            idempotent=False,
        ),
    )
    app = FastAPI()
    app.include_router(workspaces.router)

    with TestClient(app) as client:
        response = client.post(
            "/v1/workspaces/ws_1/sources/src_1/inspection-companion",
            json={
                "snapshot_id": "snap_1",
                "native_structure_sidecar_id": "docstruct_" + "c" * 64,
            },
            headers={"If-Match": '"1"'},
        )
        assert response.status_code == 200
        assert response.json()["inspection_companion_id"] == "inspcomp_" + "a" * 64

        extra_field = client.post(
            "/v1/workspaces/ws_1/sources/src_1/inspection-companion",
            json={
                "snapshot_id": "snap_1",
                "native_structure_sidecar_id": "docstruct_" + "c" * 64,
                "filesystem_path": "/tmp/untrusted.json",
            },
            headers={"If-Match": '"1"'},
        )
        assert extra_field.status_code == 422

        openapi = client.get("/openapi.json").json()
    operation = openapi["paths"][
        "/v1/workspaces/{workspace_id}/sources/{source_id}/inspection-companion"
    ]["post"]
    assert operation["responses"]["200"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/InspectionEnrollmentResponse")

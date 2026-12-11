"""Read and derive catalog metadata for an exact published workspace snapshot."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.publication import (
    ProductPublicationRegistry,
    snapshot_manifest_path,
)
from offline_rag.chunking.tokenize import TiktokenTokenCounter
from offline_rag.config.models import AppSettings
from offline_rag.core.ids import artifact_bytes_hash
from offline_rag.ingestion.persistence import load_parsed_document
from offline_rag.ingestion.semantic_catalog import (
    SemanticCatalogSource,
    SemanticCatalogStore,
    SemanticSourceCatalog,
    build_semantic_source_profile,
    semantic_catalog_id,
)


def _safe_processed_artifact(settings: AppSettings, relative: str) -> Path:
    root = settings.paths.processed.resolve(strict=True)
    path = Path(relative)
    if path.is_absolute() or ".." in path.parts or path.parts[:1] != ("processed",):
        raise ValueError("published parsed-artifact path is invalid")
    candidate = root / path.name
    if candidate.is_symlink():
        raise ValueError("published parsed artifact must not be a symlink")
    resolved = candidate.resolve(strict=True)
    if resolved.parent != root:
        raise ValueError("published parsed artifact escapes its configured root")
    return resolved


def load_or_build_semantic_catalog(
    settings: AppSettings,
    *,
    workspace_id: str,
    corpus_name: str,
    snapshot_id: str,
) -> tuple[SemanticSourceCatalog, dict[str, object]]:
    """Return a persistent catalog bound to the workspace's exact snapshot.

    Existing source bytes and passage/index artifacts are only read. Missing
    profiles are derived from their checksum-verified ParsedDocument artifacts;
    no re-ingestion, chunking, indexing, or model inference occurs.
    """
    store = SemanticCatalogStore(settings.paths.processed, settings.paths.workspaces)
    existing = store.load_catalog(workspace_id, snapshot_id)
    if existing is not None:
        profiles: dict[str, object] = {}
        for source in existing.sources:
            if source.profile_id is None:
                continue
            profile = store.load_profile(source.profile_id)
            if profile is None:
                continue
            if (
                profile.document_id == source.document_id
                and profile.content_hash == source.content_hash
                and profile.parsed_artifact_id == source.parsed_artifact_id
                and profile.parse_config_hash == source.parse_config_hash
            ):
                profiles[source.document_id] = profile
        return existing, profiles

    try:
        manifest_path = snapshot_manifest_path(
            settings.paths.corpora, corpus_name, snapshot_id
        )
        if manifest_path.is_symlink():
            raise ValueError("snapshot manifest must not be a symlink")
        snapshot = ProductPublicationRegistry(settings).resolve_snapshot(
            corpus_name, snapshot_id
        )
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            ErrorCode.SNAPSHOT_UNAVAILABLE,
            details=SafeErrorDetails(
                workspace_id=workspace_id,
                snapshot_id=snapshot_id,
                reason="semantic_catalog_snapshot_unavailable",
            ),
        ) from exc

    rows: list[SemanticCatalogSource] = []
    profiles: dict[str, object] = {}
    for entry in snapshot.corpus_manifest.documents:
        try:
            artifact_path = _safe_processed_artifact(settings, entry.processed_artifact)
            artifact_bytes = artifact_path.read_bytes()
            if artifact_bytes_hash(artifact_bytes) != entry.processed_artifact_hash:
                raise ValueError("parsed artifact checksum mismatch")
            parsed = load_parsed_document(artifact_path)
            if (
                parsed.document.document_id != entry.document_id
                or parsed.document.content_hash != entry.source_content_hash
                or parsed.parsed_artifact_id != entry.parsed_artifact_id
                or parsed.parse_config_hash != entry.parse_config_hash
            ):
                raise ValueError("parsed artifact identity mismatch")
            profile = store.save_profile(build_semantic_source_profile(parsed))
            profiles[entry.document_id] = profile
            rows.append(
                SemanticCatalogSource(
                    document_id=entry.document_id,
                    source_name=entry.source_name,
                    content_hash=entry.source_content_hash,
                    parsed_artifact_id=entry.parsed_artifact_id,
                    parse_config_hash=entry.parse_config_hash,
                    profile_id=profile.profile_id,
                    profile_status="available",
                )
            )
        except OSError, ValueError, TypeError:
            rows.append(
                SemanticCatalogSource(
                    document_id=entry.document_id,
                    source_name=entry.source_name,
                    content_hash=entry.source_content_hash,
                    parsed_artifact_id=entry.parsed_artifact_id,
                    parse_config_hash=entry.parse_config_hash,
                    profile_status="invalid",
                )
            )

    catalog = SemanticSourceCatalog(
        catalog_id=semantic_catalog_id(workspace_id, snapshot_id, rows),
        workspace_id=workspace_id,
        snapshot_id=snapshot_id,
        sources=rows,
        created_at=snapshot.corpus_manifest.created_at,
    )
    try:
        catalog = store.save_catalog(catalog)
    except (OSError, ValueError) as exc:
        raise AppError(
            ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
            details=SafeErrorDetails(
                workspace_id=workspace_id,
                snapshot_id=snapshot_id,
                reason="semantic_catalog_persistence_failed",
            ),
        ) from exc
    return catalog, profiles


def semantic_catalog_view(
    catalog: SemanticSourceCatalog, profiles: dict[str, object]
) -> dict[str, object]:
    """Return scientist-facing fields with provenance; never return filesystem paths."""
    source_rows = []
    for source in catalog.sources:
        profile = profiles.get(source.document_id)
        status = source.profile_status
        if source.profile_id is not None and profile is None:
            status = "invalid"
        elif source.profile_id is None:
            status = "missing"
        source_rows.append(
            {
                **source.model_dump(mode="json"),
                "profile_status": status,
                "profile": (
                    profile.model_dump(mode="json") if profile is not None else None
                ),
            }
        )
    return {
        "schema_version": catalog.schema_version,
        "catalog_id": catalog.catalog_id,
        "workspace_id": catalog.workspace_id,
        "snapshot_id": catalog.snapshot_id,
        "created_at": catalog.created_at.isoformat().replace("+00:00", "Z"),
        "sources": source_rows,
    }


def build_scoped_rewrite_catalog_metadata(
    settings: AppSettings,
    *,
    workspace_id: str,
    corpus_name: str,
    snapshot_id: str,
    document_ids: frozenset[str],
    question: str,
    token_budget: int,
) -> tuple[str, str]:
    """Pack snapshot-bound catalog hints for a single scoped rewrite request.

    Every selected source remains represented, even when its metadata must be
    omitted to fit the prompt budget. The returned JSON contains no source text
    passages and never widens the selected document scope.
    """
    from offline_rag.recovery.rewrite_prompt import (
        build_catalog_conditional_recovery_rewrite_messages,
    )

    if not document_ids:
        raise ValueError("catalog-aware rewriting requires a nonempty source scope")
    catalog, profiles = load_or_build_semantic_catalog(
        settings,
        workspace_id=workspace_id,
        corpus_name=corpus_name,
        snapshot_id=snapshot_id,
    )
    selected = [
        source for source in catalog.sources if source.document_id in document_ids
    ]
    if len(selected) != len(document_ids):
        raise ValueError("source scope does not match the bound snapshot catalog")

    rows: list[dict[str, Any]] = []
    candidates: list[list[dict[str, Any]]] = []
    for source in selected:
        profile = profiles.get(source.document_id)
        row = {
            "source_id": source.document_id,
            "source_name": source.source_name,
            "profile_id": source.profile_id,
            "metadata": [],
            "omitted_metadata_count": 0,
        }
        rows.append(row)
        values: list[dict[str, Any]] = []
        if profile is not None:
            field_order = (
                "source_title",
                "headings",
                "table_of_contents",
                "acronyms",
                "technical_identifiers",
                "alternative_terminology",
                "keywords",
                "named_entities",
            )
            for field_name in field_order:
                field = profile.fields.get(field_name)
                if field is None or field.value is None:
                    continue
                field_values = (
                    field.value if isinstance(field.value, list) else [field.value]
                )
                per_field_limit = {
                    "source_title": 1,
                    "headings": 6,
                    "table_of_contents": 8,
                    "acronyms": 8,
                    "technical_identifiers": 8,
                    "alternative_terminology": 4,
                    "keywords": 8,
                    "named_entities": 8,
                }[field_name]
                for value in field_values[:per_field_limit]:
                    value_ids = (
                        value.get("source_block_ids")
                        if isinstance(value, dict)
                        else None
                    )
                    if isinstance(value, dict) and isinstance(
                        value.get("source_block_id"), str
                    ):
                        value_ids = [value["source_block_id"]]
                    if not isinstance(value_ids, list):
                        value_ids = field.source_block_ids
                    values.append(
                        {
                            "field": field_name,
                            "value": value,
                            "source_block_ids": value_ids[:8],
                            "status": field.status,
                        }
                    )
        candidates.append(values)

    payload: dict[str, Any] = {
        "schema_version": "semantic-source-catalog-rewrite-input-v1",
        "catalog_id": catalog.catalog_id,
        "snapshot_id": catalog.snapshot_id,
        "workspace_id": catalog.workspace_id,
        "sources": rows,
    }
    counter = TiktokenTokenCounter(
        encoding=settings.chunking.tokenizer.encoding,
        artifacts_path=settings.paths.tokenizer_artifacts,
    )

    def input_tokens() -> int:
        serialized = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        messages = build_catalog_conditional_recovery_rewrite_messages(
            question, serialized
        )
        return counter.count(
            "\n".join(
                f"{message['role']}\n{message['content']}" for message in messages
            )
        )

    if input_tokens() > token_budget:
        raise ValueError("question and source identities exceed rewrite prompt budget")
    positions = [0] * len(candidates)
    while True:
        advanced = False
        for index, source_candidates in enumerate(candidates):
            position = positions[index]
            if position >= len(source_candidates):
                continue
            advanced = True
            positions[index] += 1
            row = rows[index]
            row["metadata"].append(source_candidates[position])
            if input_tokens() > token_budget:
                row["metadata"].pop()
                row["omitted_metadata_count"] += len(source_candidates) - position
                positions[index] = len(source_candidates)
        if not advanced:
            break
    serialized = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    if input_tokens() > token_budget:
        raise ValueError("packed source catalog exceeds rewrite prompt budget")
    return serialized, catalog.catalog_id

"""Read and derive catalog metadata for an exact published workspace snapshot."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from offline_rag.app.errors import AppError, ErrorCode, SafeErrorDetails
from offline_rag.app.publication import (
    ProductPublicationRegistry,
    snapshot_manifest_path,
)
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
from offline_rag.recovery.catalog_token_counting import (
    CATALOG_RESPONSE_FORMAT,
    Qwen4ChatTokenCounter,
    create_catalog_token_counter,
    measure_catalog_prompt,
    resolve_catalog_tokenizer_artifacts_path,
)


@dataclass(frozen=True)
class CatalogMetadataBuildResult:
    """Prompt-safe metadata plus content-free coverage accounting."""

    metadata_json: str
    catalog_id: str
    source_count: int
    metadata_candidate_count: int
    metadata_included_count: int
    metadata_omitted_count: int
    input_tokens: int
    prompt_sha256: str | None = None
    tokenizer_identity: str | None = None
    structured_output_tokens: int = 0
    packing_time_ms: int = 0
    included_by_source_field: list[dict[str, Any]] | None = None
    omitted_by_source_field: list[dict[str, Any]] | None = None
    source_profiles: list[dict[str, Any]] | None = None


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
        sources: list[SemanticCatalogSource] = []
        for source in existing.sources:
            profile = store.find_profile_for_source(
                document_id=source.document_id,
                content_hash=source.content_hash,
                parsed_artifact_id=source.parsed_artifact_id,
                parse_config_hash=source.parse_config_hash,
            )
            if profile is not None:
                profiles[source.document_id] = profile
                sources.append(
                    source.model_copy(
                        update={
                            "profile_id": profile.profile_id,
                            "profile_status": "available",
                        }
                    )
                )
            else:
                sources.append(source)
        if sources == existing.sources:
            return existing, profiles
        # A later immutable profile version may supersede a deterministic one
        # for new catalog consumers. Preserve the original snapshot catalog and
        # publish this identity under the versioned catalog store.
        updated = SemanticSourceCatalog(
            catalog_id=semantic_catalog_id(workspace_id, snapshot_id, sources),
            workspace_id=workspace_id,
            snapshot_id=snapshot_id,
            created_at=datetime.now(UTC),
            sources=sources,
        )
        updated = store.save_catalog(updated)
        return updated, profiles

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
            profile = store.find_profile_for_source(
                document_id=entry.document_id,
                content_hash=entry.source_content_hash,
                parsed_artifact_id=entry.parsed_artifact_id,
                parse_config_hash=entry.parse_config_hash,
            )
            if profile is None:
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


def _rewrite_profile_status(profile: object | None) -> str:
    """Classify a source profile without implying absent fields are known absent."""
    if profile is None:
        return "unavailable"
    if getattr(profile, "model_identity", None) is None:
        return "deterministic"
    coverage = getattr(profile, "coverage", None)
    if coverage is None or coverage.status != "complete":
        return "partial"
    required = (
        "source_title",
        "domain",
        "executive_summary",
        "detailed_summary",
    )
    fields = getattr(profile, "fields", {})
    if any(
        fields.get(name) is None
        or fields[name].value is None
        or fields[name].status in {"unknown", "unavailable"}
        for name in required
    ):
        return "partial"
    return "complete"


def build_scoped_rewrite_catalog_metadata(
    settings: AppSettings,
    *,
    workspace_id: str,
    corpus_name: str,
    snapshot_id: str,
    document_ids: frozenset[str],
    question: str,
    token_budget: int,
) -> CatalogMetadataBuildResult:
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

    started = time.perf_counter()
    candidates: list[tuple[float, int, int, str, str, Any]] = []
    candidate_counts: dict[tuple[int, str], int] = {}
    source_statuses: list[dict[str, Any]] = []
    query_terms = {
        term.casefold()
        for term in re.findall(r"[\w/&-]+", question, flags=re.UNICODE)
        if len(term) > 1
    }
    field_order = (
        "source_title",
        "domain",
        "executive_summary",
        "detailed_summary",
        "sections",
        "headings",
        "table_of_contents",
        "back_of_book_index",
        "acronyms",
        "technical_identifiers",
        "technical_mnemonics",
        "keywords",
        "key_concepts",
        "named_entities",
        "alternative_terminology",
    )

    def safe_value(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: safe_value(item)
                for key, item in value.items()
                if key
                not in {
                    "source_block_ids",
                    "source_block_id",
                    "document_id",
                    "profile_id",
                    "parsed_artifact_id",
                    "index_id",
                    "workspace_id",
                    "snapshot_id",
                }
            }
        if isinstance(value, list):
            return [safe_value(item) for item in value]
        return value

    for source_index, source in enumerate(selected, start=1):
        profile = profiles.get(source.document_id)
        profile_status = _rewrite_profile_status(profile)
        source_statuses.append(
            {
                "source_index": source_index,
                "source_name": source.source_name,
                "profile_status": profile_status,
            }
        )
        if profile is not None:
            for field_position, field_name in enumerate(field_order):
                field = profile.fields.get(field_name)
                if field is None or field.value is None:
                    continue
                field_values = (
                    field.value if isinstance(field.value, list) else [field.value]
                )
                for value_index, value in enumerate(field_values):
                    prompt_value = safe_value(value)
                    match_text = json.dumps(
                        prompt_value, ensure_ascii=False, sort_keys=True
                    ).casefold()
                    matched = sum(1 for term in query_terms if term in match_text)
                    exact_phrase = int(
                        bool(question.strip()) and question.casefold() in match_text
                    )
                    score = (matched / max(len(query_terms), 1)) + (2.0 * exact_phrase)
                    candidates.append(
                        (
                            score,
                            source_index,
                            field_position * 10_000 + value_index,
                            field_name,
                            field.status,
                            prompt_value,
                        )
                    )
                    key = (source_index, field_name)
                    candidate_counts[key] = candidate_counts.get(key, 0) + 1

    counter = create_catalog_token_counter(
        encoding=settings.retrieval_recovery.rewriter.catalog_tokenizer_encoding,
        artifacts_path=resolve_catalog_tokenizer_artifacts_path(
            encoding=settings.retrieval_recovery.rewriter.catalog_tokenizer_encoding,
            shared_artifacts_path=settings.paths.tokenizer_artifacts,
            catalog_artifacts_path=(
                settings.retrieval_recovery.rewriter.catalog_tokenizer_artifacts_path
            ),
        ),
    )
    candidates_by_source: dict[int, list[tuple[float, int, dict[str, Any]]]] = {}
    normalized_candidates: list[tuple[int, str, str, Any]] = []
    for score, source_index, position, field_name, status, value in candidates:
        candidates_by_source.setdefault(source_index, []).append(
            (
                score,
                position,
                {
                    "field": field_name,
                    "status": status,
                    "value": value,
                },
            )
        )
    for source_candidates in candidates_by_source.values():
        source_candidates.sort(key=lambda item: (-item[0], item[1]))

    # Offer one detailed item per source before considering a source's next
    # item. Relevance determines each source's own order and the order among
    # sources, while avoiding source-order crowding under a tight budget.
    maximum_candidates = max(
        (len(source_candidates) for source_candidates in candidates_by_source.values()),
        default=0,
    )
    ordered_candidates: list[tuple[int, str, str, Any]] = []
    for candidate_rank in range(maximum_candidates):
        ranked_candidates = []
        for source_index, source_candidates in candidates_by_source.items():
            if candidate_rank < len(source_candidates):
                score, position, candidate = source_candidates[candidate_rank]
                ranked_candidates.append((score, source_index, position, candidate))
        ranked_candidates.sort(key=lambda item: (-item[0], item[1], item[2]))
        for _score, source_index, _position, candidate in ranked_candidates:
            normalized_candidates.append(
                (
                    source_index,
                    candidate["field"],
                    candidate["status"],
                    candidate["value"],
                )
            )
    # Keep the established relevance order, but avoid retokenizing the full
    # growing prompt for all 37K candidates. Exact chat-template validation is
    # performed for each bounded adjustment and once again before submission.
    ordered_candidates = normalized_candidates
    serialized_candidate_sizes = [
        len(
            json.dumps(
                {"field": field, "status": status, "value": value},
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            ).encode("utf-8")
        )
        + 1
        for _source_index, field, status, value in ordered_candidates
    ]
    cumulative_bytes: list[int] = []
    total_bytes = 0
    for size in serialized_candidate_sizes:
        total_bytes += size
        cumulative_bytes.append(total_bytes)

    def pack_prefix(count: int) -> str:
        packed_rows: list[dict[str, Any]] = []
        for item in source_statuses:
            packed_rows.append(
                {
                    "source": item["source_index"],
                    "name": item["source_name"],
                    "profile_status": item["profile_status"],
                    "metadata": [],
                }
            )
        by_source_field: dict[tuple[int, str, str], list[Any]] = {}
        for source_index, field_name, status, value in ordered_candidates[:count]:
            by_source_field.setdefault((source_index, field_name, status), []).append(
                value
            )
        for (source_index, field_name, status), values in by_source_field.items():
            packed_rows[source_index - 1]["metadata"].append(
                {"field": field_name, "status": status, "values": values}
            )
        return json.dumps(
            {"sources": packed_rows},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )

    def measure_prefix(count: int):
        packed_json = pack_prefix(count)
        messages = build_catalog_conditional_recovery_rewrite_messages(
            question, packed_json
        )
        measurement = measure_catalog_prompt(
            counter,
            messages,
            response_format=CATALOG_RESPONSE_FORMAT,
            message_overhead_tokens=(
                0
                if isinstance(counter, Qwen4ChatTokenCounter)
                else settings.retrieval_recovery.rewriter.catalog_message_overhead_tokens
            ),
        )
        return packed_json, measurement

    fixed_json, fixed_measurement = measure_prefix(0)
    if fixed_measurement.input_tokens > token_budget:
        raise ValueError(
            "question and selected-source inventory exceed rewrite input budget"
        )
    estimate_bytes = max(0, token_budget * 2 - fixed_measurement.input_tokens)
    candidate_count = 0
    while (
        candidate_count < len(cumulative_bytes)
        and cumulative_bytes[candidate_count] <= estimate_bytes
    ):
        candidate_count += 1
    serialized, measurement = measure_prefix(candidate_count)
    packing_iterations = 1
    while packing_iterations < 6 and candidate_count < len(ordered_candidates):
        current_tokens = measurement.input_tokens
        if current_tokens >= int(token_budget * 0.94):
            break
        desired_bytes = int(
            max(estimate_bytes, 1) * (token_budget / max(current_tokens, 1)) * 0.9
        )
        new_count = candidate_count
        while (
            new_count < len(cumulative_bytes)
            and cumulative_bytes[new_count] <= desired_bytes
        ):
            new_count += 1
        if new_count <= candidate_count:
            new_count = min(len(ordered_candidates), candidate_count + 1)
        candidate_count = new_count
        estimate_bytes = desired_bytes
        serialized, measurement = measure_prefix(candidate_count)
        packing_iterations += 1
    while measurement.input_tokens > token_budget and candidate_count > 0:
        desired_count = int(
            candidate_count * (token_budget / measurement.input_tokens) * 0.9
        )
        candidate_count = max(0, min(candidate_count - 1, desired_count))
        serialized, measurement = measure_prefix(candidate_count)
        packing_iterations += 1
    if measurement.input_tokens > token_budget:
        raise ValueError("packed source catalog exceeds rewrite prompt budget")
    included_by_key: dict[tuple[int, str], int] = {}
    for source_index, field_name, _status, _value in ordered_candidates[
        :candidate_count
    ]:
        key = (source_index, field_name)
        included_by_key[key] = included_by_key.get(key, 0) + 1
    included_coverage = []
    omitted_coverage = []
    source_names = {row["source_index"]: row["source_name"] for row in source_statuses}
    for key, total in sorted(candidate_counts.items()):
        source_index, field_name = key
        included_count = included_by_key.get(key, 0)
        coverage = {
            "source_index": source_index,
            "source_name": source_names[source_index],
            "field": field_name,
            "count": included_count,
        }
        if included_count:
            included_coverage.append(coverage)
        omitted_count = total - included_count
        if omitted_count:
            omitted_coverage.append(
                {
                    "source_index": source_index,
                    "source_name": source_names[source_index],
                    "field": field_name,
                    "count": omitted_count,
                }
            )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    return CatalogMetadataBuildResult(
        metadata_json=serialized if candidate_count else fixed_json,
        catalog_id=catalog.catalog_id,
        source_count=len(selected),
        metadata_candidate_count=len(candidates),
        metadata_included_count=candidate_count,
        metadata_omitted_count=len(candidates) - candidate_count,
        input_tokens=measurement.input_tokens,
        prompt_sha256=measurement.prompt_sha256,
        tokenizer_identity=measurement.tokenizer_identity,
        structured_output_tokens=measurement.structured_output_tokens,
        packing_time_ms=elapsed_ms,
        included_by_source_field=included_coverage,
        omitted_by_source_field=omitted_coverage,
        source_profiles=source_statuses,
    )

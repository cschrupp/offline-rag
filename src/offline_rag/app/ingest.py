"""Product full-replace ingest use case (Phase 15D / D20)."""

from __future__ import annotations

import shutil
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from offline_rag.app.candidate_recovery import candidates_dir
from offline_rag.app.errors import (
    AppError,
    ErrorCode,
    SafeErrorDetails,
    document_identity_conflict_error,
)
from offline_rag.app.ingest_hooks import ProductIngestHooks
from offline_rag.app.ingest_upload import SpooledIngestUpload, cleanup_staging
from offline_rag.app.leases import CorpusMutationLease
from offline_rag.app.operations import OperationHandle
from offline_rag.app.snapshot import (
    PRODUCT_MODE_GROUNDED_V1,
    CanonicalSnapshotManifest,
)

if TYPE_CHECKING:
    from offline_rag.app.runtime import ApplicationRuntime
from offline_rag.chunking.persistence import chunk_state_path, load_chunk_state
from offline_rag.chunking.pipeline import run_chunking
from offline_rag.chunking.tokenize import TiktokenTokenCounter
from offline_rag.config.models import AppSettings
from offline_rag.context.config_hash import build_context_config_hash
from offline_rag.dense.config_hash import (
    build_embedding_config_hash,
    build_index_config_hash,
)
from offline_rag.dense.failure import public_dense_failure_reason
from offline_rag.dense.persistence import index_state_path, load_index_state
from offline_rag.dense.pipeline import run_indexing
from offline_rag.domain.chunking import ChunkingReport, ChunkingStatus
from offline_rag.domain.indexing import (
    IndexingReport,
    IndexingStatus,
    LexicalIndexingReport,
)
from offline_rag.domain.ingestion import IngestionReport, IngestionStatus
from offline_rag.hybrid.config_hash import build_fusion_config_hash
from offline_rag.ingestion.persistence import corpus_state_path, load_corpus_state
from offline_rag.ingestion.pipeline import (
    PublishedEmptyParse,
    SourceIdentity,
    run_ingestion,
)
from offline_rag.lexical.config_hash import build_lexical_config_hash
from offline_rag.lexical.persistence import (
    lexical_index_state_path,
    load_lexical_index_state,
)
from offline_rag.lexical.pipeline import run_lexical_indexing
from offline_rag.rerank.config_hash import build_reranker_config_hash


@dataclass(frozen=True)
class ProductIngestResult:
    corpus: str
    snapshot_id: str
    document_count: int


@dataclass
class _CandidateContext:
    candidate_id: str
    candidate_root: Path
    stage_corpora_root: Path
    sources_root: Path
    settings: AppSettings


def _candidate_settings(base: AppSettings, stage_corpora_root: Path) -> AppSettings:
    """Isolate mutable corpus stage state; keep shared immutable artifact roots."""
    paths = base.paths.model_copy(update={"corpora": stage_corpora_root})
    return base.model_copy(update={"paths": paths})


def _validate_document_identities(
    upload: SpooledIngestUpload,
) -> dict[str, SourceIdentity]:
    """Reject ambiguous identities and return the trusted spool identity map."""
    seen: dict[str, str] = {}
    identities: dict[str, SourceIdentity] = {}
    for item in upload.files:
        doc_id = item.document_id
        prior = seen.get(doc_id)
        if prior is not None:
            raise document_identity_conflict_error(document_id=doc_id)
        seen[doc_id] = item.source_name
        content_hash = doc_id.removeprefix("doc_")
        if (
            len(content_hash) != 64
            or any(character not in "0123456789abcdef" for character in content_hash)
            or not doc_id.startswith("doc_")
        ):
            raise AppError(
                ErrorCode.INGEST_FAILED,
                details=SafeErrorDetails(reason="invalid_document_identity"),
            )
        identities[item.storage_name] = SourceIdentity(
            document_id=doc_id,
            content_hash=content_hash,
        )
    return identities


def _establish_candidate(
    settings: AppSettings,
    upload: SpooledIngestUpload,
) -> _CandidateContext:
    candidate_id = uuid.uuid4().hex
    candidate_root = (
        candidates_dir(settings.paths.corpora, upload.corpus_name) / candidate_id
    )
    stage_corpora_root = candidate_root / "corpora"
    sources_root = candidate_root / "sources"
    stage_corpora_root.mkdir(parents=True, exist_ok=False)
    # Move staged sources under the corpus tree so post-lease validity is not
    # coupled to the live request body / staging lifetime.
    shutil.move(str(upload.files_root), str(sources_root))
    # Drop empty staging remainder (upload root may still exist).
    cleanup_staging(upload.staging_root)
    candidate_settings = _candidate_settings(settings, stage_corpora_root)
    return _CandidateContext(
        candidate_id=candidate_id,
        candidate_root=candidate_root,
        stage_corpora_root=stage_corpora_root,
        sources_root=sources_root,
        settings=candidate_settings,
    )


def _source_inputs(candidate: _CandidateContext) -> list[Path]:
    # Physical names are server-generated document identities (order-independent).
    return sorted(path for path in candidate.sources_root.iterdir() if path.is_file())


def _run_stage(
    hooks: ProductIngestHooks | None, name: str, fn: Callable[[], object]
) -> object:
    if hooks is not None and hooks.before_stage is not None:
        hooks.before_stage(name)
    result = fn()
    if hooks is not None and hooks.after_stage_report is not None:
        try:
            hooks.after_stage_report(name, result)
        except Exception:  # noqa: S110 - telemetry must not fail ingestion
            pass
    if hooks is not None and hooks.after_stage is not None:
        hooks.after_stage(name)
    return result


def _map_ingestion_failure(report: IngestionReport) -> AppError:
    failure_class = str(report.metadata.get("failure_class", "")).lower()
    if failure_class == "internal":
        return AppError(
            ErrorCode.INGEST_FAILED,
            details=SafeErrorDetails(reason="internal_ingest_failure"),
        )
    if report.metadata.get("failure_reason") == "ocr_required":
        return AppError(
            ErrorCode.DOCUMENT_INVALID,
            details=SafeErrorDetails(reason="ocr_required"),
        )
    return AppError(
        ErrorCode.DOCUMENT_INVALID,
        details=SafeErrorDetails(reason="document_unparseable"),
    )


def _map_dense_failure(report: IndexingReport) -> AppError:
    """Map a failed dense IndexingReport to a bounded public AppError.

    Uses a fixed trusted vocabulary from ``failure_classification``. Raw
    ``report.errors`` / exception text must never enter SafeErrorDetails.
    """
    reason = public_dense_failure_reason(report.failure_classification)
    return AppError(
        ErrorCode.INGEST_FAILED,
        details=SafeErrorDetails(stage="dense", reason=reason),
    )


def build_canonical_snapshot_manifest(
    *,
    settings: AppSettings,
    candidate_settings: AppSettings,
    corpus_name: str,
) -> CanonicalSnapshotManifest:
    """Derive CanonicalSnapshotManifest from actual immutable stage outputs."""
    corpora = candidate_settings.paths.corpora
    corpus_state = load_corpus_state(corpus_state_path(corpora, corpus_name))
    chunk_state = load_chunk_state(chunk_state_path(corpora, corpus_name))
    index_state = load_index_state(index_state_path(corpora, corpus_name))
    lexical_state = load_lexical_index_state(
        lexical_index_state_path(corpora, corpus_name)
    )

    counter = TiktokenTokenCounter(
        encoding=settings.chunking.tokenizer.encoding,
        artifacts_path=settings.paths.tokenizer_artifacts,
    )
    return CanonicalSnapshotManifest(
        product_mode_id=PRODUCT_MODE_GROUNDED_V1,
        corpus_id=corpus_state.current_corpus_id,
        corpus_manifest=Path(corpus_state.current_manifest).name,
        chunk_set_id=chunk_state.current_chunk_set_id,
        chunk_manifest=Path(chunk_state.current_chunk_manifest).name,
        dense_index_id=index_state.current_index_id,
        dense_index_manifest=Path(index_state.current_index_manifest).name,
        lexical_index_id=lexical_state.current_lexical_index_id,
        lexical_index_manifest=Path(lexical_state.current_lexical_index_manifest).name,
        embedding_config_hash=build_embedding_config_hash(settings),
        index_config_hash=build_index_config_hash(settings),
        lexical_config_hash=build_lexical_config_hash(settings),
        fusion_config_hash=build_fusion_config_hash(settings),
        reranker_config_hash=build_reranker_config_hash(settings),
        context_config_hash=build_context_config_hash(settings, token_counter=counter),
    )


def run_product_replace_ingest(
    runtime: ApplicationRuntime,
    upload: SpooledIngestUpload,
    *,
    hooks: ProductIngestHooks | None = None,
    control: OperationHandle | None = None,
    corpus_lease: CorpusMutationLease | None = None,
    authorize_workspace_id: str | None = None,
    mutation_kind: object | None = None,
    published_empty_parses: Mapping[str, PublishedEmptyParse] | None = None,
    capture_native_structure_during_fresh_pdf_conversion: bool = False,
    on_candidate_ready: Callable[
        [AppSettings, CanonicalSnapshotManifest, IngestionReport], None
    ]
    | None = None,
) -> ProductIngestResult:
    """Execute the post-spool full-replace ingest transaction.

    Caller must already hold ingest-class capacity. By default this function
    acquires the per-corpus mutation lease, builds an isolated candidate, runs
    scientific stages, and publishes via ProductPublicationRegistry.

    When ``corpus_lease`` is supplied and already held for ``upload.corpus_name``,
    that lease is reused (no nested acquire / no release). Slice-16B workspace
    mutations use this so publication observation and workspace commit stay under
    the same corpus ownership as ``current.json`` mutation.

    Legacy ``POST /v1/ingest`` must omit ``authorize_workspace_id`` and is refused
    when the target is a workspace-owned backing corpus (S16-D08). The workspace
    lifecycle path passes its own workspace id as explicit authorization.
    """
    if published_empty_parses and authorize_workspace_id is None:
        raise ValueError("published empty parses require workspace authorization")
    runtime.require_ready()
    if runtime.resources is None:
        raise AppError(ErrorCode.RUNTIME_NOT_READY)
    if control is not None:
        control.checkpoint("pre_validate")

    from offline_rag.app.workspace.corpus_ownership import (
        assert_authorized_workspace_corpus,
        assert_legacy_ingest_allowed,
    )

    if authorize_workspace_id is None:
        assert_legacy_ingest_allowed(runtime.settings, upload.corpus_name)
    else:
        assert_authorized_workspace_corpus(
            runtime.settings,
            upload.corpus_name,
            workspace_id=authorize_workspace_id,
        )

    trusted_identities = _validate_document_identities(upload)
    if published_empty_parses and not published_empty_parses.keys() <= {
        item.document_id for item in trusted_identities.values()
    }:
        raise AppError(
            ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
            details=SafeErrorDetails(reason="published_empty_source_identity_mismatch"),
        )

    owned_lease: CorpusMutationLease | None = None
    if corpus_lease is not None:
        if not corpus_lease.held or corpus_lease.corpus_name != upload.corpus_name:
            raise AppError(
                ErrorCode.WORKSPACE_STATE_UNAVAILABLE,
                details=SafeErrorDetails(
                    corpus=upload.corpus_name, reason="corpus_lease_not_held"
                ),
            )
        lease = corpus_lease
        leased = True
        release_on_exit = False
    else:
        owned_lease = CorpusMutationLease(runtime.settings, upload.corpus_name)
        lease = owned_lease
        leased = False
        release_on_exit = True

    candidate: _CandidateContext | None = None
    try:
        if control is not None:
            control.checkpoint("pre_lease")
        if not leased:
            lease.acquire()
            leased = True
        # Cancellation-aware PRE_LEASE → POST_LEASE: disconnect/shutdown/deadline
        # discovered before this transition aborts without candidate mutation.
        if control is not None:
            control.complete_lease_acquire()

        candidate = _establish_candidate(runtime.settings, upload)
        if hooks is not None and hooks.after_lease_acquired is not None:
            hooks.after_lease_acquired(upload.corpus_name, candidate.candidate_root)

        inputs = _source_inputs(candidate)
        if not inputs:
            raise AppError(
                ErrorCode.INGEST_FAILED,
                details=SafeErrorDetails(reason="candidate_sources_missing"),
            )

        embedder = runtime.resources.embedder
        qdrant = runtime.resources.qdrant

        def _gated(stage: str, fn: Callable[[], object]) -> object:
            if control is not None:
                control.checkpoint(f"pre_{stage}")
            return _run_stage(hooks, stage, fn)

        source_names = upload.source_name_by_storage_name()
        progress = hooks.on_progress if hooks is not None else None
        document_phase = hooks.on_document_phase if hooks is not None else None
        document_activity = hooks.on_document_activity if hooks is not None else None
        semantic_enrichment_generator = None
        if candidate.settings.semantic_enrichment.enabled:
            from offline_rag.generation.openai_compatible import (
                OpenAICompatibleGenerator,
            )
            from offline_rag.ingestion.semantic_enrichment import (
                semantic_enrichment_provider_settings,
            )

            semantic_enrichment_generator = OpenAICompatibleGenerator(
                semantic_enrichment_provider_settings(candidate.settings)
            )
        try:
            ingest_report = _gated(
                "ingest",
                lambda: run_ingestion(
                    settings=candidate.settings,
                    inputs=inputs,
                    corpus_name=upload.corpus_name,
                    recursive=False,
                    root=candidate.sources_root,
                    source_name_by_path=source_names,
                    trusted_identities=trusted_identities,
                    published_empty_parses=published_empty_parses,
                    on_progress=progress,
                    on_document_phase=document_phase,
                    semantic_enrichment_generator=semantic_enrichment_generator,
                    capture_native_structure_during_fresh_pdf_conversion=(
                        capture_native_structure_during_fresh_pdf_conversion
                    ),
                ),
            )
        finally:
            if semantic_enrichment_generator is not None:
                semantic_enrichment_generator.close()
        assert isinstance(ingest_report, IngestionReport)
        if ingest_report.status not in {IngestionStatus.SUCCESS, IngestionStatus.NO_OP}:
            raise _map_ingestion_failure(ingest_report)

        # Full-replace guard: candidate stage must equal uploaded set exactly.
        corpus_state = load_corpus_state(
            corpus_state_path(candidate.stage_corpora_root, upload.corpus_name)
        )
        if len(corpus_state.sources) != len(upload.files):
            raise AppError(
                ErrorCode.INGEST_FAILED,
                details=SafeErrorDetails(reason="replace_set_mismatch"),
            )
        doc_ids = [entry.document_id for entry in corpus_state.sources.values()]
        if len(doc_ids) != len(set(doc_ids)):
            raise document_identity_conflict_error()

        chunk_report = _gated(
            "chunk",
            lambda: run_chunking(
                settings=candidate.settings,
                corpus_name=upload.corpus_name,
                on_progress=progress,
                on_document_phase=document_phase,
            ),
        )
        assert isinstance(chunk_report, ChunkingReport)
        if chunk_report.status not in {ChunkingStatus.SUCCESS, ChunkingStatus.NO_OP}:
            raise AppError(
                ErrorCode.INGEST_FAILED,
                details=SafeErrorDetails(stage="chunk", reason="stage_failed"),
            )

        # 16K-C: searchable-workload admission after chunking, before dense work.
        from offline_rag.app.workspace.capacity import (
            enforce_searchable_workload_capacity,
        )
        from offline_rag.app.workspace.publication_journal import (
            PublicationMutationKind,
        )

        kind: PublicationMutationKind | None
        if isinstance(mutation_kind, PublicationMutationKind):
            kind = mutation_kind
        else:
            kind = None
        enforce_searchable_workload_capacity(
            runtime.settings,
            searchable_child_count=int(chunk_report.child_chunks),
            mutation_kind=kind,
        )

        dense_checkpoint = (
            (lambda where: control.checkpoint(where)) if control is not None else None
        )
        index_report = _gated(
            "dense",
            lambda: run_indexing(
                settings=candidate.settings,
                corpus_name=upload.corpus_name,
                embedder=embedder,
                backend=qdrant,
                on_progress=progress,
                on_document_phase=document_phase,
                on_document_activity=document_activity,
                control_checkpoint=dense_checkpoint,
            ),
        )
        assert isinstance(index_report, IndexingReport)
        if index_report.status not in {IndexingStatus.SUCCESS, IndexingStatus.NO_OP}:
            raise _map_dense_failure(index_report)

        lexical_report = _gated(
            "lexical",
            lambda: run_lexical_indexing(
                settings=candidate.settings,
                corpus_name=upload.corpus_name,
                on_progress=progress,
            ),
        )
        assert isinstance(lexical_report, LexicalIndexingReport)
        if lexical_report.status not in {IndexingStatus.SUCCESS, IndexingStatus.NO_OP}:
            raise AppError(
                ErrorCode.INGEST_FAILED,
                details=SafeErrorDetails(stage="lexical", reason="stage_failed"),
            )

        identity = build_canonical_snapshot_manifest(
            settings=runtime.settings,
            candidate_settings=candidate.settings,
            corpus_name=upload.corpus_name,
        )

        if control is not None:
            control.checkpoint("pre_publish")
        if hooks is not None and hooks.before_stage is not None:
            hooks.before_stage("publish")
        if on_candidate_ready is not None:
            on_candidate_ready(candidate.settings, identity, ingest_report)
        if control is not None:
            control.checkpoint("publish")
        # Publication critical section begins at ProductPublicationRegistry.publish.
        if control is not None:
            control.enter_publication()
        snapshot_id = runtime.publication.publish(upload.corpus_name, identity)
        if hooks is not None and hooks.after_stage is not None:
            hooks.after_stage("publish")

        return ProductIngestResult(
            corpus=upload.corpus_name,
            snapshot_id=snapshot_id,
            document_count=len(upload.files),
        )
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            ErrorCode.INGEST_FAILED,
            details=SafeErrorDetails(reason="internal_ingest_failure"),
        ) from exc
    finally:
        if release_on_exit and leased:
            lease.release()

"""Campaign creation with exact binding and atomic nested publication."""

from __future__ import annotations

import hashlib
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path

from offline_rag.app.corpus import validate_product_corpus_name
from offline_rag.app.gold_lab.baseline import (
    assert_pristine_baseline,
    validate_hard_call_targets,
    validate_historical_chunk_identities,
)
from offline_rag.app.gold_lab.errors import GoldLabError
from offline_rag.app.gold_lab.experiment import (
    HistoricalExperiment,
    WorkspaceExperiment,
)
from offline_rag.app.gold_lab.historical_source import (
    resolve_historical_experiment_chunk,
)
from offline_rag.app.gold_lab.ids import (
    HARD_CALL_DESIGNATION_CONTRACT,
    HARD_CALLS_SCHEMA,
    new_campaign_id,
    validate_campaign_id,
)
from offline_rag.app.gold_lab.leases import GoldLabProjectLease
from offline_rag.app.gold_lab.models import (
    GoldCampaign,
    GoldCampaignStatus,
    GoldProjectStatus,
    GoldSelectionPolicy,
    HardCallDesignation,
    HardCallsArtifact,
)
from offline_rag.app.gold_lab.paths import (
    campaign_dir,
    ensure_gold_lab_layout,
)
from offline_rag.app.gold_lab.publish import (
    cleanup_staged_directory,
    promote_staged_directory,
    stage_nested_directory,
)
from offline_rag.app.gold_lab.requirement_evidence import verify_requirement_evidence
from offline_rag.app.gold_lab.store import GoldLabStore
from offline_rag.app.publication import ProductPublicationRegistry
from offline_rag.app.workspace.leases import WorkspaceMutationLease
from offline_rag.app.workspace.models import WorkspaceStatus
from offline_rag.app.workspace.store import WorkspaceStore
from offline_rag.config.models import AppSettings
from offline_rag.gold_authoring.models import GoldAuthoringRun
from offline_rag.ingestion.io import atomic_write_text


class GoldCampaignService:
    """Internal campaign publication service (no product mutation commands)."""

    def __init__(
        self,
        settings: AppSettings,
        *,
        store: GoldLabStore | None = None,
        workspace_store: WorkspaceStore | None = None,
        publication: ProductPublicationRegistry | None = None,
        qdrant: object | None = None,
    ) -> None:
        self.settings = settings
        ensure_gold_lab_layout(settings)
        self.store = store or GoldLabStore(settings)
        self.workspace_store = workspace_store or WorkspaceStore(settings)
        self.publication = publication or ProductPublicationRegistry(
            settings, qdrant=qdrant
        )

    def create_campaign(
        self,
        *,
        project_id: str,
        baseline: GoldAuthoringRun,
        selection_policy: GoldSelectionPolicy,
        hard_call_designations: list[HardCallDesignation] | None = None,
        campaign_id: str | None = None,
        experiment: WorkspaceExperiment | HistoricalExperiment | None = None,
        after_stage: object | None = None,
        before_commit: object | None = None,
        before_promote: object | None = None,
    ) -> GoldCampaign:
        """Publish an immutable campaign package atomically.

        Final commit holds ``WorkspaceMutationLease`` then ``GoldLabProjectLease``
        across revalidation and ``os.replace``.

        Test hooks:
        - ``after_stage``: after staging, before lease acquisition (stale races)
        - ``before_commit`` / ``before_promote``: under both leases, before rename
        """
        under_lease_hook = (
            before_commit if before_commit is not None else before_promote
        )
        cid = validate_campaign_id(campaign_id or new_campaign_id())
        destination = campaign_dir(self.settings, cid)
        if destination.exists():
            raise GoldLabError(
                "campaign_already_exists",
                f"campaign already exists: {cid}",
            )

        # Early validation (not the final commit boundary).
        project = self.store.get_project(project_id)
        if project.status is GoldProjectStatus.ARCHIVED:
            raise GoldLabError(
                "project_archived",
                f"cannot create campaign under archived project: {project_id}",
            )
        if project.status is not GoldProjectStatus.ACTIVE:
            raise GoldLabError(
                "project_status_invalid",
                f"project not active: {project_id}",
            )
        if selection_policy.project_type != project.project_type:
            raise GoldLabError(
                "selection_policy_project_type_mismatch",
                "selection_policy.project_type must match GoldProject.project_type",
            )

        captured_workspace_id = project.workspace_id
        captured_project_type = project.project_type
        assert_pristine_baseline(baseline)
        if isinstance(experiment, HistoricalExperiment):
            if captured_workspace_id is not None:
                raise GoldLabError(
                    "experiment_binding_mismatch",
                    "historical admission requires a historical project",
                )
            captured_revision = None
            captured_snapshot_id = None
            bound_corpus_name = validate_product_corpus_name(experiment.corpus_name)
            bound_corpus_id = experiment.corpus_id
            bound_chunk_set_id = experiment.chunk_set_id
            if (baseline.corpus_name, baseline.corpus_id, baseline.chunk_set_id) != (
                bound_corpus_name,
                bound_corpus_id,
                bound_chunk_set_id,
            ):
                raise GoldLabError(
                    "experiment_binding_mismatch",
                    "historical baseline binding mismatch",
                )
        else:
            if captured_workspace_id is None:
                raise GoldLabError(
                    "experiment_binding_mismatch",
                    "workspace admission requires a workspace",
                )
            workspace = self.workspace_store.get(project.workspace_id)
            if workspace.status is not WorkspaceStatus.ACTIVE:
                raise GoldLabError(
                    "workspace_not_active",
                    f"workspace must be ACTIVE: {project.workspace_id}",
                )
            if workspace.current_snapshot_id is None:
                raise GoldLabError(
                    "workspace_snapshot_missing",
                    "ACTIVE workspace missing current_snapshot_id",
                )
            captured_revision = workspace.revision
            captured_snapshot_id = workspace.current_snapshot_id

            snapshot = self.publication.resolve_snapshot(
                workspace.backing_corpus_name,
                captured_snapshot_id,
            )

            if str(baseline.chunk_set_id).strip() != snapshot.identity.chunk_set_id:
                raise GoldLabError(
                    "chunk_set_mismatch",
                    "baseline.chunk_set_id does not match resolved snapshot",
                )
            if str(baseline.corpus_id).strip() != snapshot.identity.corpus_id:
                raise GoldLabError(
                    "corpus_id_mismatch",
                    "baseline.corpus_id does not match resolved snapshot",
                )
            if str(baseline.corpus_name).strip() != workspace.backing_corpus_name:
                raise GoldLabError(
                    "corpus_name_mismatch",
                    "baseline.corpus_name does not match workspace.backing_corpus_name",
                )
            if snapshot.corpus_name != workspace.backing_corpus_name:
                raise GoldLabError(
                    "corpus_name_mismatch",
                    "resolved snapshot corpus_name does not match workspace",
                )

            validate_historical_chunk_identities(
                self.settings,
                baseline,
                corpus_name=workspace.backing_corpus_name,
                corpus_id=snapshot.identity.corpus_id,
                chunk_set_id=snapshot.identity.chunk_set_id,
                corpus_manifest_name=snapshot.identity.corpus_manifest,
            )

            bound_corpus_name = workspace.backing_corpus_name
            bound_corpus_id = snapshot.identity.corpus_id
            bound_chunk_set_id = snapshot.identity.chunk_set_id
            if experiment is not None:
                expected_binding = (
                    captured_workspace_id,
                    captured_revision,
                    captured_snapshot_id,
                    snapshot.identity.corpus_id,
                    snapshot.identity.chunk_set_id,
                    snapshot.identity.dense_index_id,
                    snapshot.identity.lexical_index_id,
                )
                if expected_binding != (
                    experiment.workspace_id,
                    experiment.workspace_revision,
                    experiment.snapshot_id,
                    experiment.corpus_id,
                    experiment.chunk_set_id,
                    experiment.dense_index_id,
                    experiment.lexical_index_id,
                ):
                    raise GoldLabError(
                        "experiment_binding_mismatch",
                        "saved execution binding mismatch",
                    )
                active_docs = {
                    source.document_id for source in workspace.sources if source.active
                }
                if not set(experiment.document_ids).issubset(active_docs):
                    raise GoldLabError(
                        "experiment_binding_mismatch",
                        "saved execution source scope mismatch",
                    )

        experiment_bytes: bytes | None = None
        if experiment is not None:

            def verify_experiment() -> None:
                try:
                    experiment.verify_index_manifests(self.settings)
                    experiment.verify_equivalence(self.settings)
                    experiment.verify_saved_records(self.settings)
                    for query in experiment.queries:
                        verify_requirement_evidence(self.settings, experiment, query)
                except (KeyError, TypeError, ValueError, OSError) as exc:
                    raise GoldLabError("experiment_package_invalid", str(exc)) from exc
                evidence_binding = experiment.evidence_binding()
                candidates = {
                    (candidate.chunk_id, candidate.document_id)
                    for case in baseline.cases
                    for candidate in case.candidates
                }
                verified_children: dict[str, str] = {}
                for chunk_id, document_id in candidates:
                    chunk, _, _ = resolve_historical_experiment_chunk(
                        self.settings,
                        evidence_binding,
                        chunk_id=chunk_id,
                        expected_document_id=document_id,
                    )
                    if chunk.kind.value != "child":
                        raise GoldLabError(
                            "experiment_package_invalid",
                            "arm occurrence is not a child",
                        )

                    verified_children[chunk_id] = chunk.document_id
                try:
                    experiment.validate_baseline(baseline, verified_children)
                except ValueError as exc:
                    raise GoldLabError("experiment_package_invalid", str(exc)) from exc

            verify_experiment()
            baseline = baseline.model_copy(deep=True)
            for case in baseline.cases:
                case.candidates.sort(key=lambda candidate: candidate.chunk_id)
            experiment_bytes = experiment.custody_bytes()

        designations = list(hard_call_designations or [])
        validate_hard_call_targets(
            campaign_id=cid,
            run=baseline,
            target_task_ids=[d.target_task_id for d in designations],
        )
        hard_calls = HardCallsArtifact(
            schema_version=HARD_CALLS_SCHEMA,
            campaign_id=cid,
            designation_contract=HARD_CALL_DESIGNATION_CONTRACT,
            designations=designations,
        )

        baseline_text = baseline.model_dump_json()
        created_at = datetime.now(tz=UTC)

        def _populate(staged: Path) -> None:
            (staged / "baseline").mkdir(parents=True, exist_ok=True)
            (staged / "ledger").mkdir(parents=True, exist_ok=True)
            (staged / "projection").mkdir(parents=True, exist_ok=True)
            baseline_path = staged / "baseline" / "authoring_run.json"
            atomic_write_text(baseline_path, baseline_text)
            staged_baseline = baseline_path.read_bytes()
            baseline_sha256 = hashlib.sha256(staged_baseline).hexdigest()
            campaign = GoldCampaign(
                campaign_id=cid,
                project_id=project.project_id,
                workspace_id=project.workspace_id,
                snapshot_id=captured_snapshot_id,
                chunk_set_id=bound_chunk_set_id,
                corpus_id=bound_corpus_id,
                corpus_name=bound_corpus_name,
                selection_policy=selection_policy,
                baseline_authoring_run_id=baseline.authoring_run_id,
                baseline_sha256=baseline_sha256,
                experiment_sha256=(
                    hashlib.sha256(experiment_bytes).hexdigest()
                    if experiment_bytes is not None
                    else None
                ),
                workspace_revision_at_creation=captured_revision,
                experiment_review_hold=experiment.review_hold
                if experiment is not None
                else False,
                created_at=created_at,
                status=GoldCampaignStatus.OPEN,
            )
            atomic_write_text(staged / "campaign.json", campaign.model_dump_json())
            if experiment_bytes is not None:
                atomic_write_text(staged / "experiment.json", experiment_bytes.decode())
            atomic_write_text(staged / "hard_calls.json", hard_calls.model_dump_json())

        staged: Path | None = None
        try:
            staged = stage_nested_directory(destination, _populate)
            if after_stage is not None:
                assert callable(after_stage)
                after_stage()

            # Frozen lock order: workspace lease -> project lease.
            with (
                WorkspaceMutationLease(self.settings, captured_workspace_id)
                if captured_workspace_id is not None
                else nullcontext(),
                GoldLabProjectLease(self.settings, project.project_id),
            ):
                if under_lease_hook is not None:
                    assert callable(under_lease_hook)
                    under_lease_hook()

                latest_project = self.store.get_project(project.project_id)
                if latest_project.status is not GoldProjectStatus.ACTIVE:
                    raise GoldLabError(
                        "project_archived",
                        "project not active at campaign commit",
                    )
                if latest_project.workspace_id != captured_workspace_id:
                    raise GoldLabError(
                        "project_workspace_changed",
                        "project workspace_id changed at campaign commit",
                    )
                if latest_project.project_type != captured_project_type:
                    raise GoldLabError(
                        "project_type_changed",
                        "project_type changed at campaign commit",
                    )
                if selection_policy.project_type != latest_project.project_type:
                    raise GoldLabError(
                        "selection_policy_project_type_mismatch",
                        "selection_policy.project_type must match project",
                    )

                if captured_workspace_id is not None:
                    latest_ws = self.workspace_store.get(captured_workspace_id)
                    if latest_ws.status is not WorkspaceStatus.ACTIVE:
                        raise GoldLabError(
                            "workspace_stale",
                            "workspace no longer ACTIVE before campaign publication",
                        )
                    if latest_ws.revision != captured_revision:
                        raise GoldLabError(
                            "workspace_revision_changed",
                            "workspace revision changed before campaign publication",
                        )
                    if latest_ws.current_snapshot_id != captured_snapshot_id:
                        raise GoldLabError(
                            "workspace_snapshot_changed",
                            "workspace current_snapshot_id changed before publication",
                        )

                if destination.exists():
                    raise GoldLabError(
                        "campaign_already_exists",
                        f"campaign already exists: {cid}",
                    )
                if experiment is not None:
                    verify_experiment()
                    if (staged / "experiment.json").read_bytes() != experiment_bytes:
                        raise GoldLabError(
                            "experiment_custody_failed", "staged execution changed"
                        )
                    if (
                        staged / "baseline" / "authoring_run.json"
                    ).read_bytes() != baseline_text.encode():
                        raise GoldLabError(
                            "experiment_custody_failed", "staged baseline changed"
                        )
                promote_staged_directory(staged, destination)
                staged = None
        finally:
            cleanup_staged_directory(staged)

        return self.store.get_campaign(cid)

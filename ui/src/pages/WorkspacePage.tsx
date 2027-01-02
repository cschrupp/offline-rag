import { formatDefinedIndicator } from "../features/indicators/catalog";
import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  addSources,
  conversationAction,
  conversationTurn,
  getCapabilities,
  getOperation,
  getWorkspace,
  listSources,
  removeSource,
  republishWorkspaceContext,
  renameSource,
  replaceSource,
} from "../api/client";
import { isApiError, userFacingErrorMessage } from "../api/errors";
import {
  IntentHandle,
  fingerprintAddSources,
  fingerprintRemoveSource,
  fingerprintRenameSource,
  fingerprintReplaceSource,
} from "../api/idempotency";
import { queryKeys } from "../api/queryKeys";
import type {
  ConversationActionLanguage,
  ConversationActionOperation,
  ConversationPriorTurn,
  ConversationTurnResponse,
  Operation,
  Source,
  WorkspaceCitation,
} from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { TextInput } from "../components/Field";
import { ModalDialog } from "../components/ModalDialog";
import { OperationProgress } from "../components/OperationProgress";
import { ResponsiveDrawer } from "../components/ResponsiveDrawer";
import { AskPanel } from "../features/ask/AskPanel";
import {
  loadDesktopRailState,
  saveDesktopRailState,
} from "../features/ask/desktopRailState";
import { KnowledgePanel } from "../features/knowledge/KnowledgePanel";
import { KnowledgeLibraryView } from "../features/knowledge/KnowledgeLibraryView";
import type { KnowledgeRecord } from "../features/knowledge/KnowledgePanel";
import { EvidencePanel } from "../features/ask/EvidencePanel";
import { SourceRail } from "../features/ask/SourceRail";
import type { PreviewTarget } from "../features/ask/SourcePreview";
import {
  SOURCE_STATE_STALE_MESSAGE,
  canAddSources,
  canMutateExistingSource,
  deriveSourceListPhase,
  headerSourceCountLabel,
  sourcesRecordsAvailable,
  workspaceStatusBadge,
} from "../features/workspaces/sourceLoadingState";
import {
  appendConversationPair,
  buildConversationActionWindow,
  buildResolverPriorTurns,
  chronologicalPairs,
  clearConversation,
  loadConversation,
  newPairId,
  toHistoryEntry,
  type ConversationHistoryEntry,
  type ConversationPair,
  type IncompleteUserTurn,
} from "../features/ask/conversationState";
import {
  reconcileSourceSelection,
  persistSourceSelection,
  selectAllSources,
  setSourceSelected,
  sourceIdsForQuery,
  type SourceSelectionMode,
} from "../features/ask/sourceSelection";
import { useNarrowLayout } from "../features/ask/useNarrowLayout";
import { MemoryReviewPanel } from "../features/training/MemoryReviewPanel";
import { TrainingToolbar } from "../features/training/TrainingToolbar";
import {
  HIDDEN_REVEAL,
  withRevealPatch,
  type RevealMap,
  type TurnRevealState,
} from "../features/training/revealState";
import {
  deleteTrainingPrompt,
  loadTrainingPrompts,
  saveTrainingPrompt,
  type SavedTrainingPrompt,
} from "../features/training/trainingPrompts";

type AskSubmit = {
  pairId: string;
  /** Immutable submission-time order key (ISO). */
  askedAt: string;
  question: string;
  selectedSourceIds: string[];
  selectedSourceNames: string[];
  mode: SourceSelectionMode;
  /** undefined = omit source_ids (all-active); [] would mean empty scope */
  sourceIds: string[] | undefined;
  preferredDocumentIds?: string[];
  priorTurns: ReturnType<typeof buildResolverPriorTurns>;
};

type ConversationActionSubmit = {
  pairId: string;
  askedAt: string;
  targetEntryId: string | null;
  operation: ConversationActionOperation;
  targetLanguage?: ConversationActionLanguage;
  targetAssistantIndex?: number;
  priorTurns: ConversationPriorTurn[];
};
import {
  forgetActiveOperation,
  isTerminalOperationStatus,
  rememberActiveOperation,
} from "../features/operations/activeOperations";
import { WorkspaceMetadataForm } from "../features/workspaces/WorkspaceMetadataForm";
import { WorkspaceDiagnosticsPanel } from "../features/workspaces/WorkspaceDiagnosticsPanel";
import {
  activeSourceBytes,
  formatBytes,
  formatMiB,
  formatTimestamp,
  type SourceCapacityLimits,
} from "../features/workspaces/format";
import {
  appendUniqueFiles,
  oversizedPdfUploadMessage,
  validateUploadSelection,
} from "../features/workspaces/uploadStaging";

type PendingPhase = "idle" | "uploading" | "operation" | "terminal_error";

function isPdfUpload(file: File): boolean {
  return file.type === "application/pdf" || /\.pdf$/i.test(file.name);
}

/** Frozen Add Sources submission — never rebuilt from live workspace on retry. */
export type AddSourcesIntent = {
  workspaceId: string;
  expectedRevision: number;
  files: File[];
  nativeStructureCapturePolicy: "disabled" | "fresh_pdf_conversion";
  fingerprint: string;
  idempotencyKey: string;
};

function limitsFromCapabilities(
  caps: {
    transport_limits?: {
      max_files_per_upload_request: number;
      max_bytes_per_uploaded_file: number;
      max_bytes_per_upload_request: number;
    };
    workspace_capacity?: {
      max_active_sources: number | null;
      max_searchable_child_chunks: number | null;
      max_active_source_bytes?: number | null;
    };
    large_pdf?: {
      effective_max_bytes: number;
      runtime_eligible: boolean;
    };
    source_limits: {
      max_active_sources: number | null;
      max_bytes_per_source: number;
      max_active_source_bytes: number;
    };
  } | undefined,
): SourceCapacityLimits | null {
  if (!caps) return null;
  const transport = caps.transport_limits;
  return {
    maxFilesPerUploadRequest:
      transport?.max_files_per_upload_request ?? 32,
    maxBytesPerUploadedFile:
      transport?.max_bytes_per_uploaded_file ??
      caps.source_limits.max_bytes_per_source,
    maxBytesPerPdfSource:
      caps.large_pdf?.effective_max_bytes ??
      transport?.max_bytes_per_uploaded_file ??
      caps.source_limits.max_bytes_per_source,
    maxBytesPerUploadRequest:
      transport?.max_bytes_per_upload_request ??
      caps.source_limits.max_active_source_bytes,
    maxActiveSources:
      caps.workspace_capacity?.max_active_sources ??
      caps.source_limits.max_active_sources,
    maxActiveSourceBytes:
      caps.workspace_capacity?.max_active_source_bytes ?? null,
    largePdfRuntimeEligible: caps.large_pdf?.runtime_eligible ?? false,
  };
}

export function WorkspacePage() {
  const { workspaceId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const handledTerminalOps = useRef(new Set<string>());
  const addIntent = useRef(IntentHandle.newIntent());
  const renameIntent = useRef(IntentHandle.newIntent());
  const replaceIntent = useRef(IntentHandle.newIntent());
  const contextIntent = useRef(IntentHandle.newIntent());
  const removeIntent = useRef(IntentHandle.newIntent());

  const workspaceQuery = useQuery({
    queryKey: queryKeys.workspace(workspaceId),
    queryFn: ({ signal }) => getWorkspace(workspaceId, signal),
    enabled: Boolean(workspaceId),
  });

  const sourcesQuery = useQuery({
    queryKey: queryKeys.workspaceSources(workspaceId),
    queryFn: ({ signal }) => listSources(workspaceId, signal),
    enabled: Boolean(workspaceId),
  });

  const capabilitiesQuery = useQuery({
    queryKey: queryKeys.capabilities,
    queryFn: ({ signal }) => getCapabilities(signal),
  });

  const workspace = workspaceQuery.data;
  const sourcePayloadAvailable = sourcesQuery.data !== undefined;
  const sources = sourcesQuery.data?.sources ?? [];
  const limits = limitsFromCapabilities(capabilitiesQuery.data);
  const sourcePrioritization = capabilitiesQuery.data?.source_prioritization === true;
  const [preferredSources, setPreferredSources] = useState<string[]>([]);
  const sourcePhase = workspace
    ? deriveSourceListPhase({
        workspace,
        sourcePayloadAvailable,
        sourcesFailed: sourcesQuery.isError,
        sources,
      })
    : "loading";
  const askSourcesReady = sourcesRecordsAvailable(sourcePhase);
  const addSourcesAllowed = canAddSources(sourcePhase);
  const existingSourceMutationsAllowed = canMutateExistingSource(sourcePhase);

  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [addError, setAddError] = useState<string | null>(null);
  const [addOpen, setAddOpen] = useState(false);
  const [addSourcesIntent, setAddSourcesIntent] =
    useState<AddSourcesIntent | null>(null);
  const [addAmbiguous, setAddAmbiguous] = useState(false);
  /** After cancel: block Add until workspace/source refetch settles. */
  const [addCancelReconciling, setAddCancelReconciling] = useState(false);
  const [addFileInputKey, setAddFileInputKey] = useState(0);
  const [captureNativeStructureOnFreshPdf, setCaptureNativeStructureOnFreshPdf] =
    useState(false);
  const addUploadAbortRef = useRef<AbortController | null>(null);
  const [editWorkspaceOpen, setEditWorkspaceOpen] = useState(false);

  const [renameTarget, setRenameTarget] = useState<Source | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [renameError, setRenameError] = useState<string | null>(null);

  const [replaceTarget, setReplaceTarget] = useState<Source | null>(null);
  const [replaceFile, setReplaceFile] = useState<File | null>(null);
  const [captureNativeStructureOnReplace, setCaptureNativeStructureOnReplace] =
    useState(false);
  const [replaceError, setReplaceError] = useState<string | null>(null);

  const [removeTarget, setRemoveTarget] = useState<Source | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);

  const [pendingPhase, setPendingPhase] = useState<PendingPhase>("idle");
  const [activeOperationId, setActiveOperationId] = useState<string | null>(
    null,
  );
  const [operationLabel, setOperationLabel] = useState<string | undefined>();

  const [selectedSourceIds, setSelectedSourceIds] = useState<string[]>([]);
  const [selectionMode, setSelectionMode] =
    useState<SourceSelectionMode>("all");
  const [selectionSyncKey, setSelectionSyncKey] = useState("");
  const [question, setQuestion] = useState("");
  const [showKnowledge, setShowKnowledge] = useState(false);
  const [contextUpgrade, setContextUpgrade] = useState<{
    workspaceId: string;
    revision: number;
  } | null>(null);
  const [contextUpgradeError, setContextUpgradeError] = useState<string | null>(null);
  const [askError, setAskError] = useState<string | null>(null);
  const [conversationActionError, setConversationActionError] =
    useState<string | null>(null);
  const [conflictHint, setConflictHint] = useState<string | null>(null);
  const [settingsHint, setSettingsHint] = useState(false);
  const [recallPairs, setRecallPairs] = useState<ConversationPair[]>([]);
  const [pairs, setPairs] = useState<ConversationPair[]>(() =>
    workspaceId ? loadConversation(workspaceId) : [],
  );
  const [historyWorkspaceId, setHistoryWorkspaceId] = useState(workspaceId);
  const [activeEntryId, setActiveEntryId] = useState<string | null>(() =>
    workspaceId ? (loadConversation(workspaceId)[0]?.pairId ?? null) : null,
  );
  const [incompleteTurns, setIncompleteTurns] = useState<IncompleteUserTurn[]>(
    [],
  );
  const [selectedCitation, setSelectedCitation] =
    useState<WorkspaceCitation | null>(null);
  const [previewTarget, setPreviewTarget] = useState<PreviewTarget | null>(
    null,
  );
  const [sourcesDrawerOpen, setSourcesDrawerOpen] = useState(false);
  const [evidenceDrawerOpen, setEvidenceDrawerOpen] = useState(false);
  const [diagnosticsDrawerOpen, setDiagnosticsDrawerOpen] = useState(false);
  const [diagnosticsOverride, setDiagnosticsOverride] = useState<{
    traceId: string;
    question: string;
  } | null>(null);
  const [sourcesRailExpanded, setSourcesRailExpanded] = useState(
    () => loadDesktopRailState().sourcesExpanded,
  );
  const [evidenceRailExpanded, setEvidenceRailExpanded] = useState(
    () => loadDesktopRailState().evidenceExpanded,
  );
  const [trainingMode, setTrainingMode] = useState(false);
  const [memoryReviewOpen, setMemoryReviewOpen] = useState(false);
  const [knowledgeLibraryOpen, setKnowledgeLibraryOpen] = useState(false);
  const [studyLaunch, setStudyLaunch] = useState<{
    topic: string;
    sourceIds: string[];
    initialNames?: string[];
    revision?: KnowledgeRecord;
  } | null>(null);
  const [presentationMode, setPresentationMode] = useState(false);
  const [revealMap, setRevealMap] = useState<RevealMap>({});
  const [savedPrompts, setSavedPrompts] = useState<SavedTrainingPrompt[]>(() =>
    workspaceId ? loadTrainingPrompts(workspaceId) : [],
  );
  const presentationRailSnapshot = useRef<{
    sourcesExpanded: boolean;
    evidenceExpanded: boolean;
  } | null>(null);
  const presentationModeRef = useRef(false);
  const trainingModeRef = useRef(false);
  const isNarrowLayout = useNarrowLayout();

  useEffect(() => {
    presentationModeRef.current = presentationMode;
  }, [presentationMode]);

  useEffect(() => {
    trainingModeRef.current = trainingMode;
  }, [trainingMode]);

  function setSourcesRailExpandedPersisted(expanded: boolean) {
    setSourcesRailExpanded(expanded);
    if (presentationModeRef.current) return;
    saveDesktopRailState({
      sourcesExpanded: expanded,
      evidenceExpanded: evidenceRailExpanded,
    });
  }

  function setEvidenceRailExpandedPersisted(expanded: boolean) {
    setEvidenceRailExpanded(expanded);
    if (presentationModeRef.current) return;
    saveDesktopRailState({
      sourcesExpanded: sourcesRailExpanded,
      evidenceExpanded: expanded,
    });
  }

  function exitPresentationMode() {
    presentationModeRef.current = false;
    setPresentationMode(false);
    if (document.fullscreenElement && document.exitFullscreen) {
      void document.exitFullscreen().catch(() => undefined);
    }
    const snapshot = presentationRailSnapshot.current;
    presentationRailSnapshot.current = null;
    if (snapshot) {
      setSourcesRailExpanded(snapshot.sourcesExpanded);
      setEvidenceRailExpanded(snapshot.evidenceExpanded);
    }
  }

  function enterPresentationMode() {
    if (presentationModeRef.current) return;
    presentationRailSnapshot.current = {
      sourcesExpanded: sourcesRailExpanded,
      evidenceExpanded: evidenceRailExpanded,
    };
    presentationModeRef.current = true;
    setPresentationMode(true);
    setSourcesRailExpanded(false);
    setEvidenceRailExpanded(false);
    const root = document.documentElement;
    if (root.requestFullscreen) {
      void root.requestFullscreen().catch(() => undefined);
    }
  }

  function togglePresentationMode() {
    if (presentationModeRef.current) {
      exitPresentationMode();
    } else {
      enterPresentationMode();
    }
  }

  function enterTrainingMode(launch?: {
    topic: string;
    sourceIds: string[];
    initialNames?: string[];
    revision?: KnowledgeRecord;
  }) {
    setStudyLaunch(launch ?? null);
    if (launch) setMemoryReviewOpen(true);
    setTrainingMode(true);
    setSavedPrompts(loadTrainingPrompts(workspaceId));
    // Explicit seed: answered turns start fully hidden before any patch (C-R1).
    setRevealMap((prev) => {
      const next: RevealMap = { ...prev };
      for (const pair of pairs) {
        if (
          String(pair.response.status) === "answered" &&
          next[pair.pairId] == null
        ) {
          next[pair.pairId] = { ...HIDDEN_REVEAL };
        }
      }
      return next;
    });
  }

  function exitTrainingMode() {
    if (presentationModeRef.current) {
      exitPresentationMode();
    }
    setTrainingMode(false);
    setMemoryReviewOpen(false);
    setStudyLaunch(null);
  }

  function launchStudyMaterial(topic: string, sourceIds: string[], names?: string[], revision?: KnowledgeRecord) {
    enterTrainingMode({ topic, sourceIds, initialNames: names, revision });
  }

  function namesFromEntry(entry: ConversationHistoryEntry): string[] {
    const text = `${entry.question}\n${entry.response.answer ?? ""}`;
    return [...new Set(text.match(/\b[A-Z][A-Z0-9-]{2,}(?:\s+[A-Z][A-Z0-9-]{2,})*\b/g) ?? [])].slice(0, 3);
  }

  function patchReveal(entryId: string, patch: Partial<TurnRevealState>) {
    setRevealMap((prev) =>
      withRevealPatch(prev, entryId, patch, HIDDEN_REVEAL),
    );
    if (patch.evidence === true) {
      // C-R2: Reveal evidence targets this turn as Evidence/provenance context.
      setActiveEntryId(entryId);
      const pair = pairs.find((row) => row.pairId === entryId);
      if (pair) {
        const first = pair.response.citations[0] ?? null;
        setSelectedCitation(first);
        if (first) {
          setPreviewTarget({
            kind: "citation",
            workspaceId,
            citation: first,
            workspaceRevision: pair.response.workspace_revision,
            querySnapshotId: pair.response.snapshot_id,
          });
        } else {
          setPreviewTarget(null);
        }
      }
      if (isNarrowLayout) {
        setSourcesDrawerOpen(false);
        setEvidenceDrawerOpen(true);
      } else if (!evidenceRailExpanded) {
        setEvidenceRailExpandedPersisted(true);
      }
    }
  }

  if (historyWorkspaceId !== workspaceId) {
    const loaded = workspaceId ? loadConversation(workspaceId) : [];
    setHistoryWorkspaceId(workspaceId);
    setPairs(loaded);
    setRecallPairs([]);
    setMemoryReviewOpen(false);
    setActiveEntryId(loaded[0]?.pairId ?? null);
    setSelectedCitation(loaded[0]?.response.citations[0] ?? null);
    setPreviewTarget(null);
    setIncompleteTurns([]);
    setQuestion("");
    setAskError(null);
    setConflictHint(null);
    setSelectionSyncKey("");
    setSelectionMode("all");
    setSourcesDrawerOpen(false);
    setEvidenceDrawerOpen(false);
    setRevealMap({});
    setSavedPrompts(workspaceId ? loadTrainingPrompts(workspaceId) : []);
    setPresentationMode(false);
  }

  useEffect(() => {
    // Drop presentation rail snapshot when the workspace identity changes.
    presentationRailSnapshot.current = null;
  }, [workspaceId]);

  if (!isNarrowLayout && (sourcesDrawerOpen || evidenceDrawerOpen)) {
    setSourcesDrawerOpen(false);
    setEvidenceDrawerOpen(false);
  }

  const activeSources = sourcesQuery.data?.sources ?? [];
  const selectionKey = `${workspaceId}:${activeSources
    .map((source) => source.source_id)
    .join(",")}`;
  if (sourcesQuery.data && selectionSyncKey !== selectionKey) {
    const next = reconcileSourceSelection(workspaceId, activeSources);
    setSelectionSyncKey(selectionKey);
    setSelectedSourceIds(next.selectedSourceIds);
    setSelectionMode(next.mode);
  }

  if (
    previewTarget?.kind === "source" &&
    sourcesQuery.data &&
    !activeSources.some((source) => source.source_id === previewTarget.sourceId)
  ) {
    setPreviewTarget(null);
  }

  function settleTerminalOperation(operation: Operation) {
    if (handledTerminalOps.current.has(operation.operation_id)) return;
    handledTerminalOps.current.add(operation.operation_id);
    const status = String(operation.status).toLowerCase();
    void queryClient.invalidateQueries({
      queryKey: queryKeys.workspace(workspaceId),
    });
    void queryClient.invalidateQueries({
      queryKey: queryKeys.workspaceSources(workspaceId),
    });
    void queryClient.invalidateQueries({ queryKey: queryKeys.workspaces });
    if (status === "succeeded") {
      if (operation.kind === "workspace_context_republish") {
        setContextUpgrade(null);
        setAskError(null);
      }
      forgetActiveOperation(operation.operation_id);
      setPendingPhase("idle");
      return;
    }
    if (status === "failed" || status === "interrupted") {
      // Global ActiveOperationsBootstrap owns transient failure presentation.
      setPendingPhase("idle");
      setActiveOperationId(null);
      return;
    }
    setPendingPhase("idle");
  }

  const operationQuery = useQuery({
    queryKey: activeOperationId
      ? queryKeys.operation(activeOperationId)
      : ["operation", "none"],
    queryFn: async ({ signal }) => {
      const op = await getOperation(activeOperationId!, signal);
      if (isTerminalOperationStatus(String(op.status))) {
        queueMicrotask(() => settleTerminalOperation(op));
      }
      return op;
    },
    enabled: Boolean(activeOperationId),
    refetchInterval: (query) => {
      const op = query.state.data;
      if (op && isTerminalOperationStatus(String(op.status))) {
        queueMicrotask(() => settleTerminalOperation(op));
        return false;
      }
      return 100;
    },
  });

  function beginOperation(operation: Operation, label: string) {
    rememberActiveOperation({
      operation_id: operation.operation_id,
      workspace_id: operation.workspace_id,
      kind: String(operation.kind),
      label,
    });
    setOperationLabel(label);
    setActiveOperationId(operation.operation_id);
    setPendingPhase("operation");
    queryClient.setQueryData(
      queryKeys.operation(operation.operation_id),
      operation,
    );
    if (isTerminalOperationStatus(String(operation.status))) {
      queueMicrotask(() => settleTerminalOperation(operation));
    }
  }

  const contextUpgradeMutation = useMutation({
    mutationFn: (revision: number) =>
      republishWorkspaceContext({
        workspaceId,
        revision,
        idempotencyKey: contextIntent.current.prepare(
          JSON.stringify([workspaceId, revision]),
        ),
      }),
    retry: false,
    onSuccess: (operation) => {
      contextIntent.current.reset();
      beginOperation(operation, "Update workspace context");
    },
    onError: (error) => {
      handleConflict(error);
      setContextUpgradeError(userFacingErrorMessage(error));
    },
  });

  function handleConflict(error: unknown): boolean {
    if (isApiError(error) && error.code === "workspace_conflict") {
      void queryClient.invalidateQueries({
        queryKey: queryKeys.workspace(workspaceId),
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.workspaceSources(workspaceId),
      });
      return true;
    }
    return false;
  }

  function clearAddUploadTransport() {
    addUploadAbortRef.current = null;
  }

  function abandonAddSourcesIntent() {
    addUploadAbortRef.current?.abort();
    clearAddUploadTransport();
    setAddSourcesIntent(null);
    setAddAmbiguous(false);
    addIntent.current.reset();
  }

  function cancelAddUpload() {
    const controller = addUploadAbortRef.current;
    if (controller && !controller.signal.aborted) {
      controller.abort();
    }
  }

  function closeAddSourcesModal() {
    if (pendingPhase === "uploading" || addMutation.isPending) {
      cancelAddUpload();
    }
    setAddSourcesIntent(null);
    setAddAmbiguous(false);
    setAddCancelReconciling(false);
    addIntent.current.reset();
    clearAddUploadTransport();
    setSelectedFiles([]);
    setCaptureNativeStructureOnFreshPdf(false);
    setAddFileInputKey((key) => key + 1);
    setAddError(null);
    setAddOpen(false);
    setPendingPhase((phase) => (phase === "uploading" ? "idle" : phase));
  }

  const addMutation = useMutation({
    mutationFn: async (intent: AddSourcesIntent) => {
      if (!canAddSources(sourcePhase)) {
        throw new Error(SOURCE_STATE_STALE_MESSAGE);
      }
      const controller = new AbortController();
      addUploadAbortRef.current = controller;
      setPendingPhase("uploading");
      setAddAmbiguous(false);
      try {
        return await addSources({
          workspaceId: intent.workspaceId,
          files: intent.files,
          revision: intent.expectedRevision,
          idempotencyKey: intent.idempotencyKey,
          nativeStructureCapturePolicy: intent.nativeStructureCapturePolicy,
          signal: controller.signal,
        });
      } finally {
        if (addUploadAbortRef.current === controller) {
          clearAddUploadTransport();
        }
      }
    },
    onSuccess: (operation) => {
      beginOperation(operation, "Add sources");
      setSelectedFiles([]);
      setCaptureNativeStructureOnFreshPdf(false);
      setAddOpen(false);
      setAddSourcesIntent(null);
      setAddAmbiguous(false);
      setAddError(null);
      addIntent.current.reset();
    },
    onError: (error) => {
      setPendingPhase("idle");
      setAddError(userFacingErrorMessage(error));

      if (isApiError(error) && error.code === "request_aborted") {
        // Cancel is not a safe-retry surface. Abort cannot prove the server
        // lost the race, so do not leave the same files preselected under a
        // freshly reset idempotency key (would enable one-click duplicate).
        setAddAmbiguous(false);
        setAddSourcesIntent(null);
        addIntent.current.reset();
        setSelectedFiles([]);
        setAddFileInputKey((key) => key + 1);
        setAddCancelReconciling(true);
        void Promise.all([
          queryClient.invalidateQueries({
            queryKey: queryKeys.workspace(workspaceId),
          }),
          queryClient.invalidateQueries({
            queryKey: queryKeys.workspaceSources(workspaceId),
          }),
        ]).finally(() => {
          setAddCancelReconciling(false);
        });
        return;
      }

      void queryClient.invalidateQueries({
        queryKey: queryKeys.workspace(workspaceId),
      });
      void queryClient.invalidateQueries({
        queryKey: queryKeys.workspaceSources(workspaceId),
      });

      if (isApiError(error) && error.code === "upload_transport_interrupted") {
        // Keep frozen intent for explicit "Retry safely".
        setAddAmbiguous(true);
        return;
      }

      if (
        handleConflict(error) ||
        (isApiError(error) && error.kind !== "network")
      ) {
        setAddAmbiguous(false);
        setAddSourcesIntent(null);
        addIntent.current.reset();
      }
    },
  });

  function submitAddSourcesIntent(intent: AddSourcesIntent) {
    if (!canAddSources(sourcePhase)) {
      setAddError(SOURCE_STATE_STALE_MESSAGE);
      return;
    }
    setAddSourcesIntent(intent);
    setAddError(null);
    setOperationLabel("Add sources");
    addMutation.mutate(intent);
  }

  function retryAddSourcesSafely() {
    if (!addSourcesIntent || addMutation.isPending) return;
    if (!canAddSources(sourcePhase)) {
      setAddError(SOURCE_STATE_STALE_MESSAGE);
      return;
    }
    setAddError(null);
    setOperationLabel("Add sources");
    addMutation.mutate(addSourcesIntent);
  }

  const renameMutation = useMutation({
    mutationFn: () => {
      if (!canMutateExistingSource(sourcePhase)) {
        throw new Error(SOURCE_STATE_STALE_MESSAGE);
      }
      if (!workspace || !renameTarget) throw new Error("Missing rename target");
      const displayName = renameValue.trim();
      const key = renameIntent.current.prepare(
        fingerprintRenameSource({
          workspaceId,
          sourceId: renameTarget.source_id,
          revision: workspace.revision,
          displayName,
        }),
      );
      return renameSource({
        workspaceId,
        sourceId: renameTarget.source_id,
        displayName,
        revision: workspace.revision,
        idempotencyKey: key,
      });
    },
    onSuccess: async () => {
      setRenameTarget(null);
      setRenameError(null);
      renameIntent.current.reset();
      await queryClient.invalidateQueries({
        queryKey: queryKeys.workspace(workspaceId),
      });
      await queryClient.invalidateQueries({
        queryKey: queryKeys.workspaceSources(workspaceId),
      });
    },
    onError: (error) => {
      setRenameError(userFacingErrorMessage(error));
      if (handleConflict(error) || (isApiError(error) && error.kind !== "network")) {
        renameIntent.current.reset();
      }
    },
  });

  const replaceMutation = useMutation({
    mutationFn: async () => {
      if (!canMutateExistingSource(sourcePhase)) {
        throw new Error(SOURCE_STATE_STALE_MESSAGE);
      }
      if (!workspace || !replaceTarget || !replaceFile) {
        throw new Error("Missing replace target");
      }
      const key = replaceIntent.current.prepare(
        fingerprintReplaceSource({
          workspaceId,
          sourceId: replaceTarget.source_id,
          revision: workspace.revision,
          file: replaceFile,
          nativeStructureCapturePolicy: captureNativeStructureOnReplace
            ? "fresh_pdf_conversion"
            : "disabled",
        }),
      );
      return replaceSource({
        workspaceId,
        sourceId: replaceTarget.source_id,
        file: replaceFile,
        revision: workspace.revision,
        idempotencyKey: key,
        nativeStructureCapturePolicy: captureNativeStructureOnReplace
          ? "fresh_pdf_conversion"
          : "disabled",
      });
    },
    onSuccess: (operation) => {
      beginOperation(operation, "Replace source");
      setReplaceTarget(null);
      setReplaceFile(null);
      setCaptureNativeStructureOnReplace(false);
      replaceIntent.current.reset();
    },
    onError: (error) => {
      setPendingPhase("idle");
      setReplaceError(userFacingErrorMessage(error));
      if (handleConflict(error) || (isApiError(error) && error.kind !== "network")) {
        replaceIntent.current.reset();
      }
    },
  });

  const removeMutation = useMutation({
    mutationFn: async () => {
      if (!canMutateExistingSource(sourcePhase)) {
        throw new Error(SOURCE_STATE_STALE_MESSAGE);
      }
      if (!workspace || !removeTarget) throw new Error("Missing remove target");
      setRemoveError(null);
      const key = removeIntent.current.prepare(
        fingerprintRemoveSource({
          workspaceId,
          sourceId: removeTarget.source_id,
          revision: workspace.revision,
        }),
      );
      return removeSource({
        workspaceId,
        sourceId: removeTarget.source_id,
        revision: workspace.revision,
        idempotencyKey: key,
      });
    },
    onSuccess: (operation) => {
      beginOperation(operation, "Remove source");
      setRemoveTarget(null);
      removeIntent.current.reset();
    },
    onError: (error) => {
      setRemoveError(userFacingErrorMessage(error));
      if (handleConflict(error) || (isApiError(error) && error.kind !== "network")) {
        removeIntent.current.reset();
      }
    },
  });

  const askMutation = useMutation({
    mutationFn: (submit: AskSubmit) =>
      conversationTurn({
        workspaceId,
        question: submit.question,
        sourceIds: submit.sourceIds,
        preferredDocumentIds: submit.preferredDocumentIds,
        priorTurns: submit.priorTurns,
      }),
    retry: false,
    onSuccess: (response, submit) => {
      setAskError(null);
      setConflictHint(null);
      setSettingsHint(false);
      setIncompleteTurns((prev) =>
        prev.filter((turn) => turn.pairId !== submit.pairId),
      );
      const pair: ConversationPair = {
        pairId: submit.pairId,
        askedAt: submit.askedAt,
        question: submit.question,
        selectedSourceIds: submit.selectedSourceIds,
        selectedSourceNames: submit.selectedSourceNames,
        selectionMode: submit.mode,
        response,
      };
      if (response.memory_recall) {
        setRecallPairs((previous) => [pair, ...previous].slice(0, 6));
        setActiveEntryId(null);
        setSelectedCitation(null);
        setPreviewTarget(null);
        return;
      }
      const next = appendConversationPair(workspaceId, pair);
      setPairs(next);
      setActiveEntryId(pair.pairId);
      if (
        trainingModeRef.current &&
        String(response.status) === "answered"
      ) {
        // Seed before paint of answered content — fail closed for new training turns.
        setRevealMap((prev) => ({
          ...prev,
          [pair.pairId]: { ...HIDDEN_REVEAL },
        }));
      }
      if (response.status === "answered") {
        void queryClient.invalidateQueries({ queryKey: queryKeys.workspaceKnowledge(workspaceId) });
      }
      const first = response.citations[0] ?? null;
      setSelectedCitation(first);
      if (first) {
        setPreviewTarget({
          kind: "citation",
          workspaceId,
          citation: first,
          workspaceRevision: response.workspace_revision,
          querySnapshotId: response.snapshot_id,
        });
      } else {
        setPreviewTarget(null);
      }
    },
    onError: (error, submit) => {
      setContextUpgrade(
        isApiError(error) &&
        error.details?.reason === "context_config_stale" &&
        workspace
          ? { workspaceId, revision: workspace.revision }
          : null,
      );
      setContextUpgradeError(null);
      const message = userFacingErrorMessage(error);
      // A2-D10: submitted user turn remains immutable display content.
      setIncompleteTurns((prev) =>
        prev.map((turn) =>
          turn.pairId === submit.pairId
            ? {
                ...turn,
                status: "failed",
                errorMessage: message,
                failure: isApiError(error)
                  ? {
                      code: error.code,
                      traceId: error.traceId,
                      retryable: error.retryable,
                    }
                  : undefined,
              }
            : turn,
        ),
      );
      if (isApiError(error) && error.code === "workspace_conflict") {
        setConflictHint(
          "The workspace changed while this question was running. Sources were refreshed; review the selection and ask again.",
        );
        setAskError(null);
        void queryClient.invalidateQueries({
          queryKey: queryKeys.workspace(workspaceId),
        });
        void queryClient.invalidateQueries({
          queryKey: queryKeys.workspaceSources(workspaceId),
        });
        return;
      }
      setConflictHint(null);
      setAskError(message);
      setSettingsHint(
        isApiError(error) &&
          (error.code.includes("generation") ||
            error.code.includes("settings") ||
            error.code === "service_unavailable"),
      );
    },
  });

  const conversationActionMutation = useMutation({
    mutationFn: (submit: ConversationActionSubmit) =>
      conversationAction({
        workspaceId,
        operation: submit.operation,
        priorTurns: submit.priorTurns,
        targetAssistantIndex: submit.targetAssistantIndex,
        targetLanguage: submit.targetLanguage,
      }),
    retry: false,
    onSuccess: (response, submit) => {
      setConversationActionError(null);
      const pair: ConversationPair = {
        pairId: submit.pairId,
        askedAt: submit.askedAt,
        // The API supplies fixed application-owned synthetic user text.
        question: response.question,
        // Explicit conversation actions do not consume or cite selected sources.
        selectedSourceIds: [],
        selectedSourceNames: [],
        selectionMode: "all",
        response,
      };
      const next = appendConversationPair(workspaceId, pair);
      setPairs(next);
      setActiveEntryId(pair.pairId);
      setSelectedCitation(null);
      setPreviewTarget(null);
      if (trainingModeRef.current && response.status === "answered") {
        setRevealMap((prev) => ({
          ...prev,
          [pair.pairId]: { ...HIDDEN_REVEAL },
        }));
      }
    },
    onError: (error) => {
      setConversationActionError(userFacingErrorMessage(error));
    },
  });

  function submitConversationAction(
    targetEntryId: string | null,
    operation: ConversationActionOperation,
    targetLanguage?: ConversationActionLanguage,
  ) {
    if (askMutation.isPending || conversationActionMutation.isPending) return;
    const chronological = chronologicalPairs(pairs);
    const actionWindow = buildConversationActionWindow(chronological);
    let targetAssistantIndex: number | undefined;
    if (targetEntryId !== null) {
      targetAssistantIndex =
        actionWindow.assistantIndexByPairId.get(targetEntryId);
      if (targetAssistantIndex === undefined) return;
    } else if (
      operation !== "summarize_recent_conversation" ||
      actionWindow.priorTurns.length === 0
    ) {
      return;
    }

    setConversationActionError(null);
    setAskError(null);
    conversationActionMutation.mutate({
      pairId: newPairId(),
      askedAt: new Date().toISOString(),
      targetEntryId,
      operation,
      targetLanguage,
      targetAssistantIndex,
      priorTurns: actionWindow.priorTurns,
    });
  }

  function canAskWithoutSources(value: string) {
    return !trainingMode && /^(?:synthesize what (?:i|we) learned (?:about|on) |(?:please )?(?:(?:what (?:did|have) (?:i|we) (?:learn|learned|discuss|discussed|study|studied))|(?:(?:summarize|recall|review|tell me) what (?:i|we)(?: have|'ve)? (?:learned|discussed|studied))|(?:(?:recall|show me) (?:my |the )?(?:saved )?(?:study aid|mnemonic) )))/i.test(value.trim());
  }

  function canRetryQuestion(turn: IncompleteUserTurn) {
    return !trainingMode && askSourcesReady && !askMutation.isPending &&
      !conversationActionMutation.isPending && Boolean(turn.failure?.retryable) &&
      turn.selectedSourceIds.every((id) => sources.some((source) => source.source_id === id));
  }

  function submitAsk(retry?: IncompleteUserTurn) {
    if (retry && !canRetryQuestion(retry)) return;
    const trimmed = (retry?.question ?? question).trim();
    if (
      ((!askSourcesReady || (retry?.selectedSourceIds ?? selectedSourceIds).length === 0) &&
        !canAskWithoutSources(trimmed)) ||
      trimmed.length === 0 ||
      askMutation.isPending ||
      conversationActionMutation.isPending
    ) {
      return;
    }
    const submittedIds = (retry?.selectedSourceIds ?? selectedSourceIds).slice();
    const submittedNames = sources
      .filter((source) => submittedIds.includes(source.source_id))
      .map((source) => source.display_name);
    const submittedMode = retry ? "subset" : selectionMode;
    const pairId = newPairId();
    const askedAt = new Date().toISOString();
    // Only completed pairs enter resolver context — never failed/incomplete.
    const priorTurns = buildResolverPriorTurns(chronologicalPairs(pairs));
    const preferredDocumentIds = sources.flatMap((source) =>
      source.document_id && submittedIds.includes(source.source_id) &&
      preferredSources.includes(source.source_id) ? [source.document_id] : []
    );
    const submit: AskSubmit = {
      preferredDocumentIds: sourcePrioritization && preferredDocumentIds.length
        ? [...new Set(preferredDocumentIds)] : undefined,
      pairId,
      askedAt,
      question: trimmed,
      selectedSourceIds: submittedIds,
      selectedSourceNames: submittedNames,
      mode: submittedMode,
      sourceIds: retry ? submittedIds : askSourcesReady && submittedIds.length > 0
        ? sourceIdsForQuery(sources, submittedIds, submittedMode)
        : [],
      priorTurns,
    };
    setAskError(null);
    setConflictHint(null);
    if (!retry) setQuestion("");
    setIncompleteTurns((prev) => [
      ...prev,
      {
        pairId,
        askedAt,
        question: trimmed,
        selectedSourceIds: submittedIds,
        selectedSourceNames: submittedNames,
        selectionMode: submittedMode,
        status: "pending",
      },
    ]);
    askMutation.mutate(submit);
  }

  function startNewConversation() {
    if (askMutation.isPending || conversationActionMutation.isPending) return;
    clearConversation(workspaceId);
    setRecallPairs([]);
    setPairs([]);
    setActiveEntryId(null);
    setSelectedCitation(null);
    setPreviewTarget(null);
    setIncompleteTurns([]);
    setAskError(null);
    setConflictHint(null);
    setQuestion("");
  }

  function closeSourcesDrawerThen(action: () => void) {
    setSourcesDrawerOpen(false);
    queueMicrotask(action);
  }

  function validateStagedUpload(files: File[]) {
    return validateUploadSelection({
      files,
      limits,
      existingSourceCount: sources.length,
      existingSourceBytes: activeSourceBytes(sources),
    });
  }

  function onAddSubmit(event: FormEvent) {
    event.preventDefault();
    if (
      !workspace ||
      addMutation.isPending ||
      pendingPhase === "uploading" ||
      addCancelReconciling
    ) {
      return;
    }
    if (!canAddSources(sourcePhase)) {
      setAddError(SOURCE_STATE_STALE_MESSAGE);
      return;
    }
    if (addAmbiguous && addSourcesIntent) {
      // Unresolved ambiguous intent must be retried or explicitly abandoned.
      return;
    }
    const validation = validateStagedUpload(selectedFiles);
    if (
      validation.fileErrors.some(Boolean) ||
      validation.aggregateErrors.length > 0
    ) {
      return;
    }
    const fingerprint = fingerprintAddSources({
      workspaceId,
      revision: workspace.revision,
      files: selectedFiles,
      nativeStructureCapturePolicy:
        captureNativeStructureOnFreshPdf && selectedFiles.some(isPdfUpload)
        ? "fresh_pdf_conversion"
        : "disabled",
    });
    const idempotencyKey = addIntent.current.prepare(fingerprint);
    const intent: AddSourcesIntent = {
      workspaceId,
      expectedRevision: workspace.revision,
      files: selectedFiles,
      nativeStructureCapturePolicy:
        captureNativeStructureOnFreshPdf && selectedFiles.some(isPdfUpload)
        ? "fresh_pdf_conversion"
        : "disabled",
      fingerprint,
      idempotencyKey,
    };
    submitAddSourcesIntent(intent);
  }

  if (workspaceQuery.isLoading) {
    return <p className="muted">Loading workspace…</p>;
  }

  if (workspaceQuery.isError || !workspace) {
    return (
      <Card>
        <h1>Workspace unavailable</h1>
        <p className="error-box" role="alert">
          {userFacingErrorMessage(workspaceQuery.error ?? new Error("Missing"))}
        </p>
        <Link to="/workspaces">Back to workspaces</Link>
      </Card>
    );
  }

  const usedBytes = activeSourceBytes(sources);
  const displayedFiles = addSourcesIntent?.files ?? selectedFiles;
  const stagedValidation = addSourcesIntent
    ? null
    : validateStagedUpload(selectedFiles);
  const finalSourceWarning =
    removeTarget && sources.length === 1
      ? "Removing the final source will leave this workspace empty and retire its current searchable knowledge. Historical artifacts may remain locally."
      : "Removing this source rebuilds the workspace's current searchable knowledge from the remaining active sources. Historical artifacts may remain locally.";

  const busyForMutations =
    pendingPhase === "uploading" ||
    pendingPhase === "operation" ||
    askMutation.isPending;
  const addSourcesDisabled = busyForMutations || !addSourcesAllowed;
  const existingSourceMutationsDisabled =
    busyForMutations || !existingSourceMutationsAllowed;
  const addFormSubmitDisabled =
    busyForMutations ||
    addCancelReconciling ||
    !addSourcesAllowed ||
    selectedFiles.length === 0 ||
    Boolean(
      stagedValidation &&
        (stagedValidation.fileErrors.some(Boolean) ||
          stagedValidation.aggregateErrors.length > 0),
    );
  const addRetrySafelyDisabled =
    busyForMutations || addCancelReconciling || !addSourcesAllowed;
  const existingMutationSubmitDisabled =
    busyForMutations || !existingSourceMutationsAllowed;

  const history: ConversationHistoryEntry[] = [...pairs, ...recallPairs].map(toHistoryEntry);
  const conversationActionWindow = buildConversationActionWindow(
    chronologicalPairs(pairs),
  );
  const actionableEntryIds = new Set(
    conversationActionWindow.assistantIndexByPairId.keys(),
  );
  const activeEntry =
    history.find((entry) => entry.entryId === activeEntryId) ??
    history[0] ??
    null;
  const diagnosticsTraceId =
    diagnosticsOverride?.traceId ?? activeEntry?.response.query_trace_id ?? null;
  const diagnosticsQuestion =
    diagnosticsOverride?.question ?? activeEntry?.question ?? null;

  const askDisabled =
    ((!askSourcesReady || selectedSourceIds.length === 0) &&
      !canAskWithoutSources(question)) ||
    question.trim().length === 0 ||
    askMutation.isPending ||
    conversationActionMutation.isPending;

  const statusBadge = workspaceStatusBadge({
    workspaceStatus: workspace.status,
    sourcePhase,
  });

  const capacitySummary = (() => {
    const countLabel = headerSourceCountLabel({
      phase: sourcePhase,
      workspace,
      loadedCount: sources.length,
      maxActiveSources: limits?.maxActiveSources ?? null,
    });
    if (sourcePhase === "ready" && limits) {
      return (
        <>
          {countLabel} · {formatDefinedIndicator("workspace.active_source_bytes", usedBytes)} active source data
        </>
      );
    }
    if (sourcePhase === "empty" && limits) {
      return (
        <>
          {countLabel} · 0 B active source data
        </>
      );
    }
    if (sourcePhase === "loading") {
      return (
        <>
          {countLabel}
          <br />
          Loading source details…
        </>
      );
    }
    if (sourcePhase === "error") {
      return (
        <>
          {countLabel}
          <br />
          Source details could not be loaded.
        </>
      );
    }
    if (sourcePhase === "inconsistent") {
      return (
        <>
          {countLabel}
          <br />
          Source list does not match the saved workspace state.
        </>
      );
    }
    return (
      <>
        {countLabel}
        {capabilitiesQuery.isError
          ? " · capacity unavailable"
          : " · loading capacity…"}
      </>
    );
  })();

  function openCitation(
    citation: WorkspaceCitation,
    entry: ConversationHistoryEntry,
  ) {
    if (trainingModeRef.current) {
      // Citation activation while Evidence is hidden is an explicit inspect action.
      setRevealMap((prev) =>
        withRevealPatch(prev, entry.entryId, { evidence: true }, HIDDEN_REVEAL),
      );
    }
    setSelectedCitation(citation);
    setPreviewTarget({
      kind: "citation",
      workspaceId,
      citation,
      workspaceRevision: entry.response.workspace_revision,
      querySnapshotId: entry.response.snapshot_id,
    });
    if (isNarrowLayout) {
      setSourcesDrawerOpen(false);
      setEvidenceDrawerOpen(true);
    } else if (!evidenceRailExpanded) {
      // A3-D07: evidence inspection overrides collapsed Evidence rail.
      setEvidenceRailExpandedPersisted(true);
    }
  }

  function openSourcePreview(source: Source) {
    setSelectedCitation(null);
    setPreviewTarget({
      kind: "source",
      workspaceId,
      sourceId: source.source_id,
    });
    if (isNarrowLayout) {
      closeSourcesDrawerThen(() => setEvidenceDrawerOpen(true));
    } else if (!evidenceRailExpanded) {
      setEvidenceRailExpandedPersisted(true);
    }
  }

  function openRetrievedLead(target: Extract<PreviewTarget, { kind: "retrieved-lead" }>) {
    setSelectedCitation(null);
    setPreviewTarget(target);
    if (isNarrowLayout) {
      setSourcesDrawerOpen(false);
      setEvidenceDrawerOpen(true);
    } else if (!evidenceRailExpanded) {
      setEvidenceRailExpandedPersisted(true);
    }
  }

  function useRetrievedLeadForNextQuestion(
    lead: NonNullable<ConversationTurnResponse["retrieved_leads"]>[number],
    originalQuestion: string,
  ) {
    const source = sources.find((item) => item.source_id === lead.source_id);
    if (!source) return;
    const selected = [source.source_id];
    persistSourceSelection(workspaceId, {
      knownSourceIds: sources.map((item) => item.source_id),
      selectedSourceIds: selected,
      mode: "subset",
    });
    setSelectedSourceIds(selected);
    setSelectionMode("subset");
    setQuestion(originalQuestion);
    setSelectedCitation(null);
    setPreviewTarget(null);
    setShowKnowledge(false);
    if (isNarrowLayout) {
      closeSourcesDrawerThen(() => setEvidenceDrawerOpen(false));
    }
  }

  const sourceRail = (
    <>
    <SourceRail
      sources={sources}
      selectedSourceIds={selectedSourceIds}
      limits={limits}
      capacityLoading={capabilitiesQuery.isLoading}
      capacityError={capabilitiesQuery.isError}
      sourcePhase={sourcePhase}
      sourcesError={sourcesQuery.isError ? sourcesQuery.error : null}
      recordedSourceCount={workspace.source_count}
      usedBytes={usedBytes}
      addDisabled={addSourcesDisabled}
      existingSourceActionsDisabled={existingSourceMutationsDisabled}
      selectionDisabled={askMutation.isPending || !askSourcesReady}
      onRetrySources={() => {
        void sourcesQuery.refetch();
      }}
      onToggle={(sourceId, selected) => {
        const next = setSourceSelected(workspaceId, sources, sourceId, selected);
        setSelectedSourceIds(next.selectedSourceIds);
        setSelectionMode(next.mode);
      }}
      onSelectAll={() => {
        const next = selectAllSources(workspaceId, sources);
        setSelectedSourceIds(next.selectedSourceIds);
        setSelectionMode(next.mode);
      }}
      onAdd={() => {
        if (!canAddSources(sourcePhase)) return;
        closeSourcesDrawerThen(() => {
          setAddOpen(true);
          setAddError(null);
          setSelectedFiles([]);
          setCaptureNativeStructureOnFreshPdf(false);
          addIntent.current = IntentHandle.newIntent();
        });
      }}
      onPreview={openSourcePreview}
      onRename={(source) => {
        if (!canMutateExistingSource(sourcePhase)) return;
        closeSourcesDrawerThen(() => {
          setRenameTarget(source);
          setRenameValue(source.display_name);
          setRenameError(null);
          renameIntent.current = IntentHandle.newIntent();
        });
      }}
      onReplace={(source) => {
        if (!canMutateExistingSource(sourcePhase)) return;
        closeSourcesDrawerThen(() => {
          setReplaceTarget(source);
          setReplaceFile(null);
          setCaptureNativeStructureOnReplace(false);
          setReplaceError(null);
          replaceIntent.current = IntentHandle.newIntent();
        });
      }}
      onRemove={(source) => {
        if (!canMutateExistingSource(sourcePhase)) return;
        closeSourcesDrawerThen(() => {
          setRemoveTarget(source);
          setRemoveError(null);
          removeIntent.current = IntentHandle.newIntent();
        });
      }}
    />
    {sourcePrioritization && askSourcesReady && (
      <fieldset disabled={askMutation.isPending}>
        <legend>Prioritize sources</legend>
        <p>Prioritized sources get first consideration for additional evidence.</p>
        {sources.filter((source) => source.document_id && selectedSourceIds.includes(source.source_id)).map((source) => (
          <label key={source.source_id} style={{ display: "block" }}>
            <input
              type="checkbox"
              checked={preferredSources.includes(source.source_id)}
              onChange={(event) => {
                const checked = event.currentTarget.checked;
                setPreferredSources((current) => checked
                  ? [...current, source.source_id]
                  : current.filter((id) => id !== source.source_id));
              }}
            />
            {source.display_name}
          </label>
        ))}
      </fieldset>
    )}
    </>
  );

  const activeReveal = (() => {
    if (!trainingMode) {
      return { answer: true, citations: true, evidence: true };
    }
    const entryId = activeEntry?.entryId ?? "";
    if (entryId && revealMap[entryId]) return revealMap[entryId]!;
    // Answered turns fail closed until seeded/revealed; other outcomes stay visible.
    if (activeEntry?.response.status === "answered") {
      return { ...HIDDEN_REVEAL };
    }
    return { answer: true, citations: true, evidence: true };
  })();

  const evidencePanel = (
    <EvidencePanel
      previewTarget={previewTarget}
      activeEntry={activeEntry}
      selectedCitation={selectedCitation}
      currentSnapshotId={workspace.current_snapshot_id}
      currentSources={sources}
      currentWorkspaceRevision={workspace.revision}
      evidenceHidden={trainingMode && !activeReveal.evidence}
      onInspectRetrievedLead={openRetrievedLead}
      onUseRetrievedLead={useRetrievedLeadForNextQuestion}
    />
  );

  const workspaceSidePanel = (
    <>
      {!trainingMode ? (
        <div className="row" role="group" aria-label="Workspace side panel">
          <Button variant="secondary" aria-pressed={!showKnowledge} onClick={() => setShowKnowledge(false)}>Evidence</Button>
          <Button variant="secondary" aria-pressed={showKnowledge} onClick={() => setShowKnowledge(true)}>Knowledge</Button>
        </div>
      ) : null}
      {showKnowledge && !trainingMode ? (
        <KnowledgePanel
          key={workspaceId}
          workspaceId={workspaceId}
          snapshotId={workspace.current_snapshot_id}
          onMemoryChanged={() => setRecallPairs([])}
          onCreateStudyMaterial={(topic) => launchStudyMaterial(
            topic ?? "Workspace learning", askSourcesReady ? selectedSourceIds : [],
          )}
          onOpenLibrary={() => setKnowledgeLibraryOpen(true)}
          onStudyTopic={(topic) => launchStudyMaterial(
            topic, askSourcesReady ? selectedSourceIds : [],
          )}
          onReviseStudyAid={(record) => launchStudyMaterial(
            record.provenance.topic_label ?? record.topic,
            askSourcesReady ? selectedSourceIds : [], undefined, record,
          )}
        />
      ) : evidencePanel}
    </>
  );

  // Pre-admission upload may stay local; durable managed ops use the global tray.
  const showLocalUploadProgress = pendingPhase === "uploading";

  const showCompactSuccess =
    operationQuery.data &&
    String(operationQuery.data.status).toLowerCase() === "succeeded" &&
    pendingPhase === "idle";

  return (
    <div
      className={[
        "stack workspace-page",
        trainingMode ? "training-mode" : "",
        presentationMode ? "presentation-mode" : "",
      ]
        .filter(Boolean)
        .join(" ")}
    >
      <nav aria-label="Breadcrumb" className="muted">
        <Link to="/workspaces">Workspaces</Link>
        {" / "}
        <span>{workspace.title}</span>
      </nav>

      <header className="workspace-header">
        <div className="workspace-header-main">
          <div className="row" style={{ gap: "0.75rem" }}>
            <h1 style={{ margin: 0 }}>{workspace.title}</h1>
            <Badge tone={statusBadge.tone} label={statusBadge.label} />
            {trainingMode ? (
              <Badge tone="ready" label="Training Mode" />
            ) : null}
          </div>
          <p className="muted capacity-summary" style={{ margin: 0 }}>
            {capacitySummary}
          </p>
        </div>
        <div className="row workspace-header-actions">
          {!trainingMode ? (
            <Button
              type="button"
              variant="secondary"
              onClick={() => setDiagnosticsDrawerOpen(true)}
            >
              Diagnostics
            </Button>
          ) : null}
          {trainingMode ? (
            <Button
              type="button"
              variant="secondary"
              onClick={exitTrainingMode}
            >
              Exit Training Mode
            </Button>
          ) : (
            <Button
              type="button"
              variant="secondary"
              onClick={() => enterTrainingMode()}
              disabled={busyForMutations && askMutation.isPending}
            >
              Training Mode
            </Button>
          )}
          <Button
            variant="secondary"
            onClick={() => setEditWorkspaceOpen(true)}
            disabled={busyForMutations}
          >
            Edit
          </Button>
        </div>
      </header>

      {trainingMode ? (
        <TrainingToolbar
          presentationMode={presentationMode}
          onTogglePresentation={togglePresentationMode}
          memoryReviewOpen={memoryReviewOpen}
          onToggleMemoryReview={() => setMemoryReviewOpen((previous) => !previous)}
        />
      ) : null}

      {trainingMode && !presentationMode && memoryReviewOpen ? (
        <MemoryReviewPanel key={workspaceId} workspaceId={workspaceId}
          snapshotId={workspace.current_snapshot_id}
          sourceIds={studyLaunch?.sourceIds ?? (askSourcesReady ? selectedSourceIds : [])}
          initialTopic={studyLaunch?.topic}
          initialNames={studyLaunch?.initialNames}
          revisionRecord={studyLaunch?.revision}
          onOpenLibrary={() => setKnowledgeLibraryOpen(true)}
          onStudyAidSaved={() => setStudyLaunch(null)} />
      ) : null}

      {showLocalUploadProgress ? (
        <div className="operation-local" aria-live="polite">
          <OperationProgress phase="uploading" label={operationLabel} />
        </div>
      ) : null}

      {showCompactSuccess && operationQuery.data ? (
        <p className="operation-compact muted" role="status">
          Ready
          {operationLabel ? ` · ${operationLabel}` : ""}
        </p>
      ) : null}

      <div className="knowledge-mobile-bar row">
        <Button
          variant="secondary"
          type="button"
          onClick={() => {
            setEvidenceDrawerOpen(false);
            setSourcesDrawerOpen(true);
          }}
        >
          Sources
        </Button>
        <Button
          variant="secondary"
          type="button"
          onClick={() => {
            setSourcesDrawerOpen(false);
            setEvidenceDrawerOpen(true);
          }}
        >
          Evidence
        </Button>
        <Button
          variant="secondary"
          type="button"
          aria-pressed={showKnowledge}
          onClick={() => {
            setShowKnowledge(true);
            setSourcesDrawerOpen(false);
            setEvidenceDrawerOpen(true);
          }}
        >
          Knowledge
        </Button>
      </div>

      <div
        className={[
          "knowledge-layout",
          sourcesRailExpanded ? "" : "sources-collapsed",
          evidenceRailExpanded ? "" : "evidence-collapsed",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        <aside
          id="workspace-sources-rail"
          className="knowledge-sources knowledge-desktop-only"
        >
          {sourcesRailExpanded ? (
            <div className="rail-shell">
              <div className="rail-toolbar">
                <button
                  type="button"
                  className="rail-toggle"
                  aria-expanded={true}
                  aria-controls="workspace-sources-rail"
                  aria-label="Collapse Sources"
                  onClick={() => setSourcesRailExpandedPersisted(false)}
                >
                  «
                </button>
              </div>
              {sourceRail}
            </div>
          ) : (
            <div className="rail-shell rail-shell-collapsed">
              <button
                type="button"
                className="rail-toggle rail-toggle-collapsed"
                aria-expanded={false}
                aria-controls="workspace-sources-rail"
                aria-label="Expand Sources"
                onClick={() => setSourcesRailExpandedPersisted(true)}
              >
                Sources
              </button>
            </div>
          )}
        </aside>
        <div className="knowledge-ask">
          <div className="rail-shell">
            {contextUpgrade?.workspaceId === workspaceId &&
            contextUpgrade.revision === workspace?.revision ? (
              <section aria-label="Workspace context update">
                <p>
                  Update this workspace to use the current context configuration.
                  This preserves existing documents, indexes, embeddings, and historical records.
                </p>
                <button
                  type="button"
                  disabled={pendingPhase !== "idle" || contextUpgradeMutation.isPending}
                  onClick={() => {
                    setContextUpgradeError(null);
                    contextUpgradeMutation.mutate(contextUpgrade.revision);
                  }}
                >
                  Update workspace context
                </button>
                {contextUpgradeError ? <p role="alert">{contextUpgradeError}</p> : null}
              </section>
            ) : null}
            <AskPanel
              question={question}
              onQuestionChange={setQuestion}
              onRetryQuestion={submitAsk}
              canRetryQuestion={canRetryQuestion}
              onAsk={() => {
                if (askDisabled) return;
                submitAsk();
              }}
              onConversationAction={(entryId, operation, targetLanguage) =>
                submitConversationAction(entryId, operation, targetLanguage)
              }
              onSummarizeRecentConversation={() =>
                submitConversationAction(null, "summarize_recent_conversation")
              }
              canSummarizeRecentConversation={
                conversationActionWindow.priorTurns.length > 0
              }
              actionableEntryIds={actionableEntryIds}
              actionPending={conversationActionMutation.isPending}
              pendingActionEntryId={
                conversationActionMutation.variables?.targetEntryId ?? null
              }
              pendingActionOperation={
                conversationActionMutation.variables?.operation ?? null
              }
              actionError={conversationActionError}
              onNewConversation={startNewConversation}
              askDisabled={askDisabled}
              askPending={
                askMutation.isPending || conversationActionMutation.isPending
              }
              selectedCount={selectedSourceIds.length}
              totalCount={sources.length}
              askError={askError}
              conflictHint={conflictHint}
              activeEntry={activeEntry}
              history={history}
              incompleteTurns={incompleteTurns}
              selectedEvidenceUnitId={
                selectedCitation?.evidence_unit_id ?? null
              }
              onSelectCitation={(citation, entry) => {
                setShowKnowledge(false);
                setActiveEntryId(entry.entryId);
                openCitation(citation, entry);
              }}
              onSelectHistory={(entry) => {
                setDiagnosticsOverride(null);
                setActiveEntryId(entry.entryId);
                const first = entry.response.citations[0] ?? null;
                setSelectedCitation(first);
                if (first) {
                  setPreviewTarget({
                    kind: "citation",
                    workspaceId,
                    citation: first,
                    workspaceRevision: entry.response.workspace_revision,
                    querySnapshotId: entry.response.snapshot_id,
                  });
                  const reveal = trainingMode
                    ? (revealMap[entry.entryId] ?? {
                        answer: true,
                        citations: true,
                        evidence: true,
                      })
                    : { evidence: true };
                  if (
                    reveal.evidence &&
                    !isNarrowLayout &&
                    !evidenceRailExpanded
                  ) {
                    setEvidenceRailExpandedPersisted(true);
                  }
                } else {
                  setPreviewTarget(null);
                }
              }}
              onInspectFailedTurn={(turn) => {
                if (!turn.failure?.traceId) return;
                setDiagnosticsOverride({
                  traceId: turn.failure.traceId,
                  question: turn.question,
                });
                setDiagnosticsDrawerOpen(true);
              }}
              currentSnapshotId={workspace.current_snapshot_id}
              settingsHint={settingsHint}
              trainingMode={trainingMode}
              revealMap={revealMap}
              onRevealChange={patchReveal}
              workspaceId={workspaceId}
              workspaceTitle={workspace.title}
              workspaceRevision={workspace.revision}
              savedPrompts={savedPrompts}
              onSavePrompt={() => {
                setSavedPrompts(saveTrainingPrompt(workspaceId, question));
              }}
              onPromptsChange={setSavedPrompts}
              onSelectPrompt={(prompt) => {
                setQuestion(prompt.text);
              }}
              onDeletePrompt={(promptId) => {
                setSavedPrompts(deleteTrainingPrompt(workspaceId, promptId));
              }}
              drawersOpen={sourcesDrawerOpen || evidenceDrawerOpen}
              onCreateStudyMaterial={(entry) => launchStudyMaterial(
                entry.question, entry.selectedSourceIds, namesFromEntry(entry),
              )}
              onStudyAnswerTopic={(entry) => launchStudyMaterial(
                entry.question, entry.selectedSourceIds,
              )}
            />
          </div>
        </div>
        <aside
          id="workspace-evidence-rail"
          className="knowledge-evidence knowledge-desktop-only"
        >
          {evidenceRailExpanded ? (
            <div className="rail-shell">
              <div className="rail-toolbar">
                <button
                  type="button"
                  className="rail-toggle"
                  aria-expanded={true}
                  aria-controls="workspace-evidence-rail"
                  aria-label="Collapse Evidence"
                  onClick={() => setEvidenceRailExpandedPersisted(false)}
                >
                  »
                </button>
              </div>
              {isNarrowLayout ? evidencePanel : workspaceSidePanel}
            </div>
          ) : (
            <div className="rail-shell rail-shell-collapsed">
              <button
                type="button"
                className="rail-toggle rail-toggle-collapsed"
                aria-expanded={false}
                aria-controls="workspace-evidence-rail"
                aria-label="Expand Evidence"
                onClick={() => setEvidenceRailExpandedPersisted(true)}
              >
                Evidence
              </button>
            </div>
          )}
        </aside>
      </div>

      {isNarrowLayout ? (
        <ResponsiveDrawer
          open={sourcesDrawerOpen}
          title="Sources"
          side="start"
          onClose={() => setSourcesDrawerOpen(false)}
        >
          {sourceRail}
        </ResponsiveDrawer>
      ) : null}

      {isNarrowLayout ? (
        <ResponsiveDrawer
          open={evidenceDrawerOpen}
          title="Evidence"
          side="end"
          onClose={() => setEvidenceDrawerOpen(false)}
        >
          {workspaceSidePanel}
        </ResponsiveDrawer>
      ) : null}

      <ResponsiveDrawer
        open={diagnosticsDrawerOpen}
        title="Workspace diagnostics"
        side="end"
        className="drawer-panel-diagnostics"
        onClose={() => setDiagnosticsDrawerOpen(false)}
      >
        <WorkspaceDiagnosticsPanel
          workspaceId={workspaceId}
          workspaceRevision={workspace.revision}
          currentSnapshotId={workspace.current_snapshot_id}
          currentSources={sources}
          selectedSourceIds={selectedSourceIds}
          traceId={diagnosticsTraceId}
          question={diagnosticsQuestion}
        />
      </ResponsiveDrawer>

      <ModalDialog
        open={editWorkspaceOpen}
        title="Edit workspace"
        description="Update title and description, or remove this workspace."
        onClose={() => setEditWorkspaceOpen(false)}
      >
        <WorkspaceMetadataForm
          key={workspace.workspace_id}
          workspace={workspace}
          onSaved={() => setEditWorkspaceOpen(false)}
          onRemoved={() => {
            setEditWorkspaceOpen(false);
            void navigate("/workspaces");
          }}
        />
      </ModalDialog>

      <ModalDialog
        open={addOpen}
        title="Add sources"
        description="Select files to add to this knowledge workspace."
        busy={false}
        onClose={closeAddSourcesModal}
      >
        <form className="stack" onSubmit={onAddSubmit}>
          <div className="field">
            <label htmlFor="add-files">Source files</label>
            <input
              key={addFileInputKey}
              id="add-files"
              type="file"
              multiple
              disabled={
                pendingPhase === "uploading" ||
                addMutation.isPending ||
                addCancelReconciling
              }
              onChange={(event) => {
                const input = event.currentTarget;
                const files = Array.from(input.files ?? []);
                input.value = "";
                if (files.length === 0) return;
                if (addAmbiguous && addSourcesIntent) {
                  // A changed selection explicitly abandons the ambiguous intent.
                  abandonAddSourcesIntent();
                  setSelectedFiles(appendUniqueFiles([], files));
                } else {
                  setSelectedFiles((current) =>
                    appendUniqueFiles(current, files),
                  );
                }
                setAddError(null);
              }}
            />
            <p className="muted">
              {limits
                ? `Maximum upload file size: ${formatMiB(limits.maxBytesPerPdfSource)} MiB for PDF, ${formatMiB(limits.maxBytesPerUploadedFile)} MiB for other text files`
                : "Maximum file size: determined by the server"}
            </p>
          </div>
          {displayedFiles.some(isPdfUpload) ? (
            <div className="field">
              <label className="row" htmlFor="add-native-structure-capture">
                <input
                  id="add-native-structure-capture"
                  type="checkbox"
                  checked={captureNativeStructureOnFreshPdf}
                  disabled={Boolean(addSourcesIntent) || addMutation.isPending}
                  onChange={(event) =>
                    setCaptureNativeStructureOnFreshPdf(event.target.checked)
                  }
                />
                Capture native structure during fresh PDF conversion
              </label>
              <p className="muted">
                Optional. This captures source tables and headings during the
                normal conversion of a new PDF. A previously parsed PDF will
                not be converted again.
              </p>
            </div>
          ) : null}
          {displayedFiles.length > 0 ? (
            <>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <p className="muted" style={{ margin: 0 }}>
                  Selected: {displayedFiles.length} {displayedFiles.length === 1 ? "file" : "files"} ·{" "}
                  {formatBytes(
                    displayedFiles.reduce((sum, file) => sum + file.size, 0),
                  )} (raw upload bytes)
                </p>
                {!addSourcesIntent ? (
                  <Button
                    variant="secondary"
                    type="button"
                    onClick={() => {
                      setSelectedFiles([]);
                      setCaptureNativeStructureOnFreshPdf(false);
                      setAddError(null);
                      addIntent.current.reset();
                      setAddFileInputKey((key) => key + 1);
                    }}
                  >
                    Clear all
                  </Button>
                ) : null}
              </div>
              <ul aria-label="Selected upload files">
                {displayedFiles.map((file, index) => {
                  const fileError = stagedValidation?.fileErrors[index] ?? null;
                  return (
                    <li key={`${file.name}-${file.size}-${file.lastModified}-${file.type}`}>
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <span>
                          {file.name} · {formatBytes(file.size)}
                        </span>
                        {!addSourcesIntent ? (
                          <Button
                            variant="secondary"
                            type="button"
                            aria-label={`Remove ${file.name}`}
                            onClick={() => {
                              setSelectedFiles((current) =>
                                current.filter((_, itemIndex) => itemIndex !== index),
                              );
                              if (
                                !displayedFiles.some(
                                  (file, itemIndex) =>
                                    itemIndex !== index && isPdfUpload(file),
                                )
                              ) {
                                setCaptureNativeStructureOnFreshPdf(false);
                              }
                              setAddError(null);
                              addIntent.current.reset();
                              setAddFileInputKey((key) => key + 1);
                            }}
                          >
                            Remove
                          </Button>
                        ) : null}
                      </div>
                      {fileError ? (
                        <p className="error-box" role="alert">
                          {fileError}
                        </p>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
              {stagedValidation?.aggregateErrors.map((message) => (
                <p className="error-box" role="alert" key={message}>
                  {message}
                </p>
              ))}
            </>
          ) : null}
          {pendingPhase === "uploading" || addMutation.isPending ? (
            <p className="muted" aria-live="polite">
              Uploading...
            </p>
          ) : null}
          {addCancelReconciling ? (
            <p className="muted" aria-live="polite">
              Checking workspace state after cancel…
            </p>
          ) : null}
          {!addSourcesAllowed ? (
            <p className="muted" role="status">
              {SOURCE_STATE_STALE_MESSAGE}
            </p>
          ) : null}
          {addError ? (
            <p className="error-box" role="alert">
              {addError}
            </p>
          ) : null}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            {pendingPhase === "uploading" || addMutation.isPending ? (
              <Button
                variant="secondary"
                type="button"
                onClick={cancelAddUpload}
              >
                Cancel upload
              </Button>
            ) : (
              <Button
                variant="secondary"
                type="button"
                onClick={closeAddSourcesModal}
              >
                Cancel
              </Button>
            )}
            {pendingPhase === "uploading" || addMutation.isPending ? null : addAmbiguous &&
              addSourcesIntent ? (
              <Button
                type="button"
                onClick={retryAddSourcesSafely}
                disabled={addRetrySafelyDisabled}
              >
                Retry safely
              </Button>
            ) : (
              <Button type="submit" disabled={addFormSubmitDisabled}>
                Add sources
              </Button>
            )}
          </div>
        </form>
      </ModalDialog>

      <ConfirmDialog
        open={Boolean(removeTarget)}
        title="Remove source"
        body={finalSourceWarning}
        confirmLabel="Remove source"
        danger
        busy={removeMutation.isPending}
        confirmDisabled={!existingSourceMutationsAllowed}
        notice={
          !existingSourceMutationsAllowed ? SOURCE_STATE_STALE_MESSAGE : null
        }
        onCancel={() => setRemoveTarget(null)}
        onConfirm={() => {
          if (!canMutateExistingSource(sourcePhase)) return;
          removeMutation.mutate();
        }}
      />

      <ModalDialog
        open={Boolean(renameTarget)}
        title="Rename display label"
        description="This updates the display name only. It does not reindex or change the source version."
        busy={renameMutation.isPending}
        onClose={() => setRenameTarget(null)}
      >
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            if (!canMutateExistingSource(sourcePhase)) {
              setRenameError(SOURCE_STATE_STALE_MESSAGE);
              return;
            }
            renameMutation.mutate();
          }}
        >
          <TextInput
            id="rename-display-name"
            label="Display name"
            value={renameValue}
            onChange={(event) => setRenameValue(event.target.value)}
            maxLength={512}
            required
          />
          {!existingSourceMutationsAllowed ? (
            <p className="muted" role="status">
              {SOURCE_STATE_STALE_MESSAGE}
            </p>
          ) : null}
          {renameError ? (
            <p className="error-box" role="alert">
              {renameError}
            </p>
          ) : null}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <Button
              variant="secondary"
              onClick={() => setRenameTarget(null)}
              disabled={renameMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                renameMutation.isPending || existingMutationSubmitDisabled
              }
            >
              Save label
            </Button>
          </div>
        </form>
      </ModalDialog>

      <ModalDialog
        open={Boolean(replaceTarget)}
        title="Replace current version"
        description={
          replaceTarget
            ? `Replace the current version of ${replaceTarget.display_name}. The logical source identity remains stable; this does not create a second copy.`
            : undefined
        }
        busy={replaceMutation.isPending}
        onClose={() => {
          setReplaceTarget(null);
          setReplaceFile(null);
          setCaptureNativeStructureOnReplace(false);
        }}
      >
        <form
          className="stack"
          onSubmit={(event) => {
            event.preventDefault();
            if (!canMutateExistingSource(sourcePhase)) {
              setReplaceError(SOURCE_STATE_STALE_MESSAGE);
              return;
            }
            if (!replaceFile) {
              setReplaceError("Choose exactly one file.");
              return;
            }
            const replaceIsPdf =
              replaceFile.type === "application/pdf" || /\.pdf$/i.test(replaceFile.name);
            const replaceLimit = replaceIsPdf
              ? limits?.maxBytesPerPdfSource
              : limits?.maxBytesPerUploadedFile;
            if (replaceLimit != null && replaceFile.size > replaceLimit) {
              setReplaceError(
                replaceIsPdf
                  ? oversizedPdfUploadMessage(replaceLimit)
                  : `File exceeds the ${formatMiB(replaceLimit)} MiB per-file upload limit.`,
              );
              return;
            }
            if (
              limits?.maxActiveSourceBytes != null &&
              replaceTarget &&
              usedBytes - replaceTarget.byte_size + replaceFile.size >
                limits.maxActiveSourceBytes
            ) {
              setReplaceError(
                `Replacement exceeds the ${formatMiB(limits.maxActiveSourceBytes)} MiB workspace source limit.`,
              );
              return;
            }
            setReplaceError(null);
            setOperationLabel("Replace source");
            setPendingPhase("uploading");
            replaceMutation.mutate();
          }}
        >
          <div className="field">
            <label htmlFor="replace-file">Replacement file</label>
            <input
              id="replace-file"
              type="file"
              onChange={(event) => {
                const selected = event.target.files?.[0] ?? null;
                setReplaceFile(selected);
                if (!selected || !isPdfUpload(selected)) {
                  setCaptureNativeStructureOnReplace(false);
                }
                setReplaceError(null);
              }}
            />
            {limits ? (
              <p className="muted">
                Maximum upload file size:{" "}
                {formatMiB(limits.maxBytesPerPdfSource)} MiB for PDF, {formatMiB(limits.maxBytesPerUploadedFile)} MiB for other text files
              </p>
            ) : null}
          </div>
          {replaceFile && isPdfUpload(replaceFile) ? (
            <div className="field">
              <label className="row" htmlFor="replace-native-structure-capture">
                <input
                  id="replace-native-structure-capture"
                  type="checkbox"
                  checked={captureNativeStructureOnReplace}
                  disabled={replaceMutation.isPending}
                  onChange={(event) =>
                    setCaptureNativeStructureOnReplace(event.target.checked)
                  }
                />
                Capture native structure during fresh PDF conversion
              </label>
              <p className="muted">
                Optional. This applies to the replacement PDF&apos;s normal
                conversion. It does not reconvert other files in this workspace.
              </p>
            </div>
          ) : null}
          {!existingSourceMutationsAllowed ? (
            <p className="muted" role="status">
              {SOURCE_STATE_STALE_MESSAGE}
            </p>
          ) : null}
          {replaceError ? (
            <p className="error-box" role="alert">
              {replaceError}
            </p>
          ) : null}
          <div className="row" style={{ justifyContent: "flex-end" }}>
            <Button
              variant="secondary"
              onClick={() => setReplaceTarget(null)}
              disabled={replaceMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                replaceMutation.isPending || existingMutationSubmitDisabled
              }
            >
              Replace current version
            </Button>
          </div>
        </form>
      </ModalDialog>

      {removeError ? (
        <p className="error-box" role="alert">
          {removeError}
        </p>
      ) : null}

      <p className="muted" style={{ margin: 0, fontSize: "0.875rem" }}>
        Revision {workspace.revision} · Last workspace change{" "}
        {formatTimestamp(workspace.updated_at)}
      </p>
      {knowledgeLibraryOpen ? (
        <KnowledgeLibraryView
          workspaceId={workspaceId}
          snapshotId={workspace.current_snapshot_id}
          onClose={() => setKnowledgeLibraryOpen(false)}
          onStudyTopic={(topic) => {
            setKnowledgeLibraryOpen(false);
            launchStudyMaterial(topic, askSourcesReady ? selectedSourceIds : []);
          }}
          onCreateStudyMaterial={(topic) => {
            setKnowledgeLibraryOpen(false);
            launchStudyMaterial(topic, askSourcesReady ? selectedSourceIds : []);
          }}
          onReviseStudyAid={(record) => {
            setKnowledgeLibraryOpen(false);
            launchStudyMaterial(record.provenance.topic_label ?? record.topic,
              askSourcesReady ? selectedSourceIds : [], undefined, record);
          }}
        />
      ) : null}
    </div>
  );
}

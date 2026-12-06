import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { isApiError } from "../../../api/errors";
import { IntentHandle } from "../../../api/idempotency";
import { Button } from "../../../components/Button";
import { Card } from "../../../components/Card";
import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { ExpertSessionComplete } from "./ExpertSessionComplete";
import { ExpertSessionHeader } from "./ExpertSessionHeader";
import {
  getGoldTask,
  listGoldTasks,
  submitGoldQuestionCheck,
  submitGoldRelevance,
} from "../api/client";
import {
  goldLabErrorMessage,
  isAmbiguousTransportError,
  isIdempotencyConflict,
} from "../errors/goldLabErrors";
import {
  QuestionCheckGame,
  type QuestionCheckCommitDraft,
} from "../games/questionCheck/QuestionCheckGame";
import { RapidFireGame } from "../games/rapidFire/RapidFireGame";
import {
  candidatePresentationForGame,
  type I2ExpertGame,
} from "../policy/presentations";
import { goldLabQueryKeys } from "../queryKeys";
import { useGoldLabGuide } from "../guide/GoldLabGuideContext";
import type { GoldLabGuideKey } from "../guide/GoldLabGuideContext";
import {
  applySessionConfig,
  parseSessionConfig,
  taskKindForGame,
} from "../state/sessionConfig";
import type {
  AbsoluteRelevanceTaskDetail,
  GoldMutationReceipt,
  GoldRelevance,
  GoldTaskListFilters,
  QuestionCheckMutationBody,
  QuestionCheckTaskDetail,
} from "../types";
import {
  fingerprintGoldQuestionCheck,
  fingerprintGoldRelevance,
} from "./mutationIntent";
import {
  buildSessionWindow,
  nextTaskInWindow,
  resolveTaskInWindow,
  type SessionWindow,
} from "./sessionWindow";

type Props = {
  campaignId: string;
  game: I2ExpertGame;
  campaignClosed: boolean;
  portableReview?: boolean;
};

type PendingMutation = {
  campaignId: string;
  taskId: string;
  key: string;
} & (
  | {
      kind: "relevance";
      relevance: GoldRelevance;
      body: {
        relevance: GoldRelevance;
        game_id: string;
        presentation_id: string;
      };
    }
  | {
      kind: "question_check";
      body: QuestionCheckMutationBody;
    }
);

type MutationBlockReason =
  | "idempotency_conflict"
  | "gold_state_unavailable"
  | "gold_conflict";

export function GoldWorkSession({
  campaignId,
  game,
  campaignClosed,
  portableReview = false,
}: Props) {
  const queryClient = useQueryClient();
  const { setGuideKey } = useGoldLabGuide();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const session = parseSessionConfig(searchParams);
  const quickPlayWorkspaceId = searchParams.get("quick_play_workspace");
  const returnToQuickPlay =
    searchParams.get("return_to") === "quick_play" &&
    Boolean(quickPlayWorkspaceId);
  const returnHref = returnToQuickPlay
    ? `/gold-lab/quick-play?workspace=${encodeURIComponent(quickPlayWorkspaceId ?? "")}`
    : `/gold-lab/campaigns/${campaignId}`;
  const returnLabel = returnToQuickPlay
    ? "Return to Quick Play"
    : portableReview ? "Return to review" : "Return to campaign";
  const presentation = candidatePresentationForGame(game);
  const expectedKind = taskKindForGame(game);

  const [windowState, setWindowState] = useState<SessionWindow | null>(null);
  /** Latched task under review; pending-list refresh must not advance this. */
  const [currentWorkTaskId, setCurrentWorkTaskId] = useState<string | null>(
    null,
  );
  const [afterAction, setAfterAction] = useState<GoldMutationReceipt | null>(
    null,
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [ambiguous, setAmbiguous] = useState(false);
  const [mutationBlocked, setMutationBlocked] =
    useState<MutationBlockReason | null>(null);
  const [pendingMutation, setPendingMutation] =
    useState<PendingMutation | null>(null);
  const [editingDraft, setEditingDraft] = useState(false);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const intent = useRef(IntentHandle.newIntent());
  const windowBootstrapped = useRef(false);

  const listFilters: GoldTaskListFilters = useMemo(
    () => ({
      kind: expectedKind,
      state: "pending",
      active: true,
    }),
    [expectedKind],
  );

  const tasksQuery = useQuery({
    queryKey: goldLabQueryKeys.tasks(campaignId, listFilters),
    queryFn: ({ signal }) => listGoldTasks(campaignId, listFilters, signal),
  });

  useEffect(() => {
    if (!tasksQuery.data || windowBootstrapped.current) return;
    windowBootstrapped.current = true;
    const current = parseSessionConfig(searchParams);
    const built = buildSessionWindow(tasksQuery.data.tasks, {
      ...current,
      game,
    });
    setWindowState(built);
    const resolved = resolveTaskInWindow(
      built,
      tasksQuery.data.tasks,
      current.taskId,
      game,
    );
    setCurrentWorkTaskId(resolved);
    const next = applySessionConfig(searchParams, {
      ...current,
      game,
      taskId: resolved,
    });
    setSearchParams(next, { replace: true });
    // Bootstrap only once when the authoritative pending list arrives.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tasksQuery.data, game]);

  const taskQuery = useQuery({
    queryKey: goldLabQueryKeys.task(campaignId, currentWorkTaskId ?? ""),
    queryFn: ({ signal }) =>
      getGoldTask(campaignId, currentWorkTaskId!, expectedKind, signal),
    enabled: Boolean(currentWorkTaskId) && !campaignClosed,
  });

  const mutation = useMutation({
    mutationFn: async (pending: PendingMutation) => {
      if (pending.kind === "relevance") {
        return submitGoldRelevance({
          campaignId: pending.campaignId,
          taskId: pending.taskId,
          relevance: pending.relevance,
          gameId: pending.body.game_id,
          presentationId: pending.body.presentation_id,
          idempotencyKey: pending.key,
        });
      }
      return submitGoldQuestionCheck({
        campaignId: pending.campaignId,
        taskId: pending.taskId,
        body: pending.body,
        idempotencyKey: pending.key,
      });
    },
    onSuccess: async (receipt, pending) => {
      setAmbiguous(false);
      setMutationBlocked(null);
      setErrorMessage(null);
      setStatusMessage(
        receipt.replayed ? "Previous commit confirmed." : null,
      );
      setAfterAction(receipt);
      setCurrentWorkTaskId(pending.taskId);
      setPendingMutation(null);
      intent.current.reset();
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: goldLabQueryKeys.task(pending.campaignId, pending.taskId),
        }),
        queryClient.invalidateQueries({
          queryKey: goldLabQueryKeys.tasks(pending.campaignId, listFilters),
        }),
        queryClient.invalidateQueries({
          queryKey: goldLabQueryKeys.contribution(pending.campaignId),
        }),
      ]);
    },
    onError: (error) => {
      setErrorMessage(goldLabErrorMessage(error));
      if (isAmbiguousTransportError(error)) {
        setAmbiguous(true);
        setMutationBlocked(null);
        return;
      }
      if (isApiError(error) && error.code === "gold_busy") {
        setAmbiguous(true);
        setMutationBlocked(null);
        return;
      }
      if (isIdempotencyConflict(error)) {
        setAmbiguous(false);
        setMutationBlocked("idempotency_conflict");
        setPendingMutation(null);
        return;
      }
      if (isApiError(error) && error.code === "gold_state_unavailable") {
        setAmbiguous(false);
        setMutationBlocked("gold_state_unavailable");
        setPendingMutation(null);
        return;
      }
      if (isApiError(error) && error.code === "gold_conflict") {
        setAmbiguous(false);
        setMutationBlocked("gold_conflict");
        setPendingMutation(null);
        return;
      }
      if (isApiError(error) && error.code === "request_invalid") {
        setAmbiguous(false);
        setMutationBlocked(null);
        intent.current.reset();
        setPendingMutation(null);
        return;
      }
      setAmbiguous(false);
    },
  });

  function runPending(pending: PendingMutation) {
    if (mutationBlocked) return;
    if (campaignClosed && !ambiguous) {
      setMutationBlocked("gold_conflict");
      setErrorMessage(
        "This Gold Lab resource changed since you last loaded it. Refresh, then try again.",
      );
      return;
    }
    setPendingMutation(pending);
    setErrorMessage(null);
    setStatusMessage(null);
    mutation.mutate(pending);
  }

  function onRelevance(relevance: GoldRelevance) {
    if (
      mutation.isPending ||
      afterAction ||
      ambiguous ||
      mutationBlocked ||
      !currentWorkTaskId
    ) {
      return;
    }
    const body = {
      relevance,
      game_id: presentation.gameId,
      presentation_id: presentation.presentationId,
    };
    const key = intent.current.prepare(
      fingerprintGoldRelevance({
        campaignId,
        taskId: currentWorkTaskId,
        relevance,
        gameId: presentation.gameId,
        presentationId: presentation.presentationId,
      }),
    );
    runPending({
      kind: "relevance",
      campaignId,
      taskId: currentWorkTaskId,
      relevance,
      key,
      body,
    });
  }

  function onQuestionCheck(partial: QuestionCheckCommitDraft) {
    if (
      mutation.isPending ||
      afterAction ||
      ambiguous ||
      mutationBlocked ||
      !currentWorkTaskId
    ) {
      return;
    }
    const body = {
      ...partial,
      game_id: presentation.gameId,
      presentation_id: presentation.presentationId,
    } as QuestionCheckMutationBody;
    const key = intent.current.prepare(
      fingerprintGoldQuestionCheck({
        campaignId,
        taskId: currentWorkTaskId,
        body,
      }),
    );
    runPending({
      kind: "question_check",
      campaignId,
      taskId: currentWorkTaskId,
      key,
      body,
    });
  }

  function onRetrySame() {
    if (!pendingMutation || mutationBlocked) return;
    mutation.mutate(pendingMutation);
  }

  function onCorrect() {
    if (mutationBlocked) return;
    setAfterAction(null);
    setStatusMessage(null);
    setErrorMessage(null);
    setAmbiguous(false);
    setPendingMutation(null);
    intent.current.reset();
  }

  async function onNext() {
    if (!windowState || !currentWorkTaskId || mutationBlocked) return;
    const refreshed = await queryClient.fetchQuery({
      queryKey: goldLabQueryKeys.tasks(campaignId, listFilters),
      queryFn: ({ signal }) => listGoldTasks(campaignId, listFilters, signal),
    });
    const nextId = nextTaskInWindow(
      windowState,
      refreshed.tasks,
      currentWorkTaskId,
      game,
    );
    setAfterAction(null);
    setStatusMessage(null);
    setErrorMessage(null);
    setAmbiguous(false);
    setPendingMutation(null);
    intent.current.reset();
    setCurrentWorkTaskId(nextId);
    const next = applySessionConfig(searchParams, {
      ...session,
      game,
      taskId: nextId,
    });
    setSearchParams(next, { replace: false });
  }

  const endBlocked = mutation.isPending || ambiguous;
  const endDisabledReason = mutation.isPending
    ? "Wait for the current judgment to finish before ending the session."
    : ambiguous
      ? "Reconcile the ambiguous judgment before ending the session."
      : null;
  const boundedWorkload = session.workload !== "until_stop";
  const sessionTitle =
    game === "question_check" ? "Question Check" : "Rapid Fire";

  const frozenQuestion = taskQuery.data?.presentation?.kind === "question_check"
    && taskQuery.data.presentation.frozen === true;

  useEffect(() => {
    let guideKey: GoldLabGuideKey =
      game === "question_check"
        ? frozenQuestion ? "question_check_frozen" : "question_check_active"
        : "rapid_fire_active";
    if (afterAction) {
      guideKey =
        game === "question_check"
          ? "question_check_saved"
          : "rapid_fire_saved";
    } else if (mutation.isPending) {
      guideKey =
        game === "question_check"
          ? "question_check_saving"
          : "rapid_fire_saving";
    } else if (
      ambiguous ||
      mutationBlocked ||
      errorMessage ||
      tasksQuery.isError ||
      taskQuery.isError
    ) {
      guideKey = "session_error";
    } else if (campaignClosed) {
      guideKey = "session_closed";
    } else if (
      tasksQuery.isLoading ||
      (tasksQuery.isSuccess && !windowState) ||
      taskQuery.isLoading
    ) {
      guideKey = "session_preparing";
    } else if (!currentWorkTaskId) {
      guideKey = "session_complete";
    }
    setGuideKey(guideKey);
  }, [
    afterAction,
    ambiguous,
    campaignClosed,
    currentWorkTaskId,
    errorMessage,
    frozenQuestion,
    game,
    mutationBlocked,
    mutation.isPending,
    setGuideKey,
    taskQuery.isError,
    taskQuery.isLoading,
    tasksQuery.isError,
    tasksQuery.isLoading,
    tasksQuery.isSuccess,
    windowState,
  ]);

  function leaveToCampaign() {
    void navigate(returnHref);
  }

  function onEndSession() {
    if (endBlocked) return;
    if (game === "question_check" && editingDraft) {
      setConfirmEnd(true);
      return;
    }
    leaveToCampaign();
  }

  const endSessionConfirm = (
    <ConfirmDialog
      open={confirmEnd}
      title="Discard this unsaved edit and end the session?"
      body="Your unsubmitted Question Check edit will be discarded. Already committed judgments stay committed."
      confirmLabel="Discard and end"
      cancelLabel="Keep working"
      danger
      onConfirm={() => {
        setConfirmEnd(false);
        setEditingDraft(false);
        leaveToCampaign();
      }}
      onCancel={() => setConfirmEnd(false)}
    />
  );

  function sessionShell(body: ReactNode) {
    return (
      <div className="stack">
        <ExpertSessionHeader
          title={sessionTitle}
          endDisabled={endBlocked}
          endDisabledReason={endDisabledReason}
          onEndSession={onEndSession}
        />
        {body}
        {endSessionConfirm}
      </div>
    );
  }

  if (tasksQuery.isLoading || (tasksQuery.isSuccess && !windowState)) {
    return sessionShell(
      <p className="muted" role="status">
        Preparing expert work session…
      </p>,
    );
  }

  if (tasksQuery.isError) {
    return sessionShell(
      <p className="error-box" role="alert">
        {goldLabErrorMessage(tasksQuery.error)}
      </p>,
    );
  }

  if (!currentWorkTaskId) {
    return (
      <ExpertSessionComplete
        boundedWorkload={boundedWorkload}
        returnHref={returnHref}
        returnLabel={returnLabel}
      />
    );
  }

  if (campaignClosed && !ambiguous && !pendingMutation && !afterAction) {
    return (
      <Card>
        <h2>Campaign closed</h2>
        <p className="muted" role="status">
          This campaign is closed. New expert judgments cannot be started.
        </p>
        <Link to={returnHref}>{returnLabel}</Link>
      </Card>
    );
  }

  if (taskQuery.isLoading) {
    return sessionShell(
      <p className="muted" role="status">
        Loading task…
      </p>,
    );
  }

  if (taskQuery.isError || !taskQuery.data) {
    return sessionShell(
      <p className="error-box" role="alert">
        {goldLabErrorMessage(taskQuery.error)}
      </p>,
    );
  }

  const noFurtherInWindow =
    !windowState ||
    nextTaskInWindow(
      windowState,
      tasksQuery.data?.tasks ?? [],
      currentWorkTaskId,
      game,
    ) === null;
  // After a commit with no further tasks, keep after-action visible so Correct /
  // Judgment recorded remain available; Next finishes into Session complete.
  const nextDisabled =
    mutationBlocked !== null || (noFurtherInWindow && !afterAction);

  const blockedMessage =
    mutationBlocked === "idempotency_conflict"
      ? "This commit key is already bound to a different earlier attempt. Reload and reconcile state before correcting."
      : mutationBlocked === "gold_state_unavailable"
        ? "Gold Lab state is temporarily unavailable. Reload the page. Do not continue with this action until state can be trusted."
        : mutationBlocked === "gold_conflict"
          ? "This Gold Lab resource changed since you last loaded it. Reload to reconcile lifecycle state before continuing."
          : null;

  const gameProps = {
    mutationBusy: mutation.isPending,
    ambiguous,
    mutationBlocked: mutationBlocked !== null,
    errorMessage: blockedMessage ?? errorMessage,
    statusMessage,
    afterAction,
    onRetrySame,
    onNext: () => void onNext(),
    onCorrect,
    nextDisabled,
  };

  return sessionShell(
    <>
      {mutationBlocked ? (
        <div className="row" role="status">
          <Button
            variant="secondary"
            onClick={() => window.location.reload()}
          >
            Reload to reconcile
          </Button>
        </div>
      ) : null}
      {game === "rapid_fire" ? (
        <RapidFireGame
          key={currentWorkTaskId}
          task={taskQuery.data as AbsoluteRelevanceTaskDetail}
          {...gameProps}
          onCommit={onRelevance}
        />
      ) : (
        <QuestionCheckGame
          key={currentWorkTaskId}
          task={taskQuery.data as QuestionCheckTaskDetail}
          {...gameProps}
          onCommit={onQuestionCheck}
          onEditingChange={setEditingDraft}
        />
      )}
    </>,
  );
}

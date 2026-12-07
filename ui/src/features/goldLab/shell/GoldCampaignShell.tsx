import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge } from "../../../components/Badge";
import { Button } from "../../../components/Button";
import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { closeGoldCampaign, listGoldTasks } from "../api/client";
import { goldLabErrorMessage } from "../errors/goldLabErrors";
import {
  candidatePresentationForGame,
  EVIDENCE_SWEEP_GAME_ID,
  EVIDENCE_SWEEP_PRESENTATION_ID,
  isAllowProduction,
} from "../policy/presentations";
import { useGoldLabGuide } from "../guide/GoldLabGuideContext";
import { goldLabQueryKeys } from "../queryKeys";
import {
  anchorTaskForCase,
  applySessionConfig,
  caseIdForTask,
  caseIdsInServerOrder,
  eligiblePendingForGame,
  parseSessionConfig,
  pendingTasksMatchingConfig,
  sessionConfigEquals,
  type GoldGameId,
  type GoldSessionConfig,
  type GoldWorkload,
} from "../state/sessionConfig";
import type { GoldCampaign } from "../types";
import { GoldCampaignAdvanced } from "./GoldCampaignAdvanced";
import { GoldContinueAction } from "./GoldContinueAction";
import { GoldWorkCard } from "./GoldWorkCard";
import { GoldWorkflowProgress } from "./GoldWorkflowProgress";
import {
  continueAnchorTaskId,
  deriveExpertCampaignState,
} from "./deriveExpertCampaignState";

type Props = {
  campaign: GoldCampaign;
};

export function GoldCampaignShell({ campaign }: Props) {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const session = parseSessionConfig(searchParams);
  const [confirmClose, setConfirmClose] = useState(false);
  const [closeError, setCloseError] = useState<string | null>(null);
  const [prepareError, setPrepareError] = useState<string | null>(null);

  const sweepApproved = isAllowProduction(EVIDENCE_SWEEP_GAME_ID, EVIDENCE_SWEEP_PRESENTATION_ID);
  const closed = campaign.status === "closed";
  const reviewElsewhere = campaign.portable_review?.issued === true;

  const tasksQuery = useQuery({
    queryKey: goldLabQueryKeys.tasks(campaign.campaign_id),
    queryFn: ({ signal }) => listGoldTasks(campaign.campaign_id, undefined, signal),
    refetchOnMount: "always",
  });

  const tasks = useMemo(
    () => tasksQuery.data?.tasks ?? [],
    [tasksQuery.data?.tasks],
  );
  const expertState = useMemo(
    () => deriveExpertCampaignState(tasks),
    [tasks],
  );
  const { setGuideKey } = useGoldLabGuide();
  const isReviewRun = Boolean(campaign.review_run_label);
  const waitingForResponse = reviewElsewhere && !campaign.portable_review?.response_completed;
  const guide = !isReviewRun ? "campaign"
    : waitingForResponse ? "study_awaiting_response"
    : tasksQuery.isError ? "session_error"
    : tasksQuery.isPending ? "session_preparing"
    : closed || expertState.primaryComplete ? "study_review_ready"
    : "offline_review";
  useEffect(() => setGuideKey(guide), [guide, setGuideKey]);
  const gameEligiblePending = useMemo(
    () => eligiblePendingForGame(tasks, session.game),
    [tasks, session.game],
  );
  const caseIds = useMemo(
    () => caseIdsInServerOrder(gameEligiblePending),
    [gameEligiblePending],
  );
  const selectedCaseId = caseIdForTask(gameEligiblePending, session.taskId);
  const matchingPending = useMemo(
    () => pendingTasksMatchingConfig(tasks, session),
    [tasks, session],
  );

  const closeMutation = useMutation({
    mutationFn: () => closeGoldCampaign(campaign.campaign_id),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({
          queryKey: goldLabQueryKeys.campaign(campaign.campaign_id),
        }),
        queryClient.invalidateQueries({
          queryKey: goldLabQueryKeys.campaigns(campaign.project_id),
        }),
        queryClient.invalidateQueries({
          queryKey: [`/v1/gold-lab/campaigns/${campaign.campaign_id}/scientific-seals`],
        }),
      ]);
      setConfirmClose(false);
      setCloseError(null);
    },
    onError: (error) => {
      setCloseError(goldLabErrorMessage(error));
      setConfirmClose(false);
    },
  });

  function updateSession(next: GoldSessionConfig) {
    if (sessionConfigEquals(session, next)) return;
    setPrepareError(null);
    setSearchParams(applySessionConfig(searchParams, next), { replace: false });
  }

  function onGameChange(game: GoldGameId) {
    updateSession({ ...session, game, taskId: null });
  }

  function onWorkloadChange(workload: GoldWorkload) {
    if (workload === "case") {
      const currentCase = caseIdForTask(gameEligiblePending, session.taskId);
      const anchor = currentCase
        ? session.taskId
        : caseIds[0]
          ? anchorTaskForCase(gameEligiblePending, caseIds[0])
          : null;
      updateSession({ ...session, workload, taskId: anchor });
      return;
    }
    updateSession({
      ...session,
      workload,
      taskId: null,
    });
  }

  function onCaseChange(caseId: string) {
    const anchor = anchorTaskForCase(gameEligiblePending, caseId);
    updateSession({ ...session, workload: "case", taskId: anchor });
  }

  function navigateToWork(game: GoldGameId, taskId: string | null) {
    const candidate = candidatePresentationForGame(game);
    if (!isAllowProduction(candidate.gameId, candidate.presentationId)) {
      setPrepareError(
        "This presentation is not approved for production Gold Mode.",
      );
      return;
    }
    const next: GoldSessionConfig = {
      game,
      workload: "until_stop",
      taskId,
    };
    const params = applySessionConfig(new URLSearchParams(), next);
    void navigate(
      `/gold-lab/campaigns/${campaign.campaign_id}/work?${params.toString()}`,
    );
  }

  function onContinueGoldWork() {
    setPrepareError(null);
    const game = expertState.nextPrimaryGame;
    if (!game) return;
    navigateToWork(game, continueAnchorTaskId(expertState));
  }

  function onPrepareSession() {
    setPrepareError(null);
    if (session.game !== "question_check" && session.game !== "rapid_fire") {
      setPrepareError(
        "Evidence Sweep and Chunk Duel are not available for production Gold work yet.",
      );
      return;
    }
    const candidate = candidatePresentationForGame(session.game);
    if (!isAllowProduction(candidate.gameId, candidate.presentationId)) {
      setPrepareError(
        "This presentation is not approved for production Gold Mode.",
      );
      return;
    }
    let next: GoldSessionConfig = { ...session };
    if (next.workload === "case") {
      const belongs = gameEligiblePending.some(
        (task) => task.task_id === next.taskId,
      );
      if (!belongs) {
        const firstCase = caseIds[0];
        const anchor = firstCase
          ? anchorTaskForCase(gameEligiblePending, firstCase)
          : null;
        if (!anchor) {
          setPrepareError(
            "No pending tasks match this session configuration.",
          );
          return;
        }
        next = { ...next, taskId: anchor };
      }
    } else {
      const membership = pendingTasksMatchingConfig(tasks, next);
      if (membership.length === 0) {
        setPrepareError(
          "No pending tasks match this session configuration.",
        );
        return;
      }
      if (
        !next.taskId ||
        !membership.some((task) => task.task_id === next.taskId)
      ) {
        next = { ...next, taskId: membership[0]?.task_id ?? null };
      }
    }
    const params = applySessionConfig(new URLSearchParams(), next);
    void navigate(
      `/gold-lab/campaigns/${campaign.campaign_id}/work?${params.toString()}`,
    );
  }

  return (
    <div className="stack gold-lab-page">
      <header className="stack" style={{ gap: "0.5rem" }}>
        {!campaign.review_run_label ? <p className="muted" style={{ margin: 0 }}>
          <Link to={`/gold-lab/projects/${campaign.project_id}`}>Back to project</Link>
        </p> : null}
        <div className="row gold-lab-card-header">
          <h1 style={{ margin: 0 }}>{campaign.review_run_label ?? "Campaign"}</h1>
          <Badge
            tone={closed ? "empty" : "ready"}
            label={campaign.review_archived ? "Archived" : closed ? "Closed" : "Open"}
          />
        </div>
        <p className="muted" style={{ margin: 0 }}>
          {campaign.corpus_name}
          {" · "}
          {campaign.project_type === "benchmark" ? "Benchmark" : "Improvement"}
        </p>
        {campaign.review_run_label ? <p className="muted">
          {campaign.reviewer_label} · {campaign.review_group_count == null ? "Full study" : `${campaign.review_group_count} assigned review groups`}
        </p> : null}
      </header>

      {isReviewRun && !closed && !reviewElsewhere ? <p>
        End a session to take a break and resume later. Complete the review only when its assigned work is finished.
      </p> : null}
      {isReviewRun && tasksQuery.isSuccess ? <p>
        {expertState.relevanceBlocked} candidate passages awaiting Question Check · {expertState.relevanceExcluded} excluded
      </p> : null}

      {tasksQuery.isError ? (
        <section
          className="card"
          data-testid="gold-task-status-error"
          aria-labelledby="gold-task-status-error-heading"
        >
          <h2 id="gold-task-status-error-heading" style={{ marginTop: 0 }}>
            Gold work status unavailable
          </h2>
          <p className="error-box" role="alert">
            Seneca could not load the campaign task state.
            {tasksQuery.error
              ? ` ${goldLabErrorMessage(tasksQuery.error)}`
              : ""}
          </p>
          <Button
            variant="secondary"
            onClick={() => {
              void tasksQuery.refetch();
            }}
          >
            Retry
          </Button>
        </section>
      ) : null}

      {!tasksQuery.isSuccess && !tasksQuery.isError ? (
        <section
          className="card"
          data-testid="gold-task-status-loading"
          role="status"
        >
          <h2 style={{ marginTop: 0 }}>Gold work status</h2>
          <p className="muted" style={{ margin: 0 }}>
            Loading campaign task state…
          </p>
        </section>
      ) : null}

      {campaign.review_run_label && tasksQuery.isSuccess && !(closed || campaign.review_archived) ? (
        <section className="card stack">
          <h2>Complete review</h2>
          <p>{reviewElsewhere
            ? "Import the reviewer's completed response before completing this run."
            : "Finish reviewing the assigned questions and judging the available evidence. Completing the run locks its judgments."}</p>
          <Button onClick={() => setConfirmClose(true)}
            disabled={!expertState.primaryComplete || (reviewElsewhere && !campaign.portable_review?.response_completed)}>
            Mark review complete
          </Button>
        </section>
      ) : null}

      {tasksQuery.isSuccess && !reviewElsewhere ? (
        <>
          <GoldWorkflowProgress state={expertState} />

          <GoldContinueAction
            state={expertState}
            closed={closed}
            busy={false}
            onContinue={onContinueGoldWork}
          />

          <section
            className="gold-lab-work-cards"
            aria-label="Gold work activities"
            data-testid="gold-work-cards"
          >
            <GoldWorkCard
              kind="question_check"
              title="Question Check"
              purpose="Review generated questions before evidence judgment."
              status={
                expertState.qcPending > 0
                  ? `${expertState.qcPending} questions remaining`
                  : "Complete"
              }
              actionLabel={
                expertState.qcPending > 0
                  ? expertState.qcReviewed > 0
                    ? "Continue Question Check"
                    : "Start Question Check"
                  : undefined
              }
              onAction={
                expertState.qcPending > 0 && !closed
                  ? () =>
                      navigateToWork(
                        "question_check",
                        expertState.firstQcTaskId,
                      )
                  : undefined
              }
              disabled={closed}
            />
            <GoldWorkCard
              kind="rapid_fire"
              title="Rapid Fire"
              purpose="Judge how strongly a source supports the accepted question."
              status={
                expertState.relevancePending > 0
                  ? `${expertState.relevancePending} evidence judgments ready`
                  : expertState.qcPending > 0
                    ? "Available as accepted questions become ready"
                    : "Complete"
              }
              actionLabel={
                expertState.relevancePending > 0
                  ? expertState.relevanceCompleted > 0
                    ? "Continue Rapid Fire"
                    : "Start Rapid Fire"
                  : undefined
              }
              onAction={
                expertState.relevancePending > 0 && !closed
                  ? () =>
                      navigateToWork("rapid_fire", expertState.firstRfTaskId)
                  : undefined
              }
              disabled={closed}
            />
            <GoldWorkCard
              kind="evidence_sweep"
              title="Evidence Sweep"
              purpose="Optional spatial evidence review."
              status={expertState.relevancePending > 0 ? `${expertState.relevancePending} evidence judgments ready` : "No evidence judgments ready"}
              locked={!sweepApproved}
              lockedReason="Optional. Not available for production Gold work yet."
              actionLabel={sweepApproved && expertState.relevancePending > 0 ? "Open Evidence Sweep" : undefined}
              onAction={sweepApproved && expertState.relevancePending > 0 && !closed
                ? () => navigateToWork("evidence_sweep", expertState.firstRfTaskId)
                : undefined}
              disabled={closed}
            />
            <GoldWorkCard
              kind="chunk_duel"
              title="Chunk Duel"
              purpose="Optional preference comparison. Does not create canonical absolute Gold."
              status="Optional · Not available yet"
              locked
              lockedReason="Optional. Not available for production Gold work yet."
            />
          </section>
        </>
      ) : null}

      {prepareError ? (
        <p className="error-box" role="alert">
          {prepareError}
        </p>
      ) : null}

      {!reviewElsewhere ? <GoldCampaignAdvanced
        campaign={campaign}
        closed={closed}
        tasks={tasks}
        tasksLoading={tasksQuery.isLoading}
        tasksError={
          tasksQuery.isError ? goldLabErrorMessage(tasksQuery.error) : null
        }
        sessionGame={session.game}
        sessionWorkload={session.workload}
        caseIds={caseIds}
        selectedCaseId={selectedCaseId}
        matchingPendingCount={matchingPending.length}
        prepareError={null}
        closeError={closeError}
        closeBusy={closeMutation.isPending}
        onGameChange={onGameChange}
        onWorkloadChange={onWorkloadChange}
        onCaseChange={onCaseChange}
        onPrepareSession={onPrepareSession}
        prepareDisabled={
          closed ||
          tasksQuery.isLoading ||
          tasksQuery.isError ||
          matchingPending.length === 0 ||
          (session.workload === "case" && !selectedCaseId)
        }
        onRequestClose={() => {
          setCloseError(null);
          setConfirmClose(true);
        }}
      /> : null}

      <ConfirmDialog
        open={confirmClose}
        title={campaign.review_run_label ? "Complete this review?" : "Close this campaign?"}
        body={campaign.review_run_label
          ? "The judgments stay readable. Completing the review prevents further changes."
          : "Closing is permanent. The campaign stays readable, but new expert-session preparation will be disabled."}
        confirmLabel={campaign.review_run_label ? "Complete review" : "Close campaign"}
        danger
        busy={closeMutation.isPending}
        onConfirm={() => closeMutation.mutate()}
        onCancel={() => setConfirmClose(false)}
      />
    </div>
  );
}

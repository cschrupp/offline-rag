import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Button } from "../../../components/Button";
import { ConfirmDialog } from "../../../components/ConfirmDialog";
import { closeGoldCampaign, listGoldTasks } from "../api/client";
import { goldLabErrorMessage } from "../errors/goldLabErrors";
import { EVIDENCE_SWEEP_GAME_ID, EVIDENCE_SWEEP_PRESENTATION_ID, isAllowProduction } from "../policy/presentations";
import { useGoldLabGuide } from "../guide/GoldLabGuideContext";
import { goldLabQueryKeys } from "../queryKeys";
import { applySessionConfig } from "../state/sessionConfig";
import type { GoldCampaign } from "../types";
import { continueAnchorTaskId, deriveExpertCampaignState } from "./deriveExpertCampaignState";

export function GoldAssignmentReview({ campaign }: { campaign: GoldCampaign }) {
  const id = campaign.campaign_id;
  const queries = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const tasks = useQuery({
    queryKey: goldLabQueryKeys.tasks(id),
    queryFn: ({ signal }) => listGoldTasks(id, undefined, signal),
    refetchOnMount: "always",
  });
  const finish = useMutation({
    mutationFn: () => closeGoldCampaign(id),
    onSuccess: async () => {
      setConfirm(false);
      await queries.invalidateQueries({ queryKey: goldLabQueryKeys.campaign(id) });
    },
  });
  const closed = campaign.status === "closed";
  const state = deriveExpertCampaignState(tasks.data?.tasks ?? []);
  const { setGuideKey } = useGoldLabGuide();
  useEffect(() => {
    setGuideKey(closed ? "offline_complete" : "offline_review");
  }, [closed, setGuideKey]);
  const game = state.nextPrimaryGame;
  const next = game ? applySessionConfig(new URLSearchParams(), {
    game, workload: "until_stop", taskId: continueAnchorTaskId(state),
  }) : null;
  const sweep = game === "rapid_fire" &&
    isAllowProduction(EVIDENCE_SWEEP_GAME_ID, EVIDENCE_SWEEP_PRESENTATION_ID)
    ? applySessionConfig(new URLSearchParams(), { game: "evidence_sweep", workload: "until_stop", taskId: null })
    : null;
  return <div className="stack gold-lab-page">
    <Button variant="secondary" to="/gold-lab/assignments">My review assignments</Button>
    <header>
      <h1>{campaign.review_run_label}</h1>
      <p>Assigned to {campaign.reviewer_label} · {closed ? "Completed" : "Assignment verified"}</p>
    </header>
    {tasks.isPending ? <p role="status">Loading review progress…</p> : null}
    {tasks.isSuccess ? <section className="card stack">
      <h2>Review questions</h2>
      <p>Decide whether each frozen question is suitable as written.</p>
      <p>{state.qcReviewed} of {state.qcReviewed + state.qcPending} reviewed</p>
      <h2>Review evidence</h2>
      <p>Judge how well each passage supports its accepted question.</p>
      <p>{state.relevanceCompleted} judged · {state.relevancePending} ready · {state.relevanceBlocked} awaiting Question Check · {state.relevanceExcluded} excluded</p>
      {!closed && next ? <Button to={`/gold-lab/campaigns/${id}/work?${next}`}>
        {game === "question_check" ? (state.qcReviewed ? "Resume question review" : "Start question review") :
          (state.relevanceCompleted ? "Resume evidence review" : "Start evidence review")}
      </Button> : null}
      {!closed && sweep ? <Button variant="secondary" to={`/gold-lab/campaigns/${id}/work?${sweep}`}>Review with Evidence Sweep</Button> : null}
    </section> : null}
    <section className="card stack">
      <h2>Return your review</h2>
      {!closed ? <p>End a session to pause and resume later. Completing the review locks your judgments.</p> : null}
      {closed ? <>
        <p>Send the downloaded response file to the scientist who issued your assignment.</p>
        <a href={`/v1/gold-lab/campaigns/${id}/portable-response`} download>Download completed response</a>
      </> : <>
        {tasks.isSuccess && state.primaryComplete ? <Button onClick={() => setConfirm(true)}>Finish review</Button> :
          <p>The completed response becomes available after you resolve the assigned questions and evidence.</p>}
        <a href={`/v1/gold-lab/campaigns/${id}/portable-response`} download>Download progress response</a>
      </>}
    </section>
    {tasks.error || finish.error ? <p role="alert">{goldLabErrorMessage(tasks.error ?? finish.error)}</p> : null}
    <ConfirmDialog open={confirm} title="Complete this review?" body="Completing the review locks your judgments and makes the completed response available."
      confirmLabel="Complete review" busy={finish.isPending} onCancel={() => setConfirm(false)} onConfirm={() => finish.mutate()} />
  </div>;
}

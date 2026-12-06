import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Button } from "../../../components/Button";
import { goldLabErrorMessage } from "../errors/goldLabErrors";
import { goldLabQueryKeys } from "../queryKeys";
import type { GoldCampaign } from "../types";
import { downloadReviewAssignment, GoldResponseImport } from "./GoldResponseImport";

export function GoldPortableReview({ campaign }: { campaign: GoldCampaign }) {
  const status = campaign.portable_review;
  const queries = useQueryClient();
  const id = campaign.campaign_id;
  async function refresh() {
    await Promise.all([
      queries.invalidateQueries({ queryKey: goldLabQueryKeys.campaign(id) }),
      queries.invalidateQueries({ queryKey: goldLabQueryKeys.tasks(id) }),
      queries.invalidateQueries({ queryKey: [`/v1/gold-lab/campaigns/${id}/scientific-seals`] }),
    ]);
  }
  const issue = useMutation({ mutationFn: downloadReviewAssignment, onSuccess: refresh });

  if (!status || status.offline || !campaign.review_study_id) return null;
  return <section className="card stack">
    <h2>Offline collaboration</h2>
    {status.issued ? <>
      <p>Send the assignment file to the reviewer, then import the returned response.</p>
      <Button onClick={() => issue.mutate(id)} disabled={issue.isPending}>Download assignment again</Button>
      {campaign.status === "open" ? <GoldResponseImport runId={id} studyId={campaign.review_study_id} onImported={() => void refresh()} /> : null}
    </> : <p>Export assignments from the study’s Review Runs list before recording local judgments.
      {campaign.status === "closed" ? " This run is closed. Create a fresh run for independent review." : ""}
    </p>}
    {status.received ? <p role="status">{status.response_completed
      ? "Completed response imported. Evaluate this review from the study."
      : "Review progress imported. Import the completed response when ready."}</p> : null}
    <Link to={`/gold-lab/studies/${campaign.review_study_id}?tab=review-runs`}>Manage review runs</Link>
    {issue.error ? <p role="alert">{goldLabErrorMessage(issue.error)}</p> : null}
  </section>;
}

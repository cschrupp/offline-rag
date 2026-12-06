import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { apiRequest } from "../../../api/client";
import { Button } from "../../../components/Button";
import { goldLabErrorMessage } from "../errors/goldLabErrors";
import { goldLabQueryKeys } from "../queryKeys";
import type { GoldCampaign } from "../types";

const campaignApi = "/v1/gold-lab/campaigns";

export function GoldPortableReview({ campaign }: { campaign: GoldCampaign }) {
  const status = campaign.portable_review;
  const endpoint = `${campaignApi}/${encodeURIComponent(campaign.campaign_id)}`;
  const queries = useQueryClient();
  const [attested, setAttested] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  async function refresh() {
    await Promise.all([
      queries.invalidateQueries({ queryKey: goldLabQueryKeys.campaign(campaign.campaign_id) }),
      queries.invalidateQueries({ queryKey: goldLabQueryKeys.tasks(campaign.campaign_id) }),
      queries.invalidateQueries({ queryKey: [`${endpoint}/scientific-seals`] }),
    ]);
  }
  const issue = useMutation({
    mutationFn: () => apiRequest<unknown>(`${endpoint}/portable-assignment`, { method: "POST", json: {} }),
    onSuccess: async (document) => {
      const fileUrl = URL.createObjectURL(new Blob([JSON.stringify(document)], { type: "application/json" }));
      const link = window.document.createElement("a");
      link.href = fileUrl;
      link.download = `${campaign.campaign_id}-assignment.json`;
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(fileUrl), 1000);
      await refresh();
    },
  });
  const receive = useMutation({
    mutationFn: (response: File) => apiRequest<{ completed: boolean; already_imported: boolean }>(
      `${endpoint}/portable-response`, {
        method: "POST", body: response, headers: { "Content-Type": "application/json", Attested: "true" },
      },
    ),
    onSuccess: refresh,
  });

  if (!status) return null;
  if (status.offline) return (
    <section className="card stack">
      <h2>Return your review</h2>
      <p>{campaign.status === "closed"
        ? "Download the completed response and return it to the scientist who issued the assignment."
        : "Your work is saved here. You can return a progress file now, or finish the assigned tasks and mark the review complete before exporting."}</p>
      <a href={`${endpoint}/portable-response`} download>
        {campaign.status === "closed" ? "Download completed response" : "Download progress response"}
      </a>
    </section>
  );
  return (
    <section className="card stack">
      <h2>Offline collaboration</h2>
      <p>{status.issued
        ? "Send the assignment file to this reviewer. Import the returned file here. This run receives judgments from the offline assignment."
        : "Export this assignment before recording any local judgments. The file contains the assigned source excerpts. Share it with the intended reviewer."}</p>
      {(campaign.status === "open" || status.issued) ? (
        <Button onClick={() => issue.mutate()} disabled={issue.isPending}>
          {status.issued ? "Download assignment again" : "Export assignment"}
        </Button>
      ) : null}
      {status.issued && campaign.status === "open" ? (
        <form className="stack" onSubmit={(event) => {
          event.preventDefault();
          if (file && attested) receive.mutate(file);
        }}>
          <label>Review response file <input type="file" accept=".json,application/json"
            required onChange={(event) => setFile(event.target.files?.[0] ?? null)} /></label>
          <label>
            <input type="checkbox" checked={attested} onChange={(event) => setAttested(event.target.checked)} />
            {" "}I confirm this file came from the assigned reviewer.
          </label>
          <Button type="submit" disabled={!file || !attested || receive.isPending}>Import response</Button>
        </form>
      ) : null}
      {status.received ? (
        <p role="status">{status.response_completed
          ? "Completed response imported. Complete the run to use it in scientific analysis."
          : "Review progress imported. This run is waiting for a completed response."}</p>
      ) : null}
      {issue.error || receive.error ? <p role="alert">{goldLabErrorMessage(issue.error ?? receive.error)}</p> : null}
    </section>
  );
}

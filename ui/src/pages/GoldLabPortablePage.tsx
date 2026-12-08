import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { isApiError } from "../api/errors";
import { apiRequest } from "../api/client";
import { Button } from "../components/Button";
import { goldLabErrorMessage } from "../features/goldLab/errors/goldLabErrors";

const endpoint = "/v1/gold-lab/portable-assignments";
type ImportedRun = {
  campaign_id: string;
  reviewer_label: string;
  run_label: string;
  status: "open" | "closed";
};

export function GoldLabPortablePage() {
  const navigate = useNavigate();
  const [file, setFile] = useState<File | null>(null);
  const assignments = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) => apiRequest<{ runs: ImportedRun[]; review_only: boolean }>(endpoint, { signal }),
  });
  const load = useMutation({
    mutationFn: (assignment: File) => apiRequest<{ campaign_id: string }>(endpoint, {
      method: "POST", body: assignment, headers: { "Content-Type": "application/json" },
    }),
    onSuccess: (result) => navigate(`/gold-lab/campaigns/${result.campaign_id}`),
  });
  const ownAssignmentConflict = isApiError(load.error) &&
    load.error.details?.reason === "portable_assignment_run_conflict" &&
    assignments.data?.review_only === false;
  const localBrowser = ["127.0.0.1", "localhost", "[::1]"].includes(window.location.hostname);
  return (
    <div className="stack gold-lab-page">
      {!assignments.data?.review_only ? <Link to="/gold-lab">Back to Gold Lab</Link> : null}
      <h1>My review assignments</h1>
      {assignments.data ? <p>{assignments.data.review_only ? "Offline reviewer" : "Scientist workspace"}</p> : null}
      <section className="card stack" id="import-assignment">
        <h2>Import an assignment</h2>
        <p>Import an assignment you received from a scientist, or resume an imported review under Your assignments. To rehearse your own exported assignment, use the independent reviewer environment. Import completed response files from the originating scientific study’s Review Runs tab.</p>
        <form className="stack" onSubmit={(event) => {
          event.preventDefault();
          if (file) load.mutate(file);
        }}>
          <label>Assignment file <input required type="file" accept=".json,application/json"
            onChange={(event) => { setFile(event.target.files?.[0] ?? null); load.reset(); }} /></label>
          <Button type="submit" disabled={!file || load.isPending}>Import assignment</Button>
        </form>
        {ownAssignmentConflict ? <div className="stack">
          <p role="alert">This installation owns the scientific run. Use the independent reviewer environment to keep rehearsal judgments separate until you explicitly import a response.</p>
          {localBrowser ? <a href="seneca-offline-review://open">Open reviewer environment</a> : null}
          <p>If the link is unavailable, open Seneca Offline Review from your workstation’s application menu or on a separate installation. In My review assignments, select {file?.name ?? "the original assignment file"} again and choose Import assignment. Imported work can be resumed there.</p>
        </div> : load.error ? <p role="alert">{goldLabErrorMessage(load.error)}</p> : null}
      </section>
      <section className="card stack">
        <h2>Your assignments</h2>
        {assignments.data?.runs.length === 0 ? <p>No assignments imported yet.</p> : null}
        {assignments.data?.runs.map((run) => (
          <article key={run.campaign_id} className="stack">
            <h3>{run.run_label}</h3>
            <p>{run.reviewer_label} · {run.status === "open" ? "In progress" : "Complete"}</p>
            <Link to={`/gold-lab/campaigns/${run.campaign_id}`}>
              {run.status === "open" ? "Open or resume review" : "Open completed review"}
            </Link>
          </article>
        ))}
      </section>
      {assignments.error ? <p role="alert">{goldLabErrorMessage(assignments.error)}</p> : null}
    </div>
  );
}

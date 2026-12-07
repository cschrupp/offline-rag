import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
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
  return (
    <div className="stack gold-lab-page">
      {!assignments.data?.review_only ? <Link to="/gold-lab">Back to Gold Lab</Link> : null}
      <h1>My review assignments</h1>
      <section className="card stack" id="import-assignment">
        <h2>Import an assignment</h2>
        <p>Open the assignment file from the scientist. Review the frozen questions and passages, then return your response file.</p>
        <form className="stack" onSubmit={(event) => {
          event.preventDefault();
          if (file) load.mutate(file);
        }}>
          <label>Assignment file <input required type="file" accept=".json,application/json"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)} /></label>
          <Button type="submit" disabled={!file || load.isPending}>Import assignment</Button>
        </form>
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
      {load.error || assignments.error ? <p role="alert">{goldLabErrorMessage(load.error ?? assignments.error)}</p> : null}
    </div>
  );
}

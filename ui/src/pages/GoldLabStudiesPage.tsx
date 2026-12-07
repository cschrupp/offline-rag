import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { apiRequest } from "../api/client";
import { GoldReviewRuns } from "../features/goldLab/shell/GoldReviewRuns";
import { goldLabErrorMessage } from "../features/goldLab/errors/goldLabErrors";

type Study = {
  study_id: string;
  title: string;
  source: string;
  workspace_id: string | null;
  held: boolean;
  created_at: string;
};

export function GoldLabStudiesPage() {
  const studies = useQuery({
    queryKey: ["gold-lab", "studies"],
    queryFn: ({ signal }) => apiRequest<{ studies: Study[] }>("/v1/gold-lab/studies", { signal }),
  });
  return (
    <div className="stack gold-lab-page">
      <Link to="/gold-lab">Back to Gold Lab</Link>
      <h1>Scientific studies</h1>
      {studies.isLoading ? <p>Loading studies…</p> : null}
      {studies.error ? <p role="alert">{goldLabErrorMessage(studies.error)}</p> : null}
      {studies.data?.studies.length === 0 ? <p>No scientific studies have been admitted.</p> : null}
      {studies.data?.studies.map((study) => (
        <article className="card stack" key={study.study_id}>
          <h2><Link to={`/gold-lab/studies/${study.study_id}`}>{study.title}</Link></h2>
          <p>{study.workspace_id ? "Workspace publication" : "Historical experiment"} · {study.source}{study.held ? " · Held" : ""}</p>
          <small>{new Date(study.created_at).toLocaleString()}</small>
        </article>
      ))}
    </div>
  );
}

export function GoldLabStudyPage() {
  const { campaignId = "" } = useParams();
  return <GoldReviewRuns key={campaignId} campaignId={campaignId} />;
}

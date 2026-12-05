import { useMutation, useQueries, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { apiRequest } from "../../../api/client";
import { Button } from "../../../components/Button";
import { goldLabErrorMessage } from "../errors/goldLabErrors";

type Run = {
  campaign_id: string;
  run_label: string;
  reviewer_label: string;
  status: "open" | "closed";
  archived: boolean;
  assigned: number;
  completed: number;
  unassigned_groups: number;
  excluded_candidates: number;
  unjudged_candidates: number;
};
type Study = {
  groups: { id: string; question: string; candidates: number }[];
  runs: Run[];
};
type Seal = { seal_id: string; completed: boolean; consensus?: boolean };
type Selection = { run_id: string; seal_id: string };
type Analysis = {
  completed?: boolean;
  campaign_id?: string;
  seal_id?: string;
  unresolved_groups?: string[];
  analysis_id?: string;
  agreement?: number | null;
  jointly_judged?: number;
  exact_matches?: number;
  grade_matrix?: number[][];
  assigned_overlap_groups?: string[];
  question_check_disagreements?: string[];
};
const campaignApi = "/v1/gold-lab/campaigns";

export function GoldReviewRuns({ campaignId }: { campaignId: string }) {
  const endpoint = `${campaignApi}/${campaignId}/review-runs`;
  const study = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) => apiRequest<Study>(endpoint, { signal }),
  });
  const runs = study.data?.runs ?? [];
  const completed = runs.filter((run) => run.status === "closed");
  const runSeals = useQueries({
    queries: completed.map((run) => ({
      queryKey: [campaignApi, run.campaign_id, "review-seals"],
      queryFn: ({ signal }: { signal: AbortSignal }) => apiRequest<{ seals: Seal[] }>(
        `${campaignApi}/${run.campaign_id}/scientific-seals`, { signal },
      ),
    })),
  });
  const options = completed.flatMap((run, i) =>
    (runSeals[i].data?.seals ?? []).filter((seal) => seal.completed && !seal.consensus)
      .map((seal) => ({ ...seal, run_id: run.campaign_id, label: run.run_label })),
  );
  const [subset, setSubset] = useState(false);
  const [operation, setOperation] = useState("agreement");
  const [selected, setSelected] = useState<string[]>([]);
  const [adjudication, setAdjudication] = useState("");
  const intent = useRef<{ fingerprint: string; key: string } | null>(null);
  const create = useMutation({
    mutationFn: (data: FormData) => {
      const body = {
        reviewer_id: data.get("reviewer_id"),
        reviewer_label: data.get("reviewer_label"),
        run_label: data.get("run_label"),
        group_ids: subset ? data.getAll("group_ids") : null,
      };
      const fingerprint = JSON.stringify(body);
      if (intent.current?.fingerprint !== fingerprint) {
        intent.current = { fingerprint, key: crypto.randomUUID() };
      }
      return apiRequest(endpoint, { method: "POST", json: body, headers: {
        "Idempotency-Key": intent.current.key,
      } });
    },
    onSuccess: async () => {
      intent.current = null;
      await study.refetch();
    },
  });
  const retire = useMutation({
    mutationFn: ({ id, archive }: { id: string; archive: boolean }) => apiRequest(
      `${campaignApi}/${id}/review-run${archive ? "/archive" : ""}`,
      { method: archive ? "POST" : "DELETE" },
    ),
    onSuccess: async () => { await study.refetch(); },
  });
  const choose = (key: string): Selection => {
    const [run_id, seal_id] = key.split("/");
    return { run_id, seal_id };
  };
  const analyze = useMutation({
    mutationFn: () => apiRequest<Analysis>(`${campaignApi}/${campaignId}/review-analysis`, {
      method: "POST",
      json: { operation, runs: selected.map(choose), adjudicator: adjudication ? choose(adjudication) : null },
    }),
  });
  const approve = useMutation({
    mutationFn: (data: FormData) => apiRequest(`${campaignApi}/${campaignId}/review-reference`, {
      method: "POST",
      json: { ...choose(String(data.get("reference"))), approved_by: data.get("authority") },
    }),
  });
  const result = analyze.data;
  return (
    <section className="card stack">
      <h2>Review runs</h2>
      <p>Each run has separate judgments and progress against this study’s saved evidence.</p>
      <form className="stack" onSubmit={(event) => {
        event.preventDefault();
        create.mutate(new FormData(event.currentTarget));
      }}>
        <label>Run label <input name="run_label" required maxLength={128} /></label>
        <label>Reviewer identity <input name="reviewer_id" required maxLength={128} /></label>
        <label>Reviewer display name <input name="reviewer_label" required maxLength={128} /></label>
        <label><input type="checkbox" checked={subset} onChange={(event) => setSubset(event.target.checked)} /> Select review groups</label>
        {subset ? <fieldset><legend>Groups to assign</legend>
          {study.data?.groups.map((group) => (
            <label key={group.id} style={{ display: "block" }}>
              <input name="group_ids" type="checkbox" value={group.id} /> {group.question} · {group.candidates} candidates
            </label>
          ))}
        </fieldset> : null}
        <Button type="submit" disabled={!study.data || create.isPending}>Create review run</Button>
      </form>
      {runs.map((run) => <article className="card stack" key={run.campaign_id}>
        <h3>{run.run_label}</h3>
        <p>{run.reviewer_label} · {run.archived ? "Archived" : run.status} · {run.completed} / {run.assigned} assigned tasks completed</p>
        <p>{run.unassigned_groups} unassigned groups · {run.excluded_candidates} excluded candidates · {run.unjudged_candidates} unjudged candidates</p>
        <Link to={`/gold-lab/campaigns/${run.campaign_id}`}>{run.status === "open" ? "Open or resume run" : "Open run and Results"}</Link>
        {!run.archived ? <div className="row">
          <Button variant="secondary" disabled={retire.isPending} onClick={() => {
            if (window.confirm(`Delete the disposable run “${run.run_label}” and its judgments?`)) {
              retire.mutate({ id: run.campaign_id, archive: false });
            }
          }}>Delete disposable run</Button>
          {run.status === "closed" ? <Button variant="secondary" disabled={retire.isPending} onClick={() => retire.mutate({ id: run.campaign_id, archive: true })}>Archive run</Button> : null}
        </div> : null}
      </article>)}
      {options.length ? <details className="stack">
        <summary>Compare completed review runs</summary>
        <label>Scientific operation <select value={operation} onChange={(event) => {
          setOperation(event.target.value); setSelected([]); setAdjudication(""); analyze.reset();
        }}>
          <option value="agreement">Review agreement</option>
          <option value="consensus">Register consensus</option>
          <option value="calibration">Compare to approved reference</option>
        </select></label>
        <p>Register an individual seal on each completed run before selecting it here.</p>
        {operation === "calibration" ? [0, 1].map((i) => (
          <label key={i}>{i === 0 ? "Calibration run" : "Approved reference"} <select value={selected[i] ?? ""} onChange={(event) => {
            const next = [...selected];
            next[i] = event.target.value;
            setSelected(next);
            analyze.reset();
          }}><option value="">Select a seal</option>{options.map((option) => (
            <option key={option.seal_id} value={`${option.run_id}/${option.seal_id}`}>{option.label} · {option.seal_id.slice(9, 21)}</option>
          ))}</select></label>
        )) : options.map((option) => {
          const key = `${option.run_id}/${option.seal_id}`;
          return <label key={key} style={{ display: "block" }}>
            <input type="checkbox" checked={selected.includes(key)} onChange={(event) => {
              setSelected(event.target.checked ? [...selected, key] : selected.filter((value) => value !== key));
              analyze.reset();
            }} /> {option.label} · {option.seal_id.slice(9, 21)}
          </label>;
        })}
        {operation === "consensus" ? <label>Completed adjudication run <select value={adjudication} onChange={(event) => setAdjudication(event.target.value)}>
          <option value="">None</option>
          {options.map((option) => <option key={option.seal_id} value={`${option.run_id}/${option.seal_id}`}>{option.label}</option>)}
        </select></label> : null}
        <Button disabled={selected.filter(Boolean).length < 2 || (operation !== "consensus" && selected.length !== 2) || analyze.isPending}
          onClick={() => analyze.mutate()}>Run selected operation</Button>
        {result?.grade_matrix ? <>
          <p>{result.exact_matches} exact matches across {result.jointly_judged} jointly judged passages and {result.assigned_overlap_groups?.length} overlapping groups.</p>
          <p>{result.question_check_disagreements?.length} conflicting Question Check decisions.</p>
          <table>
            <caption>Grade agreement counts</caption>
            <thead><tr><th scope="col">First run</th>{[0, 1, 2].map((grade) => <th key={grade} scope="col">Second run grade {grade}</th>)}</tr></thead>
            <tbody>{result.grade_matrix.map((row, i) => <tr key={i}><th scope="row">Grade {i}</th>{row.map((value, j) => <td key={j}>{value}</td>)}</tr>)}</tbody>
          </table>
        </> : null}
        {result?.unresolved_groups?.length ? <p>Adjudication required for {result.unresolved_groups.join(", ")}.</p> : null}
        {result?.campaign_id ? <Link to={`/gold-lab/campaigns/${result.campaign_id}`}>Open run with registered consensus seal</Link> : null}
        <form className="stack" onSubmit={(event) => {
          event.preventDefault();
          approve.mutate(new FormData(event.currentTarget));
        }}>
          <label>Reference seal <select name="reference" required defaultValue="">
            <option value="" disabled>Select a seal to approve</option>
            {options.map((option) => <option key={option.seal_id} value={`${option.run_id}/${option.seal_id}`}>{option.label}</option>)}
          </select></label>
          <label>Approving authority <input name="authority" required maxLength={128} /></label>
          <Button type="submit" variant="secondary" disabled={approve.isPending}>Approve calibration reference</Button>
          {approve.isSuccess ? <p role="status">Calibration reference approved.</p> : null}
        </form>
      </details> : null}
      {[study.error, create.error, retire.error, analyze.error, approve.error].filter(Boolean).map((error, i) => (
        <p role="alert" key={i}>{goldLabErrorMessage(error)}</p>
      ))}
    </section>
  );
}

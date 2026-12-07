import { useMutation, useQueries, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { apiRequest } from "../../../api/client";
import { closeGoldCampaign } from "../api/client";
import { downloadReviewAssignment, GoldResponseImport, type ImportedResponse } from "./GoldResponseImport";
import { Button } from "../../../components/Button";
import { GoldExperimentResults } from "./GoldExperimentResults";
import { goldLabErrorMessage } from "../errors/goldLabErrors";

type Run = {
  campaign_id: string;
  has_judgments: boolean;
  work_complete: boolean;
  portable_review: { issued: boolean; received: boolean; response_completed: boolean };
  run_label: string;
  reviewer_label: string;
  reviewer_id: string;
  group_ids: string[] | null;
  referenced: boolean;
  status: "open" | "closed";
  archived: boolean;
  assigned: number;
  completed: number;
  unassigned_groups: number;
  excluded_candidates: number;
  unjudged_candidates: number;
};
type Reviewer = { reviewer_id: string; label: string };
type Study = {
  title: string;
  source: string;
  held: boolean;
  experiment_sha256: string;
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
  operation?: string;
  kind?: "intra_reviewer" | "inter_reviewer";
  known_overlap_candidates?: number;
  unjudged_in_overlap?: number[];
  excluded_candidates_in_overlap?: number[];
  excluded_groups?: string[][];
  weighted_kappa?: { weighting: string; value: number | null; undefined_reason: string | null };
  review_sources?: (Selection & { reviewer_id: string; ledger_watermark: number })[];
  adjudicator?: Selection | null;
  resolved_groups?: string[];
  assigned_overlap_groups?: string[];
  question_check_disagreements?: string[];
};
const campaignApi = "/v1/gold-lab/campaigns";

export function GoldReviewRuns({ campaignId }: { campaignId: string }) {
  const endpoint = `${campaignApi}/${campaignId}/review-runs`;
  const study = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) => apiRequest<Study>(endpoint, { signal }),
    refetchOnMount: "always",
  });
  const navigate = useNavigate();
  const location = useLocation();
  const incoming = (location.state as { imported?: ImportedResponse } | null)?.imported;
  const [section, setSection] = useState(incoming || new URLSearchParams(location.search).get("tab") === "review-runs" ? "Review Runs" : "Overview");
  const [notice, setNotice] = useState(incoming?.completed ? "Completed response received. Evaluate the review below." :
    incoming ? "Review progress received. Import the completed response when ready." : "");
  const [focusedRun, setFocusedRun] = useState(incoming?.campaign_id);
  const [creating, setCreating] = useState(false);
  const [importFor, setImportFor] = useState<string | null>(null);
  const [confirmEvaluation, setConfirmEvaluation] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [savedAnalysis, setSavedAnalysis] = useState("");
  const [resultRun, setResultRun] = useState("");
  const [resultSeal, setResultSeal] = useState("");
  const reviewers = useQuery({
    queryKey: ["/v1/gold-lab/reviewers"],
    queryFn: ({ signal }) => apiRequest<{ reviewers: Reviewer[] }>("/v1/gold-lab/reviewers", { signal }),
    enabled: section === "Review Runs",
  });
  const analysesEndpoint = `${campaignApi}/${campaignId}/review-analysis`;
  const analyses = useQuery({
    queryKey: [analysesEndpoint],
    queryFn: ({ signal }) => apiRequest<{ analyses: Analysis[] }>(analysesEndpoint, { signal }),
    enabled: section === "Results",
  });
  const reviewerMutation = useMutation({
    mutationFn: (label: string) => apiRequest<Reviewer>(
      `/v1/gold-lab/reviewers${reviewer ? `/${encodeURIComponent(reviewer)}` : ""}`,
      { method: reviewer ? "PATCH" : "POST", json: { label } },
    ),
    onSuccess: async (identity) => {
      setReviewer(identity.reviewer_id);
      await Promise.all([reviewers.refetch(), study.refetch()]);
    },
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
      .map((seal) => ({ ...seal, run_id: run.campaign_id, label: run.run_label, reviewer_id: run.reviewer_id })),
  );
  const [subset, setSubset] = useState(false);
  const [operation, setOperation] = useState("agreement");
  const [selected, setSelected] = useState<string[]>([]);
  const [adjudication, setAdjudication] = useState("");
  const intent = useRef<{ fingerprint: string; key: string } | null>(null);
  const create = useMutation({
    mutationFn: ({ data, action }: { data: FormData; action: string }) => {
      const body = {
        reviewer_id: reviewer,
        reviewer_label: reviewers.data?.reviewers.find((item) => item.reviewer_id === reviewer)?.label,
        run_label: data.get("run_label"),
        group_ids: subset ? data.getAll("group_ids") : null,
      };
      const fingerprint = JSON.stringify(body);
      if (intent.current?.fingerprint !== fingerprint) {
        intent.current = { fingerprint, key: crypto.randomUUID() };
      }
      return apiRequest<{ campaign_id: string }>(endpoint, { method: "POST", json: body, headers: {
        "Idempotency-Key": intent.current.key,
      } }).then((run) => ({ ...run, action }));
    },
    onSuccess: async ({ campaign_id, action }) => {
      intent.current = null;
      setCreating(false);
      setFocusedRun(campaign_id);
      if (action === "local") navigate(`/gold-lab/campaigns/${campaign_id}`);
      if (action === "export") transfer.mutate(campaign_id);
      await study.refetch();
    },
  });
  const transfer = useMutation({
    mutationFn: downloadReviewAssignment,
    onSuccess: async () => {
      setNotice("Assignment downloaded. Send the file to the reviewer, then import their response here.");
      await study.refetch();
    },
  });
  const evaluation = useMutation({
    mutationFn: async (run: Run) => {
      const url = `${campaignApi}/${run.campaign_id}/scientific-seals`;
      if (run.status === "open") await closeGoldCampaign(run.campaign_id);
      const readiness = await apiRequest<{ ledger_watermark: number; seals: (Seal & { ledger_watermark: number })[] }>(url);
      const existing = readiness.seals.find((seal) =>
        seal.completed && !seal.consensus && seal.ledger_watermark === readiness.ledger_watermark);
      const seal = existing ?? await apiRequest<Seal>(url, {
        method: "POST", json: { expected_watermark: readiness.ledger_watermark },
      });
      if (!seal.completed) throw new Error("Review registration is incomplete.");
      return { run: run.campaign_id, seal: seal.seal_id };
    },
    onSuccess: async (result) => {
      setConfirmEvaluation(null);
      setResultRun(result.run);
      setResultSeal(result.seal);
      setSection("Results");
    },
    onSettled: async () => {
      await Promise.all([study.refetch(), ...runSeals.map((query) => query.refetch())]);
    },
  });
  function imported(result: ImportedResponse) {
    setImportFor(null);
    setFocusedRun(result.campaign_id);
    setNotice(result.completed ? "Completed response received. Evaluate the review below." :
      "Review progress received. Import the completed response when ready.");
    void study.refetch();
  }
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
    onSuccess: async () => { await analyses.refetch(); },
  });
  const approve = useMutation({
    mutationFn: (data: FormData) => apiRequest(`${campaignApi}/${campaignId}/review-reference`, {
      method: "POST",
      json: { ...choose(String(data.get("reference"))), approved_by: data.get("authority") },
    }),
  });
  const result = analyze.data;
  const reopened = analyses.data?.analyses.find((item) => item.analysis_id === savedAnalysis);
  function openConsensus(analysis: Analysis) {
    if (!analysis.campaign_id || !analysis.seal_id) return;
    setResultRun(analysis.campaign_id);
    setResultSeal(analysis.seal_id);
    setSection("Results");
  }
  return (
    <div className="stack gold-lab-page">
      <Link to="/gold-lab/studies">Back to scientific studies</Link>
      <h1>{study.data?.title ?? "Scientific study"}</h1>
      <nav className="row" aria-label="Scientific study sections">
        {["Overview", "Review Runs", "Scientific Analysis", "Results"].map((name) => (
          <Button key={name} variant={section === name ? "primary" : "secondary"}
            aria-current={section === name ? "page" : undefined} onClick={() => setSection(name)}>{name}</Button>
        ))}
      </nav>
      {section === "Overview" && study.data ? <section className="card stack">
        <h2>Overview</h2>
        <p>{study.data.source} · {study.data.held ? "Held" : "Open for review runs"}</p>
        <p>{study.data.groups.length} frozen review groups · {study.data.groups.reduce((count, group) => count + group.candidates, 0)} candidate tasks · {runs.length} independent runs</p>
        <p>Experiment <code>{study.data.experiment_sha256}</code></p>
        <Link to={`/gold-lab/campaigns/${campaignId}`}>Open original campaign</Link>
      </section> : null}
      {section === "Review Runs" ? <section className="card stack">
      <h2>Review Runs</h2>
      {notice ? <p role="status">{notice}</p> : null}
      <div className="row">
        <Button disabled={study.data?.held} onClick={() => { setCreating(!creating); setImportFor(null); }}>New review run</Button>
        <Button variant="secondary" onClick={() => { setImportFor(importFor === "study" ? null : "study"); setCreating(false); }}>Import response</Button>
      </div>
      {importFor === "study" ? <GoldResponseImport studyId={campaignId} onImported={imported} /> : null}
      {creating ? <>
      <h3 id="create-review-run">Create a review run</h3>
      {study.data?.held ? <p>This study is held for qualification.</p> : <>
      <label htmlFor="study-reviewer">Reviewer</label><select id="study-reviewer" value={reviewer} onChange={(event) => setReviewer(event.target.value)}>
        <option value="">New reviewer</option>
        {reviewers.data?.reviewers.map((item) => <option key={item.reviewer_id} value={item.reviewer_id}>{item.label} · {item.reviewer_id.slice(-8)}</option>)}
      </select>
      <form className="row" key={reviewer} onSubmit={(event) => {
        event.preventDefault();
        reviewerMutation.mutate(String(new FormData(event.currentTarget).get("label")));
      }}>
        <label>Reviewer display name <input name="label" required maxLength={128}
          defaultValue={reviewers.data?.reviewers.find((item) => item.reviewer_id === reviewer)?.label ?? ""} /></label>
        <Button type="submit" disabled={reviewerMutation.isPending}>{reviewer ? "Save reviewer label" : "Create reviewer"}</Button>
      </form>
      </>}
      {!study.data?.held ? <form className="stack" onSubmit={(event) => {
        event.preventDefault();
        const submitter = (event.nativeEvent as SubmitEvent).submitter;
        const action = submitter instanceof HTMLButtonElement ? submitter.value : "local";
        create.mutate({ data: new FormData(event.currentTarget), action });
      }}>
        <label>Run label <input name="run_label" required maxLength={128} /></label>
        <label><input type="checkbox" checked={subset} onChange={(event) => setSubset(event.target.checked)} /> Select review groups</label>
        {subset ? <fieldset><legend>Groups to assign</legend>
          {study.data?.groups.map((group) => (
            <label key={group.id} style={{ display: "block" }}>
              <input name="group_ids" type="checkbox" value={group.id} /> {group.question} · {group.candidates} candidates
            </label>
          ))}
        </fieldset> : null}
        <div className="row">
          <Button type="submit" value="export" disabled={!study.data || !reviewer || create.isPending || transfer.isPending}>Create and export assignment</Button>
          <Button type="submit" value="local" variant="secondary" disabled={!study.data || !reviewer || create.isPending}>Create and review locally</Button>
        </div>
      </form> : null}
      </> : null}
      {[...runs].sort((left, right) => Number(right.campaign_id === focusedRun) - Number(left.campaign_id === focusedRun)).map((run) => {
        const portable = run.portable_review;
        const open = run.status === "open" && !run.archived;
        const ready = run.work_complete && (!portable?.issued || portable.response_completed);
        const saved = options.find((option) => option.run_id === run.campaign_id);
        const status = run.archived ? "Archived" : saved ? "Results available" :
          ready ? "Ready to evaluate" : portable?.issued ? "Awaiting response" :
          run.has_judgments ? "Review in progress" : open ? "Not started" : "Closed";
        return <article className="card stack" key={run.campaign_id}>
        <h3>{run.run_label}</h3>
        <p>{run.reviewer_label} · {status} · {run.completed} / {run.assigned} assigned tasks completed</p>
        <p>{run.referenced ? "Referenced by scientific artifacts" : "Disposable"} · {run.group_ids ? `${run.group_ids.length} assigned groups` : "Full study"}</p>
        <p>{run.unassigned_groups} unassigned groups · {run.excluded_candidates} excluded candidates · {run.unjudged_candidates} unjudged candidates</p>
        <div className="row">
          {portable?.issued || (open && !run.has_judgments) ? (
            <Button disabled={transfer.isPending} onClick={() => transfer.mutate(run.campaign_id)}>
              {portable?.issued ? "Download assignment" : "Export assignment"}
            </Button>
          ) : null}
          {open && portable?.issued ? <Button onClick={() => setImportFor(run.campaign_id)}>Import response</Button> : null}
          {open && !portable?.issued && !ready ? (
            <Button to={`/gold-lab/campaigns/${run.campaign_id}`}>{run.has_judgments ? "Resume review" : "Review locally"}</Button>
          ) : <Link to={`/gold-lab/campaigns/${run.campaign_id}`}>Inspect review</Link>}
          {saved ? <Button onClick={() => { setResultRun(saved.run_id); setResultSeal(saved.seal_id); setSection("Results"); }}>View Results</Button> :
            ready && !run.archived ? <Button onClick={() => setConfirmEvaluation(run.campaign_id)}>Evaluate review</Button> : null}
        </div>
        {portable?.issued && !portable.response_completed ? <p>Send the assignment to the reviewer and import their completed response to evaluate.</p> : null}
        {!portable?.issued && (run.has_judgments || !open) ? <p>
          Export unavailable. {run.has_judgments ? "This run already contains local judgments." : "This run is closed."}{" "}
          <Button variant="secondary" onClick={() => { setCreating(true); requestAnimationFrame(() => document.getElementById("create-review-run")?.scrollIntoView()); }}>Create a fresh run for an independent reviewer</Button>
        </p> : null}
        {importFor === run.campaign_id ? <GoldResponseImport studyId={campaignId} runId={run.campaign_id} onImported={imported} /> : null}
        {confirmEvaluation === run.campaign_id ? <section className="stack">
          <p>{open ? "This completes the run and locks its judgments. " : ""}
            Saving the review preserves the exact scientific input. Once saved, the run can be archived instead of deleted.</p>
          <div className="row">
            <Button disabled={evaluation.isPending} onClick={() => evaluation.mutate(run)}>Save review and open Results</Button>
            <Button variant="secondary" disabled={evaluation.isPending} onClick={() => setConfirmEvaluation(null)}>Cancel</Button>
          </div>
        </section> : null}
        {!run.archived ? <div className="row">
          {!run.referenced ? <Button variant="secondary" disabled={retire.isPending} onClick={() => {
            if (window.confirm(`Delete the disposable run “${run.run_label}” and its judgments?`)) {
              retire.mutate({ id: run.campaign_id, archive: false });
            }
          }}>Delete disposable run</Button> : null}
          {run.referenced && run.status === "closed" ? <Button variant="secondary" disabled={retire.isPending} onClick={() => retire.mutate({ id: run.campaign_id, archive: true })}>Archive run</Button> : null}
        </div> : null}
      </article>; })}
      </section> : null}
      {section === "Scientific Analysis" ? <section className="card stack">
        <h2>Scientific Analysis</h2>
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
            <input type="checkbox" checked={selected.includes(key)}
              disabled={operation === "consensus" && !selected.includes(key)
                && options.some((other) => other.reviewer_id === option.reviewer_id && selected.includes(`${other.run_id}/${other.seal_id}`))}
              onChange={(event) => {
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
        {result ? <ReviewReport result={result} /> : null}
        {result?.unresolved_groups?.length ? <p>Adjudication required for {result.unresolved_groups.join(", ")}.</p> : null}
        {result?.campaign_id ? <Button onClick={() => openConsensus(result)}>Open consensus Results</Button> : null}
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
      </section> : null}
      {section === "Results" ? <section className="stack">
        <div className="card stack">
          <h2>Results</h2>
          <label>Saved scientific analysis <select value={savedAnalysis} onChange={(event) => setSavedAnalysis(event.target.value)}>
            <option value="">Select a saved analysis</option>
            {analyses.data?.analyses.map((item) => <option key={item.analysis_id} value={item.analysis_id}>{item.operation} · {item.analysis_id?.slice(0, 12)}</option>)}
          </select></label>
          {reopened ? <ReviewReport result={reopened} /> : null}
          {reopened?.campaign_id ? <Button onClick={() => openConsensus(reopened)}>Open consensus Results</Button> : null}
          <label>Individual or consensus run <select value={resultRun} onChange={(event) => {
            setResultRun(event.target.value); setResultSeal("");
          }}><option value="">Select a completed run</option>
            {completed.map((run) => <option key={run.campaign_id} value={run.campaign_id}>{run.run_label}</option>)}
          </select></label>
        </div>
        {resultRun ? <GoldExperimentResults key={`${resultRun}/${resultSeal}`} campaignId={resultRun} initialSealId={resultSeal} /> : null}
      </section> : null}
      {[study.error, create.error, transfer.error, evaluation.error, retire.error, analyze.error, approve.error, reviewers.error, analyses.error, reviewerMutation.error].filter(Boolean).map((error, i) => (
        <p role="alert" key={i}>{goldLabErrorMessage(error)}</p>
      ))}
    </div>
  );
}

function ReviewReport({ result }: { result: Analysis }) {
  return <section className="stack" aria-label="Scientific report">
    {result.kind ? <h3>{result.kind === "inter_reviewer" ? "Inter-reviewer agreement" : "Intra-reviewer agreement"}</h3> : null}
    {result.review_sources?.map((source) => <p key={source.run_id}>
      Run <code>{source.run_id}</code> · seal <code>{source.seal_id}</code> · ledger {source.ledger_watermark}
    </p>)}
    {result.seal_id ? <p>Consensus seal <code>{result.seal_id}</code></p> : null}
    {result.adjudicator ? <p>Adjudication run <code>{result.adjudicator.run_id}</code> · seal <code>{result.adjudicator.seal_id}</code></p> : null}
    {result.resolved_groups?.length ? <p>Resolved groups {result.resolved_groups.join(", ")}</p> : null}
    {result.grade_matrix ? <>
      <p>{result.assigned_overlap_groups?.length} assigned overlap groups · {result.known_overlap_candidates} assigned overlap passages · {result.jointly_judged} jointly judged passages</p>
      <p>Agreement {result.agreement == null ? "undefined" : `${(result.agreement * 100).toFixed(1)}%`} · {result.exact_matches} exact matches</p>
      <p>Overlap exclusions (first / second) {result.excluded_candidates_in_overlap?.join(" / ")} · unjudged {result.unjudged_in_overlap?.join(" / ")}</p>
      <p>{result.question_check_disagreements?.length} conflicting Question Check decisions.</p>
      {result.weighted_kappa ? <p>Linear weighted Cohen’s κ {result.weighted_kappa.value == null
        ? result.weighted_kappa.undefined_reason === "no_joint_judgments" ? "undefined (no jointly judged passages)" : "undefined (zero expected disagreement)"
        : result.weighted_kappa.value.toFixed(3)}</p> : null}
      <table>
        <caption>Grade confusion matrix</caption>
        <thead><tr><th scope="col">First run</th>{[0, 1, 2].map((grade) => <th key={grade} scope="col">Second run grade {grade}</th>)}</tr></thead>
        <tbody>{result.grade_matrix.map((row, i) => <tr key={i}><th scope="row">Grade {i}</th>{row.map((value, j) => <td key={j}>{value}</td>)}</tr>)}</tbody>
      </table>
    </> : null}
  </section>;
}

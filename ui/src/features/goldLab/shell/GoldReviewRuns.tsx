import { useMutation, useQueries, useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { apiRequest } from "../../../api/client";
import { closeGoldCampaign } from "../api/client";
import { downloadReviewAssignment, GoldResponseImport, type ImportedResponse } from "./GoldResponseImport";
import { Button } from "../../../components/Button";
import { GoldExperimentResults } from "./GoldExperimentResults";
import { goldLabErrorMessage } from "../errors/goldLabErrors";

import { useGoldLabGuide, type GoldLabGuideKey } from "../guide/GoldLabGuideContext";
import fteDescription from "./find-the-evidence-description.json";

type Run = {
  progress?: {
    questions_reviewed: number;
    questions_remaining: number;
    evidence_judged: number;
    evidence_ready: number;
    evidence_blocked: number;
  };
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
  population?: { documents: number; families: number; queries: number; arms: number; recorded_rankings: number };
  groups: { id: string; question: string; candidates: number }[];
  runs: Run[];
};
type Seal = { seal_id: string; completed: boolean; consensus?: boolean; approved_by?: string };
type Selection = { run_id: string; seal_id: string };
type ResultReference = Selection & { kind: "individual" | "consensus"; label: string };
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
  reference_approval?: { approved_by: string };
};
const objectives = {
  agreement: {
    title: "Measure reviewer agreement",
    action: "Generate agreement report",
    method: "Compare two saved runs from this study over passages judged in both. Choose different reviewers to measure inter-reviewer agreement or two runs by the same reviewer to measure repeatability.",
    output: "The report shows exact agreement, linear weighted Cohen’s kappa, a grade confusion matrix, overlap and Question Check disagreements. Agreement measures consistency. It cannot establish which judgment is correct.",
  },
  calibration: {
    title: "Calibrate a review",
    action: "Generate calibration report",
    method: "Choose a saved review and a different run explicitly approved as a calibration reference. Seneca compares grades on jointly judged passages.",
    output: "The report shows how closely the selected review follows the designated reference. Its interpretation depends on the quality of that reference and the size of the overlap.",
  },
  consensus: {
    title: "Build a consensus reference",
    action: "Evaluate consensus",
    method: "Choose one saved run per reviewer. Within the assigned population, unanimous judgments carry forward. Disputes require explicit group adjudication from a separate completed run.",
    output: "The report identifies contributing reviews, resolved and unresolved groups, and whether a shared reference was saved. Original grades remain available. Consensus is a new relevance reference for Results.",
  },
} as const;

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
  const createHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (section === "Review Runs" && creating) createHeading.current?.focus();
  }, [section, creating]);
  const [importFor, setImportFor] = useState<string | null>(null);
  const [confirmEvaluation, setConfirmEvaluation] = useState<string | null>(null);
  const [reviewer, setReviewer] = useState("");
  const [savedAnalysis, setSavedAnalysis] = useState("");
  const [resultReferenceKey, setResultReferenceKey] = useState("");
  const reviewers = useQuery({
    queryKey: ["/v1/gold-lab/reviewers"],
    queryFn: ({ signal }) => apiRequest<{ reviewers: Reviewer[] }>("/v1/gold-lab/reviewers", { signal }),
    enabled: section === "Review Runs",
  });
  const analysesEndpoint = `${campaignApi}/${campaignId}/review-analysis`;
  const analyses = useQuery({
    queryKey: [analysesEndpoint],
    queryFn: ({ signal }) => apiRequest<{ analyses: Analysis[] }>(analysesEndpoint, { signal }),
    enabled: section === "Results" || section === "Scientific Analysis",
  });
  const reviewerMutation = useMutation({
    mutationFn: (label: string) => apiRequest<Reviewer>(
      `/v1/gold-lab/reviewers${reviewer ? `/${encodeURIComponent(reviewer)}` : ""}`,
      { method: reviewer ? "PATCH" : "POST", json: { label } },
    ),
    onSuccess: async (identity) => {
      setReviewer(identity.reviewer_id);
      setNotice("Reviewer selected. Name the run and choose its scope.");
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
      .map((seal) => ({ ...seal, run_id: run.campaign_id, label: run.run_label, reviewer_id: run.reviewer_id, reviewer_label: run.reviewer_label })),
  );
  const resultReferences: ResultReference[] = [
    ...options.map((option) => ({
      run_id: option.run_id,
      seal_id: option.seal_id,
      kind: "individual" as const,
      label: `Individual review · ${option.label} · ${option.reviewer_label} · ${option.seal_id.slice(-8)}`,
    })),
    ...(analyses.data?.analyses ?? [])
      .filter((item) => item.completed && item.operation === "consensus" && item.campaign_id && item.seal_id)
      .map((item) => ({
        run_id: item.campaign_id!,
        seal_id: item.seal_id!,
        kind: "consensus" as const,
        label: `Consensus review · ${item.review_sources?.length ?? 0} contributing runs · ${item.seal_id!.slice(-8)}`,
      })),
  ].filter((reference, index, all) => all.findIndex((candidate) =>
    candidate.run_id === reference.run_id && candidate.seal_id === reference.seal_id) === index);
  const resultReferenceKeyFor = (reference: Selection) => JSON.stringify([reference.run_id, reference.seal_id]);
  const resultReferencesReady = analyses.isSuccess && runSeals.every((query) => query.isSuccess);
  const selectedResultReference = resultReferenceKey
    ? resultReferences.find((reference) => resultReferenceKeyFor(reference) === resultReferenceKey)
    : resultReferencesReady && resultReferences.length === 1 ? resultReferences[0] : undefined;
  const unavailableResultReference = Boolean(resultReferencesReady && resultReferenceKey && !selectedResultReference);
  const description = study.data?.experiment_sha256 === fteDescription.experiment_sha256
    ? fteDescription : undefined;
  const readyToEvaluate = runs.filter((run) => !run.archived && run.work_complete &&
    (!run.portable_review?.issued || run.portable_review.response_completed));
  const openImports = runs.filter((run) => run.status === "open" && run.portable_review?.issued &&
    !run.portable_review.response_completed && !run.archived);
  const localWork = runs.filter((run) => run.status === "open" && !run.work_complete &&
    !run.portable_review?.issued && !run.archived);
  const unsavedReady = readyToEvaluate.filter((run) =>
    !options.some((option) => option.run_id === run.campaign_id));
  const { setGuideKey } = useGoldLabGuide();
  const [operationChosen, setOperationChosen] = useState(false);
  const [operation, setOperation] = useState<keyof typeof objectives>("agreement");
  const [selected, setSelected] = useState<string[]>([]);
  const [adjudication, setAdjudication] = useState("");
  const [designating, setDesignating] = useState(false);
  const optionKey = (option: Selection) => `${option.run_id}/${option.seal_id}`;
  const selections = selected.filter(Boolean).map((key) => options.find((option) => optionKey(option) === key));
  const distinctRuns = new Set(selections.map((option) => option?.run_id));
  const approved = options.filter((option) => option.approved_by?.trim());
  const inputProblem = study.data?.held ? "This study is held for qualification."
    : distinctRuns.size < 2 || selections.includes(undefined)
      || distinctRuns.size !== selections.length
      || (operation !== "consensus" && selections.length !== 2)
      || selections.length > 8
      ? operation === "calibration" && !approved.length
        ? "Designate a saved review as the calibration reference to continue."
        : operation === "consensus" ? "Select two to eight saved runs from different reviewers."
          : "Select two different saved runs."
      : operation === "calibration" && !selections[1]?.approved_by?.trim()
        ? "Select an approved calibration reference."
        : operation === "consensus" && new Set(selections.map((option) => option?.reviewer_id)).size !== selections.length
          ? "Select only one run per reviewer."
          : null;

  function openRunAction(run: Run, action: "evaluate" | "import") {
    setFocusedRun(run.campaign_id);
    setConfirmEvaluation(action === "evaluate" ? run.campaign_id : null);
    setImportFor(action === "import" ? run.campaign_id : null);
    setSection("Review Runs");
  }

  const [subset, setSubset] = useState(false);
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
      setResultReferenceKey(resultReferenceKeyFor({ run_id: result.run, seal_id: result.seal }));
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
    mutationFn: (data: FormData) => apiRequest<{ approved_by: string }>(`${campaignApi}/${campaignId}/review-reference`, {
      method: "POST",
      json: { ...choose(String(data.get("reference"))), approved_by: data.get("authority") },
    }),
    onSuccess: async () => {
      await Promise.all(runSeals.map((query) => query.refetch()));
    },
  });
  const result = analyze.data;
  const reopened = analyses.data?.analyses.find((item) => item.analysis_id === savedAnalysis);
  let guide: GoldLabGuideKey = "scientific_study";
  if (study.data?.held) guide = "study_held";
  else if (section === "Scientific Analysis") {
    guide = result || reopened ? "study_analysis_report" : operation === "calibration" ? "study_calibration"
      : operation === "consensus" ? "study_consensus" : inputProblem ? "study_analysis_blocked" : "study_analysis";
  } else if (section === "Results") guide = "study_results";
  else if (section === "Review Runs") guide = importFor ? "response_import" : "study_runs";
  else if (unsavedReady.length) guide = "study_review_ready";
  else if (openImports.length) guide = "study_awaiting_response";
  else if (study.data && !runs.length) guide = "study_empty";
  useEffect(() => setGuideKey(guide), [guide, setGuideKey]);

  function openConsensus(analysis: Analysis) {
    if (!analysis.campaign_id || !analysis.seal_id) return;
    setResultReferenceKey(resultReferenceKeyFor({ run_id: analysis.campaign_id, seal_id: analysis.seal_id }));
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
        <h3>Scientific objective</h3>
        <p>{description?.objective ?? "No approved scientific objective is recorded for this study."}</p>
        <h3>Frozen experiment</h3>
        <p>{study.data.source} · {study.data.held ? "Held for qualification" : "Open for review runs"}</p>
        {study.data.population ? <p>
          {study.data.population.documents} source documents · {study.data.population.families} concept families ·{" "}
          {study.data.population.queries} frozen queries · {study.data.population.arms} retrieval arms ·{" "}
          {study.data.population.recorded_rankings} saved rankings
        </p> : null}
        <p>{study.data.groups.length} frozen review groups · {study.data.groups.reduce((count, group) => count + group.candidates, 0)} candidate judgments</p>
        {description ? <details>
          <summary>Predeclared comparisons</summary>
          <ul>{description.contrasts.map((contrast) => <li key={contrast}>{contrast}</li>)}</ul>
          <p>Approved under {description.authority}.</p>
        </details> : null}
        <h3>Collect independent reviews</h3>
        <p>{runs.length} runs · {completed.length} closed · {openImports.length} awaiting a completed response</p>
        {study.data.held ? <p>Review creation and scientific evaluation are unavailable while the study is held.</p> :
          <div className="row">
            <Button onClick={() => { setCreating(true); setImportFor(null); setSection("Review Runs"); }}>Create Review Run</Button>
            {localWork.map((run) => <Button key={run.campaign_id} variant="secondary"
              to={`/gold-lab/campaigns/${run.campaign_id}`}>{run.has_judgments ? "Resume" : "Open"} {run.run_label}</Button>)}
            {openImports.map((run) => <Button key={run.campaign_id} variant="secondary"
              onClick={() => openRunAction(run, "import")}>Import response for {run.run_label}</Button>)}
          </div>}
        <h3>Evaluate the frozen retrieval results</h3>
        <p>{options.length ? "Saved reviews are available for scientific analysis."
          : readyToEvaluate.length ? "Save an eligible review to compare retrieval arms."
          : "Complete a local review or import a completed response to start individual evaluation."}</p>
        {!study.data.held ? <div className="row">
          {unsavedReady.map((run) =>
            <Button key={run.campaign_id} onClick={() => openRunAction(run, "evaluate")}>Evaluate {run.run_label}</Button>)}
          {options.length ? <Button onClick={() => setSection("Results")}>Open Results</Button> : null}
          {options.length >= 2 ? <Button variant="secondary" onClick={() => setSection("Scientific Analysis")}>Compare saved reviews</Button> : null}
        </div> : null}
        <details style={{ overflowWrap: "anywhere" }}><summary>Technical details</summary>
          <p>Experiment <code>{study.data.experiment_sha256}</code></p>
          {description ? <p>Approved plan SHA-256 <code>{description.campaign_plan_sha256}</code></p> : null}
          <Link to={`/gold-lab/campaigns/${campaignId}`}>Open original campaign</Link>
        </details>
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
      <h3 id="create-review-run" tabIndex={-1} ref={createHeading}>Create a review run</h3>
      {study.data?.held ? <p>This study is held for qualification.</p> : <>
      <p id="reviewer-attribution">Reviewer identity records who made the judgments. Reuse an identity for repeat reviews by the same person. Create a separate identity for each independent expert. An identity does not grant access.</p>
      {reviewers.isSuccess && !reviewers.data.reviewers.length ? <p>No reviewers yet. Create a reviewer identity to assign this run.</p> : null}
      <label htmlFor="study-reviewer">Reviewer</label><select aria-describedby="reviewer-attribution" id="study-reviewer" value={reviewer} onChange={(event) => setReviewer(event.target.value)}>
        <option value="">New reviewer</option>
        {reviewers.data?.reviewers.map((item) => <option key={item.reviewer_id} value={item.reviewer_id}>{item.label} · {item.reviewer_id.slice(-8)}</option>)}
      </select>
      <form className="row" key={reviewer} onSubmit={(event) => {
        event.preventDefault();
        reviewerMutation.mutate(String(new FormData(event.currentTarget).get("label")));
      }}>
        <label>Reviewer display name <input name="label" required maxLength={128}
          defaultValue={reviewers.data?.reviewers.find((item) => item.reviewer_id === reviewer)?.label ?? ""} /></label>
        <p>{reviewer ? "Changing the display name keeps existing attribution and assignment custody." : "Use a recognizable name for the person who will do the review."}</p>
        <Button type="submit" disabled={reviewerMutation.isPending}>{reviewer ? "Save reviewer label" : "Create reviewer"}</Button>
      </form>
      </>}
      {!study.data?.held ? <form className="stack" onSubmit={(event) => {
        event.preventDefault();
        const submitter = (event.nativeEvent as SubmitEvent).submitter;
        const action = submitter instanceof HTMLButtonElement ? submitter.value : "local";
        create.mutate({ data: new FormData(event.currentTarget), action });
      }}>
        <label>Run label <input name="run_label" aria-describedby="run-label-help" required maxLength={128} /></label>
        <p id="run-label-help">Name this particular review, for example Practice run or First independent review.</p>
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
        const ready = readyToEvaluate.some((item) => item.campaign_id === run.campaign_id);
        const saved = options.filter((option) => option.run_id === run.campaign_id);
        const status = run.archived ? "Archived" : saved.length ? "Results available" :
          ready ? "Ready to evaluate" : portable?.issued ? "Awaiting response" :
          run.has_judgments ? "Review in progress" : open ? "Not started" : "Closed";
        return <article className="card stack" key={run.campaign_id}>
        <h3>{run.run_label}</h3>
        <p>{run.reviewer_label} · {status}</p>
        {run.progress ? <>
          <p>{run.progress.questions_reviewed} questions reviewed · {run.progress.questions_remaining} remaining</p>
          <p>{run.progress.evidence_judged} evidence judgments · {run.progress.evidence_ready} ready · {run.progress.evidence_blocked} awaiting Question Check</p>
        </> : null}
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
          {saved.length ? saved.map((reference) => <Button key={reference.seal_id} onClick={() => {
            setResultReferenceKey(resultReferenceKeyFor(reference)); setSection("Results");
          }}>View Results · {reference.seal_id.slice(-8)}</Button>) :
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
        <p>Assess the consistency of human relevance judgments and build a shared reference. Use Results to evaluate retrieval configurations against even one completed review.</p>
        <div className="row" aria-label="Scientific objective">
          {Object.entries(objectives).map(([key, objective]) => <Button key={key}
            variant={operation === key ? "primary" : "secondary"} disabled={analyze.isPending} aria-pressed={operationChosen && operation === key}
            onClick={() => {
              setOperationChosen(true); setOperation(key as keyof typeof objectives); setSelected([]); setAdjudication(""); setSavedAnalysis("");
              setDesignating(false); analyze.reset();
            }}>{objective.title}</Button>)}
        </div>
        {operationChosen ? <>
        <h3>{objectives[operation].title}</h3>
        <p>{objectives[operation].method}</p>
        <p>{objectives[operation].output}</p>
        <p>A saved scientific review fixes the exact completed judgments for reproducible analysis.</p>
        {new Set(options.map((option) => option.run_id)).size < 2 ? <Button variant="secondary" onClick={() => setSection("Review Runs")}>Open Review Runs to save completed reviews</Button> : null}
        {operation === "calibration" ? [0, 1].map((i) => (
          <label key={i}>{i === 0 ? "Calibration run" : "Approved reference"} <select disabled={analyze.isPending} value={selected[i] ?? ""} onChange={(event) => {
            const next = [...selected];
            next[i] = event.target.value;
            if (i === 0 && next[1]?.split("/")[0] === next[0].split("/")[0]) next[1] = "";
            setSelected(next);
            analyze.reset();
          }}><option value="">Select a saved review</option>{(i === 1 ? approved.filter((option) =>
            option.run_id !== selected[0]?.split("/")[0]) : options).map((option) => (
            <option key={option.seal_id} value={`${option.run_id}/${option.seal_id}`}>{option.label}{i === 1 ? ` · approved by ${option.approved_by}` : ""}</option>
          ))}</select></label>
        )) : options.map((option) => {
          const key = `${option.run_id}/${option.seal_id}`;
          return <label key={key} style={{ display: "block" }}>
            <input type="checkbox" checked={selected.includes(key)}
              disabled={analyze.isPending || operation === "consensus" && !selected.includes(key)
                && options.some((other) => other.reviewer_id === option.reviewer_id && selected.includes(`${other.run_id}/${other.seal_id}`))}
              onChange={(event) => {
              setSelected(event.target.checked ? [...selected, key] : selected.filter((value) => value !== key));
              analyze.reset();
            }} /> {option.label}
          </label>;
        })}
        {operation === "consensus" ? <label>Completed adjudication run <select value={adjudication} onChange={(event) => { setAdjudication(event.target.value); analyze.reset(); }}>
          <option value="">None</option>
          {options.filter((option) => !distinctRuns.has(option.run_id)).map((option) => <option key={option.seal_id} value={optionKey(option)}>{option.label}</option>)}
        </select></label> : null}
        {inputProblem ? <p role="status">{inputProblem}</p> : null}
        <Button disabled={!!inputProblem || analyze.isPending || (!!adjudication && distinctRuns.has(adjudication.split("/")[0]))}
          onClick={() => analyze.mutate()}>{objectives[operation].action}</Button>
        {result ? <ReviewReport result={result} /> : null}
        {result?.unresolved_groups?.length ? <p>Adjudication required for {result.unresolved_groups.join(", ")}.</p> : null}
        {result?.campaign_id ? <Button onClick={() => openConsensus(result)}>Open consensus Results</Button> : null}
        {operation === "calibration" ? <Button variant="secondary" onClick={() => setDesignating(!designating)}
          aria-expanded={designating}>Designate a calibration reference</Button> : null}
        {operation === "calibration" && designating ? <form className="stack" onSubmit={(event) => {
          event.preventDefault();
          approve.mutate(new FormData(event.currentTarget));
        }}>
          <p>Designate a saved review whose judgments you consider suitable as the standard for calibration. Approval applies to that exact review and preserves its grades.</p>
          <label>Saved review to designate <select name="reference" required defaultValue="">
            <option value="" disabled>Select a saved review</option>
            {options.map((option) => <option key={option.seal_id} value={`${option.run_id}/${option.seal_id}`}>{option.label}</option>)}
          </select></label>
          <label>Person approving the reference <input name="authority" required maxLength={128} /></label>
          <p>Enter the name of the scientist taking responsibility for this designation. The name records attribution and grants no access.</p>
          <Button type="submit" variant="secondary" disabled={study.data?.held || approve.isPending || !options.length}>Approve calibration reference</Button>
          {approve.isSuccess ? <p role="status">Calibration reference approved by {approve.data?.approved_by}.</p> : null}
        </form> : null}
        </> : <p>Choose an objective to see which reviews to select and how to interpret the report.</p>}
          <label>Saved scientific analysis <select value={savedAnalysis} onChange={(event) => setSavedAnalysis(event.target.value)}>
            <option value="">Select a saved analysis</option>
            {analyses.data?.analyses.map((item) => <option key={item.analysis_id} value={item.analysis_id}>{item.operation} · {item.analysis_id?.slice(0, 12)}</option>)}
          </select></label>
          {reopened ? <ReviewReport result={reopened} /> : null}
          {reopened?.campaign_id ? <Button onClick={() => openConsensus(reopened)}>Open consensus Results</Button> : null}
      </section> : null}
      {section === "Results" ? <section className="stack">
        <div className="card stack">
          <h2>Results</h2>
          <p>Scores use the selected saved judgments and comparable depth. Check paired denominators and execution completeness before interpreting a difference. Unjudged passages and unavailable metrics are distinct from measured zero.</p>
          <label>Saved relevance reference <select disabled={!resultReferencesReady}
            value={selectedResultReference ? resultReferenceKeyFor(selectedResultReference) : resultReferenceKey} onChange={(event) => {
            setResultReferenceKey(event.target.value);
          }}><option value="">{resultReferencesReady && resultReferences.length === 1 ? "One saved reference available" : "Select a saved reference"}</option>
            {resultReferences.map((reference) => <option key={resultReferenceKeyFor(reference)} value={resultReferenceKeyFor(reference)}>{reference.label}</option>)}
            {unavailableResultReference ? <option value={resultReferenceKey}>Unavailable selected reference</option> : null}
          </select></label>
          {!resultReferencesReady ? <p role="status">Loading saved scientific references…</p> : null}
          {unavailableResultReference ? <p role="alert">The selected scientific reference is unavailable. Choose that exact seal again or select another reference; Seneca will not substitute a different review.</p> : null}
          {!selectedResultReference && !resultReferenceKey && !resultReferences.length ? <Button onClick={() => setSection("Review Runs")}>Open Review Runs to save a completed review</Button> : null}
        </div>
        {selectedResultReference ? <GoldExperimentResults
          key={resultReferenceKeyFor(selectedResultReference)}
          campaignId={selectedResultReference.run_id}
          initialSealId={selectedResultReference.seal_id}
          planned={description?.planned}
          referenceLabel={selectedResultReference.label}
        /> : null}
      </section> : null}
      {[study.error, create.error, transfer.error, evaluation.error, retire.error, analyze.error, approve.error, reviewers.error, analyses.error, reviewerMutation.error].filter(Boolean).map((error, i) => (
        <p role="alert" key={i}>{goldLabErrorMessage(error)}</p>
      ))}
    </div>
  );
}

function ReviewReport({ result }: { result: Analysis }) {
  return <section className="stack" aria-label="Scientific report">
    {result.kind ? <h3>{result.operation === "calibration" ? "Calibration report" : result.kind === "inter_reviewer" ? "Inter-reviewer agreement" : "Intra-reviewer agreement"}</h3> : null}
    {result.reference_approval ? <p>Reference approved by {result.reference_approval.approved_by}.</p> : null}
    {result.completed && result.operation === "consensus" ? <p>Consensus saved from {result.review_sources?.length} independent reviews. {result.resolved_groups?.length ?? 0} groups required adjudication.</p> : null}
    <details><summary>Technical details</summary>
    {result.review_sources?.map((source) => <p key={source.run_id}>
      Run <code>{source.run_id}</code> · seal <code>{source.seal_id}</code> · ledger {source.ledger_watermark}
    </p>)}
    {result.seal_id ? <p>Consensus seal <code>{result.seal_id}</code></p> : null}
    {result.adjudicator ? <p>Adjudication run <code>{result.adjudicator.run_id}</code> · seal <code>{result.adjudicator.seal_id}</code></p> : null}
    </details>
    {result.resolved_groups?.length ? <p>Resolved groups {result.resolved_groups.join(", ")}</p> : null}
    {result.grade_matrix ? <>
      <p>{result.assigned_overlap_groups?.length} assigned overlap groups · {result.known_overlap_candidates} assigned overlap passages · {result.jointly_judged} jointly judged passages</p>
      <p>Agreement {result.agreement == null ? "undefined" : `${(result.agreement * 100).toFixed(1)}%`} · {result.exact_matches} exact matches</p>
      <p>Overlap exclusions (first / second) {result.excluded_candidates_in_overlap?.join(" / ")} · unjudged {result.unjudged_in_overlap?.join(" / ")}</p>
      <p>{result.question_check_disagreements?.length} conflicting Question Check decisions.</p>
      {result.weighted_kappa ? <p>Linear weighted Cohen’s κ {result.weighted_kappa.value == null
        ? result.weighted_kappa.undefined_reason === "no_joint_judgments" ? "undefined (no jointly judged passages)" : "undefined (zero expected disagreement)"
        : result.weighted_kappa.value.toFixed(3)}</p> : null}
      <p>Assigned overlap counts passages in both scopes. Jointly judged passages have a grade from both runs. Exact agreement is the share with matching grades. Linear weighted kappa adjusts for chance and gives larger grade differences more weight. A small overlap limits interpretation. Kappa is undefined when no passages were jointly judged or the grade distributions imply zero expected disagreement.</p>
      <p>Matching grades appear on the diagonal of the matrix. Other cells count disagreements.</p>
      <table>
        <caption>Grade confusion matrix</caption>
        <thead><tr><th scope="col">First run</th>{[0, 1, 2].map((grade) => <th key={grade} scope="col">Second run grade {grade}</th>)}</tr></thead>
        <tbody>{result.grade_matrix.map((row, i) => <tr key={i}><th scope="row">Grade {i}</th>{row.map((value, j) => <td key={j}>{value}</td>)}</tr>)}</tbody>
      </table>
    </> : null}
  </section>;
}

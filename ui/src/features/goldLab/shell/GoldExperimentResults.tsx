import { useMutation, useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { apiRequest } from "../../../api/client";
import { Button } from "../../../components/Button";
import { MetricBarChart } from "../../engineering/MetricBarChart";
import { goldLabErrorMessage } from "../errors/goldLabErrors";

type Seal = {
  seal_id: string;
  completed: boolean;
  consensus?: boolean;
  ledger_watermark: number;
  dataset_id: string | null;
};

type Readiness = {
  ledger_watermark: number;
  arm_ids: string[];
  seals: Seal[];
};

type Effect = {
  baseline_mean: number | null;
  candidate_mean: number | null;
  delta: number | null;
  count: number;
};
type MetricSummary = {
  successful: Effect;
  failure_adjusted: Effect;
  population: number;
  missing_pairs: number;
  failed_pairs: number;
  metric_ineligible_pairs: number;
};

type ArmObservation = {
    requirements: { requirement_id: string; retrieved_support: string; packed_support: string }[];

  execution: string;
  assembly: string;
  returned: number;
  judged: number;
  cost_ms: number | null;
  cost_provenance: string | null;
  cost_basis: string | null;
  timing_temperature: string;
  failure_stage: string | null;
  native_component_ms: Record<string, number> | null;
  recorded_component_ms: { retrieval: Record<string, unknown> | null; assembly: number | null };
  all_requirements_retrieved: boolean;
  all_requirements_packed: boolean;
};

type Result = {
  result_id: string;
  seal_id: string;
  baseline_arm: string;
  candidate_arm: string;
  ndcg_at_1: MetricSummary;
  mrr: MetricSummary;
  metrics: Record<string, MetricSummary>;
  ndcg_at_1_by_family: Record<string, MetricSummary>;
  family_effect: Record<"successful" | "failure_adjusted", { delta: number | null; units: number }>;
  linked_cluster_effect: Result["family_effect"];
  population: { queries: number; unsupported: number; excluded: number };
  completeness: Record<string, Record<string, { completed: number; failed: number; missing: number }>>;
  cost_comparisons: {
    provenance: string;
    basis: string;
    temperature: string;
    pairs: number;
    baseline_ms: number;
    candidate_ms: number;
  }[];
  queries: {
    ranking_metrics?: { effective_depth: number | null };
    query_id: string;
    family_id: string;
    unsupported: boolean;
    excluded: boolean;
    arms: Record<string, ArmObservation>;
  }[];
};

type PlannedComparisons = {
  arms: Record<string, string>;
  contrasts: { baseline: string; candidate: string; question: string }[];
};

export function GoldExperimentResults({ campaignId, reviewRunOpen = false, initialSealId = "", planned, referenceLabel }: {
  campaignId: string;
  reviewRunOpen?: boolean;
  initialSealId?: string;
  planned?: PlannedComparisons;
  referenceLabel?: string;
}) {
  const endpoint = `/v1/gold-lab/campaigns/${encodeURIComponent(campaignId)}/scientific-seals`;
  const fields = useId();
  const [selectedSeal, setSealId] = useState(initialSealId);
  const [baseline, setBaseline] = useState("");
  const [candidate, setCandidate] = useState("");
  const readiness = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) => apiRequest<Readiness>(endpoint, { signal }),
    enabled: !reviewRunOpen,
  });
  const savedReviews = readiness.data?.seals.filter((item) => item.completed) ?? [];
  const requestedReviewExists = savedReviews.some((item) => item.seal_id === initialSealId);
  const externallyBound = referenceLabel !== undefined;
  const sealId = externallyBound
    ? requestedReviewExists ? initialSealId : ""
    : savedReviews.find((item) => item.seal_id === selectedSeal)?.seal_id
      ?? (savedReviews.length === 1 ? savedReviews[0].seal_id : "");
  const isCurrent = savedReviews.some((item) => item.ledger_watermark === readiness.data?.ledger_watermark);
  const arms = readiness.data?.arm_ids ?? [];
  const contrasts = planned?.contrasts.filter((pair) => arms.includes(pair.baseline) && arms.includes(pair.candidate)) ?? [];
  const armLabel = (arm: string) => planned?.arms[arm] ? `${arm} · ${planned.arms[arm]}` : arm;
  const contrast = (left: string, right: string) => contrasts.find((pair) => pair.baseline === left && pair.candidate === right);
  function compare(arm: string) {
    const query = new URLSearchParams({ baseline_arm: baseline, candidate_arm: arm });
    return apiRequest<Result>(`${endpoint}/${encodeURIComponent(sealId)}/results?${query}`);
  }
  const seal = useMutation({
    mutationFn: (watermark: number) => apiRequest<Seal>(endpoint, {
      method: "POST", json: { expected_watermark: watermark },
    }),
    onSuccess: async (registered) => {
      await readiness.refetch();
      if (registered.completed) setSealId(registered.seal_id);
    },
  });
  const comparison = useMutation({ mutationFn: (arm: string) => compare(arm) });
  const overview = useMutation({
    mutationFn: async () => {
      const rows: { arm: string; result: Result | null }[] = [];
      for (const arm of readiness.data?.arm_ids ?? []) {
        if (arm === baseline) continue;
        try {
          rows.push({ arm, result: await compare(arm) });
        } catch {
          rows.push({ arm, result: null });
        }
      }
      return rows;
    },
  });
  const disposition = useMutation({
    mutationFn: ({ data, result }: { data: FormData; result: Result }) =>
      apiRequest<{ disposition_id: string }>(
        `${endpoint}/${encodeURIComponent(result.seal_id)}/dispositions`,
        {
          method: "POST",
          json: {
            reviewer: data.get("reviewer"),
            recommendation: data.get("recommendation"),
            rationale: data.get("rationale"),
            compatibility_and_rollback: data.get("compatibility_and_rollback"),
            result_id: result.result_id,
            baseline_arm: result.baseline_arm,
            candidate_arm: result.candidate_arm,
          },
        },
      ),
  });
  const result = comparison.data;
  const successful = result?.ndcg_at_1.successful;
  return (
    <section className="card stack" aria-label="Scientific registration and results">
      <h2>Compare retrieval configurations</h2>
      <p>{reviewRunOpen
        ? "Complete the review before saving its judgments for evaluation."
        : "A saved review fixes the exact judgments used to measure the recorded retrieval configurations. One completed review is enough for individual evaluation."}</p>
      {!externallyBound && readiness.data && !isCurrent ? (
        <Button disabled={reviewRunOpen || seal.isPending} onClick={() => seal.mutate(readiness.data.ledger_watermark)}>
          Save completed review
        </Button>
      ) : null}
      {!externallyBound && isCurrent ? <p>Completed review saved.</p> : null}
      {!externallyBound && savedReviews.length > 1 ? <label>Saved review version
        <select disabled={overview.isPending || comparison.isPending} value={sealId} onChange={(event) => { comparison.reset(); overview.reset(); setSealId(event.target.value); }}>
          <option value="">Select a saved review</option>
          {savedReviews.map((item, index) => (
            <option key={item.seal_id} value={item.seal_id}>{item.consensus ? "Consensus review" : "Individual review"} · version {index + 1}</option>
          ))}
        </select>
      </label> : null}
      {readiness.data?.seals.length ? <details><summary>Technical details</summary>
        {readiness.data.seals.map((item) => <p key={item.seal_id}>
          {item.seal_id} · ledger watermark {item.ledger_watermark}{item.dataset_id ? "" : " · no positive dataset"}
        </p>)}
      </details> : null}
      {externallyBound && readiness.isSuccess && initialSealId && !requestedReviewExists
        ? <p role="alert">The selected scientific reference is unavailable. No other seal was substituted.</p>
        : null}
      <fieldset disabled={comparison.isPending || overview.isPending} className="stack">
        <legend>Scientific question</legend>
        {contrasts.length ? contrasts.map((pair) => (
          <Button key={pair.question} variant="secondary" aria-pressed={contrast(baseline, candidate) === pair}
            onClick={() => {
              comparison.reset();
              overview.reset();
              setBaseline(pair.baseline);
              setCandidate(pair.candidate);
            }}>{pair.question} ({pair.candidate} − {pair.baseline})</Button>
        )) : <p>No approved planned contrast is available. Choose two recorded configurations below.</p>}
        {contrasts.length ? <Button variant="secondary" onClick={() => {
          comparison.reset();
          overview.reset();
          setBaseline("");
          setCandidate("");
        }}>Custom comparison</Button> : null}
        <p>Each retrieval arm is one recorded configuration. The baseline is the point of comparison. The candidate is the configuration being evaluated.</p>
      <label htmlFor={`${fields}-baseline`}>Baseline arm</label>
        <select disabled={overview.isPending} id={`${fields}-baseline`} value={baseline} onChange={(event) => { comparison.reset(); overview.reset(); setBaseline(event.target.value); }}>
          <option value="">Select baseline</option>
          {arms.map((arm) => <option key={arm} value={arm}>{armLabel(arm)}</option>)}
        </select>
      <label htmlFor={`${fields}-candidate`}>Candidate arm</label>
        <select id={`${fields}-candidate`} value={candidate} onChange={(event) => { comparison.reset(); setCandidate(event.target.value); }}>
          <option value="">Select candidate</option>
          {arms.map((arm) => <option key={arm} value={arm}>{armLabel(arm)}</option>)}
        </select>
      </fieldset>
      <p>Expect paired ranking scores, execution completeness and comparable costs where available. Differences are candidate minus baseline{baseline && candidate ? ` (${candidate} − ${baseline})` : ""}.</p>
      <div className="row">
        <Button disabled={!sealId || !baseline || !candidate || baseline === candidate || comparison.isPending || overview.isPending}
          onClick={() => comparison.mutate(candidate)}>
          {baseline && candidate ? `Evaluate ${candidate} against ${baseline}` : "Compare recorded arms"}
        </Button>
        <Button variant="secondary" disabled={!sealId || !baseline || overview.isPending || comparison.isPending}
          onClick={() => overview.mutate()}>
          Compare all arms to baseline
        </Button>
      </div>
      {overview.data ? (
        <section className="stack" aria-label="Experiment overview">
          <h3>Directed comparisons against {baseline}</h3>
          <p>Each row uses its reported paired population. Differences are candidate minus baseline.</p>
          <div className="table-scroll">
            <table>
              <thead><tr>
                <th>Candidate</th><th>Paired nDCG@1</th><th>Failure-adjusted difference</th>
                <th>Successful / eligible pairs</th><th>Equal-weight family difference</th>
                <th>Linked-evidence sensitivity</th><th>Result</th>
              </tr></thead>
              <tbody>{overview.data.map(({ arm, result: pair }) => {
                const metric = pair?.ndcg_at_1;
                return <tr key={arm}>
                  <th scope="row">{arm}</th>
                  <td>{metric?.successful.delta ?? "Unavailable"}</td>
                  <td>{metric?.failure_adjusted.delta ?? "Unavailable"}</td>
                  <td>{metric ? `${metric.successful.count} / ${metric.population}` : "Unavailable"}</td>
                  <td>{pair?.family_effect.successful.delta ?? "Unavailable"}</td>
                  <td>{pair?.linked_cluster_effect.successful.delta ?? "Unavailable"}</td>
                  <td>{pair ? <Button variant="secondary" onClick={() => {
                    setCandidate(arm);
                    comparison.mutate(arm);
                  }} disabled={comparison.isPending}>Inspect {arm}</Button> : "Comparison unavailable"}</td>
                </tr>;
              })}</tbody>
            </table>
          </div>
        </section>
      ) : null}
      {[readiness.error, seal.error, comparison.error].filter(Boolean).map((error, index) => (
        <p role="alert" key={index}>{goldLabErrorMessage(error)}</p>
      ))}
      {result && successful ? (
        <>
          <h3>{contrast(result.baseline_arm, result.candidate_arm)?.question ?? "Retrieval comparison"}</h3>
          <p>{armLabel(result.candidate_arm)} compared with {armLabel(result.baseline_arm)}.</p>
          <p>Relevance reference: {referenceLabel ?? "Selected saved review"}</p>
          <MetricBarChart caption="Paired successful nDCG@1" rows={[
            { id: result.baseline_arm, label: result.baseline_arm, metric: { value: successful.baseline_mean, availability: successful.baseline_mean === null ? "unavailable" : "measured" } },
            { id: result.candidate_arm, label: result.candidate_arm, metric: { value: successful.candidate_mean, availability: successful.candidate_mean === null ? "unavailable" : "measured" } },
          ]} />
          <p>Successful pairs: {successful.count} of {result.ndcg_at_1.population}</p>
          <p>Candidate minus baseline: {successful.delta ?? "Unavailable"}</p>
          <p>Failure-adjusted difference: {result.ndcg_at_1.failure_adjusted.delta ?? "Unavailable"}</p>
          <p>The successful-pair scores include queries where both configurations completed and the metric could be measured. Use failure-adjusted scores and execution counts to check whether that subset changes the comparison.</p>
          <details><summary>Result provenance</summary>
            <p>Result <code>{result.result_id}</code></p>
            <p>Saved scientific review <code>{result.seal_id}</code></p>
          </details>
          <p>{result.population.queries} queries · {result.population.unsupported} unsupported controls · {result.population.excluded} excluded</p>
          <p>Equal-weight family difference {result.family_effect.successful.delta ?? "Unavailable"} across {result.family_effect.successful.units} units.</p>
          <p>Linked-evidence sensitivity {result.linked_cluster_effect.successful.delta ?? "Unavailable"} across {result.linked_cluster_effect.successful.units} units.</p>
          <p>Family effects weight each information need equally. Linked-evidence sensitivity tests how the comparison changes when families sharing evidence count together.</p>
          <h3>Comparable retrieval cost</h3>
          {result.cost_comparisons.length ? result.cost_comparisons.map((cost) => (
            <p key={`${cost.provenance}-${cost.basis}-${cost.temperature}`}>
              {cost.basis} ({cost.provenance}, {cost.temperature === "unknown" ? "temperature unrecorded" : cost.temperature}, {cost.pairs} pairs) · {result.baseline_arm} {cost.baseline_ms.toFixed(1)} ms · {result.candidate_arm} {cost.candidate_ms.toFixed(1)} ms
            </p>
          )) : <p>No comparable paired costs were recorded.</p>}
          <details>
            <summary>Paired retrieval metrics</summary>
            <p>At cutoff k, nDCG rewards highly relevant passages near the top, recall measures how much known relevant evidence was found, precision measures how much returned evidence was relevant, and hit rate measures how often any relevant evidence was found. MRR measures how early the first relevant passage appeared at comparable depth. An unavailable metric has no applicable measurement, while zero is a measured score.</p>
            <table>
              <thead><tr><th>Metric</th><th>Baseline</th><th>Candidate</th><th>Successful difference</th><th>Failure-adjusted difference</th><th>Successful pairs</th><th>Missing</th><th>Failed</th><th>Ineligible</th></tr></thead>
              <tbody>{Object.entries({ MRR: result.mrr, ...result.metrics }).map(([name, metric]) => (
                <tr key={name}><th scope="row">{name}</th><td>{metric.successful.baseline_mean ?? "Unavailable"}</td><td>{metric.successful.candidate_mean ?? "Unavailable"}</td><td>{metric.successful.delta ?? "Unavailable"}</td><td>{metric.failure_adjusted.delta ?? "Unavailable"}</td><td>{metric.successful.count} / {metric.population}</td><td>{metric.missing_pairs}</td><td>{metric.failed_pairs}</td><td>{metric.metric_ineligible_pairs}</td></tr>
              ))}</tbody>
            </table>
          </details>
          <details>
            <summary>Family-level effects</summary>
            <ul>{Object.entries(result.ndcg_at_1_by_family).map(([family, metric]) => (
              <li key={family}>{family} · nDCG@1 difference {metric.successful.delta ?? "Unavailable"} · {metric.successful.count} / {metric.population} successful pairs</li>
            ))}</ul>
          </details>
          <details>
            <summary>Query completeness, evidence and cost</summary>
            <ul>{Object.entries(result.completeness).flatMap(([arm, phases]) =>
              Object.entries(phases).map(([phase, counts]) => (
                <li key={`${arm}-${phase}`}>{arm} {phase} · {counts.completed} completed · {counts.failed} failed · {counts.missing} missing</li>
              ))
            )}</ul>
            <ul>{result.queries.map((query) => (
              <li key={query.query_id}>
                {query.query_id} · {query.family_id} · comparable depth {query.ranking_metrics?.effective_depth ?? "unavailable"}{query.unsupported ? " · unsupported control" : ""}{query.excluded ? " · excluded" : ""}
                <ul>{Object.entries(query.arms).map(([arm, observation]) => (
                  <li key={arm}>{arm} · execution {observation.execution} · assembly {observation.assembly} · {observation.judged} / {observation.returned} returned passages judged · {observation.cost_ms === null ? "cost unavailable" : `${observation.cost_ms.toFixed(1)} ms (${observation.cost_provenance}, ${observation.cost_basis})`}
                    {observation.failure_stage ? <p>Failure stage {observation.failure_stage}</p> : null}
                    {observation.requirements.length > 1 ? <p>All requirements confirmed {observation.all_requirements_retrieved ? "in retrieval" : "retrieval coverage unconfirmed"} · {observation.all_requirements_packed ? "in packed evidence" : "packing coverage unconfirmed"}</p> : null}
                    {observation.native_component_ms || observation.recorded_component_ms.retrieval || observation.recorded_component_ms.assembly !== null ? (
                      <details>
                        <summary>Recorded component timings</summary>
                        <pre>{JSON.stringify(observation.native_component_ms ?? observation.recorded_component_ms, null, 2)}</pre>
                      </details>
                    ) : null}
                    {observation.requirements.map((requirement) => (
                      <p key={requirement.requirement_id}>{requirement.requirement_id} · retrieved support {requirement.retrieved_support.replaceAll("_", " ")} · packed support {requirement.packed_support.replaceAll("_", " ")}</p>
                    ))}
                  </li>
                ))}</ul>
              </li>
            ))}</ul>
          </details>
          <details key={result.result_id} onToggle={(event) => { if (event.currentTarget.open) disposition.reset(); }}>
            <summary>Record configuration recommendation</summary>
            <form className="stack" onSubmit={(event) => {
              event.preventDefault();
              disposition.mutate({ data: new FormData(event.currentTarget), result });
            }}>
              <label>Reviewer <input name="reviewer" required maxLength={128} /></label>
              <label>Recommendation <select name="recommendation" required defaultValue="">
                <option value="" disabled>Select a recommendation</option>
                <option value="retain_baseline">Retain baseline</option>
                <option value="qualify_candidate">Advance candidate for qualification</option>
                <option value="inconclusive">Inconclusive</option>
              </select></label>
              <label>Rationale, quality and cost caveats <textarea name="rationale" required maxLength={4096} /></label>
              <label>Compatibility and rollback implications <textarea name="compatibility_and_rollback" required maxLength={4096} /></label>
              <Button type="submit" disabled={disposition.isPending}>Record recommendation</Button>
              {disposition.data ? <p>Recorded <code>{disposition.data.disposition_id}</code></p> : null}
              {disposition.error ? <p role="alert">{goldLabErrorMessage(disposition.error)}</p> : null}
            </form>
          </details>
        </>
      ) : null}
    </section>
  );
}

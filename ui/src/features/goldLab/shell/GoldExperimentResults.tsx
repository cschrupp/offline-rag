import { useMutation, useQuery } from "@tanstack/react-query";
import { useId, useState } from "react";
import { apiRequest } from "../../../api/client";
import { Button } from "../../../components/Button";
import { MetricBarChart } from "../../engineering/MetricBarChart";
import { goldLabErrorMessage } from "../errors/goldLabErrors";

type Seal = {
  seal_id: string;
  completed: boolean;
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
type Result = {
  seal_id: string;
  baseline_arm: string;
  candidate_arm: string;
  ndcg_at_1: { successful: Effect; failure_adjusted: Effect; population: number };
};

export function GoldExperimentResults({ campaignId }: { campaignId: string }) {
  const endpoint = `/v1/gold-lab/campaigns/${encodeURIComponent(campaignId)}/scientific-seals`;
  const fields = useId();
  const [sealId, setSealId] = useState("");
  const [baseline, setBaseline] = useState("");
  const [candidate, setCandidate] = useState("");
  const readiness = useQuery({
    queryKey: [endpoint],
    queryFn: ({ signal }) => apiRequest<Readiness>(endpoint, { signal }),
  });
  const seal = useMutation({
    mutationFn: (watermark: number) => apiRequest<Seal>(endpoint, {
      method: "POST", json: { expected_watermark: watermark },
    }),
    onSuccess: async () => { await readiness.refetch(); },
  });
  const comparison = useMutation({
    mutationFn: () => apiRequest<Result>(
      `${endpoint}/${encodeURIComponent(sealId)}/results?${new URLSearchParams({
        baseline_arm: baseline, candidate_arm: candidate,
      })}`,
    ),
  });
  const result = comparison.data;
  const successful = result?.ndcg_at_1.successful;
  return (
    <section className="card stack" aria-label="Scientific registration and results">
      <h2>Scientific registration and results</h2>
      <p>Results require a completed adjudication and a closed campaign.</p>
      {readiness.data ? (
        <Button disabled={seal.isPending} onClick={() => seal.mutate(readiness.data.ledger_watermark)}>
          Register scientific seal
        </Button>
      ) : null}
      {readiness.data?.seals.map((item) => (
        <p key={item.seal_id}>
          {item.completed ? "Completed seal" : "Partial seal"} · ledger {item.ledger_watermark}
          {item.dataset_id ? "" : " · no positive dataset"}
        </p>
      ))}
      <label htmlFor={`${fields}-sealId`}>Completed seal</label>
        <select id={`${fields}-sealId`} value={sealId} onChange={(event) => { comparison.reset(); setSealId(event.target.value); }}>
          <option value="">Select a seal</option>
          {readiness.data?.seals.filter((item) => item.completed).map((item) => (
            <option key={item.seal_id} value={item.seal_id}>{item.seal_id}</option>
          ))}
        </select>
      <label htmlFor={`${fields}-baseline`}>Baseline arm</label>
        <select id={`${fields}-baseline`} value={baseline} onChange={(event) => { comparison.reset(); setBaseline(event.target.value); }}>
          <option value="">Select baseline</option>
          {readiness.data?.arm_ids.map((arm) => <option key={arm}>{arm}</option>)}
        </select>
      <label htmlFor={`${fields}-candidate`}>Candidate arm</label>
        <select id={`${fields}-candidate`} value={candidate} onChange={(event) => { comparison.reset(); setCandidate(event.target.value); }}>
          <option value="">Select candidate</option>
          {readiness.data?.arm_ids.map((arm) => <option key={arm}>{arm}</option>)}
        </select>
      <Button disabled={!sealId || !baseline || !candidate || baseline === candidate || comparison.isPending}
        onClick={() => comparison.mutate()}>
        Compare recorded arms
      </Button>
      {[readiness.error, seal.error, comparison.error].filter(Boolean).map((error, index) => (
        <p role="alert" key={index}>{goldLabErrorMessage(error)}</p>
      ))}
      {result && successful ? (
        <>
          <MetricBarChart caption="Paired successful nDCG@1" rows={[
            { id: result.baseline_arm, label: result.baseline_arm, metric: { value: successful.baseline_mean, availability: successful.baseline_mean === null ? "unavailable" : "measured" } },
            { id: result.candidate_arm, label: result.candidate_arm, metric: { value: successful.candidate_mean, availability: successful.candidate_mean === null ? "unavailable" : "measured" } },
          ]} />
          <p>Successful pairs: {successful.count} of {result.ndcg_at_1.population}</p>
          <p>Candidate minus baseline: {successful.delta ?? "Unavailable"}</p>
          <p>Failure-adjusted difference: {result.ndcg_at_1.failure_adjusted.delta ?? "Unavailable"}</p>
        </>
      ) : null}
    </section>
  );
}

import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { GoldExperimentResults } from "../features/goldLab/shell/GoldExperimentResults";
import { GoldReviewRuns } from "../features/goldLab/shell/GoldReviewRuns";
import { installFetchMock, jsonResponse, type FetchCall } from "./mockApi";
import { renderWithProviders } from "./render";

afterEach(() => cleanup());

const campaignId = "goldcamp_shared_anchor";
const individualSeal = "goldseal_individual_12345678";
const consensusSeal = "goldseal_consensus_87654321";

function effect(delta: number) {
  return {
    successful: { baseline_mean: 0.2, candidate_mean: 0.2 + delta, delta, count: 1 },
    failure_adjusted: { baseline_mean: 0.2, candidate_mean: 0.2 + delta, delta, count: 1 },
    population: 1,
    missing_pairs: 0,
    failed_pairs: 0,
    metric_ineligible_pairs: 0,
  };
}

function result(sealId: string, delta: number) {
  return {
    result_id: `result-${sealId}`,
    seal_id: sealId,
    baseline_arm: "raw",
    candidate_arm: "prompted",
    ndcg_at_1: effect(delta),
    mrr: effect(delta),
    metrics: {},
    ndcg_at_1_by_family: {},
    family_effect: { successful: { delta, units: 1 }, failure_adjusted: { delta, units: 1 } },
    linked_cluster_effect: { successful: { delta, units: 1 }, failure_adjusted: { delta, units: 1 } },
    population: { queries: 1, unsupported: 0, excluded: 0 },
    completeness: {},
    cost_comparisons: [],
    queries: [],
  };
}

function installMocks({ includeConsensus = true }: { includeConsensus?: boolean } = {}) {
  const resultCalls: FetchCall[] = [];
  const dispositionCalls: FetchCall[] = [];
  const mock = installFetchMock((call) => {
    if (call.url === `/v1/gold-lab/campaigns/${campaignId}/review-runs`) {
      return jsonResponse({
        title: "Reference identity fixture",
        source: "Disposable fixture",
        held: false,
        experiment_sha256: "fixture",
        groups: [],
        runs: [{
          campaign_id: campaignId,
          has_judgments: true,
          work_complete: true,
          portable_review: { issued: false, received: false, response_completed: false },
          run_label: "Reviewer one",
          reviewer_label: "Reviewer One",
          reviewer_id: "reviewer_one",
          group_ids: null,
          referenced: true,
          status: "closed",
          archived: false,
          assigned: 1,
          completed: 1,
          unassigned_groups: 0,
          excluded_candidates: 0,
          unjudged_candidates: 0,
        }],
      });
    }
    if (call.url === `/v1/gold-lab/campaigns/${campaignId}/scientific-seals`) {
      return jsonResponse({
        ledger_watermark: 1,
        arm_ids: ["raw", "prompted"],
        seals: [
          { seal_id: individualSeal, completed: true, consensus: false, ledger_watermark: 1, dataset_id: "gold-individual" },
          ...(includeConsensus ? [{ seal_id: consensusSeal, completed: true, consensus: true, ledger_watermark: 1, dataset_id: "gold-consensus" }] : []),
        ],
      });
    }
    if (call.url === `/v1/gold-lab/campaigns/${campaignId}/review-analysis`) {
      return jsonResponse({ analyses: includeConsensus ? [{
        analysis_id: "analysis-consensus",
        completed: true,
        operation: "consensus",
        campaign_id: campaignId,
        seal_id: consensusSeal,
        review_sources: [
          { run_id: campaignId, seal_id: "source-a", reviewer_id: "a", ledger_watermark: 1 },
          { run_id: "other-run", seal_id: "source-b", reviewer_id: "b", ledger_watermark: 1 },
        ],
      }] : [] });
    }
    const resultMatch = call.url.match(/\/scientific-seals\/([^/]+)\/results\?/);
    if (resultMatch) {
      resultCalls.push(call);
      const sealId = decodeURIComponent(resultMatch[1]);
      return jsonResponse(result(sealId, sealId === individualSeal ? 0.2 : 0.8));
    }
    if (call.url.endsWith("/dispositions") && call.method === "POST") {
      dispositionCalls.push(call);
      return jsonResponse({ disposition_id: "disposition-fixture" }, { status: 201 });
    }
    if (call.url === "/v1/gold-lab/reviewers") return jsonResponse({ reviewers: [] });
    return jsonResponse({ error: "unexpected request", url: call.url }, { status: 404 });
  });
  return { ...mock, resultCalls, dispositionCalls };
}

describe("scientific Results reference identity", () => {
  it("preserves exact seals when Results open from a run or a saved consensus analysis", async () => {
    const mock = installMocks();
    renderWithProviders(<GoldReviewRuns campaignId={campaignId} />, {
      initialPath: `/gold-lab/studies/${campaignId}?tab=review-runs`,
    });

    fireEvent.click(await screen.findByRole("button", { name: "View Results · 12345678" }));
    await screen.findByText(/Individual review · Reviewer one · Reviewer One · 12345678/);
    await screen.findAllByRole("option", { name: "raw" });
    fireEvent.change(screen.getByLabelText("Baseline arm"), { target: { value: "raw" } });
    fireEvent.change(screen.getByLabelText("Candidate arm"), { target: { value: "prompted" } });
    fireEvent.click(screen.getByRole("button", { name: "Evaluate prompted against raw" }));
    await screen.findByText("Candidate minus baseline: 0.2");
    expect(mock.resultCalls.at(-1)?.url).toContain(`/${individualSeal}/results?`);

    fireEvent.click(screen.getByRole("button", { name: "Scientific Analysis" }));
    fireEvent.change(screen.getByLabelText("Saved scientific analysis"), { target: { value: "analysis-consensus" } });
    fireEvent.click(screen.getByRole("button", { name: "Open consensus Results" }));
    await screen.findByText(/Consensus review · 2 contributing runs · 87654321/);
    await screen.findAllByRole("option", { name: "raw" });
    fireEvent.change(screen.getByLabelText("Baseline arm"), { target: { value: "raw" } });
    fireEvent.change(screen.getByLabelText("Candidate arm"), { target: { value: "prompted" } });
    fireEvent.click(screen.getByRole("button", { name: "Evaluate prompted against raw" }));
    await screen.findByText("Candidate minus baseline: 0.8");
    expect(mock.resultCalls.at(-1)?.url).toContain(`/${consensusSeal}/results?`);
    mock.restore();
  });

  it("keeps individual and consensus seals distinct when they share an anchor campaign", async () => {
    const mock = installMocks();
    renderWithProviders(<GoldReviewRuns campaignId={campaignId} />);
    fireEvent.click(await screen.findByRole("button", { name: "Results" }));

    const reference = await screen.findByLabelText("Saved relevance reference");
    await waitFor(() => expect(reference.querySelectorAll("option")).toHaveLength(3));
    expect(reference).toHaveValue("");
    expect(screen.getByRole("option", { name: /Individual review · Reviewer one/ })).toBeTruthy();
    expect(screen.getByRole("option", { name: /Consensus review · 2 contributing runs/ })).toBeTruthy();

    fireEvent.change(reference, { target: { value: JSON.stringify([campaignId, individualSeal]) } });
    await screen.findAllByRole("option", { name: "raw" });
    fireEvent.change(screen.getByLabelText("Baseline arm"), { target: { value: "raw" } });
    fireEvent.change(screen.getByLabelText("Candidate arm"), { target: { value: "prompted" } });
    fireEvent.click(screen.getByRole("button", { name: "Evaluate prompted against raw" }));
    await screen.findByText(/Individual review · Reviewer one · Reviewer One · 12345678/);
    await screen.findByText("Candidate minus baseline: 0.2");
    expect(mock.resultCalls.at(-1)?.url).toBe(
      `/v1/gold-lab/campaigns/${campaignId}/scientific-seals/${individualSeal}/results?baseline_arm=raw&candidate_arm=prompted`,
    );

    fireEvent.change(reference, { target: { value: JSON.stringify([campaignId, consensusSeal]) } });
    await screen.findAllByRole("option", { name: "raw" });
    fireEvent.change(screen.getByLabelText("Baseline arm"), { target: { value: "raw" } });
    fireEvent.change(screen.getByLabelText("Candidate arm"), { target: { value: "prompted" } });
    fireEvent.click(screen.getByRole("button", { name: "Evaluate prompted against raw" }));
    await screen.findByText("Consensus review · 2 contributing runs · 87654321", { exact: false });
    await screen.findByText("Candidate minus baseline: 0.8");
    expect(mock.resultCalls.at(-1)?.url).toBe(
      `/v1/gold-lab/campaigns/${campaignId}/scientific-seals/${consensusSeal}/results?baseline_arm=raw&candidate_arm=prompted`,
    );

    fireEvent.click(screen.getByText("Record configuration recommendation"));
    fireEvent.change(screen.getByLabelText("Reviewer"), { target: { value: "Scientist" } });
    fireEvent.change(screen.getByLabelText("Recommendation"), { target: { value: "inconclusive" } });
    fireEvent.change(screen.getByLabelText("Rationale, quality and cost caveats"), { target: { value: "Fixture" } });
    fireEvent.change(screen.getByLabelText("Compatibility and rollback implications"), { target: { value: "Fixture" } });
    fireEvent.click(screen.getByRole("button", { name: "Record recommendation" }));
    await waitFor(() => expect(mock.dispositionCalls).toHaveLength(1));
    expect(mock.dispositionCalls[0]?.url).toBe(
      `/v1/gold-lab/campaigns/${campaignId}/scientific-seals/${consensusSeal}/dispositions`,
    );
    const body = JSON.parse(String(mock.dispositionCalls[0]?.body)) as Record<string, unknown>;
    expect(body.result_id).toBe(`result-${consensusSeal}`);
    expect(body.baseline_arm).toBe("raw");
    expect(body.candidate_arm).toBe("prompted");
    mock.restore();
  });

  it("auto-selects the only reference after all source queries finish", async () => {
    const mock = installMocks({ includeConsensus: false });
    renderWithProviders(<GoldReviewRuns campaignId={campaignId} />);
    fireEvent.click(await screen.findByRole("button", { name: "Results" }));

    const reference = await screen.findByLabelText("Saved relevance reference");
    await waitFor(() => expect(reference).toHaveValue(JSON.stringify([campaignId, individualSeal])));
    await screen.findByText(/Individual review · Reviewer one · Reviewer One · 12345678/);
    mock.restore();
  });

  it("does not substitute an available seal when an explicitly selected seal is missing", async () => {
    const mock = installFetchMock((call) => {
      if (call.url === `/v1/gold-lab/campaigns/${campaignId}/scientific-seals`) {
        return jsonResponse({
          ledger_watermark: 1,
          arm_ids: ["raw", "prompted"],
          seals: [{ seal_id: individualSeal, completed: true, ledger_watermark: 1, dataset_id: "gold-individual" }],
        });
      }
      if (call.url.includes("/results?")) throw new Error("Unavailable reference must not issue a comparison");
      return jsonResponse({});
    });
    renderWithProviders(<GoldExperimentResults
      campaignId={campaignId}
      initialSealId={consensusSeal}
      referenceLabel="Consensus review · missing seal"
    />);

    expect(await screen.findByRole("alert")).toHaveTextContent("No other seal was substituted");
    expect(screen.getByRole("button", { name: "Compare recorded arms" })).toBeDisabled();
    expect(screen.queryByLabelText("Saved review version")).toBeNull();
    mock.restore();
  });
});

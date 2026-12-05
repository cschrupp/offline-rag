import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it } from "vitest";
import { GoldRegistrationPanel } from "../features/goldLab/shell/GoldRegistrationPanel";
import { installFetchMock, jsonResponse } from "./mockApi";

afterEach(cleanup);

it("registers an eligible dataset through the existing export API and refreshes the list", async () => {
  const campaignId = "camp_1";
  const datasetId = `gold_${"a".repeat(64)}`;
  const endpoint = `/v1/gold-lab/campaigns/${campaignId}`;
  let registered = false;
  const mock = installFetchMock(async (call) => {
    if (call.url === `${endpoint}/export` && call.method === "POST") {
      registered = true;
      return jsonResponse({ dataset_id: datasetId }, { status: 201 });
    }
    if (call.url === `${endpoint}/registrations` && call.method === "GET") {
      return jsonResponse({
        campaign_id: campaignId,
        registrations: registered ? [{
          dataset_id: datasetId,
          baseline_sha256: "b".repeat(64),
          projection_sha256: "c".repeat(64),
          exported_case_ids: ["case_1"],
          registered_at: "2026-12-04T00:00:00Z",
        }] : [],
      });
    }
    return jsonResponse({}, { status: 404 });
  });
  try {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <GoldRegistrationPanel campaignId={campaignId} />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(screen.getByText("Gold dataset registration"));
    await screen.findByText("No dataset registered.");
    await user.click(screen.getByRole("button", { name: "Register Gold dataset" }));
    expect(await screen.findByText(datasetId)).toBeInTheDocument();
  } finally {
    mock.restore();
  }
});

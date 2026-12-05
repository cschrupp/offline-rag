import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { apiRequest } from "../../../api/client";
import { Button } from "../../../components/Button";
import { listGoldRegistrations } from "../api/client";
import { goldLabErrorMessage } from "../errors/goldLabErrors";

export function GoldRegistrationPanel({ campaignId }: { campaignId: string }) {
  const [open, setOpen] = useState(false);
  const registrations = useQuery({
    queryKey: ["gold-registration-panel", campaignId],
    queryFn: ({ signal }) => listGoldRegistrations(campaignId, signal),
    enabled: open,
  });
  const publish = useMutation({
    mutationFn: () =>
      apiRequest<unknown>(
        `/v1/gold-lab/campaigns/${encodeURIComponent(campaignId)}/export`,
        { method: "POST" },
      ),
    onSuccess: async () => {
      await registrations.refetch();
    },
  });

  return (
    <details className="card" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>Gold dataset registration</summary>
      <p>
        Register the completed, eligible cases for evaluation. The Gold dataset
        includes positive judgments. Other judgments remain in the campaign ledger.
        Review can continue after registration.
      </p>
      {registrations.isError ? (
        <p className="error-box" role="alert">{goldLabErrorMessage(registrations.error)}</p>
      ) : null}
      {registrations.isLoading ? <p role="status">Loading registrations…</p> : null}
      {registrations.data?.registrations.length === 0 ? <p>No dataset registered.</p> : null}
      {registrations.data?.registrations.length ? (
        <ul>
          {registrations.data.registrations.map((registration) => (
            <li key={registration.dataset_id}>
              <code>{registration.dataset_id}</code> · {registration.exported_case_ids.length} cases
            </li>
          ))}
        </ul>
      ) : null}
      <Button
        onClick={() => publish.mutate()}
        disabled={!registrations.isSuccess || publish.isPending}
      >
        {publish.isPending ? "Registering…" : "Register Gold dataset"}
      </Button>
      {publish.isError ? (
        <p className="error-box" role="alert">{goldLabErrorMessage(publish.error)}</p>
      ) : null}
    </details>
  );
}

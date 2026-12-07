import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { apiRequest } from "../../../api/client";
import { Button } from "../../../components/Button";
import { goldLabErrorMessage, safeReasonFromError } from "../errors/goldLabErrors";

export type ImportedResponse = {
  campaign_id: string;
  study_id: string;
  already_imported: boolean;
  completed: boolean;
};

export function GoldResponseImport({ studyId, runId, onImported }: {
  studyId?: string;
  runId?: string;
  onImported: (result: ImportedResponse) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [attested, setAttested] = useState(false);
  const endpoint = runId
    ? `/v1/gold-lab/campaigns/${encodeURIComponent(runId)}/portable-response`
    : `/v1/gold-lab/portable-responses${studyId ? `?study_id=${encodeURIComponent(studyId)}` : ""}`;
  const receive = useMutation({
    mutationFn: async (response: File) => {
      const result = await apiRequest<ImportedResponse>(endpoint, {
        method: "POST", body: response,
        headers: { "Content-Type": "application/json", Attested: "true" },
      });
      return runId && studyId ? { ...result, campaign_id: runId, study_id: studyId } : result;
    },
    onSuccess: onImported,
  });
  const reason = safeReasonFromError(receive.error);
  const wrongOrigin = reason === "campaign_not_found" || reason === "portable_response_wrong_study";
  return (
    <form className="stack" onSubmit={(event) => {
      event.preventDefault();
      if (file && attested) receive.mutate(file);
    }}>
      <label>Review response file <input type="file" accept=".json,application/json"
        required onChange={(event) => { setFile(event.target.files?.[0] ?? null); receive.reset(); }} /></label>
      <label>
        <input type="checkbox" checked={attested} onChange={(event) => setAttested(event.target.checked)} />
        {" "}I confirm this file came from the assigned reviewer.
      </label>
      <Button type="submit" disabled={!file || !attested || receive.isPending}>Import response</Button>
      {receive.error ? <p role="alert">{wrongOrigin
        ? "No judgments were imported. Open the scientist instance where the assignment was exported and import this same response from Gold Lab → Import response."
        : goldLabErrorMessage(receive.error)}</p> : null}
    </form>
  );
}

export async function downloadReviewAssignment(runId: string) {
  const document = await apiRequest<unknown>(
    `/v1/gold-lab/campaigns/${encodeURIComponent(runId)}/portable-assignment`,
    { method: "POST", json: {} },
  );
  const url = URL.createObjectURL(new Blob([JSON.stringify(document)], { type: "application/json" }));
  const link = window.document.createElement("a");
  link.href = url;
  link.download = `${runId}-assignment.json`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

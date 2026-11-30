import type { RetrievedEvidenceLead, Source, WorkspaceCitation } from "../../api/types";
import { Button } from "../../components/Button";
import { SourcePreview, type PreviewTarget } from "./SourcePreview";
import {
  snapshotBadge,
  type ConversationHistoryEntry,
} from "./conversationState";

type Props = {
  previewTarget: PreviewTarget | null;
  activeEntry: ConversationHistoryEntry | null;
  selectedCitation: WorkspaceCitation | null;
  currentSnapshotId: string | null;
  currentSources: Source[];
  currentWorkspaceRevision: number;
  onInspectRetrievedLead: (target: Extract<PreviewTarget, { kind: "retrieved-lead" }>) => void;
  onUseRetrievedLead: (lead: RetrievedEvidenceLead, question: string) => void;
  /** Training Mode: omit source excerpts / evidence-bearing provenance. */
  evidenceHidden?: boolean;
};

export function EvidencePanel({
  previewTarget,
  activeEntry,
  selectedCitation,
  currentSnapshotId,
  currentSources,
  currentWorkspaceRevision,
  onInspectRetrievedLead,
  onUseRetrievedLead,
  evidenceHidden = false,
}: Props) {
  const isSourcePreview = previewTarget?.kind === "source";
  const isCitationPreview = previewTarget?.kind === "citation";
  const liveSource =
    isSourcePreview && previewTarget
      ? (currentSources.find(
          (source) => source.source_id === previewTarget.sourceId,
        ) ?? null)
      : null;

  const queryBadge =
    activeEntry != null
      ? snapshotBadge(activeEntry.response.snapshot_id, currentSnapshotId)
      : null;

  // Query provenance belongs to citation / answer evidence only — never under
  // an unrelated current-source inspection.
  const showQueryProvenance =
    !evidenceHidden &&
    (isCitationPreview || previewTarget == null) &&
    activeEntry != null;
  const showCitationDetails =
    !evidenceHidden && isCitationPreview && selectedCitation != null;
  const showSourceProvenance =
    !evidenceHidden && isSourcePreview && liveSource != null;
  const showProvenance =
    showQueryProvenance || showCitationDetails || showSourceProvenance;

  return (
    <section className="evidence-panel" aria-labelledby="evidence-heading">
      <h2 id="evidence-heading" style={{ margin: 0, flexShrink: 0 }}>
        Evidence
      </h2>
      <div className="evidence-scroll">
        {evidenceHidden ? (
          <div className="training-evidence-hidden" role="status">
            <p style={{ margin: 0 }}>Evidence hidden</p>
            <p className="muted" style={{ margin: 0 }}>
              Reveal evidence from Training Mode controls, or activate a
              revealed citation to inspect the exact source.
            </p>
          </div>
        ) : (
          <SourcePreview
            target={previewTarget}
            currentSnapshotId={currentSnapshotId}
            currentSources={currentSources}
            currentWorkspaceRevision={currentWorkspaceRevision}
          />
        )}
        {!evidenceHidden && activeEntry?.response.retrieved_leads?.length ? (
          <section className="stack" aria-label="Retrieved leads" style={{ marginTop: "1rem" }}>
            <h3 style={{ margin: 0 }}>Retrieved leads</h3>
            <p className="muted" role="note" style={{ margin: 0 }}>
              These passages may help, but they have not been verified as an answer.
            </p>
            {activeEntry.response.abstention_reason === "conflicting_evidence" ? (
              <p className="badge badge-warning" role="alert">
                Selecting one source may exclude information that contradicts it.
                Review the other leads before narrowing the source selection.
              </p>
            ) : null}
            {activeEntry.response.retrieved_leads.map((lead) => {
              const currentSource = currentSources.find(
                (source) => source.source_id === lead.source_id,
              );
              return (
                <article
                  className="card stack"
                  key={lead.evidence_unit_id}
                  data-testid="retrieved-evidence-lead"
                >
                  <div>
                    <strong>{lead.source_display_name}</strong>
                    <div className="muted">
                      Version {lead.source_version}
                      {lead.page_start != null
                        ? ` · page ${lead.page_start}${lead.page_end != null && lead.page_end !== lead.page_start ? `–${lead.page_end}` : ""}`
                        : ""}
                    </div>
                  </div>
                  <p style={{ margin: 0 }}>{lead.excerpt}</p>
                  {lead.excerpt_clipped ? (
                    <p className="muted" style={{ margin: 0 }}>
                      Excerpt shortened for display.
                    </p>
                  ) : null}
                  <p className="muted" style={{ margin: 0 }}>
                    Choosing this lead will select only this source and fill the
                    composer. Seneca will not send it until you press Send.
                  </p>
                  <div className="row">
                    <Button
                      variant="secondary"
                      onClick={() =>
                        onInspectRetrievedLead({
                          kind: "retrieved-lead",
                          workspaceId: activeEntry.response.workspace_id,
                          lead,
                          querySnapshotId: activeEntry.response.snapshot_id,
                        })
                      }
                    >
                      Inspect original passage
                    </Button>
                    {currentSource ? (
                      <Button
                        variant="secondary"
                        onClick={() =>
                          onUseRetrievedLead(lead, activeEntry.response.question)
                        }
                      >
                        {currentSource.version === lead.source_version
                          ? "Use this source for the next question"
                          : "Use current source version for the next question"}
                      </Button>
                    ) : null}
                  </div>
                  {!currentSource ? (
                    <p className="muted" style={{ margin: 0 }}>
                      This source is no longer active. You can still inspect this
                      historical passage.
                    </p>
                  ) : null}
                </article>
              );
            })}
          </section>
        ) : null}
        {showProvenance ? (
          <details className="provenance-disclosure">
            <summary>Provenance</summary>
            <dl className="provenance-list">
              {showSourceProvenance && liveSource ? (
                <>
                  <div>
                    <dt>Snapshot status</dt>
                    <dd>Current snapshot</dd>
                  </div>
                  <div>
                    <dt>Source version</dt>
                    <dd>{liveSource.version}</dd>
                  </div>
                  <div>
                    <dt>Workspace revision</dt>
                    <dd>{currentWorkspaceRevision}</dd>
                  </div>
                </>
              ) : null}
              {showQueryProvenance && activeEntry ? (
                <>
                  <div>
                    <dt>Snapshot status</dt>
                    <dd>
                      {queryBadge === "current"
                        ? "Current snapshot"
                        : "Historical snapshot"}
                    </dd>
                  </div>
                  <div>
                    <dt>Snapshot ID</dt>
                    <dd>{activeEntry.response.snapshot_id}</dd>
                  </div>
                  <div>
                    <dt>Workspace revision</dt>
                    <dd>{activeEntry.response.workspace_revision}</dd>
                  </div>
                  <div>
                    <dt>Conversation trace ID</dt>
                    <dd>{activeEntry.response.conversation_trace_id}</dd>
                  </div>
                  {activeEntry.response.query_trace_id != null ? (
                    <div>
                      <dt>Query trace ID</dt>
                      <dd>{activeEntry.response.query_trace_id}</dd>
                    </div>
                  ) : (
                    <div>
                      <dt>Query trace ID</dt>
                      <dd>None (no scientific query for this turn)</dd>
                    </div>
                  )}
                </>
              ) : null}
              {showCitationDetails && selectedCitation ? (
                <>
                  <div>
                    <dt>Source version</dt>
                    <dd>{selectedCitation.source_version}</dd>
                  </div>
                  <div>
                    <dt>Evidence unit ID</dt>
                    <dd>{selectedCitation.evidence_unit_id}</dd>
                  </div>
                  {selectedCitation.section_path?.length ? (
                    <div>
                      <dt>Section path</dt>
                      <dd>{selectedCitation.section_path.join(" / ")}</dd>
                    </div>
                  ) : null}
                  {selectedCitation.page_start != null ? (
                    <div>
                      <dt>Page range</dt>
                      <dd>
                        {selectedCitation.page_start}
                        {selectedCitation.page_end != null &&
                        selectedCitation.page_end !==
                          selectedCitation.page_start
                          ? `–${selectedCitation.page_end}`
                          : ""}
                      </dd>
                    </div>
                  ) : null}
                  {selectedCitation.line_start != null ? (
                    <div>
                      <dt>Line range</dt>
                      <dd>
                        {selectedCitation.line_start}
                        {selectedCitation.line_end != null &&
                        selectedCitation.line_end !==
                          selectedCitation.line_start
                          ? `–${selectedCitation.line_end}`
                          : ""}
                      </dd>
                    </div>
                  ) : null}
                  {selectedCitation.clipped ? (
                    <div>
                      <dt>Clipped</dt>
                      <dd>Yes</dd>
                    </div>
                  ) : null}
                </>
              ) : null}
            </dl>
          </details>
        ) : null}
      </div>
    </section>
  );
}

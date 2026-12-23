import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import {
  getSourceInspection,
  getWorkspaceQueryDiagnostics,
} from "../../api/client";
import { userFacingErrorMessage } from "../../api/errors";
import { queryKeys } from "../../api/queryKeys";
import type {
  Source,
  SourceNativeInspection,
  WorkspaceQueryDiagnostics,
  WorkspaceQueryDiagnosticsSource,
  WorkspaceQueryObservedCandidate,
  WorkspaceQueryRetrievalAttempt,
} from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card } from "../../components/Card";

type Tab = "sources" | "query" | "configuration";

type Props = {
  workspaceId: string;
  workspaceRevision: number;
  currentSnapshotId: string | null;
  currentSources: Source[];
  selectedSourceIds: string[];
  traceId: string | null;
  question: string | null;
};

function numberOrDash(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : String(value);
}

function scoreOrDash(value: number | null | undefined): string {
  return value === null || value === undefined ? "—" : value.toFixed(5);
}

function sourcesForView(
  diagnostics: WorkspaceQueryDiagnostics | undefined,
  currentSources: Source[],
  selectedSourceIds: string[],
): WorkspaceQueryDiagnosticsSource[] {
  if (diagnostics) return diagnostics.sources;
  return currentSources.map((source) => ({
    source_id: source.source_id,
    source_version: source.version,
    document_id: source.document_id,
    display_name: source.display_name,
    selected_for_query: selectedSourceIds.includes(source.source_id),
    parent_chunk_count: null,
    child_chunk_count: null,
  }));
}

function bestRank(
  candidates: WorkspaceQueryObservedCandidate[],
  documentId: string,
): number | null {
  const ranks = candidates
    .filter((candidate) => candidate.document_id === documentId)
    .map((candidate) => candidate.rank);
  return ranks.length ? Math.min(...ranks) : null;
}

function candidateRows(
  attempt: WorkspaceQueryRetrievalAttempt,
  source: WorkspaceQueryDiagnosticsSource,
) {
  const documentId = source.document_id;
  if (!documentId) return [];
  const stages: Array<[string, WorkspaceQueryObservedCandidate[]]> = [
    ["Dense", attempt.dense_candidates],
    ["Lexical", attempt.lexical_candidates],
    ["Fused RRF", attempt.fused_candidates],
    ["Nomination", attempt.nominated_candidates],
    ["Displaced from BGE input", attempt.displaced_candidates],
    ["Original retained for recovery", attempt.original_retained_candidates],
    ["BGE input", attempt.reranker_input],
  ];
  const rows: Array<{
    stage: string;
    candidate: WorkspaceQueryObservedCandidate;
  }> = [];
  for (const [stage, candidates] of stages) {
    for (const candidate of candidates) {
      if (candidate.document_id === documentId) rows.push({ stage, candidate });
    }
  }
  return rows;
}

function candidateTable(
  attempt: WorkspaceQueryRetrievalAttempt,
  source: WorkspaceQueryDiagnosticsSource,
) {
  const rows = candidateRows(attempt, source);
  const byChunk = new Map(
    attempt.reranked_candidates.map((candidate) => [candidate.chunk_id, candidate]),
  );
  const survivors = new Set(attempt.reranker_survivors);
  const evidence = attempt.assembled_evidence.filter(
    (unit) => unit.document_id === source.document_id,
  );
  if (!rows.length) {
    return (
      <>
        <p className="muted">No candidate identities were retained for this source.</p>
        {evidence.length ? <EvidenceTable evidence={evidence} /> : null}
      </>
    );
  }
  return (
    <div className="stack">
      <div style={{ overflowX: "auto" }}>
        <table>
          <thead>
            <tr>
              <th>Stage</th>
              <th>Rank</th>
              <th>Chunk</th>
              <th>Score</th>
              <th>Section / pages</th>
              <th>BGE</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ stage, candidate }, index) => {
              const reranked = byChunk.get(candidate.chunk_id);
              return (
                <tr key={`${stage}:${candidate.chunk_id}:${index}`}>
                  <td>{stage}</td>
                  <td>{candidate.rank}</td>
                  <td><code>{candidate.chunk_id}</code></td>
                  <td>{scoreOrDash(candidate.score)}</td>
                  <td>
                    {candidate.section_path.join(" › ") || "Section unavailable"}
                    {candidate.page_start ? ` · p. ${candidate.page_start}` : ""}
                    {candidate.page_end && candidate.page_end !== candidate.page_start
                      ? `–${candidate.page_end}`
                      : ""}
                  </td>
                  <td>
                    {reranked
                      ? `#${reranked.rank} · ${scoreOrDash(reranked.score)}${
                          survivors.has(candidate.chunk_id) ? " · BGE survivor" : ""
                        }`
                      : "Not scored"}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {evidence.length ? <EvidenceTable evidence={evidence} /> : null}
    </div>
  );
}

function EvidenceTable({
  evidence,
}: {
  evidence: WorkspaceQueryRetrievalAttempt["assembled_evidence"];
}) {
  return (
    <div>
      <h4>Evidence assembled</h4>
      <div style={{ overflowX: "auto" }}>
        <table>
          <thead>
            <tr>
              <th>Evidence unit</th>
              <th>Source passage</th>
              <th>Kind</th>
              <th>Section / pages</th>
              <th>Context</th>
            </tr>
          </thead>
          <tbody>
            {evidence.map((unit) => (
              <tr key={unit.evidence_unit_id}>
                <td><code>{unit.evidence_unit_id}</code></td>
                <td><code>{unit.source_chunk_id}</code></td>
                <td>{unit.kind}</td>
                <td>
                  {unit.section_path.join(" › ") || "Section unavailable"}
                  {unit.page_start ? ` · p. ${unit.page_start}` : ""}
                  {unit.page_end && unit.page_end !== unit.page_start
                    ? `–${unit.page_end}`
                    : ""}
                </td>
                <td>{unit.clipped ? `Clipped · ${unit.token_count} tokens` : `${unit.token_count} tokens`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

function AttemptView({
  attempt,
  diagnostics,
}: {
  attempt: WorkspaceQueryRetrievalAttempt;
  diagnostics: WorkspaceQueryDiagnostics;
}) {
  const [expandedSourceId, setExpandedSourceId] = useState<string | null>(null);
  const searchedSources = diagnostics.sources.filter(
    (source) => source.selected_for_query,
  );
  return (
    <section className="stack">
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h4 style={{ margin: 0 }}>{attempt.role === "initial" ? "Initial retrieval" : "Recovery retrieval"}</h4>
        <Badge tone={attempt.failure_stage ? "error" : "ready"} label={attempt.failure_stage ?? attempt.generation_status ?? "Observed"} />
      </div>
      <p className="muted" style={{ margin: 0 }}>
        Attempt {attempt.attempt_id} · retrieval question SHA-256 <code>{attempt.retrieval_question_sha256}</code>
        {attempt.observation_truncated ? " · Some bounded candidate observations were omitted." : ""}
      </p>
      <div className="row" style={{ flexWrap: "wrap" }}>
        <span>Dense {attempt.dense_candidates.length}</span>
        <span>Lexical {attempt.lexical_candidates.length}</span>
        <span>Fused {attempt.fused_candidates.length}</span>
        <span>Nominated {attempt.nominated_candidates.length}</span>
        <span>Displaced {attempt.displaced_candidates.length}</span>
        <span>Original retained {attempt.original_retained_candidates.length}</span>
        <span>BGE input {attempt.reranker_input.length}</span>
        <span>BGE scored {attempt.reranked_candidates.length}</span>
        <span>BGE passed to context {attempt.reranker_survivors.length}</span>
        <span>Evidence units {attempt.assembled_evidence.length}</span>
      </div>
      {attempt.complementary_evidence ? (
        <details>
          <summary>Complementary evidence ({attempt.complementary_evidence.policy})</summary>
          <p>
            Searched {attempt.complementary_evidence.source_document_ids.length} sources in global RRF order
            · {attempt.complementary_evidence.nominations.length} local nominations
            · {attempt.complementary_evidence.acquisition_ms} ms
          </p>
          <p>
            Kept {attempt.complementary_evidence.direct_chunk_ids.length} direct BGE anchors
            · {attempt.complementary_evidence.nominations.filter((item) => item.outcome === "assembled").length} complements assembled
            · {attempt.complementary_evidence.nominations.filter((item) => item.outcome === "nonfit").length} skipped for budget
          </p>
          <p>
            {attempt.complementary_evidence.direct_tokens} direct tokens
            · {attempt.complementary_evidence.total_tokens} of {attempt.complementary_evidence.token_limit} total
          </p>
          <ul>
            {attempt.complementary_evidence.nominations.map((item) => (
              <li key={item.chunk_id}>
                {searchedSources.find((source) => source.document_id === item.document_id)?.display_name ?? item.document_id}
                {" · "}Local RRF {item.local_rank} · Dense {item.dense_rank ?? "—"}
                {" · "}Lexical {item.lexical_rank ?? "—"} · {item.outcome.replaceAll("_", " ")}
                {" · "}<code>{item.chunk_id}</code>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
      {attempt.failure_stage ? (
        <p role="status">Stopped at {attempt.failure_stage} ({attempt.failure_class ?? "failure class unavailable"}).</p>
      ) : null}
      {searchedSources.map((source) => {
        const documentId = source.document_id;
        const dense = attempt.dense_candidates.filter(
          (candidate) => candidate.document_id === documentId,
        );
        const lexical = attempt.lexical_candidates.filter(
          (candidate) => candidate.document_id === documentId,
        );
        const fused = attempt.fused_candidates.filter(
          (candidate) => candidate.document_id === documentId,
        );
        const nominated = attempt.nominated_candidates.filter(
          (candidate) => candidate.document_id === documentId,
        );
        const input = attempt.reranker_input.filter(
          (candidate) => candidate.document_id === documentId,
        );
        const inputChunkIds = new Set(input.map((candidate) => candidate.chunk_id));
        const bgeRanks = attempt.reranked_candidates
          .filter((candidate) => inputChunkIds.has(candidate.chunk_id))
          .map((candidate) => candidate.rank);
        const bgeSurvivorIds = new Set(attempt.reranker_survivors);
        const bgeSurvivorCount = input.filter((candidate) =>
          bgeSurvivorIds.has(candidate.chunk_id),
        ).length;
        const evidence = attempt.assembled_evidence.filter(
          (unit) => unit.document_id === documentId,
        );
        const citationCount = diagnostics.citation_document_ids.filter(
          (id) => id === documentId,
        ).length;
        const searched = diagnostics.source_scope.document_ids.includes(documentId ?? "");
        const expanded = expandedSourceId === source.source_id;
        return (
          <Card key={source.source_id}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <strong>{source.display_name}</strong>
                <p className="muted" style={{ margin: "0.25rem 0 0" }}>
                  Source v{source.source_version} · {source.source_id}
                </p>
              </div>
              <Button
                variant="secondary"
                aria-expanded={expanded}
                onClick={() => setExpandedSourceId(expanded ? null : source.source_id)}
              >
                {expanded ? "Hide candidates" : "Show candidates"}
              </Button>
            </div>
            {!searched ? (
              <p className="muted">Not searched in this query scope.</p>
            ) : !dense.length && !lexical.length ? (
              <p className="muted">No candidates at the observed retrieval depth.</p>
            ) : (
              <p>
                Dense {dense.length} (best #{numberOrDash(bestRank(attempt.dense_candidates, documentId ?? ""))}) · lexical {lexical.length} (best #{numberOrDash(bestRank(attempt.lexical_candidates, documentId ?? ""))}) · fused {fused.length} · nominated {nominated.length} · BGE input {input.length} · BGE survivors {bgeSurvivorCount} (best #{numberOrDash(bgeRanks.length ? Math.min(...bgeRanks) : null)}) · assembled evidence units {evidence.length} · published citations {citationCount}
              </p>
            )}
            {expanded ? candidateTable(attempt, source) : null}
          </Card>
        );
      })}
      {diagnostics.sources_omitted > 0 ? (
        <p className="muted">{diagnostics.sources_omitted} workspace sources were omitted from the bounded source list.</p>
      ) : null}
    </section>
  );
}

function QueryTab({
  diagnostics,
  question,
}: {
  diagnostics: WorkspaceQueryDiagnostics;
  question: string | null;
}) {
  return (
    <div className="stack">
      <Card>
        <h3>Selected conversation turn</h3>
        <p><strong>{question ?? "Question text is not available in this browser history."}</strong></p>
        <div className="row" style={{ flexWrap: "wrap" }}>
          <Badge tone={diagnostics.status ? "ready" : "error"} label={diagnostics.status ?? diagnostics.error_code ?? "Incomplete"} />
          <span>Workspace revision {diagnostics.workspace_revision}</span>
          <span>Snapshot <code>{diagnostics.snapshot_id}</code></span>
          <span>Sources searched {diagnostics.source_scope.source_ids.length}</span>
        <span>Indexed passages {numberOrDash(diagnostics.indexed_child_chunk_count)}</span>
        <span>
          Evidence units {diagnostics.attempts.at(-1)?.assembled_evidence.length ?? "—"}
        </span>
          <span>Citations {diagnostics.citation_count}</span>
        </div>
      </Card>
      {!diagnostics.diagnostics_available ? (
        <Card>
          <p role="status">
            {diagnostics.missing_reason === "observation_not_retained"
              ? "Detailed retrieval observations were not retained for this turn."
              : "Detailed retrieval observations could not be captured for this turn."}
          </p>
        </Card>
      ) : (
        diagnostics.attempts.map((attempt) => (
          <AttemptView
            key={attempt.attempt_id}
            attempt={attempt}
            diagnostics={diagnostics}
          />
        ))
      )}
      {diagnostics.failure ? (
        <Card>
          <h3>Execution failure</h3>
          <p>{diagnostics.failure.stage} · {diagnostics.failure.failure_class}</p>
          <p>Exception type: <code>{diagnostics.failure.exception_type}</code></p>
        </Card>
      ) : null}
      <Card>
        <h3>Published citations</h3>
        {diagnostics.citation_count ? (
          <ul>
            {diagnostics.citation_evidence_unit_ids.map((id) => (
              <li key={id}><code>{id}</code></li>
            ))}
          </ul>
        ) : <p className="muted">No citations were published for this turn.</p>}
      </Card>
    </div>
  );
}

function ConfigurationTab({ diagnostics }: { diagnostics: WorkspaceQueryDiagnostics }) {
  const configuration = diagnostics.effective_configuration;
  return (
    <div className="stack">
      <Card>
        <h3>Snapshot and indexes</h3>
        <dl>
          <dt>Workspace revision</dt><dd>{diagnostics.workspace_revision}</dd>
          <dt>Snapshot</dt><dd><code>{diagnostics.snapshot_id}</code></dd>
          <dt>Corpus / chunk set</dt><dd><code>{diagnostics.identity.corpus_id} / {diagnostics.identity.chunk_set_id}</code></dd>
          <dt>Dense index</dt><dd><code>{diagnostics.identity.dense_index_id}</code></dd>
          <dt>Lexical index</dt><dd><code>{diagnostics.identity.lexical_index_id}</code></dd>
        </dl>
      </Card>
      {configuration ? (
        <Card>
          <h3>Effective retrieval configuration</h3>
          <dl>
            <dt>Dense query</dt><dd>{configuration.dense_query_strategy} · {configuration.dense_query_contract} · {configuration.dense_model}</dd>
            <dt>Branch depths</dt><dd>Dense {configuration.dense_depth} · lexical {configuration.lexical_depth}</dd>
            <dt>Fusion</dt><dd>{configuration.fusion_method} · {configuration.fusion_contract} · RRF k={configuration.rrf_k} · fused-pool limit {configuration.fused_candidate_limit}</dd>
            {configuration.complementary_policy_id ? (
              <><dt>Complementary evidence</dt><dd>{configuration.complementary_policy_id}</dd></>
            ) : null}
            <dt>BGE</dt><dd>{configuration.reranker_model} ({configuration.reranker_revision}) · {configuration.reranker_input_contract} · input {configuration.reranker_input_limit} · sequence {configuration.reranker_sequence_limit}</dd>
            <dt>Context</dt><dd>Anchors {configuration.context_anchor_limit} · {configuration.context_token_limit} tokens</dd>
            <dt>Candidate nomination</dt><dd>{configuration.candidate_nomination_enabled ? `${configuration.nomination_policy_id} · depth ${configuration.candidate_depth}` : "Off"}</dd>
            <dt>Contextual BGE</dt><dd>{configuration.contextual_reranking_enabled ? `${configuration.contextual_input_contract} · up to ${configuration.contextual_metadata_max_tokens} metadata tokens` : "Off"}</dd>
            <dt>Conditional recovery</dt><dd>{configuration.recovery_enabled ? configuration.recovery_strategy ?? "Enabled" : "Off"}</dd>
            <dt>Treatment identity</dt><dd><code>{configuration.treatment_config_sha256}</code></dd>
            <dt>Fusion identity</dt><dd><code>{diagnostics.identity.fusion_config_hash}</code></dd>
            <dt>Reranker identity</dt><dd><code>{diagnostics.identity.reranker_config_hash}</code></dd>
            <dt>Context identity</dt><dd><code>{diagnostics.identity.context_config_hash}</code></dd>
          </dl>
        </Card>
      ) : (
        <Card><p className="muted">Effective retrieval configuration was not retained.</p></Card>
      )}
      <Card>
        <h3>Generation and timing</h3>
        <dl>
          <dt>Model</dt><dd>{diagnostics.generation?.model ?? "Unavailable"}</dd>
          <dt>Provider</dt><dd>{diagnostics.generation?.provider ?? "Unavailable"}</dd>
          <dt>Output contract</dt><dd>{diagnostics.generation?.output_contract_id ?? "Unavailable"}</dd>
          <dt>Tokens</dt><dd>Prompt {numberOrDash(diagnostics.generation?.prompt_tokens)} · completion {numberOrDash(diagnostics.generation?.completion_tokens)} · total {numberOrDash(diagnostics.generation?.total_tokens)}</dd>
          <dt>Finish reason</dt><dd>{diagnostics.generation?.finish_reason ?? "Unavailable"}</dd>
          <dt>Answer-generation dispatches</dt><dd>{numberOrDash(diagnostics.generation?.answer_generation_dispatch_count)}</dd>
          <dt>Rewriter dispatches</dt><dd>{numberOrDash(diagnostics.generation?.rewriter_dispatch_count)}</dd>
          <dt>Grounded-query provider dispatches</dt><dd>{
            diagnostics.generation
              ? diagnostics.generation.answer_generation_dispatch_count +
                diagnostics.generation.rewriter_dispatch_count
              : "—"
          }</dd>
          <dt>Resolver provider calls</dt><dd>Recorded in conversation diagnostics, not this query trace</dd>
          <dt>End-to-end query latency</dt><dd>{numberOrDash(diagnostics.generation?.total_latency_ms)} ms</dd>
          <dt>Recovery configuration</dt><dd>{configuration ? configuration.recovery_enabled ? `Enabled${configuration.recovery_strategy ? ` · ${configuration.recovery_strategy}` : ""}` : "Disabled" : "Unavailable"}</dd>
        </dl>
        {diagnostics.conditional_recovery ? (
          <div>
            <h4>Conditional recovery execution</h4>
            <dl>
              <dt>Trigger</dt><dd>{diagnostics.conditional_recovery.trigger}</dd>
              <dt>Outcome</dt><dd>{diagnostics.conditional_recovery.outcome ?? "Not recorded"}</dd>
              <dt>Logical rewrites / provider dispatches</dt><dd>{diagnostics.conditional_recovery.rewrite_calls} / {diagnostics.conditional_recovery.rewriter_provider_submission_count}</dd>
              <dt>Retrieval retries</dt><dd>{diagnostics.conditional_recovery.retrieval_attempts}</dd>
              <dt>Additional answer-generation dispatches</dt><dd>{diagnostics.conditional_recovery.additional_generation_submissions}</dd>
              {diagnostics.conditional_recovery.rewritten_query ? (
                <>
                  <dt>Attempted rewritten query</dt><dd>{diagnostics.conditional_recovery.rewritten_query}</dd>
                  <dt>Rewritten-query identity</dt><dd><code>{diagnostics.conditional_recovery.rewritten_query_sha256}</code></dd>
                </>
              ) : diagnostics.conditional_recovery.rewritten_query_sha256 ? (
                <>
                  <dt>Attempted rewritten query</dt><dd>Text exceeded the retained display limit; exact query identity is preserved.</dd>
                  <dt>Rewritten-query identity</dt><dd><code>{diagnostics.conditional_recovery.rewritten_query_sha256}</code></dd>
                </>
              ) : null}
              {diagnostics.conditional_recovery.skip_reason ? (
                <><dt>Skip reason</dt><dd>{diagnostics.conditional_recovery.skip_reason}</dd></>
              ) : null}
              {diagnostics.conditional_recovery.failure_stage ? (
                <><dt>Failure</dt><dd>{diagnostics.conditional_recovery.failure_stage} · {diagnostics.conditional_recovery.failure_class ?? "class unavailable"}</dd></>
              ) : null}
              <dt>Rewriter provider / model</dt><dd>{diagnostics.conditional_recovery.rewriter_provider ?? "Unavailable"} / {diagnostics.conditional_recovery.rewriter_model ?? "Unavailable"}</dd>
            </dl>
          </div>
        ) : configuration?.recovery_enabled ? (
          <p role="status">Recovery was enabled, but no eligible recovery trigger was recorded for this query.</p>
        ) : null}
        {diagnostics.attempts.map((attempt) => (
          <div key={attempt.attempt_id}>
            <h4>{attempt.role === "initial" ? "Initial" : "Recovery"} stage latency</h4>
            <p>Retrieval/context {numberOrDash(attempt.context_latency_ms)} ms · rewrite {numberOrDash(attempt.rewrite_latency_ms)} ms · generation {numberOrDash(attempt.generation_latency_ms)} ms</p>
            <ul>
              {Object.entries(attempt.stage_latency_ms).map(([stage, value]) => (
                <li key={stage}>{stage}: {value} ms</li>
              ))}
            </ul>
          </div>
        ))}
      </Card>
    </div>
  );
}

export function WorkspaceDiagnosticsPanel({
  workspaceId,
  workspaceRevision,
  currentSnapshotId,
  currentSources,
  selectedSourceIds,
  traceId,
  question,
}: Props) {
  const [tab, setTab] = useState<Tab>(traceId ? "query" : "sources");
  const [inspectionSource, setInspectionSource] = useState<WorkspaceQueryDiagnosticsSource | null>(null);
  const diagnosticsQuery = useQuery({
    queryKey: queryKeys.workspaceDiagnostics(workspaceId, traceId ?? "none"),
    queryFn: ({ signal }) =>
      getWorkspaceQueryDiagnostics(workspaceId, traceId as string, signal),
    enabled: Boolean(traceId),
    staleTime: 0,
    retry: false,
  });
  const diagnostics = diagnosticsQuery.data;
  const sourceRows = sourcesForView(diagnostics, currentSources, selectedSourceIds);
  const inspectionSnapshotId = diagnostics?.snapshot_id ?? currentSnapshotId;
  const inspectionQuery = useQuery({
    queryKey: queryKeys.sourceInspection({
      workspaceId,
      sourceId: inspectionSource?.source_id ?? "none",
      snapshotId: inspectionSnapshotId ?? "none",
      workspaceRevision:
        diagnostics?.workspace_revision ?? workspaceRevision,
    }),
    queryFn: ({ signal }) =>
      getSourceInspection({
        workspaceId,
        sourceId: inspectionSource?.source_id ?? "",
        snapshotId: inspectionSnapshotId ?? "",
        signal,
      }),
    enabled: Boolean(inspectionSource && inspectionSnapshotId),
    retry: false,
  });
  const inspection = inspectionQuery.data;
  const bindingMatches = Boolean(
    inspection &&
    inspection.navigation.source_binding.workspace_id === workspaceId &&
    inspection.navigation.source_binding.workspace_revision ===
      (diagnostics?.workspace_revision ?? workspaceRevision) &&
    inspection.navigation.source_binding.source_id === inspectionSource?.source_id &&
    inspection.navigation.source_binding.source_version === inspectionSource?.source_version &&
    inspection.navigation.source_binding.snapshot_id === inspectionSnapshotId,
  );

  const tabs: Array<[Tab, string]> = [
    ["sources", "Source inventory"],
    ["query", "Query diagnostics"],
    ["configuration", "Configuration"],
  ];
  return (
    <div className="stack">
      <div className="row" role="tablist" aria-label="Workspace diagnostics views">
        {tabs.map(([value, label]) => (
          <Button
            key={value}
            variant={tab === value ? "primary" : "secondary"}
            role="tab"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
          >
            {label}
          </Button>
        ))}
      </div>
      {diagnosticsQuery.isLoading ? <p role="status">Loading retained diagnostics…</p> : null}
      {diagnosticsQuery.isError ? (
        <Card>
          <p role="alert">This query trace is unavailable or expired. Diagnostics are not substituted from the current workspace.</p>
          <p className="muted">{userFacingErrorMessage(diagnosticsQuery.error)}</p>
        </Card>
      ) : null}
      {tab === "sources" ? (
        <div className="stack">
          <Card>
            <p>Source inventory for workspace revision {diagnostics?.workspace_revision ?? workspaceRevision} · snapshot <code>{inspectionSnapshotId ?? "not published"}</code></p>
            {!diagnostics ? (
              <p className="muted">
                Active source identities and versions are available before the
                first question. Chunk counts are retained with a query; use
                Inspect structure for snapshot-bound navigation and terminology.
              </p>
            ) : null}
            {diagnostics?.sources_omitted ? <p>{diagnostics.sources_omitted} additional sources were omitted by the bounded trace inventory.</p> : null}
          </Card>
          {sourceRows.map((source) => (
            <Card key={source.source_id}>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <div>
                  <strong>{source.display_name}</strong>
                  <p className="muted" style={{ margin: "0.25rem 0" }}>
                    v{source.source_version} · {source.source_id} · {source.document_id ?? "No parsed document binding"}
                  </p>
                  {diagnostics ? (
                    <p className="muted" style={{ margin: "0.25rem 0" }}>
                      Indexed child / parent chunks: {numberOrDash(source.child_chunk_count)} / {numberOrDash(source.parent_chunk_count)}
                    </p>
                  ) : null}
                  <Badge
                    tone={source.selected_for_query ? "ready" : "empty"}
                    label={
                      diagnostics
                        ? source.selected_for_query
                          ? "Selected for this query"
                          : "Not searched"
                        : source.selected_for_query
                          ? "Selected for queries"
                          : "Not selected"
                    }
                  />
                </div>
                <Button
                  variant="secondary"
                  disabled={!inspectionSnapshotId || !source.document_id}
                  onClick={() => {
                    setInspectionSource(source);
                    setTab("sources");
                  }}
                >
                  Inspect structure
                </Button>
              </div>
            </Card>
          ))}
          {inspectionSource ? (
            <Card>
              <div className="row" style={{ justifyContent: "space-between" }}>
                <h3>{inspectionSource.display_name}: source structure</h3>
                <Button variant="secondary" onClick={() => setInspectionSource(null)}>Close inspection</Button>
              </div>
              {inspectionQuery.isLoading ? <p role="status">Loading the bound source inspection…</p> : null}
              {inspectionQuery.isError ? <p role="alert">{userFacingErrorMessage(inspectionQuery.error)}</p> : null}
              {inspection && !bindingMatches ? <p role="alert">The inspection identity does not match this source and snapshot. It is hidden.</p> : null}
              {inspection && bindingMatches ? <InspectionSummary inspection={inspection} /> : null}
            </Card>
          ) : null}
        </div>
      ) : null}
      {tab === "query" ? (
        diagnostics ? <QueryTab diagnostics={diagnostics} question={question} /> : (
          <Card><p className="muted">Select a conversation turn with a retained source-query trace to inspect its retrieval stages.</p></Card>
        )
      ) : null}
      {tab === "configuration" ? (
        diagnostics ? <ConfigurationTab diagnostics={diagnostics} /> : (
          <Card><p className="muted">Configuration is shown from an individual retained query trace, not from workspace defaults.</p></Card>
        )
      ) : null}
    </div>
  );
}

function InspectionSummary({ inspection }: { inspection: SourceNativeInspection }) {
  return (
    <div>
      <p>Snapshot-bound deterministic inspection · {inspection.schema_version}</p>
      <dl>
        <dt>Pages</dt><dd>{inspection.navigation.page_count}</dd>
        <dt>Navigation</dt><dd>{inspection.navigation.availability} · {inspection.navigation.hierarchy_status}</dd>
        <dt>Heading observations</dt><dd>{inspection.navigation.expected_heading_block_count} expected · {inspection.navigation.represented_heading_block_ids.length} represented · {inspection.navigation.omitted_heading_block_ids.length} omitted</dd>
        <dt>Sections</dt><dd>{inspection.navigation.sections.length}</dd>
        <dt>Terminology tables</dt><dd>{inspection.terminology.native_table_count_inspected}</dd>
        <dt>Dictionary candidates</dt><dd>{inspection.terminology.dictionary_candidate_count} · unresolved {inspection.terminology.dictionary_unresolved_count}</dd>
        <dt>Native capture</dt><dd>{inspection.terminology.native_structure_status} · {inspection.terminology.native_structure_sidecar_id ?? "no sidecar"}</dd>
      </dl>
      {inspection.navigation.limitations.length || inspection.terminology.limitations.length ? (
        <details>
          <summary>Inspection limitations</summary>
          <ul>{[...inspection.navigation.limitations, ...inspection.terminology.limitations].map((limitation, index) => <li key={`${limitation}:${index}`}>{limitation}</li>)}</ul>
        </details>
      ) : null}
    </div>
  );
}

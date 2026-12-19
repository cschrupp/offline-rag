import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  SourceNativeInspection,
  WorkspaceQueryDiagnostics,
} from "../api/types";
import { WorkspaceDiagnosticsPanel } from "../features/workspaces/WorkspaceDiagnosticsPanel";
import { installFetchMock, jsonResponse, source } from "./mockApi";

afterEach(() => {
  vi.restoreAllMocks();
});

function diagnosticsFixture(): WorkspaceQueryDiagnostics {
  const candidate = {
    chunk_id: "chunk_1",
    document_id: "doc_1",
    rank: 1,
    score: 0.5,
    parent_chunk_id: "parent_1",
    section_path: ["Definitions"],
    page_start: 2,
    page_end: 2,
    dense_rank: 1,
    dense_score: 0.7,
    lexical_rank: 3,
    lexical_score: 4.2,
    selection_reason: "direct" as const,
  };
  return {
    schema_version: "workspace-query-diagnostics-v1",
    workspace_id: "ws_1",
    trace_id: "trace_1",
    workspace_revision: 4,
    snapshot_id: "snap_1",
    product_mode_id: "grounded-v1",
    created_at: "2026-12-19T12:00:00Z",
    query_sha256: "a".repeat(64),
    query_char_count: 16,
    source_scope: {
      workspace_id: "ws_1",
      workspace_revision: 4,
      mode: "selected",
      source_ids: ["src_1"],
      document_ids: ["doc_1"],
    },
    identity: {
      corpus_id: "corpus_1",
      chunk_set_id: "chunkset_1",
      dense_index_id: "dense_1",
      lexical_index_id: "lexical_1",
      fusion_config_hash: "fusion_1",
      reranker_config_hash: "reranker_1",
      context_config_hash: "context_1",
      generation_config_hash: "generation_1",
    },
    status: "insufficient_evidence",
    error_code: null,
    failure: null,
    diagnostics_available: true,
    missing_reason: null,
    effective_configuration: {
      dense_query_strategy: "raw",
      dense_query_contract: "raw-query-v1",
      dense_model: "embedder-1",
      dense_depth: 30,
      lexical_depth: 30,
      fusion_method: "rrf",
      fusion_contract: "rrf-v1",
      rrf_k: 60,
      fused_candidate_limit: 30,
      reranker_model: "bge",
      reranker_revision: "rev1",
      reranker_input_contract: "plain-pair-v1",
      reranker_input_limit: 30,
      reranker_output_limit: 5,
      reranker_sequence_limit: 1024,
      context_anchor_limit: 5,
      context_token_limit: 6000,
      recovery_enabled: false,
      recovery_strategy: null,
      candidate_nomination_enabled: false,
      candidate_depth: null,
      nomination_policy_id: null,
      contextual_reranking_enabled: false,
      contextual_metadata_max_tokens: 0,
      contextual_input_contract: "plain-pair-v1",
      treatment_config_sha256: "b".repeat(64),
    },
    sources: [
      {
        source_id: "src_1",
        source_version: 1,
        document_id: "doc_1",
        display_name: "manual.pdf",
        selected_for_query: true,
        parent_chunk_count: 1,
        child_chunk_count: 4,
      },
      {
        source_id: "src_2",
        source_version: 2,
        document_id: "doc_2",
        display_name: "other.pdf",
        selected_for_query: false,
        parent_chunk_count: 0,
        child_chunk_count: 2,
      },
    ],
    sources_omitted: 0,
    indexed_parent_chunk_count: 1,
    indexed_child_chunk_count: 6,
    attempts: [
      {
        attempt_id: "initial",
        role: "initial",
        retrieval_question_sha256: "c".repeat(64),
        dense_candidates: [candidate],
        lexical_candidates: [candidate],
        fused_candidates: [candidate],
        reranker_input: [candidate],
        nominated_candidates: [],
        displaced_candidates: [
          { ...candidate, chunk_id: "chunk_2", rank: 30, selection_reason: null },
        ],
        reranked_candidates: [{ chunk_id: "chunk_1", rank: 1, score: 0.9 }],
        reranker_survivors: ["chunk_1"],
        contextual_metadata_token_counts: {},
        effective_fusion_config_hash: "fusion_1",
        effective_reranker_config_hash: "reranker_1",
        assembled_evidence: [
          {
            evidence_unit_id: "evidence_1",
            source_chunk_id: "chunk_1",
            document_id: "doc_1",
            kind: "child",
            section_path: ["Definitions"],
            page_start: 2,
            page_end: 2,
            clipped: true,
            token_count: 14,
          },
        ],
        context_latency_ms: 8,
        rewrite_latency_ms: null,
        generation_latency_ms: 12,
        generation_status: "insufficient_support",
        abstention_reason: "insufficient_support",
        failure_stage: null,
        failure_class: null,
        observation_truncated: false,
        stage_latency_ms: { dense: 2, lexical: 3, rerank_infer: 4 },
      },
    ],
    citation_evidence_unit_ids: [],
    citation_document_ids: [],
    citation_chunk_ids: [],
    citation_count: 0,
    generation: {
      provider: "openai_compatible",
      model: "local-test-model",
      output_contract_id: "structured-v1",
      prompt_tokens: 100,
      completion_tokens: 4,
      total_tokens: 104,
      max_output_tokens: 256,
      finish_reason: "stop",
      provider_submission_count: 1,
      total_latency_ms: 20,
    },
  };
}

function inspectionFixture(): SourceNativeInspection {
  return {
    schema_version: "source-native-inspection-v2",
    inspection_id: "inspection_1",
    navigation: {
      source_binding: {
        workspace_id: "ws_1",
        workspace_revision: 4,
        snapshot_id: "snap_1",
        source_id: "src_1",
        source_version: 1,
      },
      page_count: 12,
      availability: "available",
      hierarchy_status: "resolved",
      expected_heading_block_count: 1,
      represented_heading_block_ids: ["heading_1"],
      omitted_heading_block_ids: [],
      sections: [],
      limitations: [],
    },
    terminology: {
      native_table_count_inspected: 0,
      dictionary_candidate_count: 0,
      dictionary_unresolved_count: 0,
      native_structure_status: "not_captured",
      native_structure_sidecar_id: null,
      limitations: [],
    },
  } as unknown as SourceNativeInspection;
}

describe("WorkspaceDiagnosticsPanel", () => {
  it("loads only retained diagnostics and inspects the trace-bound source on request", async () => {
    const user = userEvent.setup();
    const diagnostics = diagnosticsFixture();
    const inspection = inspectionFixture();
    const fetchMock = installFetchMock((call) => {
      if (call.url.includes("/diagnostics/trace_1")) {
        return jsonResponse(diagnostics);
      }
      if (call.url.includes("/sources/src_1/inspection")) {
        return jsonResponse(inspection);
      }
      return jsonResponse({ error: { code: "not_found", message: "Not found" } }, { status: 404 });
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    const props = {
      workspaceId: "ws_1",
      workspaceRevision: 4,
      currentSnapshotId: "snap_1",
      currentSources: [source({ source_id: "src_1", document_id: "doc_1" })],
      selectedSourceIds: ["src_1"],
      traceId: null,
      question: null,
    };
    const view = render(
      <QueryClientProvider client={queryClient}>
        <WorkspaceDiagnosticsPanel {...props} />
      </QueryClientProvider>,
    );

    expect(screen.getByText("sops.pdf")).toBeInTheDocument();
    expect(screen.getByText("Selected for queries")).toBeInTheDocument();
    expect(fetchMock.calls).toHaveLength(0);

    await user.click(screen.getByRole("tab", { name: "Source inventory" }));
    await user.click(screen.getByRole("button", { name: "Inspect structure" }));
    expect(
      await screen.findByText(/Snapshot-bound deterministic inspection/),
    ).toBeInTheDocument();
    expect(
      fetchMock.calls.some((call) =>
        call.url.includes("/sources/src_1/inspection?snapshot_id=snap_1"),
      ),
    ).toBe(true);

    view.rerender(
      <QueryClientProvider client={queryClient}>
        <WorkspaceDiagnosticsPanel
          {...props}
          traceId="trace_1"
          question="What is in the source?"
        />
      </QueryClientProvider>,
    );
    await user.click(screen.getByRole("tab", { name: "Query diagnostics" }));
    expect(await screen.findByText("insufficient_evidence")).toBeInTheDocument();
    expect(screen.getAllByText(/Dense 1/)).toHaveLength(2);
    expect(screen.getByText("Indexed passages 6")).toBeInTheDocument();
    expect(screen.getAllByText("Evidence units 1")).toHaveLength(2);
    expect(
      screen.getByText("BGE survivors 1 (best #1)", { exact: false }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Configuration" }));
    expect(
      screen.getByText("Provider submissions").nextElementSibling,
    ).toHaveTextContent("1");
    expect(
      screen.getByText("End-to-end query latency").nextElementSibling,
    ).toHaveTextContent("20 ms");
    await user.click(screen.getByRole("tab", { name: "Query diagnostics" }));
    await user.click(screen.getByRole("button", { name: "Show candidates" }));
    expect(screen.getByText("Displaced from BGE input")).toBeInTheDocument();
    expect(screen.getByText("Evidence assembled")).toBeInTheDocument();
    expect(screen.getByText("Clipped · 14 tokens")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Source inventory" }));
    expect(screen.getByText("other.pdf")).toBeInTheDocument();
    expect(screen.getByText(/Indexed child \/ parent chunks: 2 \/ 0/)).toBeInTheDocument();
    expect(screen.getByText("Not searched")).toBeInTheDocument();
    expect(
      fetchMock.calls.some((call) => call.url.includes("/diagnostics/trace_1")),
    ).toBe(true);
    expect(fetchMock.calls.some((call) => call.url.includes("/query"))).toBe(false);

    fetchMock.restore();
    queryClient.clear();
  });
});

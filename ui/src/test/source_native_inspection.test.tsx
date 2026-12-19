import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { SourceNativeInspection } from "../api/types";
import { SourcePreview } from "../features/ask/SourcePreview";
import { errorResponse, installFetchMock, jsonResponse, source } from "./mockApi";

afterEach(() => {
  vi.restoreAllMocks();
});

function inspectionFixture(): SourceNativeInspection {
  const sourceBinding: SourceNativeInspection["navigation"]["source_binding"] = {
    workspace_id: "ws_1",
    workspace_revision: 4,
    snapshot_id: "snap_1",
    source_id: "src_1",
    source_version: 1,
    source: {
      document_id: "doc_abcdef1234567890",
      source_sha256: "a".repeat(64),
      parsed_artifact_id: "parsed_1",
      parsed_sha256: "b".repeat(64),
      parse_config_hash: "config_1",
      parser_name: "docling_pdf",
      parser_version: "2.test",
    },
    native_structure_sidecar_id: "docstruct_" + "c".repeat(64),
    native_structure_sidecar_sha256: "d".repeat(64),
  };
  const abbreviationCandidates = Array.from({ length: 22 }, (_item, index) => ({
    occurrence_id: `termocc_${String(index).padStart(64, "0")}`,
    observed_spelling: `AB${index}`,
    normalized_lookup_label: `ab${index}`,
    candidate_expansion: `Source phrase ${index}`,
    occurrence_locator: { block_id: `block_${index}`, page_number: index + 1 },
    expansion_locator: { block_id: `block_${index}`, page_number: index + 1 },
    contextual_section_path: ["Definitions"],
    derivation: "schwartz_hearst_candidate" as const,
    support_state: "candidate_not_reviewed" as const,
  }));

  return {
    schema_version: "source-native-inspection-v2",
    inspection_id: "srcinspect_fixture",
    navigation: {
      schema_version: "source-native-navigation-projection-v2",
      projection_id: "navproj_fixture",
      implementation: "source-native-navigation-reconcile-2",
      source_binding: sourceBinding,
      page_count: 20,
      outline_status: "present",
      availability: "partial",
      heading_observation_status: "complete",
      hierarchy_status: "resolved",
      block_coverage_status: "partial",
      completeness_basis: "bound_source_observations",
      expected_heading_block_count: 1,
      represented_heading_block_ids: ["heading_1"],
      omitted_heading_block_ids: [],
      outline_observations: [],
      sections: [
        {
          section_id: "navsec_parent",
          label: "Scope",
          section_number: "1",
          origin: "pdf_outline",
          source_observation_ids: ["navobs_parent"],
          parent_section_id: null,
          parent_status: "root",
          parent_basis: "root",
          child_section_ids: ["navsec_child"],
          physical_page_number: 3,
          printed_page_label: null,
          heading_block_id: "heading_1",
          heading_binding_status: "unique_exact",
          observed_parsed_section_path: ["Scope"],
          direct_block_ids: ["heading_1"],
          descendant_block_ids: ["heading_1"],
          direct_coverage_status: "reconciled",
          descendant_coverage_status: "reconciled",
          parser_path_conflict_block_ids: [],
          conflict_observation_ids: [],
        },
        {
          section_id: "navsec_child",
          label: "Unmatched child",
          section_number: null,
          origin: "native_heading",
          source_observation_ids: ["#/texts/2"],
          parent_section_id: "navsec_parent",
          parent_status: "resolved",
          parent_basis: "native_structure",
          child_section_ids: [],
          physical_page_number: 4,
          printed_page_label: null,
          heading_block_id: null,
          heading_binding_status: "not_applicable",
          observed_parsed_section_path: null,
          direct_block_ids: [],
          descendant_block_ids: [],
          direct_coverage_status: "unavailable",
          descendant_coverage_status: "unavailable",
          parser_path_conflict_block_ids: [],
          conflict_observation_ids: [],
        },
      ],
      limitations: ["Printed page labels are unavailable."],
    },
    terminology: {
      schema_version: "source-native-terminology-projection-v2",
      projection_id: "termproj_fixture",
      source_binding: sourceBinding,
      native_structure_status: "available",
      native_structure_sidecar_id: sourceBinding.native_structure_sidecar_id,
      native_structure_sidecar_sha256: sourceBinding.native_structure_sidecar_sha256,
      dictionary_detection_status: "candidate_header_scan_complete",
      native_table_count_inspected: 1,
      dictionary_candidate_count: 1,
      dictionary_unresolved_count: 0,
      dictionary_records: [
        {
          record_id: "termrec_fixture",
          navigation_projection_id: "navproj_fixture",
          section_scope_status: "inherited",
          inherited_section_ids: ["navsec_parent"],
          dictionary_kind: "mnemonic_dictionary",
          table_ref: "#/tables/0",
          row_index: 1,
          physical_pages: [7],
          parsed_section_path: ["Definitions"],
          section_heading_evidence: [],
          identifier_header: "Mnemonic",
          description_header: "Description",
          mode_header: "Mode",
          observed_identifier: "AB-42",
          source_description: "Example source definition",
          explicit_row_mode: "Open hole",
          applicability_status: "explicit",
          support_state: "parser_observed_candidate",
          table_block_binding_status: "exact_block_bound",
          cell_association_status: "available",
          flattened_text_correspondence: "ambiguous",
          cell_locators: {},
          continuation_candidates: [],
          unresolved_reason: null,
        },
      ],
      logical_dictionary_continuations: [],
      parsed_blocks_scanned_for_abbreviations: abbreviationCandidates.length,
      abbreviation_candidates: abbreviationCandidates,
      limitations: ["Candidates require source inspection."],
    },
  };
}

describe("source-native source inspection", () => {
  it("shows provenance states, navigates to pages, and searches paginated terms", async () => {
    const user = userEvent.setup();
    const inspection = inspectionFixture();
    const fetchMock = installFetchMock(async (call) => {
      if (call.url.includes("/inspection?")) return jsonResponse(inspection);
      if (call.url.includes("/semantic-profile")) {
        return errorResponse("not_found", "No semantic profile", 404);
      }
      if (call.url.includes("/versions/") && call.url.includes("/content")) {
        return new Response("%PDF source preview", {
          status: 200,
          headers: { "Content-Type": "application/pdf" },
        });
      }
      return errorResponse("not_found", "Not found", 404);
    });
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:source-preview"),
      revokeObjectURL: vi.fn(),
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <SourcePreview
          target={{ kind: "source", workspaceId: "ws_1", sourceId: "src_1" }}
          currentSnapshotId="snap_1"
          currentSources={[source({ source_id: "src_1" })]}
          currentWorkspaceRevision={4}
        />
      </QueryClientProvider>,
    );

    expect(await screen.findByText(/Authored PDF bookmark/)).toBeInTheDocument();
    expect(
      screen.getByText(/parent root \(root\) · direct coverage reconciled/),
    ).toBeInTheDocument();
    expect(screen.getByText(/parser-derived candidates/)).toBeInTheDocument();
    expect(screen.getByText(/table-to-block binding exact_block_bound/)).toBeInTheDocument();
    expect(screen.getByText("Inherited section context: Scope")).toBeInTheDocument();
    expect(screen.getByText("AB0")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("AB21")).toBeInTheDocument();
    expect(screen.queryByText("AB0")).not.toBeInTheDocument();

    await user.click(screen.getAllByRole("button", { name: "Open page 4" })[0]);
    expect(screen.getByTitle("PDF preview for sops.pdf")).toHaveAttribute(
      "src",
      "blob:source-preview#page=4",
    );

    await user.type(screen.getByLabelText("Search identifiers and abbreviations"), "ab-42");
    expect(screen.getByText("AB-42")).toBeInTheDocument();
    expect(screen.queryByText("AB0")).not.toBeInTheDocument();
    expect(fetchMock.calls.some((call) => call.url.includes("/inspection?snapshot_id=snap_1"))).toBe(true);
    expect(fetchMock.calls.some((call) => call.url.includes("workspace_revision=4"))).toBe(true);
    fetchMock.restore();
    queryClient.clear();
  });

  it("keeps confirmed logical continuations separate and navigable by physical page", async () => {
    const user = userEvent.setup();
    const inspection = inspectionFixture();
    inspection.terminology.logical_dictionary_continuations = [
      {
        continuation_id: "logicalcont_fixture",
        review_record_sha256: "e".repeat(64),
        source_sha256: "a".repeat(64),
        native_structure_sidecar_id: inspection.terminology.native_structure_sidecar_id!,
        earlier_table_ref: "#/tables/10",
        later_table_ref: "#/tables/11",
        earlier_physical_pages: [127],
        later_physical_pages: [128],
        status: "source_confirmed",
      },
    ];
    installFetchMock(async (call) => {
      if (call.url.includes("/inspection?")) return jsonResponse(inspection);
      if (call.url.includes("/semantic-profile")) {
        return errorResponse("not_found", "No semantic profile", 404);
      }
      if (call.url.includes("/versions/") && call.url.includes("/content")) {
        return new Response("%PDF source preview", {
          status: 200,
          headers: { "Content-Type": "application/pdf" },
        });
      }
      return errorResponse("not_found", "Not found", 404);
    });
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn(() => "blob:source-preview"),
      revokeObjectURL: vi.fn(),
    });
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });

    render(
      <QueryClientProvider client={queryClient}>
        <SourcePreview
          target={{ kind: "source", workspaceId: "ws_1", sourceId: "src_1" }}
          currentSnapshotId="snap_1"
          currentSources={[source({ source_id: "src_1" })]}
          currentWorkspaceRevision={4}
        />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByRole("heading", {
        name: "Source-confirmed logical dictionary continuations",
      }),
    ).toBeInTheDocument();
    expect(screen.getByText(/Earlier table #\/tables\/10 · pages 127/)).toBeInTheDocument();
    expect(screen.getByText(/Continues in #\/tables\/11 · pages 128/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Open page 128" }));
    expect(screen.getByTitle("PDF preview for sops.pdf")).toHaveAttribute(
      "src",
      "blob:source-preview#page=128",
    );
    queryClient.clear();
  });
});

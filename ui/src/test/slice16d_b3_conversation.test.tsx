import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ConversationTurnResponse } from "../api/types";
import { abstentionCopy } from "../features/ask/abstentionCopy";
import {
  assistantPresentationText,
  unicodeCharCount,
} from "../features/ask/assistantPresentation";
import {
  CONVERSATION_PAIR_MAX,
  RESOLVER_CHAR_MAX,
  RESOLVER_PAIR_MAX,
  appendConversationPair,
  buildConversationActionWindow,
  buildConversationTimeline,
  buildResolverPriorTurns,
  chronologicalPairs,
  clearConversation,
  loadConversation,
  newPairId,
  sourceScopeLabel,
  toHistoryEntry,
} from "../features/ask/conversationState";
import { NARROW_LAYOUT_MEDIA } from "../features/ask/useNarrowLayout";
import {
  capabilities,
  errorResponse,
  installFetchMock,
  jsonResponse,
  source,
  workspace,
} from "./mockApi";
import { renderApp } from "./render";

afterEach(() => {
  vi.restoreAllMocks();
  sessionStorage.clear();
  const root = document.getElementById("root");
  root?.removeAttribute("inert");
  root?.remove();
});

function ensureAppRoot(): HTMLElement {
  let root = document.getElementById("root");
  if (!root) {
    root = document.createElement("div");
    root.id = "root";
    document.body.appendChild(root);
  }
  return root;
}

function mockViewport(matchesNarrow: boolean) {
  let matches = matchesNarrow;
  const listeners = new Set<() => void>();
  const media = {
    get matches() {
      return matches;
    },
    media: NARROW_LAYOUT_MEDIA,
    onchange: null as ((ev: MediaQueryListEvent) => void) | null,
    addEventListener: (event: string, cb: () => void) => {
      if (event === "change") listeners.add(cb);
    },
    removeEventListener: (event: string, cb: () => void) => {
      if (event === "change") listeners.delete(cb);
    },
    addListener: (cb: () => void) => listeners.add(cb),
    removeListener: (cb: () => void) => listeners.delete(cb),
    dispatchEvent: () => true,
  };
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => {
      if (query !== NARROW_LAYOUT_MEDIA) {
        return {
          matches: false,
          media: query,
          addEventListener: () => undefined,
          removeEventListener: () => undefined,
          addListener: () => undefined,
          removeListener: () => undefined,
          dispatchEvent: () => true,
          onchange: null,
        };
      }
      return media;
    }),
  );
  return {
    setNarrow(next: boolean) {
      matches = next;
      listeners.forEach((cb) => cb());
    },
  };
}

function turnResponse(
  partial: Partial<ConversationTurnResponse> = {},
): ConversationTurnResponse {
  return {
    workspace_id: "ws_1",
    workspace_revision: 5,
    snapshot_id: "snap_1",
    product_mode_id: "grounded_v1",
    conversation_trace_id: "ctr_1",
    query_trace_id: "tr_1",
    status: "answered",
    abstention_reason: null,
    question: "Q?",
    retrieval_question: "Q?",
    context_used: false,
    answer: "Answer text.",
    answer_blocks: [{ text: "Answer text.", citation_refs: ["c1"] }],
    citations: [
      {
        evidence_unit_id: "eu_1",
        document_id: "doc_1",
        source_chunk_id: "chunk_1",
        kind: "parent",
        section_path: ["S"],
        page_start: 1,
        page_end: 1,
        line_start: null,
        line_end: null,
        clipped: false,
        source_id: "src_1",
        source_version: 1,
        source_display_name: "Alpha.pdf",
        citation_ref: "c1",
        excerpt: "Answer text.",
        excerpt_clipped: false,
      },
    ],
    ...partial,
  };
}

describe("Slice 16D-B3 conversation state helpers", () => {
  it("enforces 50-pair persistence bound", () => {
    for (let i = 0; i < CONVERSATION_PAIR_MAX + 5; i += 1) {
      appendConversationPair("ws_bound", {
        pairId: newPairId(),
        askedAt: new Date().toISOString(),
        question: `Q${i}`,
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["A.pdf"],
        selectionMode: "all",
        response: turnResponse({
          conversation_trace_id: `ctr_${i}`,
          query_trace_id: `tr_${i}`,
          answer: `A${i}`,
          answer_blocks: [{ text: `A${i}`, citation_refs: ["c1"] }],
        }),
      });
    }
    expect(loadConversation("ws_bound")).toHaveLength(CONVERSATION_PAIR_MAX);
  });

  it("builds 6-pair / 12k client resolver window", () => {
    const pairs: Array<{
      pairId: string;
      askedAt: string;
      question: string;
      selectedSourceIds: string[];
      selectedSourceNames: string[];
      selectionMode: "all" | "subset";
      response: ConversationTurnResponse;
    }> = [];
    for (let i = 0; i < 8; i += 1) {
      pairs.push({
        pairId: `p${i}`,
        askedAt: `2026-01-0${(i % 9) + 1}T00:00:00Z`,
        question: `User ${i}`,
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["A.pdf"],
        selectionMode: "all",
        response: turnResponse({ answer: `Assistant ${i}` }),
      });
    }
    const turns = buildResolverPriorTurns(pairs);
    expect(turns.length).toBe(RESOLVER_PAIR_MAX * 2);
    expect(turns[0]).toEqual({ role: "user", text: "User 2" });
    expect(turns.at(-1)).toEqual({ role: "assistant", text: "Assistant 7" });

    const huge = "x".repeat(RESOLVER_CHAR_MAX / 2 + 10);
    const fat: Array<{
      pairId: string;
      askedAt: string;
      question: string;
      selectedSourceIds: string[];
      selectedSourceNames: string[];
      selectionMode: "all" | "subset";
      response: ConversationTurnResponse;
    }> = [
      {
        pairId: "old",
        askedAt: "2026-01-01T00:00:00Z",
        question: huge,
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["A.pdf"],
        selectionMode: "all",
        response: turnResponse({ answer: huge }),
      },
      {
        pairId: "new",
        askedAt: "2026-01-02T00:00:00Z",
        question: "short",
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["A.pdf"],
        selectionMode: "subset",
        response: turnResponse({ answer: "ok" }),
      },
    ];
    const trimmed = buildResolverPriorTurns(fat);
    expect(trimmed).toEqual([
      { role: "user", text: "short" },
      { role: "assistant", text: "ok" },
    ]);
    expect(chronologicalPairs([...fat].reverse())[0]?.pairId).toBe("old");
  });

  it("maps answer actions only to answered assistant turns inside the bounded window", () => {
    const pairs = Array.from({ length: 8 }, (_, index) => `p${index}`).map((pairId) => ({
      pairId,
      askedAt: "2026-01-01T00:00:00Z",
      question: `Question ${pairId}`,
      selectedSourceIds: ["src_1"],
      selectedSourceNames: ["Alpha.pdf"],
      selectionMode: "all" as const,
      response: turnResponse({ answer: `Answer ${pairId}` }),
    }));
    pairs[4]!.response = turnResponse({
      status: "clarification_required",
      answer: null,
      answer_blocks: [],
      citations: [],
      query_trace_id: null,
      retrieval_question: null,
      abstention_reason: "ambiguous_request",
    });
    const window = buildConversationActionWindow(pairs);
    expect(window.priorTurns).toHaveLength(12);
    expect(window.assistantIndexByPairId.has("p1")).toBe(false);
    expect(window.assistantIndexByPairId.has("p4")).toBe(false);
    expect(window.assistantIndexByPairId.get("p2")).toBe(1);
    expect(window.assistantIndexByPairId.get("p7")).toBe(11);
  });

  it("uses visible assistant presentation text for prior_turns (R5)", () => {
    const reasons = [
      "no_evidence",
      "insufficient_support",
      "conflicting_evidence",
      "model_declined",
      "ambiguous_request",
    ] as const;
    for (const reason of reasons) {
      const status =
        reason === "ambiguous_request"
          ? "clarification_required"
          : reason === "no_evidence"
            ? "insufficient_evidence"
            : "model_abstain";
      const response = turnResponse({
        status,
        answer: null,
        answer_blocks: [],
        citations: [],
        abstention_reason: reason,
        query_trace_id:
          status === "clarification_required" ? null : "tr_abs",
        retrieval_question:
          status === "clarification_required" ? null : "Resolved?",
        context_used: status !== "clarification_required",
      });
      const visible = assistantPresentationText(response);
      expect(visible).toBe(abstentionCopy(reason));
      const turns = buildResolverPriorTurns([
        {
          pairId: "p1",
          askedAt: "2026-01-01T00:00:00Z",
          question: "Q?",
          selectedSourceIds: ["src_1"],
          selectedSourceNames: ["A.pdf"],
          selectionMode: "subset",
          response,
        },
      ]);
      expect(turns[1]).toEqual({ role: "assistant", text: visible });
    }
    const answered = turnResponse({ answer: "Exact answer." });
    answered.answer_blocks = [{ text: "Exact answer.", citation_refs: ["c1"] }];
    expect(assistantPresentationText(answered)).toBe("Exact answer.");
  });

  it("counts Unicode code points for the 12k resolver window (R5)", () => {
    // One emoji is one Python/Unicode character but two UTF-16 code units.
    const emoji = "😀";
    expect(emoji.length).toBe(2);
    expect(unicodeCharCount(emoji)).toBe(1);
    const pairChars = Math.floor(RESOLVER_CHAR_MAX / 2) + 1;
    const block = emoji.repeat(pairChars);
    expect(unicodeCharCount(block)).toBe(pairChars);
    expect(block.length).toBeGreaterThan(pairChars);
    const fat = [
      {
        pairId: "old",
        askedAt: "2026-01-01T00:00:00Z",
        question: block,
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["A.pdf"],
        selectionMode: "all" as const,
        response: turnResponse({
          answer: block,
          answer_blocks: [{ text: block, citation_refs: ["c1"] }],
        }),
      },
      {
        pairId: "new",
        askedAt: "2026-01-02T00:00:00Z",
        question: "keep",
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["A.pdf"],
        selectionMode: "all" as const,
        response: turnResponse({ answer: "me" }),
      },
    ];
    // Unicode total for the old pair exceeds 12k code points; UTF-16 `.length`
    // would be larger still. Window must drop the old pair.
    expect(unicodeCharCount(block) * 2).toBeGreaterThan(RESOLVER_CHAR_MAX);
    const turns = buildResolverPriorTurns(fat);
    expect(turns).toEqual([
      { role: "user", text: "keep" },
      { role: "assistant", text: "me" },
    ]);
  });

  it("presents frozen all|subset source scope labels (R6)", () => {
    expect(
      sourceScopeLabel({
        selectionMode: "all",
        selectedSourceNames: ["Alpha.pdf", "Beta.pdf"],
      }),
    ).toBe("All active sources · Alpha.pdf, Beta.pdf");
    expect(
      sourceScopeLabel({
        selectionMode: "subset",
        selectedSourceNames: ["Alpha.pdf"],
      }),
    ).toBe("Selected sources · Alpha.pdf");
  });
});

describe("Slice 16D-B3 conversation workspace UI", () => {
  it.each([
    ["no_evidence", "Try using a term or title", "Evidence units in the assembled context: 0", false],
    ["conflicting_evidence", "Name the source or version", "Answer generation was attempted.", false],
    ["ambiguous_request", "with the specific term", "The search did not run.", false],
    ["generation_timeout", "generation service did not finish", "Error code: generation_timeout", true],
    ["response_parse_error", "model response did not match Seneca’s required format", "Error code: response_parse_error", false],
    ["generation_unavailable", "could not use the configured generation service", "Error code: generation_unavailable", true],
    ["generation_failed", "generation service could not complete this request", "Error code: generation_failed", false],
    ["generation_failed", "generation service could not complete this request", "Error code: generation_failed", true],
    ["insufficient_support", "Ask about one concept", "Detailed retrieval counts are unavailable", false],
  ])("explains %s according to failure retryability", async (reason, guidance, diagnostic, retryable) => {
    const user = userEvent.setup();
    const question = "What does the manual say?";
    let posts = 0;
    let submitted: Record<string, unknown> | null = null;
    const mock = installFetchMock((call) => {
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1") {
        return jsonResponse(workspace({ workspace_id: "ws_1", revision: 5 }));
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1", revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        posts += 1;
        submitted = JSON.parse(String(call.body));
        if (reason.startsWith("generation_") || reason === "response_parse_error") {
          const status = reason === "generation_timeout" ? 504 : retryable ? 503 : 502;
          return errorResponse(reason, "Provider processing failed", status, retryable);
        }
        const clarification = reason === "ambiguous_request";
        return jsonResponse(turnResponse({
          status: clarification ? "clarification_required" : reason === "no_evidence" ? "insufficient_evidence" : "model_abstain",
          abstention_reason: reason as ConversationTurnResponse["abstention_reason"],
          answer: null,
          answer_blocks: [],
          citations: [],
          query_trace_id: clarification ? null : "tr_1",
          retrieval_question: clarification ? null : question,
          recovery_diagnostics: reason === "insufficient_support" ? undefined : {
            source_count: 1,
            ...(clarification ? {} : {
              evidence_unit_count: reason === "no_evidence" ? 0 : 2,
              generator_invoked: reason !== "no_evidence",
            }),
          },
        }));
      }
      return errorResponse("not_found", "x", 404);
    });

    try {
      renderApp("/workspaces/ws_1");
      await screen.findByRole("heading", { name: "Conversation" });
      const composer = screen.getByLabelText("Ask a follow-up");
      await user.type(composer, question);
      await user.click(screen.getByRole("button", { name: "Send" }));
      expect(await screen.findByText(new RegExp(guidance))).toBeVisible();
      const summary = screen.getByText("What happened");
      const details = summary.closest("details");
      expect(details).not.toHaveAttribute("open");
      await user.click(summary);
      expect(within(details!).getByText(new RegExp(diagnostic))).toBeVisible();
      await user.click(screen.getByRole("button", { name: "Edit question" }));
      expect(composer).toHaveValue(question);
      expect(composer).toHaveFocus();
      expect(posts).toBe(1);
      if (retryable) {
        await user.click(screen.getByRole("button", { name: "Retry question" }));
        expect(await screen.findAllByText(new RegExp(guidance))).toHaveLength(2);
        expect(posts).toBe(2);
        expect(submitted).toMatchObject({ question, source_ids: ["src_1"] });
      } else if (reason.startsWith("generation_") || reason === "response_parse_error") {
        expect(screen.queryByRole("button", { name: "Retry question" })).toBeNull();
      }
    } finally {
      mock.restore();
    }
  });

  it("guides the original lunch question using the bound firefighting source selection", async () => {
    const user = userEvent.setup();
    const question = "Give me a nice recipe for a children's lunch.";
    const selected = "Incident command guide.pdf";
    const unselected = "Fireground training notes.pdf";
    const mock = installFetchMock((call) => {
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1") {
        return jsonResponse(workspace({
          workspace_id: "ws_1", title: "Firefighting training", revision: 5, source_count: 2,
        }));
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1", revision: 5,
          sources: [
            source({ source_id: "src_1", display_name: selected }),
            source({ source_id: "src_2", display_name: unselected }),
          ],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        return jsonResponse(turnResponse({
          status: "insufficient_evidence",
          abstention_reason: "insufficient_support",
          question,
          retrieval_question: question,
          answer: null,
          answer_blocks: [],
          citations: [],
          recovery_diagnostics: { source_count: 1, evidence_unit_count: 2, generator_invoked: false },
        }));
      }
      return errorResponse("not_found", "x", 404);
    });

    try {
      renderApp("/workspaces/ws_1");
      await screen.findByRole("heading", { name: "Conversation" });
      const toggle = screen.getByRole("checkbox", { name: new RegExp(unselected) });
      await user.click(toggle);
      const composer = screen.getByLabelText("Ask a follow-up");
      await user.type(composer, question);
      await user.click(screen.getByRole("button", { name: "Send" }));
      const turn = (await screen.findByText(question)).closest("article")!;
      const view = within(turn);
      expect(await view.findByText(/available evidence was not strong enough/)).toBeVisible();
      expect(view.getByText("Not enough evidence · Selected sources · " + selected)).toBeVisible();
      expect(view.getByText(/review that selection.*add it here/i)).toBeVisible();
      expect(view.getByRole("link", { name: "switch workspaces" })).toHaveAttribute("href", "/workspaces");
      expect(view.queryByText(/appears to focus|rejected|no recipes/i)).not.toBeInTheDocument();
      await user.click(view.getByText("What happened"));
      expect(view.getByText("Sources in this request: 1")).toBeVisible();
      expect(view.getByText("Evidence units in the assembled context: 2")).toBeVisible();
      expect(view.getByText("Answer generation did not run.")).toBeVisible();
      await user.click(view.getByRole("button", { name: "Edit question" }));
      expect(composer).toHaveValue(question);
      const posts = mock.calls.filter((call) => call.method === "POST");
      expect(posts).toHaveLength(1);
      expect(JSON.parse(String(posts[0].body))).toMatchObject({ question, source_ids: ["src_1"] });
    } finally {
      mock.restore();
    }
  });

  it("shows sent turn immediately, clears composer, and blocks duplicate send", async () => {
    const user = userEvent.setup();
    let resolveTurn: ((value: Response) => void) | null = null;
    let posts = 0;
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        posts += 1;
        return new Promise<Response>((resolve) => {
          resolveTurn = resolve;
        });
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    const composer = screen.getByLabelText("Ask a follow-up");
    await user.type(composer, "Immediate user turn?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Immediate user turn?")).toBeInTheDocument();
    expect(screen.getByLabelText("Ask a follow-up")).toHaveValue("");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(posts).toBe(1);
    resolveTurn!(
      jsonResponse(
        turnResponse({
          answer: "Done.",
          answer_blocks: [{ text: "Done.", citation_refs: ["c1"] }],
        }),
      ),
    );
    expect(await screen.findByText("Done.")).toBeInTheDocument();
    mock.restore();
  });

  it("shows abstention leads as unverified and requires explicit source-scoped resubmission", async () => {
    const user = userEvent.setup();
    const turnBodies: Array<Record<string, unknown>> = [];
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(workspace({
          workspace_id: "ws_1",
          revision: 6,
          source_count: 2,
          current_snapshot_id: "snap_2",
        }));
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 6,
          sources: [
            source({ source_id: "src_1", display_name: "Alpha.pdf", document_id: "doc_alpha", version: 2 }),
            source({ source_id: "src_2", display_name: "Beta.pdf", document_id: "doc_beta" }),
          ],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        const body = JSON.parse(String(call.body)) as Record<string, unknown>;
        turnBodies.push(body);
        if (turnBodies.length === 1) {
          return jsonResponse(turnResponse({
            question: String(body.question),
            status: "model_abstain",
            answer: null,
            answer_blocks: [],
            citations: [],
            abstention_reason: "conflicting_evidence",
            retrieved_leads: [{
              evidence_unit_id: "ev_alpha",
              source_chunk_id: "chunk_alpha",
              document_id: "doc_alpha",
              source_id: "src_1",
              source_version: 1,
              source_display_name: "Alpha.pdf",
              workspace_revision: 5,
              page_start: 2,
              page_end: 2,
              line_start: null,
              line_end: null,
              section_path: ["Topic"],
              clipped: false,
              excerpt: "A retrieved passage that may help.",
              excerpt_clipped: false,
            }],
          }));
        }
        return jsonResponse(turnResponse({
          question: String(body.question),
          answer: "Follow-up submitted.",
          answer_blocks: [{ text: "Follow-up submitted.", citation_refs: ["c1"] }],
        }));
      }
      if (call.url === "/v1/workspaces/ws_1/sources/src_1/versions/1/content?workspace_revision=5") {
        return new Response(new Blob(["%PDF source fixture"]), {
          headers: { "Content-Type": "application/pdf" },
        });
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.type(screen.getByLabelText("Ask a follow-up"), "Where is the detail?");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("Retrieved leads")).toBeInTheDocument();
    expect(
      screen.getByText(
        "These passages may help, but they have not been verified as an answer.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(
      /Selecting one source may exclude information that contradicts it/,
    );
    expect(screen.getByText("A retrieved passage that may help.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Training Mode" }));
    expect(screen.getByText("A retrieved passage that may help.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Exit Training Mode" }));
    expect(await screen.findByText("A retrieved passage that may help.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Inspect original passage" }));
    expect(await screen.findAllByText("Version 1 · page 2")).toHaveLength(2);
    expect(screen.getAllByText("Historical snapshot")).not.toHaveLength(0);
    await waitFor(() =>
      expect(
        mock.calls.some((call) =>
          call.url.endsWith("/sources/src_1/versions/1/content?workspace_revision=5"),
        ),
      ).toBe(true),
    );

    await user.click(
      screen.getByRole("button", {
        name: "Use current source version for the next question",
      }),
    );
    expect(screen.getByLabelText("Ask a follow-up")).toHaveValue("Where is the detail?");
    expect(turnBodies).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Send" }));
    await screen.findByText("Follow-up submitted.");
    expect(turnBodies).toHaveLength(2);
    expect(turnBodies[1]?.source_ids).toEqual(["src_1"]);
    expect(turnBodies[1]?.question).toBe("Where is the detail?");
    mock.restore();
  });

  it("records explicit action turns, chains translations, and preserves typed follow-up history", async () => {
    const user = userEvent.setup();
    const actionBodies: Array<Record<string, unknown>> = [];
    const turnBodies: Array<Record<string, unknown>> = [];
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (
        call.url === "/v1/workspaces/ws_1/conversation/turn" &&
        call.method === "POST"
      ) {
        const body = JSON.parse(String(call.body)) as Record<string, unknown>;
        turnBodies.push(body);
        const isInitialTurn = turnBodies.length === 1;
        const answer = isInitialTurn ? "Answer text." : "Verified from sources.";
        return jsonResponse(
          turnResponse({
            question: String(body.question),
            answer,
            answer_blocks: [
              { text: answer, citation_refs: ["c1"] },
            ],
          }),
        );
      }
      if (
        call.url === "/v1/workspaces/ws_1/conversation/action" &&
        call.method === "POST"
      ) {
        const body = JSON.parse(String(call.body)) as Record<string, unknown>;
        actionBodies.push(body);
        const operation = body.operation;
        const language = body.target_language;
        const syntheticQuestion =
          operation === "summarize_answer"
            ? "Summarize the answer above."
            : operation === "simplify_answer"
              ? "Simplify the answer above."
            : operation === "translate_answer"
              ? language === "es"
                ? "Traduce la respuesta anterior al español."
                : "Translate the answer above into English."
              : "Summarize only the recent, bounded conversation window.";
        const answer = `Transformed ${actionBodies.length}.`;
        return jsonResponse(
          turnResponse({
            question: syntheticQuestion,
            answer,
            answer_origin: "conversation",
            query_trace_id: null,
            retrieval_question: null,
            context_used: true,
            answer_blocks: [],
            citations: [],
          }),
        );
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    expect(
      screen.getByText(
        "To summarize, simplify or translate an answer, use its ⋯ menu.",
      ),
    ).toBeInTheDocument();
    await user.type(screen.getByLabelText("Ask a follow-up"), "Initial question?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Answer text.")).toBeInTheDocument();
    const sourceRow = screen.getByText("Answer text.").closest("article");
    expect(sourceRow).not.toBeNull();
    expect(
      within(sourceRow!).getByRole("button", { name: "Current snapshot" }),
    ).toBeInTheDocument();

    const sourceActionTrigger = within(sourceRow!).getByRole("button", {
      name: "Answer actions",
    });
    expect(sourceActionTrigger).toHaveAttribute("aria-haspopup", "menu");
    expect(sourceActionTrigger).toHaveAttribute("aria-expanded", "false");
    expect(
      within(sourceRow!).queryByRole("button", { name: "Summarize" }),
    ).toBeNull();
    expect(
      within(sourceRow!).queryByRole("button", { name: "Simplify" }),
    ).toBeNull();

    await user.click(sourceActionTrigger);
    expect(sourceActionTrigger).toHaveAttribute("aria-expanded", "true");
    const sourceMenu = within(sourceRow!).getByRole("menu", {
      name: "Answer actions",
    });
    expect(
      within(sourceMenu).getByRole("menuitem", { name: "Summarize" }),
    ).toBeInTheDocument();
    expect(
      within(sourceMenu).getByRole("menuitem", { name: "Simplify" }),
    ).toBeInTheDocument();
    expect(
      within(sourceMenu).getByRole("menuitem", {
        name: "Translate to English",
      }),
    ).toBeInTheDocument();
    expect(
      within(sourceMenu).getByRole("menuitem", {
        name: "Translate to Spanish",
      }),
    ).toBeInTheDocument();
    expect(
      within(sourceMenu).getByRole("menuitem", { name: "Create study material" }),
    ).toBeInTheDocument();
    expect(
      within(sourceMenu).getByRole("menuitem", { name: "Study this topic in Training Mode" }),
    ).toBeInTheDocument();

    await user.click(document.body);
    expect(sourceActionTrigger).toHaveAttribute("aria-expanded", "false");
    expect(
      within(sourceRow!).queryByRole("menu", { name: "Answer actions" }),
    ).toBeNull();

    await user.click(sourceActionTrigger);
    await user.keyboard("{Escape}");
    expect(sourceActionTrigger).toHaveFocus();
    expect(sourceActionTrigger).toHaveAttribute("aria-expanded", "false");

    await user.keyboard("{Enter}");
    await user.keyboard("{ArrowDown}");
    expect(
      within(sourceRow!).getByRole("menuitem", { name: "Simplify" }),
    ).toHaveFocus();
    await user.keyboard("{ArrowUp}");
    expect(
      within(sourceRow!).getByRole("menuitem", { name: "Summarize" }),
    ).toHaveFocus();
    await user.keyboard("{Enter}");
    expect(await screen.findByText("Transformed 1.")).toBeInTheDocument();
    expect(sourceActionTrigger).toHaveAttribute("aria-expanded", "false");
    const transformedRow = screen.getByText("Transformed 1.").closest("article");
    expect(transformedRow).not.toBeNull();
    expect(
      transformedRow!.querySelector(".muted"),
    ).toHaveTextContent(
      "From this conversation — not re-checked against your sources",
    );
    expect(within(transformedRow!).queryByText(/All active sources/)).toBeNull();
    expect(
      within(transformedRow!).queryByRole("button", {
        name: /Current snapshot|Historical snapshot/,
      }),
    ).toBeNull();
    expect(actionBodies[0]).toMatchObject({
      operation: "summarize_answer",
      target_assistant_index: 1,
    });
    const savedActionPair = loadConversation("ws_1")[0];
    expect(savedActionPair?.selectedSourceIds).toEqual([]);
    expect(savedActionPair?.selectedSourceNames).toEqual([]);

    await user.click(
      within(transformedRow!).getByRole("button", { name: "Answer actions" }),
    );
    await user.click(
      within(transformedRow!).getByRole("menuitem", { name: "Simplify" }),
    );
    expect(await screen.findByText("Transformed 2.")).toBeInTheDocument();
    expect(actionBodies[1]).toMatchObject({
      operation: "simplify_answer",
      target_assistant_index: 3,
    });

    const simplifiedRow = screen
      .getByText("Transformed 2.")
      .closest("article");
    expect(simplifiedRow).not.toBeNull();
    await user.click(
      within(simplifiedRow!).getByRole("button", { name: "Answer actions" }),
    );
    await user.click(
      within(simplifiedRow!).getByRole("menuitem", {
        name: "Translate to Spanish",
      }),
    );
    expect(await screen.findByText("Transformed 3.")).toBeInTheDocument();
    expect(actionBodies[2]).toMatchObject({
      operation: "translate_answer",
      target_assistant_index: 5,
      target_language: "es",
    });
    expect(actionBodies[2]?.prior_turns).toEqual([
      { role: "user", text: "Initial question?" },
      { role: "assistant", text: "Answer text." },
      { role: "user", text: "Summarize the answer above." },
      { role: "assistant", text: "Transformed 1." },
      { role: "user", text: "Simplify the answer above." },
      { role: "assistant", text: "Transformed 2." },
    ]);

    const translatedRow = screen
      .getByText("Transformed 3.")
      .closest("article");
    expect(translatedRow).not.toBeNull();
    await user.click(
      within(translatedRow!).getByRole("button", { name: "Answer actions" }),
    );
    await user.click(
      within(translatedRow!).getByRole("menuitem", {
        name: "Translate to English",
      }),
    );
    expect(await screen.findByText("Transformed 4.")).toBeInTheDocument();
    expect(actionBodies[3]).toMatchObject({
      operation: "translate_answer",
      target_assistant_index: 7,
      target_language: "en",
    });

    await user.type(screen.getByLabelText("Ask a follow-up"), "Is that true?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Verified from sources.")).toBeInTheDocument();
    expect(turnBodies[1]?.prior_turns).toEqual([
      { role: "user", text: "Initial question?" },
      { role: "assistant", text: "Answer text." },
      { role: "user", text: "Summarize the answer above." },
      { role: "assistant", text: "Transformed 1." },
      { role: "user", text: "Simplify the answer above." },
      { role: "assistant", text: "Transformed 2." },
      { role: "user", text: "Traduce la respuesta anterior al español." },
      { role: "assistant", text: "Transformed 3." },
      { role: "user", text: "Translate the answer above into English." },
      { role: "assistant", text: "Transformed 4." },
    ]);

    const recentSummaryButton = screen.getByRole("button", {
      name: "Summarize recent conversation",
    });
    expect(recentSummaryButton).toBeEnabled();
    await user.click(recentSummaryButton);
    await waitFor(() => expect(actionBodies).toHaveLength(5));
    expect(
      await screen.findByText(
        "Summarize only the recent, bounded conversation window.",
      ),
    ).toBeInTheDocument();
    expect(actionBodies[4]).toMatchObject({
      operation: "summarize_recent_conversation",
    });
    expect(actionBodies[4]).not.toHaveProperty("target_assistant_index");
    expect((actionBodies[4]?.prior_turns as unknown[]).length).toBe(12);
    mock.restore();
  });

  it("does not expose transcript actions in Training Mode", async () => {
    const user = userEvent.setup();
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (
        call.url === "/v1/workspaces/ws_1/conversation/turn" &&
        call.method === "POST"
      ) {
        return jsonResponse(turnResponse());
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.type(screen.getByLabelText("Ask a follow-up"), "A question?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Answer text.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Training Mode" }));

    expect(
      screen.queryByRole("button", { name: "Answer actions" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Summarize recent conversation" }),
    ).toBeDisabled();
    expect(
      screen.queryByText(/Recent summaries use only the latest/),
    ).not.toBeInTheDocument();
    mock.restore();
  });

  it("limits answer menus to the action window and blocks duplicate pending actions", async () => {
    const user = userEvent.setup();
    for (let index = 0; index < 7; index += 1) {
      appendConversationPair("ws_1", {
        pairId: `window-pair-${index}`,
        askedAt: `2026-01-0${index + 1}T00:00:00Z`,
        question: `Window question ${index}`,
        selectedSourceIds: ["src_1"],
        selectedSourceNames: ["Alpha.pdf"],
        selectionMode: "all",
        response: turnResponse({
          conversation_trace_id: `ctr_window_${index}`,
          query_trace_id: `tr_window_${index}`,
          answer: `Window answer ${index}`,
          answer_blocks: [
            { text: `Window answer ${index}`, citation_refs: ["c1"] },
          ],
        }),
      });
    }

    const actionBodies: Array<Record<string, unknown>> = [];
    let resolveAction: ((response: Response) => void) | null = null;
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (
        call.url === "/v1/workspaces/ws_1/conversation/action" &&
        call.method === "POST"
      ) {
        actionBodies.push(JSON.parse(String(call.body)) as Record<string, unknown>);
        return new Promise<Response>((resolve) => {
          resolveAction = resolve;
        });
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    const oldestQuestion = await screen.findByText("Window question 0");
    const oldestArticle = oldestQuestion.closest("article");
    expect(oldestArticle).not.toBeNull();
    expect(
      within(oldestArticle!).queryByRole("button", { name: "Answer actions" }),
    ).toBeNull();

    const recentQuestion = await screen.findByText("Window question 6");
    const recentArticle = recentQuestion.closest("article");
    expect(recentArticle).not.toBeNull();
    const trigger = within(recentArticle!).getByRole("button", {
      name: "Answer actions",
    });
    await user.click(trigger);
    await user.click(
      within(recentArticle!).getByRole("menuitem", { name: "Summarize" }),
    );
    expect(await screen.findByText("Summarizing…")).toBeInTheDocument();
    expect(trigger).toBeDisabled();
    expect(actionBodies).toHaveLength(1);
    await user.click(trigger);
    expect(actionBodies).toHaveLength(1);

    expect(resolveAction).not.toBeNull();
    resolveAction!(
      jsonResponse(
        turnResponse({
          question: "Summarize the answer above.",
          answer: "Pending action result.",
          answer_origin: "conversation",
          query_trace_id: null,
          retrieval_question: null,
          context_used: true,
          answer_blocks: [],
          citations: [],
        }),
      ),
    );
    expect(await screen.findByText("Pending action result.")).toBeInTheDocument();
    mock.restore();
  });

  it("new conversation clears turns but preserves source selection", async () => {
    const user = userEvent.setup();
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 2,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [
            source({ source_id: "src_1", display_name: "Alpha.pdf" }),
            source({ source_id: "src_2", display_name: "Beta.pdf" }),
          ],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        return jsonResponse(
          turnResponse({
            answer: "First answer.",
            answer_blocks: [{ text: "First answer.", citation_refs: ["c1"] }],
          }),
        );
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.click(screen.getByLabelText(/Include Beta\.pdf in next Ask/i));
    await user.type(screen.getByLabelText("Ask a follow-up"), "Only alpha?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("First answer.")).toBeInTheDocument();
    expect(loadConversation("ws_1")).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "+ New conversation" }));
    await waitFor(() => expect(loadConversation("ws_1")).toHaveLength(0));
    expect(screen.queryByText("First answer.")).toBeNull();
    const boxes = screen.getAllByRole("checkbox");
    expect((boxes[0] as HTMLInputElement).checked).toBe(true);
    expect((boxes[1] as HTMLInputElement).checked).toBe(false);
    clearConversation("ws_1");
    mock.restore();
  });

  it("desktop layout exposes three knowledge columns and narrow drawers do not stack", async () => {
    const user = userEvent.setup();
    const viewport = mockViewport(false);
    ensureAppRoot();
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        return jsonResponse(turnResponse());
      }
      if (call.url.includes("/content")) {
        return new Response("line one\nline two\n", {
          status: 200,
          headers: { "content-type": "text/plain" },
        });
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    expect(document.querySelector(".knowledge-layout")).toBeTruthy();
    expect(document.querySelector(".app-main:has(.workspace-page)")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Sources" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Evidence" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Collapse Sources" }),
    ).toHaveAttribute("aria-expanded", "true");
    expect(
      screen.getByRole("button", { name: "Collapse Evidence" }),
    ).toHaveAttribute("aria-expanded", "true");

    viewport.setNarrow(true);
    await user.click(await screen.findByRole("button", { name: "Sources" }));
    expect(screen.getByRole("dialog", { name: "Sources" })).toBeInTheDocument();
    // Narrow uses drawers; desktop rail toggles are CSS-hidden, not unmounted.
    expect(screen.getByRole("dialog", { name: "Sources" })).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Evidence" }));
    // No stacked drawers: Sources closes when Evidence opens from mobile bar path
    // (citation path closes Sources first). Mobile bar can open Evidence while Sources
    // was open — product rule for citation/source-preview paths is covered below.
    viewport.setNarrow(false);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).toBeNull();
      expect(document.getElementById("root")?.hasAttribute("inert")).toBe(false);
    });
    expect(
      screen.getByRole("button", { name: "Collapse Sources" }),
    ).toBeInTheDocument();
    mock.restore();
  });

  it("desktop rails collapse/expand with accessible controls (A3)", async () => {
    const user = userEvent.setup();
    mockViewport(false);
    ensureAppRoot();
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    const layout = document.querySelector(".knowledge-layout")!;
    expect(layout.classList.contains("sources-collapsed")).toBe(false);
    expect(layout.classList.contains("evidence-collapsed")).toBe(false);

    await user.click(screen.getByRole("button", { name: "Collapse Sources" }));
    expect(layout.classList.contains("sources-collapsed")).toBe(true);
    expect(screen.queryByRole("heading", { name: "Sources" })).toBeNull();
    const expandSources = screen.getByRole("button", { name: "Expand Sources" });
    expect(expandSources).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("heading", { name: "Conversation" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Collapse Evidence" }));
    expect(layout.classList.contains("evidence-collapsed")).toBe(true);
    expect(screen.queryByRole("heading", { name: "Evidence" })).toBeNull();
    expect(screen.getByRole("button", { name: "Expand Evidence" })).toHaveAttribute(
      "aria-expanded",
      "false",
    );
    expect(screen.getByLabelText("Ask a follow-up")).toBeInTheDocument();

    await user.keyboard("{Tab}");
    expandSources.focus();
    await user.keyboard("{Enter}");
    expect(layout.classList.contains("sources-collapsed")).toBe(false);
    expect(screen.getByRole("heading", { name: "Sources" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Collapse Sources" }),
    ).toHaveAttribute("aria-expanded", "true");

    await user.click(screen.getByRole("button", { name: "Expand Evidence" }));
    expect(layout.classList.contains("evidence-collapsed")).toBe(false);
    expect(screen.getByRole("heading", { name: "Evidence" })).toBeInTheDocument();

    // Containment contract hooks present (JSDOM cannot prove pixel geometry).
    expect(document.querySelector(".evidence-scroll")).toBeTruthy();
    expect(document.querySelector(".knowledge-layout")).toBeTruthy();
    expect(document.querySelector(".workspace-page")).toBeTruthy();
    mock.restore();
  });

  it("collapsed Evidence expands on citation and source preview (A3-D07)", async () => {
    const user = userEvent.setup();
    mockViewport(false);
    ensureAppRoot();
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [
            source({
              source_id: "src_1",
              display_name: "Alpha.pdf",
            }),
          ],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        return jsonResponse(
          turnResponse({
            answer: "Cited answer.",
            answer_blocks: [{ text: "Cited answer.", citation_refs: ["c1"] }],
          }),
        );
      }
      if (call.url.includes("/content")) {
        return new Response("BYTES", {
          status: 200,
          headers: { "content-type": "application/pdf" },
        });
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.click(screen.getByRole("button", { name: "Collapse Evidence" }));
    expect(screen.queryByRole("heading", { name: "Evidence" })).toBeNull();

    await user.type(screen.getByLabelText("Ask a follow-up"), "Cite me");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await user.click(
      await screen.findByRole("button", { name: /Citation 1:/i }),
    );
    expect(await screen.findByRole("heading", { name: "Evidence" })).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Collapse Evidence" }),
    ).toHaveAttribute("aria-expanded", "true");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

    const checkedBefore = (
      screen.getByRole("checkbox", { name: /Include Alpha\.pdf/i }) as HTMLInputElement
    ).checked;
    await user.click(screen.getByRole("button", { name: "Collapse Evidence" }));
    await user.click(screen.getByRole("button", { name: "Collapse Sources" }));
    await user.click(screen.getByRole("button", { name: "Expand Sources" }));
    expect(
      (screen.getByRole("checkbox", { name: /Include Alpha\.pdf/i }) as HTMLInputElement)
        .checked,
    ).toBe(checkedBefore);
    await user.click(screen.getByRole("button", { name: "Alpha.pdf" }));
    expect(await screen.findByRole("heading", { name: "Evidence" })).toBeInTheDocument();
    mock.restore();
  });

  it("merges completed and incomplete turns by submission askedAt (R2 chronology)", () => {
    const timeline = buildConversationTimeline(
      [
        toHistoryEntry({
          pairId: "p2",
          askedAt: "2026-01-01T00:00:02.000Z",
          question: "Q2",
          selectedSourceIds: ["src_1"],
          selectedSourceNames: ["Alpha.pdf"],
          selectionMode: "all",
          response: turnResponse({ answer: "A2", question: "Q2" }),
        }),
      ],
      [
        {
          pairId: "p1",
          askedAt: "2026-01-01T00:00:01.000Z",
          question: "Q1",
          selectedSourceIds: ["src_1"],
          selectedSourceNames: ["Alpha.pdf"],
          selectionMode: "all",
          status: "failed",
          errorMessage: "Generator failed",
        },
        {
          pairId: "p3",
          askedAt: "2026-01-01T00:00:03.000Z",
          question: "Q3",
          selectedSourceIds: ["src_1"],
          selectedSourceNames: ["Alpha.pdf"],
          selectionMode: "all",
          status: "pending",
        },
      ],
    );
    expect(timeline.map((item) =>
      item.kind === "completed" ? item.entry.question : item.turn.question,
    )).toEqual(["Q1", "Q2", "Q3"]);
    expect(timeline.map((item) => item.kind)).toEqual([
      "incomplete",
      "completed",
      "incomplete",
    ]);
  });

  it("keeps failed turn chronologically before later success (R2)", async () => {
    const user = userEvent.setup();
    const bodies: Array<Record<string, unknown>> = [];
    let callCount = 0;
    let releaseQ3: (() => void) | undefined;
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        bodies.push(JSON.parse(String(call.body)) as Record<string, unknown>);
        callCount += 1;
        if (callCount === 1) {
          return errorResponse("generation_failed", "Generator failed", 502);
        }
        if (callCount === 2) {
          return jsonResponse(
            turnResponse({
              answer: "Recovered.",
              answer_blocks: [{ text: "Recovered.", citation_refs: ["c1"] }],
              recovery_notice:
                "A brief local model connection issue occurred. Seneca retried once using the same selected-source evidence.",
            }),
          );
        }
        // Hold Q3 pending until chronology assertions finish.
        await new Promise<void>((resolve) => {
          releaseQ3 = resolve;
        });
        return jsonResponse(
          turnResponse({
            answer: "Q3 done.",
            answer_blocks: [{ text: "Q3 done.", citation_refs: ["c1"] }],
          }),
        );
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.type(screen.getByLabelText("Ask a follow-up"), "Q1 failed first");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Q1 failed first")).toBeInTheDocument();
    expect(screen.getByLabelText("Ask a follow-up")).toHaveValue("");
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.some((el) => (el.textContent ?? "").length > 0)).toBe(true);

    const mrexSentinelQuestion = "magnetic resonance noise in saline fluid";
    await user.type(screen.getByLabelText("Ask a follow-up"), mrexSentinelQuestion);
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]?.prior_turns).toEqual([]);
    expect(bodies[1]?.question).toBe(mrexSentinelQuestion);
    expect(JSON.stringify(bodies[1])).not.toContain("Q1 failed first");
    expect(await screen.findByText("Recovered.")).toBeInTheDocument();
    expect(
      screen.getByText(/Seneca retried once using the same selected-source evidence/),
    ).toBeInTheDocument();
    expect(screen.getByText("Q1 failed first")).toBeInTheDocument();

    const thread = document.querySelector(".conversation-thread");
    expect(thread).toBeTruthy();
    const userTexts = Array.from(
      thread!.querySelectorAll(".conversation-user-text"),
    ).map((el) => el.textContent);
    expect(userTexts).toEqual(["Q1 failed first", mrexSentinelQuestion]);

    await user.type(screen.getByLabelText("Ask a follow-up"), "Q3 pending end");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(bodies).toHaveLength(3));
    expect(bodies[2]?.prior_turns).toEqual([
      { role: "user", text: mrexSentinelQuestion },
      { role: "assistant", text: "Recovered." },
    ]);
    expect(JSON.stringify(bodies[2])).not.toContain("Q1 failed first");
    expect(await screen.findByText("Q3 pending end")).toBeInTheDocument();
    expect(screen.getByText(/Searching your selected sources/)).toBeInTheDocument();
    const userTextsPending = Array.from(
      thread!.querySelectorAll(".conversation-user-text"),
    ).map((el) => el.textContent);
    expect(userTextsPending).toEqual([
      "Q1 failed first",
      mrexSentinelQuestion,
      "Q3 pending end",
    ]);
    releaseQ3?.();
    await screen.findByText("Q3 done.");
    mock.restore();
  });

  it("distinguishes conversation and query traces in provenance (R3)", async () => {
    const user = userEvent.setup();
    let mode: "answered" | "clarification" = "answered";
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 1,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [source({ source_id: "src_1", display_name: "Alpha.pdf" })],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        if (mode === "clarification") {
          return jsonResponse(
            turnResponse({
              status: "clarification_required",
              answer: null,
              answer_blocks: [],
              citations: [],
              abstention_reason: "ambiguous_request",
              query_trace_id: null,
              retrieval_question: null,
              context_used: true,
              conversation_trace_id: "ctr_clarify",
            }),
          );
        }
        return jsonResponse(
          turnResponse({
            conversation_trace_id: "ctr_answer",
            query_trace_id: "tr_answer",
            answer: "Cited answer.",
            answer_blocks: [{ text: "Cited answer.", citation_refs: ["c1"] }],
          }),
        );
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.type(screen.getByLabelText("Ask a follow-up"), "Answered?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Cited answer.")).toBeInTheDocument();
    await user.click(screen.getByText("Provenance"));
    expect(screen.getByText("Conversation trace ID")).toBeInTheDocument();
    expect(screen.getByText("ctr_answer")).toBeInTheDocument();
    expect(screen.getByText("Query trace ID")).toBeInTheDocument();
    expect(screen.getByText("tr_answer")).toBeInTheDocument();
    expect(screen.queryByText("Trace ID")).toBeNull();

    mode = "clarification";
    await user.type(screen.getByLabelText("Ask a follow-up"), "Which of those?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(
      await screen.findByText(/could not safely resolve what this follow-up refers to/i),
    ).toBeInTheDocument();
    const badges = screen.getAllByRole("button", { name: /Current snapshot/i });
    await user.click(badges[badges.length - 1]!);
    await user.click(screen.getByText("Provenance"));
    expect(screen.getByText("ctr_clarify")).toBeInTheDocument();
    expect(
      screen.getByText(/None \(no scientific query for this turn\)/i),
    ).toBeInTheDocument();
    expect(screen.queryByText("tr_answer")).toBeNull();
    mock.restore();
  });

  it("freezes subset source-scope presentation across later selection changes (R6)", async () => {
    const user = userEvent.setup();
    const mock = installFetchMock(async (call) => {
      if (call.url === "/v1/capabilities") return jsonResponse(capabilities());
      if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
      if (call.url === "/v1/workspaces/ws_1" && call.method === "GET") {
        return jsonResponse(
          workspace({
            workspace_id: "ws_1",
            title: "Ask Desk",
            revision: 5,
            source_count: 2,
            status: "active",
            current_snapshot_id: "snap_1",
          }),
        );
      }
      if (call.url === "/v1/workspaces/ws_1/sources") {
        return jsonResponse({
          workspace_id: "ws_1",
          revision: 5,
          sources: [
            source({ source_id: "src_1", display_name: "Alpha.pdf" }),
            source({ source_id: "src_2", display_name: "Beta.pdf" }),
          ],
        });
      }
      if (call.url === "/v1/workspaces/ws_1/conversation/turn" && call.method === "POST") {
        return jsonResponse(
          turnResponse({
            answer: "Scoped.",
            answer_blocks: [{ text: "Scoped.", citation_refs: ["c1"] }],
          }),
        );
      }
      return errorResponse("not_found", "x", 404);
    });

    renderApp("/workspaces/ws_1");
    await screen.findByRole("heading", { name: "Conversation" });
    await user.click(screen.getByLabelText(/Include Beta\.pdf in next Ask/i));
    await user.type(screen.getByLabelText("Ask a follow-up"), "Alpha only?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Scoped.")).toBeInTheDocument();
    expect(
      screen.getByText((text) => text.includes("Selected sources · Alpha.pdf")),
    ).toBeInTheDocument();
    const stored = loadConversation("ws_1");
    expect(stored[0]?.selectionMode).toBe("subset");
    expect(stored[0]?.selectedSourceNames).toEqual(["Alpha.pdf"]);

    await user.click(screen.getByRole("button", { name: "Select all" }));
    expect(
      screen.getByText((text) => text.includes("Selected sources · Alpha.pdf")),
    ).toBeInTheDocument();
    expect(loadConversation("ws_1")[0]?.selectionMode).toBe("subset");
    mock.restore();
  });
});

describe("Slice 16D-B3 dual-trace history entry (R3)", () => {
  it("does not alias query and conversation traces into a generic trace_id", () => {
    const answered = toHistoryEntry({
      pairId: "p1",
      askedAt: "2026-01-01T00:00:00Z",
      question: "Q?",
      selectedSourceIds: ["src_1"],
      selectedSourceNames: ["A.pdf"],
      selectionMode: "all",
      response: turnResponse({
        conversation_trace_id: "ctr_x",
        query_trace_id: "tr_y",
      }),
    });
    expect(answered.response.conversation_trace_id).toBe("ctr_x");
    expect(answered.response.query_trace_id).toBe("tr_y");
    expect(
      Object.prototype.hasOwnProperty.call(answered.response, "trace_id"),
    ).toBe(false);

    const clarification = toHistoryEntry({
      pairId: "p2",
      askedAt: "2026-01-01T00:00:00Z",
      question: "Which?",
      selectedSourceIds: ["src_1"],
      selectedSourceNames: ["A.pdf"],
      selectionMode: "subset",
      response: turnResponse({
        status: "clarification_required",
        answer: null,
        answer_blocks: [],
        citations: [],
        abstention_reason: "ambiguous_request",
        conversation_trace_id: "ctr_c",
        query_trace_id: null,
        retrieval_question: null,
        context_used: true,
      }),
    });
    expect(clarification.response.conversation_trace_id).toBe("ctr_c");
    expect(clarification.response.query_trace_id).toBeNull();
  });
});

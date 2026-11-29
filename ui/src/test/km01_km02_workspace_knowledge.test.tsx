import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it } from "vitest";
import { errorResponse, installFetchMock, jsonResponse, source, workspace } from "./mockApi";
import { renderApp } from "./render";

it("inspects recalled knowledge, corrects it and forgets it through the workspace panel", async () => {
  const user = userEvent.setup();
  const initial = {
    id: "concept_1", category: "semantic", origin: "source_grounded",
    revision: 1, topic: "inspection", text: "Historical inspection discussion.",
    parent_id: null, relation: null, history: [],
    provenance: { snapshot_id: "snap_old", workspace_revision: 1, citations: [] },
  };
  let records = [initial];
  const knowledge = "/v1/workspaces/ws_1/knowledge";
  const mock = installFetchMock((call) => {
    if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
    if (call.url === "/v1/workspaces/ws_1") return jsonResponse(workspace({ workspace_id: "ws_1" }));
    if (call.url === "/v1/workspaces/ws_1/sources") {
      return jsonResponse({ workspace_id: "ws_1", revision: 1, sources: [source({ source_id: "src_1" })] });
    }
    if (call.url.startsWith(knowledge + "?")) return jsonResponse({ enabled: true, records, summaries: [] });
    if (call.url === knowledge + "/records/concept_1" && call.method === "PATCH") {
      const input = JSON.parse(String(call.body));
      expect(input.revision).toBe(records[0].revision);
      records = input.text === null ? [] : [{ ...initial, origin: "user_provided", revision: 2, text: input.text }];
      return new Response(null, { status: 204 });
    }
    return errorResponse("not_found", "x", 404);
  });

  try {
    renderApp("/workspaces/ws_1");
    await user.click((await screen.findAllByRole("button", { name: "Knowledge" }))[0]);
    const panel = screen.getByRole("region", { name: "Workspace knowledge" });
    const view = within(panel);
    await user.type(view.getByLabelText("Find a topic"), "inspection");
    await user.click(view.getByRole("button", { name: "Find" }));
    await user.click(await view.findByText("inspection", { selector: ".knowledge-topic-group > summary" }));
    await user.click(await view.findByText("Concept · inspection", { selector: "summary" }));
    await user.click(view.getByText("Source provenance", { selector: "summary" }));
    expect(view.getByText(/Historical publication/)).toBeVisible();
    await user.click(view.getByRole("button", { name: "Correct" }));
    await user.clear(view.getByLabelText("Correction"));
    await user.type(view.getByLabelText("Correction"), "My correction");
    await user.click(view.getByRole("button", { name: "Save" }));
    expect(await view.findByText("Learner · Revision 2")).toBeVisible();
    await user.click(view.getByRole("button", { name: "Forget" }));
    await user.click(view.getByRole("button", { name: "Confirm forget" }));
    expect(await view.findByText("No matching knowledge yet.")).toBeVisible();
    expect(mock.calls.some((call) => call.url === knowledge + "?topic=inspection")).toBe(true);
    expect(mock.calls.some((call) => call.url.endsWith("/conversation/turn"))).toBe(false);
  } finally {
    mock.restore();
  }
});

it("shows learning-history recall in chat without persisting it or using it for factual follow-ups", async () => {
  const user = userEvent.setup();
  const memoryQuestion = "What did I learn about forcible entry?";
  const remembered = "Saved discussion about inspection.";
  const submitted: { question: string; prior_turns: unknown[] }[] = [];
  const mock = installFetchMock((call) => {
    if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
    if (call.url === "/v1/workspaces/ws_1") return jsonResponse(workspace({ workspace_id: "ws_1" }));
    if (call.url === "/v1/workspaces/ws_1/sources") {
      return jsonResponse({ workspace_id: "ws_1", revision: 1, sources: [source({ source_id: "src_1" })] });
    }
    if (call.url.endsWith("/conversation/turn")) {
      const input = JSON.parse(String(call.body));
      submitted.push(input);
      if (input.question === memoryQuestion) {
        return jsonResponse({
          workspace_id: "ws_1", workspace_revision: 1, snapshot_id: "snap_1",
          product_mode_id: "knowledge_recall_v1", conversation_trace_id: "memory_fixture",
          status: "answered", answer: remembered, answer_origin: "conversation",
          memory_recall: true, query_trace_id: null, retrieval_question: null,
          context_used: false, question: memoryQuestion, abstention_reason: null,
          answer_blocks: [], citations: [],
        });
      }
      return errorResponse("generation_timeout", "Generation timed out.", 504, true);
    }
    return errorResponse("not_found", "x", 404);
  });
  try {
    renderApp("/workspaces/ws_1");
    const composer = await screen.findByLabelText("Ask a follow-up");
    await user.type(composer, memoryQuestion);
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(remembered)).toBeVisible();
    expect(screen.getByText(/From workspace learning history/)).toBeVisible();
    expect(Object.values(sessionStorage).join(" ")).not.toContain(remembered);
    await user.type(composer, "What does the current source say?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("The model did not finish in time.")).toBeVisible();
    expect(submitted[1].prior_turns).toEqual([]);
  } finally {
    mock.restore();
    sessionStorage.clear();
  }
});

it("browses older Knowledge pages and returns to the intact conversation", async () => {
  const user = userEvent.setup();
  const knowledge = "/v1/workspaces/ws_1/knowledge";
  const makeRecord = (index: number) => ({
    id: `episode_${index}`, category: "episode", origin: "user_provided",
    topic: "forcible entry", text: index === 31 ? "Older saved discussion 31." : `Discussion ${index}.`,
    revision: 1, created_at: `2026-01-${String(index).padStart(2, "0")}T00:00:00Z`,
    parent_id: null, relation: null, terms: ["forcible", "entry"], history: [], provenance: { topic_label: "Forcible entry" },
  });
  const mock = installFetchMock((call) => {
    if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
    if (call.url === "/v1/workspaces/ws_1") return jsonResponse(workspace({ workspace_id: "ws_1" }));
    if (call.url === "/v1/workspaces/ws_1/sources") {
      return jsonResponse({ workspace_id: "ws_1", revision: 1, sources: [source({ source_id: "src_1" })] });
    }
    if (call.url.startsWith(knowledge + "?")) return jsonResponse({ enabled: true, records: [makeRecord(1)], summaries: [] });
    if (call.url.startsWith(knowledge + "/library?")) {
      const url = new URL(call.url, "http://localhost");
      const offset = Number(url.searchParams.get("offset"));
      const limit = Number(url.searchParams.get("limit"));
      const records = Array.from({ length: Math.max(0, Math.min(limit, 31 - offset)) }, (_, index) => makeRecord(offset + index + 1));
      return jsonResponse({ enabled: true, records, offset, limit, total: 31, has_more: offset + records.length < 31 });
    }
    return errorResponse("not_found", "x", 404);
  });

  try {
    renderApp("/workspaces/ws_1");
    await user.click((await screen.findAllByRole("button", { name: "Knowledge" }))[0]);
    const rail = within(screen.getByRole("region", { name: "Workspace knowledge" }));
    expect(rail.getByLabelText("Knowledge topics and learning history")).toHaveAttribute("tabindex", "0");
    const composer = screen.getByLabelText("Ask a follow-up");
    await user.type(composer, "Draft to keep while browsing");
    await user.click(rail.getByRole("button", { name: "Open full library" }));
    const library = within(await screen.findByRole("dialog", { name: "Knowledge library" }));
    expect(library.getByText("31 items")).toBeVisible();
    await user.click(library.getByRole("button", { name: "Load more" }));
    expect(await library.findAllByText("Older saved discussion 31.")).toHaveLength(2);
    await user.click(library.getByRole("button", { name: "Return to conversation" }));
    expect(screen.getByLabelText("Ask a follow-up")).toHaveValue("Draft to keep while browsing");
  } finally {
    mock.restore();
  }
});

it("keeps Knowledge library correction and forgetting bound to the selected record revision", async () => {
  const user = userEvent.setup();
  const root = "/v1/workspaces/ws_1/knowledge";
  const records = Array.from({ length: 31 }, (_, index) => ({
    id: index === 0 ? "record-a" : index === 1 ? "record-b" : `record-${index}`,
    category: "episode",
    origin: "user_provided",
    topic: index === 0 ? "record A" : index === 1 ? "record B" : `record ${index}`,
    text: index === 0 ? "Record A text" : index === 1 ? "Record B text" : `Record ${index} text`,
    revision: 1,
    parent_id: null,
    relation: null,
    history: [],
    provenance: { topic_label: index === 0 ? "Record A" : index === 1 ? "Record B" : `Record ${index}` },
  }));
  const writes: { id: string; revision: number; text: string | null }[] = [];
  let currentRevision = 1;
  const mock = installFetchMock((call) => {
    if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
    if (call.url === "/v1/workspaces/ws_1") return jsonResponse(workspace({ workspace_id: "ws_1" }));
    if (call.url === "/v1/workspaces/ws_1/sources") {
      return jsonResponse({ workspace_id: "ws_1", revision: 1, sources: [] });
    }
    if (call.url.startsWith(root + "/library?")) {
      const url = new URL(call.url, "http://localhost");
      const query = url.searchParams.get("q")?.toLowerCase() ?? "";
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const limit = Number(url.searchParams.get("limit") ?? 30);
      const filtered = records.filter((record) => `${record.topic} ${record.text}`.toLowerCase().includes(query));
      const rows = filtered.slice(offset, offset + limit);
      return jsonResponse({
        enabled: true,
        records: rows,
        offset,
        limit,
        total: filtered.length,
        has_more: offset + rows.length < filtered.length,
      });
    }
    if (call.url === `${root}/records/record-a` && call.method === "PATCH") {
      const body = JSON.parse(String(call.body));
      writes.push({ id: "record-a", revision: body.revision, text: body.text });
      if (body.revision !== currentRevision) return errorResponse("workspace_conflict", "Revision changed", 409);
      return new Response(null, { status: 204 });
    }
    return errorResponse("not_found", "x", 404);
  });

  try {
    renderApp("/workspaces/ws_1");
    await user.click((await screen.findAllByRole("button", { name: "Knowledge" }))[0]);
    const rail = within(screen.getByRole("region", { name: "Workspace knowledge" }));
    await user.click(rail.getByRole("button", { name: "Open full library" }));
    const library = within(await screen.findByRole("dialog", { name: "Knowledge library" }));

    await user.click(await library.findByRole("button", { name: /Correct item/ }));
    expect(library.getByLabelText("Correct saved text")).toHaveValue("Record A text");
    await user.click(library.getByRole("button", { name: /Record B/ }));
    expect(library.queryByLabelText("Correct saved text")).not.toBeInTheDocument();
    expect(writes).toHaveLength(0);

    await user.click(library.getByRole("button", { name: /Record A/ }));
    await user.click(library.getByRole("button", { name: "Forget item" }));
    expect(library.getByRole("group", { name: "Confirm forgetting item" })).toBeVisible();
    await user.click(library.getByRole("button", { name: /Record B/ }));
    expect(library.queryByRole("group", { name: "Confirm forgetting item" })).not.toBeInTheDocument();
    expect(writes).toHaveLength(0);

    await user.click(library.getByRole("button", { name: /Record A/ }));
    await user.click(library.getByRole("button", { name: "Forget item" }));
    await user.type(library.getByLabelText("Search the library"), "Record B");
    await user.click(library.getByRole("button", { name: "Search" }));
    expect(library.queryByRole("group", { name: "Confirm forgetting item" })).not.toBeInTheDocument();
    expect(writes).toHaveLength(0);

    await user.clear(library.getByLabelText("Search the library"));
    await user.click(library.getByRole("button", { name: "Search" }));
    await user.click(library.getByRole("button", { name: /Record A/ }));
    await user.click(library.getByRole("button", { name: "Forget item" }));
    await user.click(library.getByRole("button", { name: "Load more" }));
    expect(library.queryByRole("group", { name: "Confirm forgetting item" })).not.toBeInTheDocument();
    expect(writes).toHaveLength(0);

    await user.click(library.getByRole("button", { name: "Previous" }));
    await user.click(library.getByRole("button", { name: /Record A/ }));
    await user.click(library.getByRole("button", { name: "Correct item" }));
    currentRevision = 2;
    await user.clear(library.getByLabelText("Correct saved text"));
    await user.type(library.getByLabelText("Correct saved text"), "Updated A");
    await user.click(library.getByRole("button", { name: "Save correction" }));
    await library.findByRole("alert");
    expect(writes).toEqual([{ id: "record-a", revision: 1, text: "Updated A" }]);
  } finally {
    mock.restore();
  }
});

it("carries a grounded WALLACE WAS HOT answer into Training Mode with all thirteen source concepts", async () => {
  const user = userEvent.setup();
  const knowledge = "/v1/workspaces/ws_1/knowledge";
  const factors = [
    "Water", "Area", "Life", "Location/Extent", "Apparatus/Personnel", "Construction", "Exposures",
    "Weather", "Auxiliary appliances", "Special hazards", "Height", "Occupancy", "Time",
  ];
  const definitions = factors.map((term) => ({ term, definition: "" }));
  const citation = { source_id: "src_1", source_version: 1, source_display_name: "Module 1 PDF", evidence_unit_id: "eu_page_9" };
  const inputs = [{ name: "WALLACE WAS HOT", concepts: definitions, source_record_id: "wallace-source-ref", incomplete: true }];
  const coverage = definitions.map((row, index) => ({
    ...row, original: "WALLACE WAS HOT", cue: `${index + 1}. ${row.term.slice(0, 1)}`,
    support_kind: "enumerated",
    source_record_id: "wallace-source-ref", origin: "source_grounded", citation,
  }));
  const aid = {
    title: "WALLACE WAS HOT", inputs, cue: "W · A · L · L · A · C · E · W · A · S · H · O · T",
    suggested_phrase: null, complete: false, missing: ["WALLACE WAS HOT"], coverage,
  };
  let cards: Record<string, unknown>[] = [];
  const mock = installFetchMock((call) => {
    if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
    if (call.url === "/v1/workspaces/ws_1") return jsonResponse(workspace({ workspace_id: "ws_1" }));
    if (call.url === "/v1/workspaces/ws_1/sources") {
      return jsonResponse({ workspace_id: "ws_1", revision: 1, sources: [source({ source_id: "src_1", display_name: "Module 1 PDF" })] });
    }
    if (call.url.startsWith(knowledge + "?")) return jsonResponse({ enabled: true, records: [], summaries: [] });
    if (call.url.startsWith(knowledge + "/training?")) return jsonResponse({ enabled: true, cards, topics: [], aids: [], history: [] });
    if (call.url.startsWith(knowledge + "/library?")) return jsonResponse({ enabled: true, records: [], offset: 0, limit: 100, total: 0, has_more: false });
    if (call.url.endsWith("/conversation/turn")) {
      const body = JSON.parse(String(call.body));
      expect(body.question).toBe("What does WALLACE WAS HOT stand for?");
      return jsonResponse({
        workspace_id: "ws_1", workspace_revision: 1, snapshot_id: "snap_1", product_mode_id: "grounded_v1",
        conversation_trace_id: "turn-wallace", query_trace_id: "query-wallace", status: "answered",
        abstention_reason: null, question: body.question, retrieval_question: body.question, context_used: true,
        answer: "WALLACE WAS HOT organizes the documented size-up factors.",
        memory_capture_status: "captured",
        answer_blocks: [{ text: "WALLACE WAS HOT organizes the documented size-up factors.", citation_refs: ["c1"] }],
        citations: [{ ...citation, document_id: "doc_1", source_chunk_id: "chunk_9", kind: "parent", section_path: [], page_start: 9, page_end: 10, line_start: null, line_end: null, clipped: false, citation_ref: "c1", excerpt: "WALLACE WAS HOT", excerpt_clipped: false }],
      });
    }
    if (call.url === knowledge + "/study-aids/from-sources") {
      expect(JSON.parse(String(call.body))).toEqual({ names: ["WALLACE WAS HOT"], source_ids: ["src_1"] });
      return jsonResponse({ inputs, verified_definitions: definitions.map((row) => ({
        original: "WALLACE WAS HOT", ...row, support_kind: "enumerated", citation,
      })) });
    }
    if (call.url === knowledge + "/study-aids/preview") {
      const body = JSON.parse(String(call.body));
      expect(body.inputs[0].concepts).toHaveLength(13);
      expect(body.inputs[0].incomplete).toBe(true);
      return jsonResponse(aid);
    }
    if (call.url === knowledge + "/study-aids" && call.method === "POST") {
      expect(JSON.parse(String(call.body)).inputs[0].concepts).toHaveLength(13);
      return new Response(null, { status: 204 });
    }
    if (call.url === knowledge + "/training/cards" && call.method === "POST") {
      expect(JSON.parse(String(call.body)).source_ids).toEqual(["src_1"]);
      cards = [{
        id: "wallace-card", topic: "WALLACE WAS HOT", flashcard_question: "Recall the source mnemonic.",
        exercise: "Name the factor ____.", citation, snapshot_id: "snap_1", requires_revalidation: false,
      }];
      return new Response(null, { status: 204 });
    }
    if (call.url === knowledge + "/training/cards/wallace-card/attempts") return jsonResponse({ outcome: "revealed", statement: "Source-linked practice was recorded." });
    return errorResponse("not_found", `fixture route missing: ${call.url}`, 404);
  });

  try {
    renderApp("/workspaces/ws_1");
    const composer = await screen.findByLabelText("Ask a follow-up");
    await user.type(composer, "What does WALLACE WAS HOT stand for?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    const answer = await screen.findByText("WALLACE WAS HOT organizes the documented size-up factors.");
    const article = answer.closest("article")!;
    expect(within(article).getByText("Saved to this workspace’s Knowledge.")).toBeVisible();
    await user.click(within(article).getByRole("button", { name: "Answer actions" }));
    await user.click(within(article).getByRole("menuitem", { name: "Create study material" }));

    const training = within(await screen.findByRole("region", { name: "Training memory review" }));
    const editor = within(training.getByText("Create a study aid", { selector: "summary" }).closest("details")!);
    expect(editor.getByLabelText("Mnemonic or concept set")).toHaveValue("WALLACE WAS HOT");
    await user.click(editor.getByRole("button", { name: "Check concepts in selected sources" }));
    await waitFor(() => expect(editor.getAllByLabelText("Original concept")).toHaveLength(13));
    expect(editor.getAllByLabelText("Definition")).toHaveLength(13);
    expect(await editor.findAllByText(/Module 1 PDF · Version 1 · Evidence eu_page_9/)).toHaveLength(13);
    await user.clear(editor.getAllByLabelText("Original concept")[0]);
    await user.type(editor.getAllByLabelText("Original concept")[0], "Changed Water");
    expect(editor.getAllByText(/Module 1 PDF · Version 1 · Evidence eu_page_9/)).toHaveLength(12);
    await user.click(editor.getByRole("button", { name: "Check concepts in selected sources" }));
    await waitFor(() => expect(editor.getAllByText(/Module 1 PDF · Version 1 · Evidence eu_page_9/)).toHaveLength(13));
    const incomplete = editor.getByLabelText(/This original still has concepts or definitions/);
    expect(incomplete).toBeChecked();
    await user.click(editor.getByLabelText(/I reviewed this incomplete original/));
    await user.click(editor.getByRole("button", { name: "Preview study aid" }));
    expect(await editor.findByText(/Partial study aid/)).toBeVisible();
    expect(await editor.findByText("Definitions not established for WALLACE WAS HOT.")).toBeVisible();
    expect(editor.getAllByText(/WALLACE WAS HOT/).length).toBeGreaterThan(0);
    await user.click(editor.getByRole("button", { name: "Save study aid" }));
    await waitFor(() => expect(mock.calls.some((call) => call.url === knowledge + "/study-aids" && call.method === "POST")).toBe(true));

    await user.click(training.getByRole("button", { name: "Create flashcard and recall exercise" }));
    const card = await training.findByText("WALLACE WAS HOT", { selector: "summary" });
    await user.click(card);
    await user.click(training.getByRole("button", { name: "Reveal source answer" }));
    expect(await training.findByText("Source-linked practice was recorded.")).toBeVisible();
  } finally {
    mock.restore();
  }
});

it("uses the selected sources for a mnemonic proposal and saves a structured revision", async () => {
  const user = userEvent.setup();
  const root = "/v1/workspaces/ws_1/knowledge";
  const input = {
    name: "Fixture A", concepts: [{ term: "Assess", definition: "Synthetic definition." }],
    source_record_id: "concept_ref", incomplete: true,
  };
  const aid = {
    title: "Trial aid", inputs: [input], cue: "A", suggested_phrase: "Amber",
    complete: false, missing: ["Fixture A"],
    coverage_assessment: [{
      original: "Fixture A", original_concept_coverage: "not_established",
      source_verified_concept_count: 1, explanatory_definitions_available: 1,
      enumerated_without_explanation: 0, unknown_or_unverified_concepts: ["Fire Safety Officers"],
      learner_confirmed_additions: ["Fire Safety Officers"],
    }],
    coverage: [{
      original: "Fixture A", term: "Assess", definition: "Synthetic definition.",
      cue: "1. A", origin: "source_grounded",
      citation: { source_display_name: "Alpha.txt", source_version: 2, evidence_unit_id: "eu_2" },
    }],
  };
  const saves: { method: string; body: unknown; key: string | null }[] = [];
  const previews: unknown[] = [];
  const memoryRecord = {
    id: "aid_1", category: "derived", origin: "generated", topic: "trial aid",
    text: "Cue: A", revision: 3, parent_id: null, relation: null, history: [],
    provenance: { study_aid: aid, topic_label: aid.title, snapshot_id: "snap_1", citations: [] },
  };
  const mock = installFetchMock((call) => {
    if (call.url === "/health/ready") return jsonResponse({ status: "ready" });
    if (call.url === "/v1/workspaces/ws_1") return jsonResponse(workspace({ workspace_id: "ws_1" }));
    if (call.url === "/v1/workspaces/ws_1/sources") {
      return jsonResponse({ workspace_id: "ws_1", revision: 1, sources: [source({ source_id: "src_1" })] });
    }
    if (call.url.startsWith(root + "?")) {
      return jsonResponse({ enabled: true, summaries: [], records: [memoryRecord] });
    }
    if (call.url.startsWith(root + "/library?")) {
      return jsonResponse({ enabled: true, records: [memoryRecord], offset: 0, limit: 100, total: 1, has_more: false });
    }
    if (call.url.startsWith(root + "/training?")) {
      return jsonResponse({ enabled: true, cards: [], topics: [], aids: [
        { id: "aid_1", title: "Trial aid", text: "Cue: A", revision: 3, origin: "generated", requires_revalidation: false, references: [] },
      ], history: [] });
    }
    if (call.url === root + "/study-aids/from-sources") {
      expect(JSON.parse(String(call.body))).toEqual({ names: ["Fixture A"], source_ids: ["src_1"] });
      return jsonResponse({ inputs: [input], verified_definitions: [{
        original: "Fixture A", term: "Assess", definition: "Synthetic definition.",
        citation: { source_id: "src_1", source_version: 2, source_display_name: "Alpha.txt", evidence_unit_id: "eu_2" },
      }], coverage_assessment: [{
        original: "Fixture A", original_concept_coverage: "not_established",
        source_verified_concept_count: 1, explanatory_definitions_available: 1,
        enumerated_without_explanation: 0, unknown_or_unverified_concepts: ["Fire Safety Officers"],
        learner_confirmed_additions: [],
      }] });
    }
    if (call.url === root + "/study-aids/preview") {
      previews.push(JSON.parse(String(call.body)));
      return jsonResponse(aid);
    }
    if (call.url === root + "/study-aids" && call.method === "POST") {
      saves.push({ method: call.method, body: JSON.parse(String(call.body)), key: call.headers.get("Idempotency-Key") });
      return new Response(null, { status: 204 });
    }
    if (call.url === root + "/study-aids/aid_1") {
      saves.push({ method: call.method, body: JSON.parse(String(call.body)), key: call.headers.get("Idempotency-Key") });
      return new Response(null, { status: 204 });
    }
    return errorResponse("not_found", "x", 404);
  });

  try {
    renderApp("/workspaces/ws_1");
    await user.click((await screen.findAllByRole("button", { name: "Knowledge" }))[0]);
    const view = within(screen.getByRole("region", { name: "Workspace knowledge" }));
    await user.click(await view.findByRole("button", { name: "Create study material" }));
    const training = within(await screen.findByRole("region", { name: "Training memory review" }));
    expect(training.getByText("Create a study aid", { selector: "summary" })).toBeVisible();
    expect(training.getByLabelText("Study-aid title")).toHaveValue("Workspace learning");
    await user.click(training.getByRole("button", { name: "Open full Knowledge library" }));
    const trainingLibrary = within(await screen.findByRole("dialog", { name: "Knowledge library" }));
    expect(trainingLibrary.getByRole("heading", { name: "Knowledge library" })).toBeVisible();
    await user.click(trainingLibrary.getByRole("button", { name: "Return to conversation" }));
    expect(screen.getByRole("region", { name: "Training memory review" })).toBeVisible();
    const title = training.getByLabelText("Study-aid title");
    await user.clear(title);
    await user.type(title, "Trial aid");
    await user.type(training.getByLabelText("Mnemonic or concept set"), "Fixture A");
    await user.click(training.getByRole("button", { name: "Check concepts in selected sources" }));
    expect(await training.findByText(/Concept names and any explicit definitions/)).toBeVisible();
    expect(training.getByLabelText("Original concept")).toHaveValue("Assess");
    expect(training.getByLabelText("Definition")).toHaveValue("Synthetic definition.");
    expect(await training.findByText(/not established; 1 concepts are individually source-verified/)).toBeVisible();
    await user.click(training.getByRole("button", { name: /Confirm “Fire Safety Officers” as a learner concept/ }));
    expect(training.getAllByLabelText("Original concept").map((node) => (node as HTMLInputElement).value))
      .toEqual(["Assess", "Fire Safety Officers"]);
    await user.click(training.getByLabelText(/I reviewed this incomplete original/));
    await user.click(training.getByRole("button", { name: "Preview study aid" }));
    expect(await training.findAllByText(/Alpha.txt · Version 2 · Evidence eu_2/)).toHaveLength(2);
    expect(await training.findAllByText(/Learner-confirmed additions: Fire Safety Officers/)).toHaveLength(2);
    await user.click(training.getByRole("button", { name: "Save study aid" }));
    await waitFor(() => expect(saves).toHaveLength(1));
    expect(saves[0].method).toBe("POST");
    expect(saves[0].key).toBeTruthy();
    expect(saves[0].body).toEqual(previews[0]);
    expect(previews[0]).toMatchObject({
      inputs: [{ concepts: [
        { term: "Assess", definition: "Synthetic definition." },
        { term: "Fire Safety Officers", definition: "", origin: "learner_confirmed" },
      ] }],
    });
    await user.click(screen.getByRole("button", { name: "Exit Training Mode" }));
    const knowledge = within(screen.getByRole("region", { name: "Workspace knowledge" }));
    await user.click(knowledge.getByRole("button", { name: "Open full library" }));
    const library = within(await screen.findByRole("dialog", { name: "Knowledge library" }));
    await user.click(await library.findByRole("button", { name: "Edit study aid in Training Mode" }));
    const revisedTraining = within(await screen.findByRole("region", { name: "Training memory review" }));
    const revisedTitle = revisedTraining.getByLabelText("Study-aid title");
    expect(revisedTitle).toHaveValue("Trial aid");
    await user.clear(revisedTitle);
    await user.type(revisedTitle, "Updated trial aid");
    await user.click(revisedTraining.getByLabelText(/I reviewed this incomplete original/));
    await user.click(revisedTraining.getByRole("button", { name: "Preview study aid" }));
    const revisionEditor = within(revisedTitle.closest("details")!);
    expect(await revisionEditor.findAllByText(/Alpha.txt · Version 2 · Evidence eu_2/)).toHaveLength(2);
    await user.click(revisedTraining.getByRole("button", { name: "Add another original" }));
    expect(revisedTraining.queryByRole("region", { name: "Study aid preview" })).not.toBeInTheDocument();
    await user.click(revisedTraining.getByRole("button", { name: "Remove original 2" }));
    expect(revisedTraining.queryByRole("region", { name: "Study aid preview" })).not.toBeInTheDocument();
    await user.click(revisedTraining.getByRole("button", { name: "Preview study aid" }));
    await revisionEditor.findByRole("region", { name: "Study aid preview" });
    await user.click(revisedTraining.getByRole("button", { name: "Save study aid" }));
    await waitFor(() => expect(saves).toHaveLength(2));
    expect(saves[1]).toMatchObject({ method: "PUT", body: { title: "Updated trial aid", revision: 3, inputs: [input] } });
    expect(saves[1].key).toBeTruthy();
    expect(saves[1].body).toEqual({ ...(previews[1] as object), revision: 3 });

    await user.click(revisedTraining.getByRole("button", { name: "Add another original" }));
    await user.click(revisedTraining.getByRole("button", { name: "Add another original" }));
    await user.selectOptions(revisedTraining.getByLabelText("Use a saved study aid"), "aid_1");
    await waitFor(() => expect(revisedTraining.getByRole("button", { name: "Add original" })).toBeDisabled());
    expect(revisedTraining.getByText(/saved aid contains more originals than the remaining/)).toHaveTextContent("three-original limit");
  } finally {
    mock.restore();
  }
});

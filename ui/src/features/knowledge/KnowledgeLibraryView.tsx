import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { apiRequest } from "../../api/client";
import { Button } from "../../components/Button";
import { AnswerMarkdown } from "../../components/AnswerMarkdown";
import { userFacingErrorMessage } from "../../api/errors";
import type { KnowledgeRecord } from "./KnowledgePanel";

type Page = {
  enabled: boolean;
  records: KnowledgeRecord[];
  offset: number;
  limit: number;
  total: number;
  has_more: boolean;
};

const categories = [
  ["", "All material"],
  ["episode", "Discussions"],
  ["semantic", "Concepts"],
  ["learning", "Learning notes"],
  ["derived", "Study aids and excerpts"],
] as const;

type RecordTarget = {
  workspaceId: string;
  recordId: string;
  revision: number;
};

export function KnowledgeLibraryView({
  workspaceId,
  snapshotId,
  onClose,
  onStudyTopic,
  onCreateStudyMaterial,
  onReviseStudyAid,
}: {
  workspaceId: string;
  snapshotId: string | null;
  onClose: () => void;
  onStudyTopic: (topic: string) => void;
  onCreateStudyMaterial: (topic: string) => void;
  onReviseStudyAid: (record: KnowledgeRecord) => void;
}) {
  const [queryDraft, setQueryDraft] = useState("");
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [editing, setEditing] = useState<(RecordTarget & { text: string }) | null>(null);
  const [forgetTarget, setForgetTarget] = useState<RecordTarget | null>(null);
  const queryClient = useQueryClient();
  const page = useQuery({
    queryKey: ["workspace-knowledge-library", workspaceId, query, category, offset],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ q: query, offset: String(offset), limit: "30" });
      if (category) params.set("category", category);
      return apiRequest<Page>(
        `/v1/workspaces/${encodeURIComponent(workspaceId)}/knowledge/library?${params}`,
        { signal },
      );
    },
    retry: false,
  });
  const records = page.data?.records ?? [];
  const selected = records.find((record) => record.id === selectedId) ?? records[0] ?? null;
  const change = useMutation({
    mutationFn: ({ target, text }: { target: RecordTarget; text: string | null }) =>
      apiRequest<void>(`/v1/workspaces/${encodeURIComponent(target.workspaceId)}/knowledge/records/${encodeURIComponent(target.recordId)}`, {
        method: "PATCH", json: { revision: target.revision, text },
      }),
    onSuccess: async (_data, variables) => {
      setEditing(null);
      setForgetTarget(null);
      await queryClient.invalidateQueries({
        queryKey: ["workspace-knowledge-library", variables.target.workspaceId],
      });
      await queryClient.invalidateQueries({
        queryKey: ["workspace-knowledge", variables.target.workspaceId],
      });
    },
  });

  function targetFor(record: KnowledgeRecord): RecordTarget {
    return { workspaceId, recordId: record.id, revision: record.revision };
  }

  function selectRecord(record: KnowledgeRecord) {
    setSelectedId(record.id);
    setEditing(null);
    setForgetTarget(null);
  }

  function changeCategory(value: string) {
    setCategory(value);
    setOffset(0);
    setSelectedId(null);
    setEditing(null);
    setForgetTarget(null);
  }

  function changePage(nextOffset: number) {
    setOffset(nextOffset);
    setSelectedId(null);
    setEditing(null);
    setForgetTarget(null);
  }

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    setQuery(queryDraft.trim());
    setOffset(0);
    setSelectedId(null);
    setEditing(null);
    setForgetTarget(null);
  }

  return (
    <div className="knowledge-library-overlay" role="dialog" aria-modal="true" aria-labelledby="knowledge-library-title">
      <section className="knowledge-library-view">
        <header className="knowledge-library-header">
          <div>
            <p className="eyebrow">Workspace learning</p>
            <h2 id="knowledge-library-title">Knowledge library</h2>
            <p className="muted">Browse saved discussions, concepts, notes, and study aids. Source provenance remains attached to each item.</p>
          </div>
          <Button variant="secondary" onClick={onClose}>Return to conversation</Button>
        </header>
        {page.isError ? <p role="alert" className="error-box">{userFacingErrorMessage(page.error)}</p> : null}
        {page.data && !page.data.enabled ? <p role="status">Workspace memory is paused. Resume it in the Knowledge panel to browse saved material.</p> : null}
        <div className="knowledge-library-grid">
          <nav className="knowledge-library-nav" aria-label="Knowledge filters">
            <form className="stack" onSubmit={applyFilters}>
              <label htmlFor="knowledge-library-search">Search the library</label>
              <input id="knowledge-library-search" value={queryDraft} maxLength={256}
                onChange={(event) => setQueryDraft(event.target.value)} />
              <Button type="submit" variant="secondary">Search</Button>
            </form>
            <h3>Material type</h3>
            <div className="stack">
              {categories.map(([value, label]) => (
                <Button key={value} type="button" variant="secondary" aria-pressed={category === value}
                  onClick={() => changeCategory(value)}>{label}</Button>
              ))}
            </div>
            <p className="muted" role="status">{page.data ? `${page.data.total} items` : "Loading inventory…"}</p>
          </nav>
          <section className="knowledge-library-list" aria-label="Knowledge items">
            <h3>Items</h3>
            {page.isPending ? <p role="status">Loading saved knowledge…</p> : null}
            {records.length === 0 && page.data?.enabled ? <p>No items match this search.</p> : null}
            {records.map((record) => (
              <button type="button" key={record.id} className="knowledge-library-item"
                aria-pressed={selected?.id === record.id} onClick={() => selectRecord(record)}>
                <strong>{record.provenance.topic_label ?? record.topic}</strong>
                <span>{materialLabel(record)} · {record.origin.replaceAll("_", " ")}</span>
                <span>{record.text.slice(0, 160)}{record.text.length > 160 ? "…" : ""}</span>
              </button>
            ))}
            <div className="row">
              {offset > 0 ? <Button variant="secondary" onClick={() => changePage(Math.max(0, offset - 30))}>Previous</Button> : null}
              {page.data?.has_more ? <Button variant="secondary" onClick={() => changePage(offset + 30)}>Load more</Button> : null}
            </div>
          </section>
          <section className="knowledge-library-detail" aria-label="Selected knowledge details">
            {selected ? (
              <>
                <p className="eyebrow">{materialLabel(selected)} · Revision {selected.revision}</p>
                <h3>{selected.provenance.topic_label ?? selected.topic}</h3>
                <div className="workspace-knowledge-text"><AnswerMarkdown text={selected.text} /></div>
                {selected.provenance.study_aid ? <StudyAidDetails record={selected} snapshotId={snapshotId} /> : null}
                {selected.provenance.snapshot_id ? (
                  <details>
                    <summary>Source provenance</summary>
                    <p>Workspace revision {selected.provenance.workspace_revision} · {selected.provenance.snapshot_id === snapshotId ? "Current publication" : "Historical publication"}</p>
                    <p><code>{selected.provenance.snapshot_id}</code></p>
                    <ul>{selected.provenance.citations?.map((citation, index) => (
                      <li key={index}>{citation.source_display_name || citation.source_id} · Version {citation.source_version} · evidence reference retained</li>
                    ))}</ul>
                  </details>
                ) : null}
                {selected.history.length ? (
                  <details><summary>Revision history</summary>{selected.history.map((revision) => (
                    <p key={revision.revision}>Revision {revision.revision} · {revision.origin.replaceAll("_", " ")}<br />{revision.text}</p>
                  ))}</details>
                ) : null}
                <div className="row">
                  <Button onClick={() => onStudyTopic(selected.provenance.topic_label ?? selected.topic)}>Study this topic</Button>
                  <Button variant="secondary" onClick={() => onCreateStudyMaterial(selected.provenance.topic_label ?? selected.topic)}>Create study material</Button>
                  {selected.provenance.study_aid ? <Button variant="secondary" onClick={() => onReviseStudyAid(selected)}>Edit study aid in Training Mode</Button> : null}
                  {!selected.provenance.study_aid && !selected.provenance.training_card && !selected.provenance.training_outcome ? (
                    <Button variant="secondary" disabled={!page.data?.enabled || change.isPending}
                      onClick={() => {
                        const target = targetFor(selected);
                        setSelectedId(selected.id);
                        setEditing({ ...target, text: selected.text });
                        setForgetTarget(null);
                      }}>Correct item</Button>
                  ) : null}
                  <Button variant="secondary" disabled={!page.data?.enabled || change.isPending}
                    onClick={() => {
                      setSelectedId(selected.id);
                      setForgetTarget(targetFor(selected));
                      setEditing(null);
                    }}>Forget item</Button>
                </div>
                {editing?.workspaceId === workspaceId
                  && editing.recordId === selected.id
                  && editing.revision === selected.revision ? (
                  <form className="stack" onSubmit={(event) => {
                    event.preventDefault();
                    if (editing.text.trim()) {
                      change.mutate({
                        target: {
                          workspaceId: editing.workspaceId,
                          recordId: editing.recordId,
                          revision: editing.revision,
                        },
                        text: editing.text,
                      });
                    }
                  }}>
                    <label htmlFor="knowledge-library-correction">Correct saved text</label>
                    <textarea id="knowledge-library-correction" value={editing.text} maxLength={6000}
                      onChange={(event) => setEditing({ ...editing, text: event.target.value })} />
                    <div className="row">
                      <Button type="submit" disabled={change.isPending || !editing.text.trim()}>Save correction</Button>
                      <Button type="button" variant="secondary" onClick={() => setEditing(null)}>Cancel</Button>
                    </div>
                  </form>
                ) : null}
                {forgetTarget?.workspaceId === workspaceId
                  && forgetTarget.recordId === selected.id
                  && forgetTarget.revision === selected.revision ? (
                  <div className="stack" role="group" aria-label="Confirm forgetting item">
                    <p>Forget this item and its dependent memory records?</p>
                    <div className="row">
                      <Button disabled={change.isPending} onClick={() => change.mutate({ target: forgetTarget, text: null })}>Confirm forget</Button>
                      <Button variant="secondary" disabled={change.isPending} onClick={() => setForgetTarget(null)}>Keep item</Button>
                    </div>
                  </div>
                ) : null}
                {change.isError ? <p role="alert" className="error-box">{userFacingErrorMessage(change.error)}</p> : null}
              </>
            ) : <p className="muted">Select an item to inspect its content and provenance.</p>}
          </section>
        </div>
      </section>
    </div>
  );
}

function materialLabel(record: KnowledgeRecord): string {
  if (record.provenance.study_aid) return "Study aid";
  if (record.provenance.training_card) return "Flashcard";
  if (record.provenance.training_outcome) return "Practice activity";
  return {
    episode: "Discussion",
    semantic: "Concept",
    learning: "Learning note",
    derived: "Study excerpt",
  }[record.category];
}

function StudyAidDetails({ record, snapshotId }: { record: KnowledgeRecord; snapshotId: string | null }) {
  const aid = record.provenance.study_aid;
  if (!aid) return null;
  return (
    <details open>
      <summary>Original concept coverage</summary>
      {aid.coverage_assessment?.map((assessment) => (
        <div key={assessment.original} className="study-aid-coverage-assessment">
          <strong>{assessment.original}</strong>
          <p>Original concept coverage: {assessment.original_concept_coverage === "source_verified_complete"
            ? `source enumeration verified (${assessment.source_verified_concept_count} concepts)`
            : `not established; ${assessment.source_verified_concept_count} concepts are individually source-verified`}.</p>
          <p>Explanatory definitions available: {assessment.explanatory_definitions_available}; enumerated concepts without an explanation: {assessment.enumerated_without_explanation}.</p>
          <p>Unknown or unverified concepts: {assessment.unknown_or_unverified_concepts.length
            ? assessment.unknown_or_unverified_concepts.join(", ")
            : "none reported by the source lookup"}.</p>
          <p>Learner-confirmed additions: {assessment.learner_confirmed_additions.length
            ? assessment.learner_confirmed_additions.join(", ")
            : "none"}.</p>
        </div>
      ))}
      <p>{aid.complete ? "All supplied concepts are mapped." : "Partial study aid; unsupported concepts remain listed."}</p>
      {aid.missing.length ? <p>Definitions not established: {aid.missing.join(", ")}</p> : null}
      <ul>{aid.coverage.map((item, index) => (
        <li key={index}><strong>{item.original}</strong>: {item.term} — {item.definition}
          <small> {item.origin === "source_grounded" ? `${item.citation?.source_display_name ?? "Selected source"} · Version ${item.citation?.source_version ?? "unknown"} · Evidence ${item.citation?.evidence_unit_id ?? "retained"}` : item.origin === "learner_confirmed" ? "Learner-confirmed addition" : "Learner-provided"}</small>
          {item.source_record_id ? <small> · linked record {item.source_record_id}</small> : null}
        </li>
      ))}</ul>
      {record.provenance.references?.map((reference) => (
        <p key={reference.record_id}>Source context revision {reference.revision} · {reference.provenance.snapshot_id === snapshotId ? "current publication" : "historical or learner material"}</p>
      ))}
    </details>
  );
}

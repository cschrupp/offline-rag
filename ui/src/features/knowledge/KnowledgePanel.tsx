import { AnswerMarkdown } from "../../components/AnswerMarkdown";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useRef, useState, type FormEvent } from "react";
import { apiRequest } from "../../api/client";
import { IntentHandle } from "../../api/idempotency";
import { queryKeys } from "../../api/queryKeys";
import { userFacingErrorMessage } from "../../api/errors";
import { Button } from "../../components/Button";
import { TextArea } from "../../components/Field";

import { StudyAidCoverage, type StudyAid } from "./StudyAidEditor";

type Revision = { revision: number; text: string; origin: string; corrected_at: string };
type Citation = {
  source_id: string;
  source_display_name?: string;
  source_version: number;
  document_id: string;
  source_chunk_id: string;
  evidence_unit_id: string;
};
type SourceReference = { snapshot_id?: string; workspace_revision?: number; citations?: Citation[] };
export type KnowledgeRecord = {
  id: string;
  category: "episode" | "semantic" | "learning" | "derived";
  origin: string;
  topic: string;
  text: string;
  revision: number;
  created_at: string;
  parent_id: string | null;
  relation: string | null;
  history: Revision[];
  provenance: SourceReference & {
    parent_revision?: number;
    topic_label?: string;
    study_aid?: StudyAid;
    training_card?: object;
    training_outcome?: string;
    references?: { record_id: string; revision: number; provenance: SourceReference }[];
  };
};
type Recall = {
  enabled: boolean;
  records: KnowledgeRecord[];
  summaries: {
    topic: string;
    label?: string;
    category: "derived";
    origin: "generated";
    items: { record_id: string; text: string; origin: string }[];
  }[];
};
type Change =
  | { kind: "settings"; enabled: boolean }
  | { kind: "note"; id: string; text: string; operationId: string }
  | { kind: "change"; id: string; revision: number; text: string | null };
type Editor = { kind: "note" | "correct" | "forget"; record: KnowledgeRecord };

const categoryLabel = {
  episode: "Discussion",
  semantic: "Concept",
  learning: "Learning note",
  derived: "Study excerpt",
};
const originLabel: { [origin: string]: string } = {
  user_provided: "Learner",
  source_grounded: "From a cited discussion",
  generated: "Generated",
};

export function KnowledgePanel({
  workspaceId,
  snapshotId,
  onMemoryChanged,
  onCreateStudyMaterial,
  onOpenLibrary,
  onStudyTopic,
  onReviseStudyAid,
}: {
  workspaceId: string;
  snapshotId: string | null;
  onMemoryChanged: () => void;
  onCreateStudyMaterial: (topic?: string) => void;
  onOpenLibrary: () => void;
  onStudyTopic: (topic: string) => void;
  onReviseStudyAid: (record: KnowledgeRecord) => void;
}) {
  const root = `/v1/workspaces/${encodeURIComponent(workspaceId)}/knowledge`;
  const client = useQueryClient();
  const queryKey = queryKeys.workspaceKnowledge(workspaceId);
  const [searchDraft, setSearchDraft] = useState("");
  const [topic, setTopic] = useState("");
  const [editor, setEditor] = useState<Editor | null>(null);
  const [draft, setDraft] = useState("");
  const [section, setSection] = useState<"topics" | "study-aids" | "recent">("topics");
  const noteIntent = useRef<IntentHandle | null>(null);
  const recall = useQuery({
    queryKey: [...queryKey, topic],
    queryFn: ({ signal }) => apiRequest<Recall>(`${root}?topic=${encodeURIComponent(topic)}`, { signal }),
    retry: false,
  });
  const change = useMutation({
    mutationFn: (input: Change) => {
      switch (input.kind) {
        case "settings":
          return apiRequest<void>(`${root}/settings`, {
            method: "PUT", json: { enabled: input.enabled },
          });
        case "note":
          return apiRequest<void>(`${root}/notes`, {
            method: "POST", idempotencyKey: input.operationId,
            json: { parent_id: input.id, text: input.text },
          });
        case "change":
          return apiRequest<void>(`${root}/records/${encodeURIComponent(input.id)}`, {
            method: "PATCH", json: { revision: input.revision, text: input.text },
          });
      }
    },
    onSuccess: async () => {
      onMemoryChanged();
      setEditor(null);
      setDraft("");
      await client.invalidateQueries({ queryKey });
    },
  });
  function openEditor(kind: Editor["kind"], record: KnowledgeRecord) {
    change.reset();
    noteIntent.current = kind === "note" ? new IntentHandle() : null;
    setEditor({ kind, record });
    setDraft(kind === "correct" ? record.text : "");
  }

  const groupedRecords = useMemo(() => {
    const groups = new Map<string, KnowledgeRecord[]>();
    for (const record of recall.data?.records ?? []) {
      const key = record.topic;
      groups.set(key, [...(groups.get(key) ?? []), record]);
    }
    return [...groups.entries()].sort(([left], [right]) => left.localeCompare(right));
  }, [recall.data?.records]);

  const visibleRecords = useMemo(() => {
    const records = recall.data?.records ?? [];
    if (section === "study-aids") return records.filter((record) => record.provenance.study_aid);
    if (section === "recent") return records.slice(0, 8);
    return records;
  }, [recall.data?.records, section]);
  function submitEdit(event: FormEvent) {
    event.preventDefault();
    if (!editor || change.isPending) return;
    const { kind, record } = editor;
    if (kind !== "forget" && !draft.trim()) return;
    if (kind === "note") {
      const text = draft.trim();
      const intent = noteIntent.current ?? (noteIntent.current = new IntentHandle());
      const operationId = intent.prepare(JSON.stringify([record.id, text]));
      change.mutate({ kind, id: record.id, text, operationId });
    } else {
      change.mutate({
        kind: "change", id: record.id, revision: record.revision,
        text: kind === "forget" ? null : draft,
      });
    }
  }

  return (
    <section className="workspace-knowledge" aria-label="Workspace knowledge">
      <header className="workspace-knowledge-header">
        <h2>Knowledge</h2>
        <div className="row knowledge-panel-actions">
          <Button disabled={!recall.data?.enabled} onClick={() => onCreateStudyMaterial(topic || undefined)}>
            Create study material
          </Button>
          <Button variant="secondary" onClick={onOpenLibrary}>Open full library</Button>
        </div>
      </header>
      <div className="workspace-knowledge-scroll" tabIndex={0} aria-label="Knowledge topics and learning history">
      {recall.isPending ? <p role="status">Loading workspace knowledge…</p> : null}
      {recall.isError ? (
        <>
          <p className="error-box" role="alert">Workspace knowledge could not be loaded.</p>
          <Button variant="secondary" onClick={() => void recall.refetch()}>Try again</Button>
        </>
      ) : null}
      {change.isError ? (
        <p className="error-box" role="alert">{userFacingErrorMessage(change.error)}</p>
      ) : null}
      {recall.data ? (
        <>
          <p className="muted">
            {recall.data.enabled
              ? "Seneca saves cited discussions in this workspace. This panel shows a bounded topic view; open the full library to search older material. Current answers still rely on selected sources."
              : "Enable memory to save future cited discussions locally in this workspace."}
          </p>
          <Button variant="secondary" disabled={change.isPending}
            onClick={() => change.mutate({ kind: "settings", enabled: !recall.data.enabled })}>
            {recall.data.enabled ? "Pause memory" : "Enable memory"}
          </Button>
          {recall.data.enabled ? (
            <p className="muted">Saved learning keeps continuity. Current answers still rely on selected sources.</p>
          ) : null}
          <form className="stack" onSubmit={(event) => {
            event.preventDefault();
            setTopic(searchDraft.trim());
          }}>
            <label htmlFor="workspace-knowledge-search">Find a topic</label>
            <input id="workspace-knowledge-search" value={searchDraft} maxLength={256}
              onChange={(event) => setSearchDraft(event.target.value)} />
            <Button variant="secondary" type="submit">Find</Button>
          </form>
          <div className="row knowledge-section-tabs" role="group" aria-label="Knowledge views">
            {([
              ["topics", "Topics"],
              ["study-aids", "Study aids"],
              ["recent", "Recent learning"],
            ] as const).map(([value, label]) => (
              <Button key={value} type="button" variant="secondary"
                aria-pressed={section === value} onClick={() => setSection(value)}>{label}</Button>
            ))}
          </div>
          {recall.data.records.length === 0 ? <p>No matching knowledge yet.</p> : null}
          {section === "topics" ? groupedRecords.map(([topicKey, records]) => (
            <details className="knowledge-topic-group" key={topicKey}>
              <summary>{records[0]?.provenance.topic_label ?? topicKey} <small>{records.length} items</small></summary>
              <Button type="button" variant="secondary" onClick={() => onStudyTopic(records[0]?.provenance.topic_label ?? topicKey)}>
                Study this topic in Training Mode
              </Button>
              {records.map((record) => renderRecord(record))}
            </details>
          )) : null}
          {section !== "topics" ? visibleRecords.map((record) => renderRecord(record)) : null}
          {recall.data.summaries.map((summary) => (
            <details key={summary.topic}>
              <summary>Related learning · {summary.label ?? summary.topic}</summary>
              <p className="muted">A query-time association across saved records</p>
              <ul>{summary.items.map((item) => (
                <li key={item.record_id}>
                  <a href={`#memory-${item.record_id}`}>{item.text}</a>{" "}
                  <small>{originLabel[item.origin] ?? item.origin}</small>
                </li>
              ))}</ul>
            </details>
          ))}
        </>
      ) : null}
      </div>
    </section>
  );

  function renderRecord(record: KnowledgeRecord) {
    return (
      <details id={`memory-${record.id}`} className="knowledge-record" key={record.id}>
        <summary>{record.provenance.training_card ? "Flashcard"
          : record.provenance.training_outcome ? "Practice outcome"
          : record.provenance.study_aid ? "Study aid" : categoryLabel[record.category]} · {record.provenance.topic_label ?? record.topic}</summary>
        <p className="muted">{originLabel[record.origin] ?? record.origin} · Revision {record.revision}</p>
        <div className="workspace-knowledge-text"><AnswerMarkdown text={record.text} /></div>
        {record.provenance.study_aid ? <StudyAidCoverage aid={record.provenance.study_aid} /> : null}
        {record.provenance.snapshot_id ? (
          <details><summary>Source provenance</summary>
            <p>Workspace revision {record.provenance.workspace_revision} · {record.provenance.snapshot_id === snapshotId ? "Current publication" : "Historical publication"}</p>
            <p><code>{record.provenance.snapshot_id}</code></p>
            <ul>{record.provenance.citations?.map((citation, index) => (
              <li key={index}>{citation.source_display_name || citation.source_id} · Version {citation.source_version} · {citation.evidence_unit_id}</li>
            ))}</ul>
          </details>
        ) : null}
        {record.provenance.references?.map((reference) => (
          <details key={reference.record_id}>
            <summary>Original concepts and references · revision {reference.revision}</summary>
            {reference.provenance.snapshot_id ? <p>{reference.provenance.snapshot_id === snapshotId ? "Current publication" : "Historical publication"} · {reference.provenance.snapshot_id}</p> : null}
            <ul>{reference.provenance.citations?.map((citation, index) => (
              <li key={index}>{citation.source_display_name || citation.source_id} · Version {citation.source_version}</li>
            ))}</ul>
          </details>
        ))}
        {record.parent_id ? <p>{record.relation === "note_on" ? "Note on" : record.relation === "excerpt_of" ? "Excerpt from" : "Related to"} <code>{record.parent_id}</code>
          {record.provenance.parent_revision ? ` · Revision ${record.provenance.parent_revision}` : ""}</p> : null}
        {record.history.length ? <details><summary>Revision history</summary>{record.history.map((old) => (
          <p key={old.revision} className="workspace-knowledge-text">Revision {old.revision} · {originLabel[old.origin] ?? old.origin}<br />{old.text}</p>
        ))}</details> : null}
        <div className="row">
          {record.provenance.study_aid ? (
            <Button variant="secondary" disabled={!recall.data?.enabled} onClick={() => onReviseStudyAid(record)}>Edit in Training Mode</Button>
          ) : record.category !== "learning" ? (
            <Button variant="secondary" disabled={change.isPending} onClick={() => openEditor("note", record)}>Add note</Button>
          ) : null}
          {!record.provenance.study_aid && !record.provenance.training_card && !record.provenance.training_outcome ? (
            <Button variant="secondary" disabled={change.isPending} onClick={() => openEditor("correct", record)}>Correct</Button>
          ) : null}
          <Button variant="secondary" disabled={change.isPending} onClick={() => openEditor("forget", record)}>Forget</Button>
        </div>
        {editor?.record.id === record.id ? (
          <form className="stack" onSubmit={submitEdit}>
            {editor.kind === "forget" ? <p>Remove this item, its revision history and attached dependent items?</p>
              : <TextArea id="workspace-knowledge-editor" label={editor.kind === "note" ? "Learning note" : "Correction"}
                value={draft} maxLength={6000} onChange={(event) => setDraft(event.target.value)} />}
            <div className="row">
              <Button type="submit" disabled={change.isPending || (editor.kind !== "forget" && !draft.trim())}>
                {editor.kind === "forget" ? "Confirm forget" : "Save"}
              </Button>
              <Button type="button" variant="secondary" disabled={change.isPending} onClick={() => setEditor(null)}>Cancel</Button>
            </div>
          </form>
        ) : null}
      </details>
    );
  }
}

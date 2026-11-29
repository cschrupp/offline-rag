import { useMutation } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";
import { apiRequest } from "../../api/client";
import { userFacingErrorMessage } from "../../api/errors";
import { IntentHandle } from "../../api/idempotency";
import { Button } from "../../components/Button";

type Citation = {
  source_id: string;
  source_version: number;
  source_display_name?: string;
  evidence_unit_id: string;
};
type Concept = { term: string; definition: string };
type Group = {
  name: string;
  concepts: Concept[];
  reference: string;
  incomplete: boolean;
  citations: Citation[];
};
export type StudyAid = {
  title: string;
  cue: string;
  complete: boolean;
  suggested_phrase?: string | null;
  inputs?: Input["inputs"];
  missing: string[];
  coverage: {
    original: string;
    term: string;
    definition: string;
    cue: string;
    source_record_id?: string | null;
    origin?: string;
    citation?: Citation;
  }[];
};
export type Input = {
  title: string;
  inputs: {
    name: string;
    concepts: Concept[];
    source_record_id: string | null;
    incomplete: boolean;
  }[];
};
type Proposal = {
  inputs: Input["inputs"];
  verified_definitions?: {
    original: string;
    term: string;
    definition: string;
    citation: Citation;
  }[];
};

function emptyGroup(name = ""): Group {
  return { name, concepts: [], reference: "", incomplete: false, citations: [] };
}

function toGroup(input: Input["inputs"][number]): Group {
  return {
    name: input.name,
    concepts: input.concepts.map((concept) => ({ ...concept })),
    reference: input.source_record_id ?? "",
    incomplete: input.incomplete,
    citations: [],
  };
}

function safeTitle(value: string): string {
  return value.replace(/[^\p{L}\p{N}_ '-]/gu, " ").replace(/\s+/g, " ").trim().slice(0, 120);
}

export function StudyAidCoverage({ aid }: { aid: StudyAid }) {
  return (
    <div className="stack">
      {aid.cue ? <p><strong>Original cue</strong> {aid.cue}</p> : null}
      {aid.suggested_phrase ? <p><strong>Suggested learning phrase</strong> {aid.suggested_phrase}</p> : null}
      <p>{aid.complete ? "All listed concepts are mapped." : "Partial study aid; some source concepts may still be unknown."}</p>
      {aid.missing.length ? <p>Definitions not established for {aid.missing.join(", ")}.</p> : null}
      {aid.coverage.length ? (
        <dl>{aid.coverage.map((row, index) => (
          <div key={index}>
            <dt>{row.cue} · {row.original} · {row.term}</dt>
            <dd>
              {row.definition}{" "}
              <small>{row.origin === "source_grounded"
                ? `${row.citation?.source_display_name ?? "Selected source"} · Version ${row.citation?.source_version ?? "unknown"} · Evidence ${row.citation?.evidence_unit_id ?? "reference retained"}`
                : "Learner-provided"}</small>
            </dd>
          </div>
        ))}</dl>
      ) : null}
    </div>
  );
}

export function StudyAidEditor({
  root, references, sourceIds, initialNames = [], initialTitle = "", revision,
  savedAids = [], onCancel, onSaved,
}: {
  root: string;
  references: { id: string; label: string }[];
  sourceIds: string[];
  initialNames?: string[];
  initialTitle?: string;
  revision?: { id: string; version: number; aid: StudyAid };
  savedAids?: { id: string; title: string; aid: StudyAid }[];
  onCancel: () => void;
  onSaved: () => Promise<void>;
}) {
  const [title, setTitle] = useState(revision?.aid.title ?? safeTitle(initialTitle));
  const [groups, setGroups] = useState<Group[]>(() => {
    if (revision?.aid.inputs?.length) return revision.aid.inputs.map(toGroup);
    if (initialNames.length) return initialNames.map((name) => emptyGroup(name));
    return [emptyGroup()];
  });
  const [selectedAidId, setSelectedAidId] = useState("");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<{ input: Input; aid: StudyAid } | null>(null);
  const [saved, setSaved] = useState(false);
  const intent = useRef<IntentHandle | null>(null);
  const propose = useMutation({
    mutationFn: (names: string[]) => apiRequest<Proposal>(
      `${root}/study-aids/from-sources`,
      { method: "POST", json: { names, source_ids: sourceIds } },
    ),
    onSuccess: (proposal) => {
      const citations = new Map<string, Citation[]>();
      for (const row of proposal.verified_definitions ?? []) {
        const group = citations.get(row.original) ?? [];
        if (!group.some((item) => item.evidence_unit_id === row.citation.evidence_unit_id)) {
          group.push(row.citation);
        }
        citations.set(row.original, group);
      }
      setGroups(proposal.inputs.map((input) => ({
        ...toGroup(input), citations: citations.get(input.name) ?? [],
      })));
      setPreview(null);
    },
  });
  const prepare = useMutation({
    mutationFn: (input: Input) => apiRequest<StudyAid>(`${root}/study-aids/preview`, {
      method: "POST", json: input,
    }),
    onSuccess: (aid, input) => setPreview({ aid, input }),
  });
  const save = useMutation({
    mutationFn: ({ input, operationId }: { input: Input; operationId: string }) =>
      apiRequest<void>(revision ? `${root}/study-aids/${encodeURIComponent(revision.id)}` : `${root}/study-aids`, {
        method: revision ? "PUT" : "POST", idempotencyKey: operationId,
        json: revision ? { ...input, revision: revision.version } : input,
      }),
    onSuccess: async () => {
      setPreview(null);
      setSaved(true);
      intent.current = null;
      await onSaved();
    },
  });
  const pending = prepare.isPending || save.isPending || propose.isPending;

  function updateGroup(index: number, update: Partial<Group>) {
    setGroups((previous) => previous.map((group, i) => i === index ? { ...group, ...update } : group));
    setPreview(null);
  }

  function updateConcept(groupIndex: number, conceptIndex: number, update: Partial<Concept>) {
    const group = groups[groupIndex];
    updateGroup(groupIndex, {
      concepts: group.concepts.map((concept, i) => i === conceptIndex ? { ...concept, ...update } : concept),
    });
  }

  function addSavedAid() {
    const aid = savedAids.find((item) => item.id === selectedAidId)?.aid;
    if (!aid || groups.length >= 3) return;
    const savedGroups = aid.inputs?.map(toGroup) ?? [];
    if (!savedGroups.length) {
      const byOriginal = new Map<string, Concept[]>();
      for (const row of aid.coverage) {
        const concepts = byOriginal.get(row.original) ?? [];
        concepts.push({ term: row.term, definition: row.definition });
        byOriginal.set(row.original, concepts);
      }
      for (const missing of aid.missing) {
        if (!byOriginal.has(missing)) byOriginal.set(missing, []);
      }
      for (const [name, concepts] of byOriginal) {
        savedGroups.push({ ...emptyGroup(name), concepts, incomplete: aid.missing.includes(name) });
      }
    }
    setGroups((current) => [...current, ...savedGroups].slice(0, 3));
    setTitle((current) => current || safeTitle(`${aid.title} review`));
    setPreview(null);
    setSelectedAidId("");
  }

  function previewAid(event: FormEvent) {
    event.preventDefault();
    setError("");
    setPreview(null);
    setSaved(false);
    const inputs = groups.map((group) => ({
      name: group.name.trim(),
      concepts: group.concepts.filter((concept) => concept.term.trim() && concept.definition.trim())
        .map((concept) => ({ term: concept.term.trim(), definition: concept.definition.trim() })),
      source_record_id: group.reference || null,
      incomplete: group.incomplete || group.concepts.some((concept) => Boolean(concept.term.trim()) !== Boolean(concept.definition.trim())),
    }));
    if (inputs.some((group) => !group.name)) {
      setError("Name each original mnemonic before previewing.");
      return;
    }
    if (!inputs.some((group) => group.concepts.length)) {
      setError("Find source-supported concepts or enter the original concepts before previewing.");
      return;
    }
    prepare.mutate({ title: title.trim(), inputs });
  }

  function savePreview() {
    if (!preview || pending) return;
    const handle = intent.current ?? (intent.current = new IntentHandle());
    save.mutate({ input: preview.input, operationId: handle.prepare(JSON.stringify(preview.input)) });
  }

  return (
    <details className="stack study-aid-editor" open={Boolean(initialNames.length || initialTitle || revision)}>
      <summary>{revision ? "Revise study aid" : "Create a study aid"}</summary>
      <p className="muted">Select an original mnemonic or look up its definitions in selected sources. Unknown concepts stay marked as incomplete.</p>
      {savedAids.length ? (
        <div className="row">
          <label htmlFor="study-aid-original">Use a saved study aid</label>
          <select id="study-aid-original" value={selectedAidId} onChange={(event) => setSelectedAidId(event.target.value)}>
            <option value="">Choose saved material</option>
            {savedAids.map((aid) => <option key={aid.id} value={aid.id}>{aid.title}</option>)}
          </select>
          <Button type="button" variant="secondary" disabled={!selectedAidId || pending || groups.length >= 3} onClick={addSavedAid}>
            Add original
          </Button>
        </div>
      ) : null}
      <form className="stack" onSubmit={previewAid}>
        <h3>1. Select originals and concepts</h3>
        <label htmlFor="study-aid-title">Study-aid title</label>
        <input id="study-aid-title" value={title} onChange={(event) => { setTitle(event.target.value); setPreview(null); }}
          maxLength={120} required disabled={pending} />
        {groups.map((group, index) => (
          <fieldset className="stack study-aid-original" key={index} disabled={pending}>
            <legend>Original {index + 1}</legend>
            <label htmlFor={`mnemonic-name-${index}`}>Mnemonic or concept set</label>
            <input id={`mnemonic-name-${index}`} value={group.name} maxLength={48} required
              onChange={(event) => updateGroup(index, { name: event.target.value, citations: [] })} />
            {group.concepts.map((concept, conceptIndex) => (
              <div className="study-aid-concept-row" key={conceptIndex}>
                <div className="field">
                  <label htmlFor={`concept-term-${index}-${conceptIndex}`}>Original concept</label>
                  <input id={`concept-term-${index}-${conceptIndex}`} value={concept.term} maxLength={80}
                    onChange={(event) => updateConcept(index, conceptIndex, { term: event.target.value })} />
                </div>
                <div className="field">
                  <label htmlFor={`concept-definition-${index}-${conceptIndex}`}>Definition</label>
                  <input id={`concept-definition-${index}-${conceptIndex}`} value={concept.definition} maxLength={240}
                    onChange={(event) => updateConcept(index, conceptIndex, { definition: event.target.value })} />
                </div>
                <Button type="button" variant="secondary" aria-label={`Remove concept row ${conceptIndex + 1} from ${group.name || "original"}`}
                  onClick={() => updateGroup(index, { concepts: group.concepts.filter((_, i) => i !== conceptIndex) })}>Remove</Button>
              </div>
            ))}
            <div className="row">
              <Button type="button" variant="secondary" disabled={group.concepts.length >= 13}
                onClick={() => updateGroup(index, { concepts: [...group.concepts, { term: "", definition: "" }] })}>
                Add concept
              </Button>
              <Button type="button" variant="secondary" disabled={!sourceIds.length || !group.name.trim() || pending}
                onClick={() => { setError(""); propose.mutate(groups.map((item) => item.name.trim()).filter(Boolean)); }}>
                {propose.isPending ? "Checking selected sources…" : "Find definitions in selected sources"}
              </Button>
            </div>
            {group.citations.length ? (
              <details open><summary>Verified source references ({group.citations.length})</summary>
                <ul>{group.citations.map((citation) => <li key={citation.evidence_unit_id}>
                  {citation.source_display_name ?? citation.source_id} · Version {citation.source_version} · Evidence {citation.evidence_unit_id}
                </li>)}</ul>
              </details>
            ) : null}
            {group.incomplete ? <p className="muted">Some definitions remain unknown. They are not inferred from memory.</p> : null}
            <label><input type="checkbox" checked={group.incomplete}
              onChange={(event) => updateGroup(index, { incomplete: event.target.checked })} />
              I have not established every concept in this original</label>
            <label htmlFor={`mnemonic-reference-${index}`}>Related discussion or concept</label>
            <select id={`mnemonic-reference-${index}`} value={group.reference}
              onChange={(event) => updateGroup(index, { reference: event.target.value })}>
              <option value="">No prior knowledge reference</option>
              {group.reference && !references.some((item) => item.id === group.reference)
                ? <option value={group.reference}>Existing source-linked reference</option> : null}
              {references.map((item) => <option key={item.id} value={item.id}>{item.label}</option>)}
            </select>
          </fieldset>
        ))}
        <div className="row">
          <Button type="button" variant="secondary" disabled={pending || groups.length >= 3}
            onClick={() => setGroups([...groups, emptyGroup()])}>Add another original</Button>
          {revision ? <Button type="button" variant="secondary" disabled={pending} onClick={onCancel}>Cancel revision</Button> : null}
        </div>
        <h3>2. Preview and check coverage</h3>
        <p className="muted">The cue is derived deterministically from the supplied concepts. A suggested phrase is shown only when supported by the existing source-linked workflow.</p>
        <Button type="submit" disabled={pending}>{prepare.isPending ? "Preparing preview…" : "Preview study aid"}</Button>
      </form>
      {error || prepare.isError || save.isError || propose.isError ? (
        <p role="alert" className="error-box">{error || userFacingErrorMessage(prepare.error ?? save.error ?? propose.error)}</p>
      ) : null}
      {propose.isSuccess ? <p role="status">Definitions shown above were verified against selected evidence. Check the source references and mark the original incomplete if any factors are missing.</p> : null}
      {preview ? (
        <section className="stack study-aid-preview" aria-label="Study aid preview">
          <h3>3. Review original concept coverage</h3>
          <StudyAidCoverage aid={preview.aid} />
          <p>Original mnemonic and Seneca's derived cue are kept distinct.</p>
          <Button disabled={pending || !preview.aid.coverage.length} onClick={savePreview}>
            Save study aid
          </Button>
        </section>
      ) : null}
      {saved ? <p role="status">Saved. Find it in the Knowledge library or open its available review in Training Mode.</p> : null}
    </details>
  );
}

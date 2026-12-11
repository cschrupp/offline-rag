import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import {
  getSourceSemanticProfile,
  getSourceVersionContent,
} from "../../api/client";
import { userFacingErrorMessage } from "../../api/errors";
import { queryKeys } from "../../api/queryKeys";
import type { RetrievedEvidenceLead, Source, WorkspaceCitation } from "../../api/types";
import { snapshotBadge } from "./askHistory";
import {
  buildTextLineWindow,
  isPdfContentType,
  isTextPreviewContentType,
  isUnsafePreviewContentType,
} from "./previewText";

export type PreviewTarget =
  | {
      kind: "citation";
      workspaceId: string;
      citation: WorkspaceCitation;
      workspaceRevision: number;
      querySnapshotId: string;
    }
  | {
      kind: "source";
      workspaceId: string;
      sourceId: string;
    }
  | {
      kind: "retrieved-lead";
      workspaceId: string;
      lead: RetrievedEvidenceLead;
      querySnapshotId: string;
    };

type Props = {
  target: PreviewTarget | null;
  currentSnapshotId: string | null;
  currentSources: Source[];
  currentWorkspaceRevision: number;
};

export function SourcePreview({
  target,
  currentSnapshotId,
  currentSources,
  currentWorkspaceRevision,
}: Props) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [decodedText, setDecodedText] = useState<string | null>(null);

  const liveSource =
    target?.kind === "source"
      ? (currentSources.find((source) => source.source_id === target.sourceId) ??
        null)
      : null;
  const sourcePreviewTarget = target?.kind === "source" ? target : null;

  const fetchParams =
    target == null
      ? null
      : target.kind === "citation"
        ? {
            workspaceId: target.workspaceId,
            sourceId: target.citation.source_id,
            version: target.citation.source_version,
            workspaceRevision: target.workspaceRevision,
          }
        : target.kind === "retrieved-lead"
          ? {
              workspaceId: target.workspaceId,
              sourceId: target.lead.source_id,
              version: target.lead.source_version,
              workspaceRevision: target.lead.workspace_revision,
            }
          : liveSource
          ? {
              workspaceId: target.workspaceId,
              sourceId: liveSource.source_id,
              version: liveSource.version,
              workspaceRevision: currentWorkspaceRevision,
            }
          : null;

  const contentQuery = useQuery({
    queryKey: fetchParams
      ? queryKeys.sourceVersionContent(fetchParams)
      : ["source-version-content", "idle"],
    queryFn: ({ signal }) =>
      getSourceVersionContent({
        ...fetchParams!,
        signal,
      }),
    enabled: Boolean(fetchParams),
  });

  const semanticProfileQuery = useQuery({
    queryKey:
      sourcePreviewTarget && currentSnapshotId
        ? queryKeys.sourceSemanticProfile({
            workspaceId: sourcePreviewTarget.workspaceId,
            sourceId: sourcePreviewTarget.sourceId,
            snapshotId: currentSnapshotId,
          })
        : ["source-semantic-profile", "idle"],
    queryFn: ({ signal }) =>
      getSourceSemanticProfile({
        workspaceId: sourcePreviewTarget!.workspaceId,
        sourceId: sourcePreviewTarget!.sourceId,
        signal,
      }),
    enabled: sourcePreviewTarget != null && currentSnapshotId != null,
    staleTime: 5 * 60 * 1000,
  });

  useEffect(() => {
    if (!contentQuery.data) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- revoke/replace blob URL for lazy preview
      setObjectUrl(null);
      setDecodedText(null);
      return;
    }
    const url = URL.createObjectURL(contentQuery.data.blob);
    setObjectUrl(url);

    let cancelled = false;
    const contentType = contentQuery.data.contentType;
    if (
      !isUnsafePreviewContentType(contentType) &&
      isTextPreviewContentType(contentType) &&
      !isPdfContentType(contentType)
    ) {
      void contentQuery.data.blob.text().then((text) => {
        if (!cancelled) setDecodedText(text);
      });
    } else {
      setDecodedText(null);
    }

    return () => {
      cancelled = true;
      URL.revokeObjectURL(url);
    };
  }, [contentQuery.data]);

  const lineWindow = useMemo(() => {
    if (decodedText == null || !target) return null;
    if (target.kind === "citation") {
      return buildTextLineWindow(
        decodedText,
        target.citation.line_start,
        target.citation.line_end,
      );
    }
    if (target.kind === "retrieved-lead") {
      return buildTextLineWindow(
        decodedText,
        target.lead.line_start,
        target.lead.line_end,
      );
    }
    return buildTextLineWindow(decodedText, null, null);
  }, [decodedText, target]);

  if (!target) {
    return (
      <p className="muted" style={{ margin: 0 }}>
        Ask a question or choose a source to inspect its evidence.
      </p>
    );
  }

  if (target.kind === "source" && !liveSource) {
    return (
      <p className="muted" style={{ margin: 0 }}>
        Ask a question or choose a source to inspect its evidence.
      </p>
    );
  }

  const title =
    target.kind === "citation"
      ? target.citation.source_display_name
      : target.kind === "retrieved-lead"
        ? target.lead.source_display_name
        : liveSource!.display_name;
  const version =
    target.kind === "citation"
      ? target.citation.source_version
      : target.kind === "retrieved-lead"
        ? target.lead.source_version
        : liveSource!.version;
  const pageStart =
    target.kind === "citation"
      ? target.citation.page_start
      : target.kind === "retrieved-lead"
        ? target.lead.page_start
        : null;
  const contentType = contentQuery.data?.contentType ?? "";
  const showUnsupported =
    Boolean(contentQuery.data) &&
    (isUnsafePreviewContentType(contentType) ||
      (!isPdfContentType(contentType) && !isTextPreviewContentType(contentType)));

  const historical =
    target.kind === "citation" || target.kind === "retrieved-lead"
      ? snapshotBadge(target.querySnapshotId, currentSnapshotId) === "historical"
      : false;

  return (
    <div className="stack source-preview">
      <div className="stack" style={{ gap: "0.35rem" }}>
        <h3 className="evidence-source-title">{title}</h3>
        <p className="muted" style={{ margin: 0 }}>
          Version {version}
          {pageStart != null ? ` · page ${pageStart}` : ""}
        </p>
        <span
          className={
            historical
              ? "snapshot-badge snapshot-badge-historical"
              : "snapshot-badge snapshot-badge-current"
          }
        >
          {historical ? "Historical snapshot" : "Current snapshot"}
        </span>
      </div>

      {target.kind === "source" ? (
        <section className="stack" aria-label="Semantic source catalog">
          <h4>Source catalog</h4>
          {semanticProfileQuery.isLoading ? (
            <p className="muted" role="status">Loading source catalog…</p>
          ) : null}
          {semanticProfileQuery.isError ? (
            <p className="muted" role="status">
              Catalog details are not available for this publication.
            </p>
          ) : null}
          {semanticProfileQuery.data?.profile ? (
            <SemanticProfileSummary
              fields={semanticProfileQuery.data.profile.fields}
              snapshotId={semanticProfileQuery.data.snapshot_id}
            />
          ) : semanticProfileQuery.data?.profile_status === "missing" ? (
            <p className="muted">No catalog profile is available for this source version.</p>
          ) : null}
        </section>
      ) : null}

      {contentQuery.isLoading ? (
        <p className="muted" aria-live="polite">
          Loading source preview…
        </p>
      ) : null}
      {contentQuery.isError ? (
        <p className="error-box" role="alert">
          {userFacingErrorMessage(contentQuery.error)}
        </p>
      ) : null}

      {contentQuery.data && isPdfContentType(contentType) && objectUrl ? (
        <iframe
          title={`PDF preview for ${title}`}
          className="pdf-preview-frame"
          src={
            pageStart != null && pageStart >= 1
              ? `${objectUrl}#page=${pageStart}`
              : objectUrl
          }
        />
      ) : null}

      {contentQuery.data &&
      !isUnsafePreviewContentType(contentType) &&
      isTextPreviewContentType(contentType) &&
      !isPdfContentType(contentType) &&
      lineWindow ? (
        <div className="text-preview">
          {!lineWindow.hasExactLocation ? (
            <p className="muted">No exact line location</p>
          ) : null}
          <pre className="text-preview-pre" tabIndex={0}>
            {lineWindow.lines.map((line) => (
              <div
                key={line.lineNumber}
                className={
                  line.cited
                    ? "text-preview-line text-preview-line-cited"
                    : "text-preview-line"
                }
              >
                <span className="text-preview-gutter" aria-hidden="true">
                  {line.lineNumber}
                </span>
                <span>{line.text || " "}</span>
              </div>
            ))}
          </pre>
        </div>
      ) : null}

      {showUnsupported ? (
        <p className="muted" role="status">
          Preview is not available for this source format.
        </p>
      ) : null}
    </div>
  );
}

function SemanticProfileSummary({
  fields,
  snapshotId,
}: {
  fields: Record<string, { status: string; value: unknown; note?: string | null }>;
  snapshotId: string;
}) {
  const headings = fields.headings?.value;
  const acronyms = fields.acronyms?.value;
  const contents = fields.table_of_contents?.value;
  const indexEntries = fields.back_of_book_index?.value;
  const keywords = fields.keywords?.value;
  const alternatives = fields.alternative_terminology?.value;
  const entityCandidates = fields.named_entities?.value;
  const sections = fields.sections?.value;
  const title = fields.source_title?.value;
  return (
    <div className="stack">
      <p className="muted">Bound to publication {snapshotId.slice(0, 20)}…</p>
      {typeof title === "string" ? <p><strong>Catalog title:</strong> {title}</p> : null}
      <p>
        <strong>Summary:</strong>{" "}
        {fields.executive_summary?.status === "unavailable"
          ? "Not generated for this source version."
          : "See catalog record."}
      </p>
      {Array.isArray(headings) && headings.length > 0 ? (
        <details>
          <summary>Extracted headings ({headings.length})</summary>
          <ul>
            {headings.map((item, index) => {
              if (typeof item !== "object" || item === null) return null;
              const row = item as { text?: unknown; page?: unknown };
              return typeof row.text === "string" ? (
                <li key={`${row.text}-${index}`}>
                  {row.text}{typeof row.page === "number" ? ` · page ${row.page}` : ""}
                </li>
              ) : null;
            })}
          </ul>
        </details>
      ) : null}
      {Array.isArray(contents) && contents.length > 0 ? (
        <ProfileEntryList
          title="Explicit table-of-contents entries"
          entries={contents}
        />
      ) : null}
      {Array.isArray(indexEntries) && indexEntries.length > 0 ? (
        <ProfileEntryList title="Explicit index entries" entries={indexEntries} />
      ) : null}
      {Array.isArray(sections) && sections.length > 0 ? (
        <details>
          <summary>Section hierarchy ({sections.length})</summary>
          <ul>
            {sections.map((item, index) => {
              if (typeof item !== "object" || item === null) return null;
              const row = item as { heading_path?: unknown; page_start?: unknown; page_end?: unknown };
              if (!Array.isArray(row.heading_path)) return null;
              const path = row.heading_path.filter((part): part is string => typeof part === "string");
              return path.length ? (
                <li key={`${path.join("/")}-${index}`}>
                  {path.join(" › ")}
                  {typeof row.page_start === "number"
                    ? ` · pages ${row.page_start}${typeof row.page_end === "number" && row.page_end !== row.page_start ? `–${row.page_end}` : ""}`
                    : ""}
                </li>
              ) : null;
            })}
          </ul>
        </details>
      ) : null}
      {Array.isArray(acronyms) && acronyms.length > 0 ? (
        <details>
          <summary>Source-anchored acronym candidates ({acronyms.length})</summary>
          <p className="muted">Derived from literal patterns; inspect the cited source before relying on an expansion.</p>
          <ul>
            {acronyms.map((item, index) => {
              if (typeof item !== "object" || item === null) return null;
              const row = item as { spelling?: unknown; expansion?: unknown };
              return typeof row.spelling === "string" ? (
                <li key={`${row.spelling}-${index}`}>
                  <strong>{row.spelling}</strong>
                  {typeof row.expansion === "string" ? ` — ${row.expansion}` : ""}
                </li>
              ) : null;
            })}
          </ul>
        </details>
      ) : null}
      {Array.isArray(keywords) && keywords.length > 0 ? (
        <details>
          <summary>Frequency-ranked keyword candidates ({keywords.length})</summary>
          <p className="muted">These are lexical candidates, not validated subject terms.</p>
          <p>{keywords.flatMap((item) => {
            if (typeof item !== "object" || item === null) return [];
            const term = (item as { term?: unknown }).term;
            return typeof term === "string" ? [term] : [];
          }).join(", ")}</p>
        </details>
      ) : null}
      {Array.isArray(alternatives) && alternatives.length > 0 ? (
        <details>
          <summary>Explicit alternative-term phrases ({alternatives.length})</summary>
          <p className="muted">Extracted from source wording; review the full sentence before treating these as synonyms.</p>
          <ul>
            {alternatives.map((item, index) => {
              if (typeof item !== "object" || item === null) return null;
              const row = item as { source_statement?: unknown; alternative_phrase?: unknown };
              return typeof row.source_statement === "string" && typeof row.alternative_phrase === "string" ? (
                <li key={`${row.alternative_phrase}-${index}`}>
                  <strong>{row.alternative_phrase}</strong> — {row.source_statement}
                </li>
              ) : null;
            })}
          </ul>
        </details>
      ) : null}
      {Array.isArray(entityCandidates) && entityCandidates.length > 0 ? (
        <details>
          <summary>Capitalized phrase candidates ({entityCandidates.length})</summary>
          <p className="muted">Candidate phrases only; entity types and cross-document identity are unverified.</p>
          <p>{entityCandidates.flatMap((item) => {
            if (typeof item !== "object" || item === null) return [];
            const candidate = (item as { candidate?: unknown }).candidate;
            return typeof candidate === "string" ? [candidate] : [];
          }).join(", ")}</p>
        </details>
      ) : null}
      <p className="muted">
        Catalog metadata helps locate material. Use the original source passage as evidence.
      </p>
    </div>
  );
}

function ProfileEntryList({ title, entries }: { title: string; entries: unknown[] }) {
  return (
    <details>
      <summary>{title} ({entries.length})</summary>
      <ul>
        {entries.map((item, index) => {
          if (typeof item !== "object" || item === null) return null;
          const row = item as { text?: unknown; page?: unknown };
          return typeof row.text === "string" ? (
            <li key={`${row.text}-${index}`}>
              {row.text}{typeof row.page === "number" ? ` · page ${row.page}` : ""}
            </li>
          ) : null;
        })}
      </ul>
    </details>
  );
}

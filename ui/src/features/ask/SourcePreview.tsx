import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import {
  getSourceInspection,
  getSourceSemanticProfile,
  getSourceVersionContent,
} from "../../api/client";
import { userFacingErrorMessage } from "../../api/errors";
import { queryKeys } from "../../api/queryKeys";
import type {
  RetrievedEvidenceLead,
  Source,
  SourceNativeNavigationProjection,
  SourceNativeTerminologyProjection,
  WorkspaceCitation,
} from "../../api/types";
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
  const [selectedPage, setSelectedPage] = useState<{
    targetKey: string;
    page: number;
  } | null>(null);
  const [termSearch, setTermSearch] = useState("");
  const [termPage, setTermPage] = useState(0);

  const liveSource =
    target?.kind === "source"
      ? (currentSources.find((source) => source.source_id === target.sourceId) ??
        null)
      : null;
  const sourcePreviewTarget = target?.kind === "source" ? target : null;
  const pageSelectionKey = target
    ? target.kind === "source"
      ? `source:${target.workspaceId}:${target.sourceId}`
      : target.kind === "citation"
        ? `citation:${target.workspaceId}:${target.citation.source_id}:${target.querySnapshotId}`
        : `lead:${target.workspaceId}:${target.lead.source_id}:${target.querySnapshotId}`
    : "none";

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

  const sourceInspectionQuery = useQuery({
    queryKey:
      sourcePreviewTarget && currentSnapshotId
        ? queryKeys.sourceInspection({
            workspaceId: sourcePreviewTarget.workspaceId,
            sourceId: sourcePreviewTarget.sourceId,
            snapshotId: currentSnapshotId,
            workspaceRevision: currentWorkspaceRevision,
          })
        : ["source-navigation", "idle"],
    queryFn: ({ signal }) =>
      getSourceInspection({
        workspaceId: sourcePreviewTarget!.workspaceId,
        sourceId: sourcePreviewTarget!.sourceId,
        snapshotId: currentSnapshotId!,
        signal,
      }),
    enabled:
      sourcePreviewTarget != null &&
      currentSnapshotId != null &&
      liveSource?.content_type === "application/pdf",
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
  const displayedPage =
    selectedPage?.targetKey === pageSelectionKey ? selectedPage.page : pageStart;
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

      {target.kind === "source" && liveSource?.content_type === "application/pdf" ? (
        <section className="stack" aria-label="Source structure">
          <h4>Source structure</h4>
          {sourceInspectionQuery.isLoading ? (
            <p className="muted" role="status">Reading the published document structure…</p>
          ) : null}
          {sourceInspectionQuery.isError ? (
            <p className="muted" role="status">
              Source structure is unavailable for this publication.
            </p>
          ) : null}
          {sourceInspectionQuery.data ? (
            <>
              {sourceInspectionQuery.data.inspection_companion_status ===
              "conflict" ? (
                <p className="muted" role="status">
                  Native structure has conflicting source bindings and was not
                  loaded.
                </p>
              ) : sourceInspectionQuery.data.inspection_companion_status ===
                "invalid" ||
                sourceInspectionQuery.data.terminology.native_structure_status ===
                  "invalid" ? (
                <p className="muted" role="status">
                  Supplementary native structure could not be verified. Parsed
                  text inspection remains available.
                </p>
              ) : sourceInspectionQuery.data.terminology.native_structure_status ===
                "unavailable" ? (
                <p className="muted" role="status">
                  Native table inspection is unavailable for this source.
                  Parsed abbreviation candidates are unreviewed observations.
                </p>
              ) : sourceInspectionQuery.data.inspection_companion_id ? (
                <p className="muted" role="status">
                  Verified native structure is enrolled for this retrieval
                  snapshot.
                </p>
              ) : null}
              <p className="muted" style={{ margin: 0 }}>
                {sourceInspectionQuery.data.navigation.availability === "available"
                  ? "Navigation is available. Structural coverage is reported separately."
                  : sourceInspectionQuery.data.navigation.availability === "partial"
                    ? "Partial map; unresolved entries remain visible."
                    : "No usable structural map is available."}
                {` ${sourceInspectionQuery.data.navigation.outline_observations.length} authored outline entries · `}
                {`${sourceInspectionQuery.data.navigation.represented_heading_block_ids.length}/${sourceInspectionQuery.data.navigation.expected_heading_block_count} parsed headings represented · `}
                {`hierarchy ${sourceInspectionQuery.data.navigation.hierarchy_status} · `}
                {`block coverage ${sourceInspectionQuery.data.navigation.block_coverage_status}.`}
              </p>
              {sourceInspectionQuery.data.navigation.sections.length > 0 ? (
                <details>
                  <summary>Browse sections</summary>
                  <ul className="source-navigation-list">
                    <NavigationSectionTree
                      sections={sourceInspectionQuery.data.navigation.sections}
                      onOpenPage={(page) =>
                        setSelectedPage({ targetKey: pageSelectionKey, page })
                      }
                    />
                  </ul>
                </details>
              ) : (
                <p className="muted">No outline or parsed headings were available.</p>
              )}
              {sourceInspectionQuery.data.navigation.limitations.length > 0 ? (
                <p className="muted" style={{ margin: 0 }}>
                  {sourceInspectionQuery.data.navigation.limitations.join(" ")}
                </p>
              ) : null}
              <SourceTerminologyLookup
                projection={sourceInspectionQuery.data.terminology}
                sections={sourceInspectionQuery.data.navigation.sections}
                search={termSearch}
                page={termPage}
                onSearch={(value) => {
                  setTermSearch(value);
                  setTermPage(0);
                }}
                onPageChange={setTermPage}
                onOpenPage={(page) =>
                  setSelectedPage({ targetKey: pageSelectionKey, page })
                }
              />
            </>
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
            displayedPage != null && displayedPage >= 1
              ? `${objectUrl}#page=${displayedPage}`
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

function NavigationSectionTree({
  sections,
  onOpenPage,
}: {
  sections: SourceNativeNavigationProjection["sections"];
  onOpenPage: (page: number) => void;
}) {
  const childrenByParent = new Map<string | null, SourceNativeNavigationProjection["sections"]>();
  for (const section of sections) {
    const siblings = childrenByParent.get(section.parent_section_id) ?? [];
    childrenByParent.set(section.parent_section_id, [...siblings, section]);
  }

  function renderSections(parentId: string | null): ReactNode[] {
    return (childrenByParent.get(parentId) ?? []).map((section) => {
      const children = childrenByParent.get(section.section_id) ?? [];
      return (
        <li key={section.section_id}>
          <div className="source-navigation-row">
            <span>{section.label}</span>
            {section.physical_page_number != null ? (
              <>
                <span className="muted">{` · page ${section.physical_page_number}`}</span>
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => onOpenPage(section.physical_page_number!)}
                >
                  {`Open page ${section.physical_page_number}`}
                </button>
              </>
            ) : null}
            {section.heading_binding_status !== "unique_exact" ? (
              <span className="muted">
                {` · ${section.heading_binding_status.replaceAll("_", " ")}`}
              </span>
            ) : null}
          </div>
          <div className="muted">
            {`${section.origin === "pdf_outline" ? "Authored PDF bookmark" : section.origin === "native_heading" ? "Native document heading" : "Parsed heading"} · `}
            {`parent ${section.parent_status} (${section.parent_basis}) · `}
            {`direct coverage ${section.direct_coverage_status} · `}
            {`descendant coverage ${section.descendant_coverage_status}`}
          </div>
          {children.length > 0 ? (
            <details>
              <summary>{`Subsections (${children.length})`}</summary>
              <ul>{renderSections(section.section_id)}</ul>
            </details>
          ) : null}
        </li>
      );
    });
  }

  return <>{renderSections(null)}</>;
}

function SourceTerminologyLookup({
  projection,
  sections,
  search,
  page,
  onSearch,
  onPageChange,
  onOpenPage,
}: {
  projection: SourceNativeTerminologyProjection;
  sections: SourceNativeNavigationProjection["sections"];
  search: string;
  page: number;
  onSearch: (value: string) => void;
  onPageChange: (page: number) => void;
  onOpenPage: (page: number) => void;
}) {
  const pageSize = 20;
  const normalizedSearch = normalizeSourceTerm(search);
  const sectionLabels = new Map(
    sections.map((section) => [section.section_id, section.label]),
  );
  const records = [
    ...projection.dictionary_records.map((record) => ({
      id: record.record_id,
      kind: "dictionary" as const,
      label: record.observed_identifier ?? "Unresolved identifier",
      description: record.source_description,
      pageNumber: record.physical_pages[0] ?? null,
      record,
    })),
    ...projection.abbreviation_candidates.map((record) => ({
      id: record.occurrence_id,
      kind: "abbreviation" as const,
      label: record.observed_spelling,
      description: record.candidate_expansion,
      pageNumber: record.occurrence_locator.page_number as number | null,
      record,
    })),
  ].filter((record) =>
    normalizedSearch.length === 0
      ? true
      : normalizeSourceTerm(record.label).includes(normalizedSearch),
  );
  const pageCount = Math.max(1, Math.ceil(records.length / pageSize));
  const currentPage = Math.min(page, pageCount - 1);
  const visibleRecords = records.slice(
    currentPage * pageSize,
    (currentPage + 1) * pageSize,
  );

  return (
    <section className="stack" aria-label="Source terminology">
      <h4>Source terminology</h4>
      <label className="stack source-term-search">
        <span>Search identifiers and abbreviations</span>
        <input
          type="search"
          value={search}
          onChange={(event) => onSearch(event.target.value)}
          placeholder="For example, NMR or GR"
        />
      </label>
      <p className="muted" style={{ margin: 0 }}>
        Matches exact or normalized spelling. These are parser-derived candidates;
        inspect the source before treating a definition as verified.
      </p>
      {projection.native_structure_status !== "available" ? (
        <p className="muted" role="status">
          Native table dictionaries are unavailable because this publication has
          no validated native structure sidecar. Parsed-text abbreviation candidates
          remain searchable.
        </p>
      ) : (
        <p className="muted" style={{ margin: 0 }}>
          {`${projection.native_table_count_inspected} native tables inspected · `}
          {`${projection.dictionary_candidate_count} dictionary candidates · `}
          {`${projection.dictionary_unresolved_count} unresolved rows.`}
        </p>
      )}
      {records.length === 0 ? (
        <p className="muted" role="status">
          {search.trim()
            ? "No source terminology matches that spelling."
            : "No terminology candidates were found in the available source artifacts."}
        </p>
      ) : (
        <>
          <ul className="source-terminology-list">
            {visibleRecords.map((record) => (
              <li key={record.id}>
                <strong>{record.label}</strong>
                {record.description ? <span>{` — ${record.description}`}</span> : null}
                {record.kind === "dictionary" ? (
                  <>
                    <div className="muted">
                      {`${record.record.dictionary_kind.replaceAll("_", " ")} · `}
                      {`row status ${record.record.support_state} · `}
                      {`applicability ${record.record.applicability_status}`}
                      {record.record.explicit_row_mode
                        ? ` · source mode: ${record.record.explicit_row_mode}`
                        : ""}
                    </div>
                    {record.record.section_scope_status === "inherited" ? (
                      <div className="muted">
                        {`Inherited section context: ${record.record.inherited_section_ids
                          .map((sectionId) => sectionLabels.get(sectionId) ?? "unavailable section")
                          .join(" › ")}`}
                      </div>
                    ) : record.record.section_scope_status === "ambiguous" ? (
                      <div className="muted">
                        {`Section context is ambiguous${record.record.inherited_section_ids.length
                          ? `: ${record.record.inherited_section_ids
                              .map((sectionId) => sectionLabels.get(sectionId) ?? "unavailable section")
                              .join(" · ")}`
                          : " because the source table could not be uniquely bound"}`}
                      </div>
                    ) : (
                      <div className="muted">Section context is unavailable.</div>
                    )}
                    <details>
                      <summary>Native row provenance</summary>
                      <p className="muted">
                        {`${record.record.table_ref}, row ${record.record.row_index == null ? "unknown" : record.record.row_index + 1}`}
                        {record.record.physical_pages.length
                          ? ` · physical page${record.record.physical_pages.length === 1 ? "" : "s"} ${record.record.physical_pages.join(", ")}`
                          : " · physical page unavailable"}
                      </p>
                      <p className="muted">
                        {`table-to-block binding ${record.record.table_block_binding_status} · cell association ${record.record.cell_association_status}`}
                      </p>
                      {Object.entries(record.record.cell_locators).map(([field, locator]) => (
                        <p className="muted" key={locator.cell_ref}>
                          {`${field}: ${locator.native_text || "(empty native cell)"} · ${locator.cell_ref}`}
                          {locator.row_start == null || locator.column_start == null
                            ? " · grid position unavailable"
                            : ` · row ${locator.row_start + 1}, column ${locator.column_start + 1}`}
                          {locator.cell_position_status === "invalid"
                            ? ` · invalid position: ${locator.cell_position_issue ?? "unspecified"}`
                            : ""}
                          {` · flattened text ${locator.literal_span_status}`}
                          {locator.bbox
                            ? ` · native bounds ${JSON.stringify(locator.bbox)}`
                            : " · bounds unavailable"}
                        </p>
                      ))}
                      {record.record.parsed_section_path?.length ? (
                        <p className="muted">
                          {`Parsed section context: ${record.record.parsed_section_path.join(" › ")}`}
                        </p>
                      ) : null}
                      {record.record.unresolved_reason ? (
                        <p className="muted">
                          {`Unresolved: ${record.record.unresolved_reason.replaceAll("_", " ")}`}
                        </p>
                      ) : null}
                    </details>
                  </>
                ) : (
                  <div className="muted">
                    {`Parenthetical source-text candidate · ${record.record.contextual_section_path.join(" › ") || "section context unavailable"}`}
                  </div>
                )}
                {record.pageNumber != null ? (
                  <button
                    type="button"
                    className="button button-secondary button-small"
                    onClick={() => onOpenPage(record.pageNumber!)}
                  >
                    {`Open page ${record.pageNumber}`}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
          {pageCount > 1 ? (
            <div className="source-terminology-pagination" aria-label="Terminology pages">
              <button
                type="button"
                className="button button-secondary button-small"
                disabled={currentPage === 0}
                onClick={() => onPageChange(currentPage - 1)}
              >
                Previous
              </button>
              <span aria-live="polite">
                {`Page ${currentPage + 1} of ${pageCount} · ${records.length} results`}
              </span>
              <button
                type="button"
                className="button button-secondary button-small"
                disabled={currentPage + 1 >= pageCount}
                onClick={() => onPageChange(currentPage + 1)}
              >
                Next
              </button>
            </div>
          ) : null}
        </>
      )}
      {projection.logical_dictionary_continuations.length > 0 ? (
        <section className="stack" aria-label="Confirmed table continuations">
          <h5>Source-confirmed logical dictionary continuations</h5>
          <p className="muted" style={{ margin: 0 }}>
            Physical tables and their rows remain separate. These records only
            show that the source independently confirms the listed tables continue
            one logical dictionary.
          </p>
          <ul>
            {projection.logical_dictionary_continuations.map((continuation) => (
              <li key={continuation.continuation_id}>
                <div>
                  {`Earlier table ${continuation.earlier_table_ref} · pages ${continuation.earlier_physical_pages.join(", ")}`}
                </div>
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => onOpenPage(continuation.earlier_physical_pages[0])}
                >
                  {`Open page ${continuation.earlier_physical_pages[0]}`}
                </button>
                <div>
                  {`Continues in ${continuation.later_table_ref} · pages ${continuation.later_physical_pages.join(", ")}`}
                </div>
                <button
                  type="button"
                  className="button button-secondary button-small"
                  onClick={() => onOpenPage(continuation.later_physical_pages[0])}
                >
                  {`Open page ${continuation.later_physical_pages[0]}`}
                </button>
                <details>
                  <summary>Continuation provenance</summary>
                  <p className="muted">
                    {`Source-confirmed · review record SHA-256 ${continuation.review_record_sha256} · source SHA-256 ${continuation.source_sha256} · sidecar ${continuation.native_structure_sidecar_id}`}
                  </p>
                </details>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {projection.limitations.length > 0 ? (
        <p className="muted" style={{ margin: 0 }}>
          {projection.limitations.join(" ")}
        </p>
      ) : null}
    </section>
  );
}

function normalizeSourceTerm(value: string): string {
  return value.normalize("NFKC").toLocaleLowerCase().trim().replace(/\s+/g, " ");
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

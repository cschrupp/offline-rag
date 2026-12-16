# PF00 — Current corpus structure survey

**Observed:** 2026-12-16  
**Purpose:** constrain PF01 fallback work from existing structures, without conversion or retrieval execution.  
**Scope:** current active Well Logging workspace revision 10 and its exact published snapshot.

## Pinned scope and integrity

| Field | Observed value |
| --- | --- |
| Workspace | ws_464d92440ba343bf9372216e508e81b4 |
| Workspace revision | 10 |
| Snapshot | snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8 |
| Corpus | corpus_637fb05a149778894601c05fe990a2a8274c32e60a8989eba82c8a83d88f566d |
| Current active sources | 20/20 PDF versions |
| Source bytes verified against source identity | 20/20 |
| Parsed artifacts verified against manifest checksums and identities | 20/20 |
| Total physical pages | 2,939 |
| Docling Parse / Core | 7.23.1 / 2.104.0 |
| Page decoding scheduled for outline inspection | 0 pages |

The exact per-source source/parse identities, hashes, page counts, outline entries/destinations, heading correspondence observations, existing parsed-structure counts, and inspection timing are in the private machine-readable inventory:

/home/user/.local/share/seneca/qualifications/semantic-profile-v2/pf00-source-native-20261216/source-structure-inventory-v1.json

The inventory is private (directory mode 0700, file mode 0600), 955,424 bytes, SHA-256 c6faf64aa5376c33d02c7ed7e85efb89ae202b00d8f48aa183beb78c08f172b0. It contains source-derived outline labels and is intentionally outside Git. No source text or page images were committed.

## Outline availability and usability observations

| Routing observation | Sources |
| --- | ---: |
| No embedded outline | 8 |
| Destination-bearing outline with at least one exact same-page parsed-heading match | 8 |
| Destination-bearing outline with no exact parsed-heading match | 4 |
| Unavailable source or parsed artifact | 0 |
| **Total in-scope sources** | **20** |

Twelve PDFs contain 1,356 outline entries. Of these, 1,343 entries contain destinations and all 1,343 resolve to a physical page within the PDF. Thirteen entries have no destination. There are 1,148 leaf entries; 1,136 have a resolved destination and 12 do not. Outline depth observations: three documents are flat (maximum depth 0), five have maximum depth 1, and four have maximum depth 3. A flat outline or a single bookmark can provide point navigation, but it is not a nested section hierarchy.

A conservative exact normalized-label plus exact physical-page probe found 894 unique outline-to-heading matches, zero multiple same-page exact matches, one exact label found only on another page, and 461 entries with no exact parsed heading match. This is a correspondence diagnostic, not the PF01 binding algorithm or a judgment that the unmatched authored outline entries are invalid. A valid page destination remains useful when a parser absorbed or renamed a heading.

Every destination-bearing outline entry resolved at the physical-page level. That establishes destination availability, not destination accuracy, title correctness, precise block extent, or source-wide structural recall. Heading matching deliberately did not accept fuzzy matches.

## Existing parsed and native structure

The 20 existing ParsedDocuments contain:

- 23,021 blocks.
- 3,827 heading blocks.
- 2,941 distinct nonempty section paths.
- 1,160 parsed table blocks.
- Zero recorded parser warnings.

Zero warnings are not evidence of complete structural extraction. A heading keyword scan found 29 candidate headings containing “contents” or “index” and five candidate headings containing dictionary-like terms (such as glossary, abbreviation, nomenclature, symbol, definition, curve, or mnemonic). These are discovery leads only; none was promoted to a verified source-authored TOC or dictionary based on its heading text alone.

The active corpus manifest binds **zero** native-structure sidecars. One separately retained private MReX qualification sidecar is available outside the active corpus binding. Its schema and source/parse identity validated against the existing immutable MReX ParsedDocument; it is not treated as published native-structure coverage. That sidecar records 266 native headings, 56 native tables, 1,537 exact block associations, and 1,171 unmapped associations. PF02 will preserve native evidence and parsed-span correspondence as distinct states.

## Verified Appendix B.3 development observation

The retained Rev D source renders for physical pages 127 and 128 and the source-bound native sidecar were checked together. Printed page labels are B-3 and B-4. They show one logical B.3 dictionary split across two distinct page-local native tables:

| Physical page | Native table | Rows including header | Data rows | Cells | Unique nonempty identifiers | Nonempty descriptions |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 127 (printed B-3) | #/tables/43 | 33 | 32 | 66 | 32 | 32 |
| 128 (printed B-4) | #/tables/44 | 21 | 20 | 42 | 20 | 20 |
| **Combined development sample** | Two page-local tables | 54 | **52** | **108** | **52** | **52** |

There were no duplicate nonempty identifiers within either page-local table or across the pair. The exact native table and page relationships are preserved; a logical continuation relation must be separately source-supported. The observed 52 rows are a checked development fact, not a hard-coded rule or a corpus-wide quality threshold.

## PF01 fallback scope recommended from the survey

1. Use the existing Docling Parse outline API first. It reads document annotations/page-tree metadata without scheduling page decoding. Keep authored entries, parent/child structure, destination status, and host-resolved relationships separate.
2. Bind a heading only with conservative source evidence. Begin with exact normalized title, physical page, and section-number consistency. Preserve page-only navigation if a precise block binding is unavailable.
3. For the eight sources without outlines, use existing ParsedDocument heading blocks and section paths, plus conservative numbering recognition. A region that lacks decisive structure remains partial or unavailable.
4. Use existing native structure only when its sidecar is verified against the exact source and parsed artifact. Do not treat private sidecar availability as a binding in the current workspace publication.
5. Do not add visual-style inference or PDF layout reconstruction in PF01. The locked Docling stack already provides outline metadata and the existing parsed/native representations supply the bounded fallback signals.
6. Treat PDF text extraction, parser warnings, title keyword matches, and outline presence as separate evidence; none alone establishes completeness.

One additional non-MReX source with a different, nested outline was selected for the private PF01 development demonstration. Its exact identities are in the private inventory; its source content is not reproduced here.

## Method, cost, and limitations

The current source list came from a read-only API request and was reconciled with the workspace record and corpus manifest. Each source object and processed artifact was checksum-verified before inspection. PDF outline metadata was read using the installed Docling Parse 7.23.1 API with an empty page schedule. No Docling conversion, page-text decoding, OCR, rendering, new dependency, model call, embedding, retrieval, indexing, workspace mutation, or source publication occurred. The 20 metadata reads took 11.3 seconds total in this workstation run; this is a local survey timing, not a product latency guarantee.

The inventory proves availability for the observed snapshot only. It does not establish accuracy for all authored headings, printed-page labels, structural rows, or source versions. No fresh source conversion was performed. No source was unavailable in this survey; lack of an active-manifest native sidecar remains a distinct prerequisite limitation for native-table terminology.

## PF01 — Source-native navigation qualification

PF01 is implemented as a deterministic, source-bound projection over existing PDF outlines, ParsedDocument headings/section paths, and a validated native sidecar when the selected publication binds one. Authored outline entries remain separate from resolved section relationships. A page destination does not imply an exact heading span. Ambiguous, conflicting, unmatched, page-only, and unavailable states are retained.

The metadata-only Docling outline reader verifies that no page decoding was scheduled. Navigation projection construction does not modify the ParsedDocument or source artifacts. The read-only Sources endpoint checks the current workspace snapshot, active source identity, source bytes, parsed artifact digest, and optional manifest-bound sidecar before deriving the projection.

| Private development result | Authored outline entries | Same-page exact heading bindings | Page-only entries | Other-page exact label | Parsed headings represented | Projection result |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| MReX, existing revision-10 source and parse artifacts | 193 | 187 | 4 | 2 | 265/265 | Partial; 271 sections, 248 with parsed-section-path coverage, 17 ambiguous and 6 unavailable |
| Second surveyed PDF without an embedded outline | 0 | 0 | 0 | 0 | 6/6 | Complete only against the six existing parsed structural observations |

All 193 MReX outline destinations resolved to an in-range physical page. The 187 same-page exact title matches are heading bindings; the four page-only bookmarks and two exact labels found on another page are not promoted to heading bindings. The projection retains 25 root sections, one ambiguous parent relationship, and one unresolved parent relationship. These counts describe the private sample, not independently verified whole-document structural accuracy.

The private outputs are outside Git. The MReX projection is `srcinspect_09bc00ae2c58cc7eb91e0374861cd65067bd095fba55d3ea0c4d9762b464c1ce`, SHA-256 `3547bce2d40a5e65e5ae2e7191a04abf1b103c6af0c38b7e74b12921e8fe18b8`, 746,601 bytes, and 3.899 seconds on this workstation. The no-outline projection is `srcinspect_fc11be8adf93cb12221cdf1ad94507ee011ed2f1b917270b55f0b9b803046715`, SHA-256 `4978b74b91e3005b3532293970d18d9190a1d9d9cc696a0ee172136fc043607e`, 14,586 bytes, and 0.009 seconds. These timings include local reads and deterministic projection work and are not latency guarantees.

## PF02 — Native-cell terminology qualification

PF02 extends the existing `semantic_source_analysis.py` extraction path. Native cell/table identity, row/column coordinates, physical page, geometry, table-to-parsed-block association, and optional literal-text correspondence are represented separately. Repeated flattened text remains ambiguous without erasing uniquely identified native cells. Invalid coordinates, merged or ambiguous role mappings, and unavailable native evidence remain unresolved. Dictionary detection requires an explicit identifier header paired with an explicit description header; general “parameter” tables are not treated as identifier dictionaries. Row-level mode is kept distinct from section context inherited through an exact table-block binding.

The retained, privately inspected MReX sidecar is source/parse-bound but is not bound by the active revision-10 publication. Its pre-section-context private analysis covered 56 native tables and 266 native headings. It yielded 231 structurally associated dictionary-row candidates and no unresolved rows in that candidate set; native-to-flattened correspondence was exact for 124 and ambiguous for 107. The old private summary classified applicability as unknown for all 231 rows. This output is a parser-observation inventory, not a semantic review or source-truth assertion; its identity is `termproj_d66983d500f24b70a425cdc36e4f0397dab63f66ef687cbca82b53d066ce9503`, SHA-256 `0c868dbfaaf91366f34a0f1c66e58b341eb6c2c97afd6c281a7a9fcd5724c8d6`, 1,069,986 bytes. It is retained unchanged as an intermediate result; it predates the final section-scope fields and is not represented as the final projection schema output.

For Appendix B.3, source inspection independently confirmed 32 data rows in the physical-page-127 table and 20 in the physical-page-128 table. The two physical tables remain distinct; no continuation is automatically joined. The 52-row combined observation is a checked development observation, not a production rule. In the active publication, native sidecar binding remains absent, so its user-facing terminology response correctly reports native table dictionaries unavailable. Parsed-text abbreviation candidates remain separate, explicitly unreviewed candidates.

The final tests require an exact source-block binding before a dictionary row inherits a reconciled section. A native row with no parsed-block binding reports section scope unavailable even if a navigation product exists. This prevents unrelated page or heading metadata from being presented as row applicability.

## PF-BETA — Read-only Sources workflow

The current Sources preview now has a source-bound navigation tree, physical-page actions using the existing PDF preview, and a searchable/paginated terminology list. It exposes parser support states, native row/cell locator details, flattened-span correspondence, and inherited section context separately from explicit row-level mode. When a published sidecar is missing, the UI says native table dictionaries are unavailable rather than implying the private MReX sidecar is published.

The backend exposes `GET /v1/workspaces/{workspace_id}/sources/{source_id}/inspection?snapshot_id=...`. It uses the application’s existing publication registry and performs no write, inference, reconversion, publication, retrieval, or index change. Query-cache identity includes workspace revision and snapshot. The UI component workflow is exercised in Vitest; the API route and source-binding behavior are covered in unit tests. No live browser session was started for this candidate.

## Implementation qualification and boundaries

The focused backend suite passes **45 tests** across Docling outline inspection, navigation reconciliation, native terminology, source-inspection service/API, and the intentional OpenAPI product-path update. The complete frontend suite passes **509 tests** across 60 files. TypeScript typecheck passes; ESLint passes with one pre-existing warning in `ui/src/features/goldLab/shell/GoldResponseImport.tsx:55`; the frontend production build passes with the existing large-chunk warning. Ruff lint passes on the changed Python files. Ruff format check passes on the changed Python files except `pipeline.py`: its one-line syntax repair is required because the predecessor contains an invalid Python `except` clause, and the installed formatter proposes reverting that repair to the invalid syntax. `git diff --check` passes.

The broader Python unit run, excluding three modules that cannot be collected in the project venv because `uvicorn` or `torch` is absent, reported 2,397 passed, 29 skipped, and 89 failed. One failure was the exact OpenAPI path allowlist, updated to include the new inspection route and independently rerun successfully. The other reported failures were not baseline-compared in this increment, so they remain unattributed maintenance failures; no full-suite PASS is claimed. Collection of the excluded packaging and tensor tests remains blocked by those missing test-environment packages. No package was installed or lockfile changed.

No inference request, source transmission, retrieval, re-ingestion, OCR, embedding, index mutation, workspace mutation, Gold Lab operation, Knowledge Memory operation, or source publication was performed. Source-derived private files remain under `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/`; they are not committed. Existing source, ParsedDocument, sidecar, corpus, passage identities, indexes, and scientific artifacts remain unchanged.

Remaining limitations: native table definitions are not visible in the current published revision because its manifest has no native sidecar; no current-source historical-version viewer or browser-server demonstration was added; parsed abbreviation candidates are not semantic verification; table continuation and multi-row applicability remain conservative; the larger backend suite still has unresolved baseline-relative failures. PF03A/PF03B, PF04/PF05, PF06A–PF06D, model execution, retrieval evaluation, and production activation remain deferred and unauthorized.

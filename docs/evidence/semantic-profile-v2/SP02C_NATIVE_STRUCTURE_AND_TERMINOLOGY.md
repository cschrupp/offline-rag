# SP02C — Native structure and deterministic terminology

**Disposition:** deterministic implementation complete; provider-free engineering qualification complete within the limits below. G1 remains withheld.

**Repository base:** `360517318b206e258a3a2c43e12eba53cd904803` (`research/ssc02-04`).

**Scope:** an opt-in, source-bound Docling native-structure sidecar and transient deterministic analysis using the existing SP01 profile domain and SP02 source bindings. The normal `ParsedDocument`, passage text, source locators, indexes, workspace artifacts, Knowledge Memory and scientific experiments are unchanged. No generative inference, source transmission, retrieval, reindexing, Gold Lab operation or production activation occurred.

## Source and private evidence custody

The only inspected source was the already-authorized MReX Rev D manual. Source-derived sidecars, rendered pages, reference samples and analysis records remain in the restricted local qualification store; none is committed.

| Artifact | Identity and measurement |
| --- | --- |
| Rev D source PDF | SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`; 3,919,975 bytes |
| Existing parsed artifact | `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`; serialized SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`; 1,044,919 bytes; 1,537 blocks |
| Parse configuration | `cfg_2b13aaf5076a70a1f25b969422c704b2ecfc610b4987d7a19deb1d40617fe059` |
| Native sidecar | `docstruct_48b79153b520ecf8ab003ac5c2b55cd366fb4832e0243527988db0aa117b20c2`; SHA-256 `a218a3ce7885b0b6956aba244cee4ea1be495f118c5f9f99aafb594b57edd9d5`; 3,345,993 bytes |
| Docling model tree | SHA-256 `c32b57a1129d88fef84fe0fc2b01dc28e79ba03404fdff2ab9535fd240e4b2f8` |
| Frozen structural sample | Private `frozen_source_sample_v1.json`; SHA-256 `3503ec66a8483279fe675abb92937e7f7857a84364251703f0d044b7e2face1b`; frozen before the current sidecar extraction |
| Corrected analysis | Private `sp02c_corrected_analysis_v1.json`; SHA-256 `5a1e99f0af46a52419a321d447b86965c27940ab4e5871805ad1b08fe122c09e` |
| Preserved preliminary capture | Private `native_capture.json`; SHA-256 `898da7915ec550aa8d6e4e5b5103615101f0cec73d8ae45d0688896aac4e00d8`; retained unchanged, with its Appendix B analyzer counts superseded by the corrected record above |
| Supplied frontier prototype | Private bundle SHA-256 `bb065a6e9b6834fd8b803db770f8cd03b2649f59bb2850d990e1c5bcf3bfdb96`; exploratory reference only, not Qwen input or independent ground truth |

The source bundle manifest SHA-256 is `96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`. The prototype remains outside Git with restricted local custody. Its methodology and artifact organization were inspected; its generated terminology and curve-row records were not treated as verified labels.

## Regression attribution

The cleanup candidate and its immediate predecessor were run in isolated worktrees with the same Python 3.14.5 environment and command. Both had the same 81 failing test identities and seven skip reasons. No new, base-only or intermittent failure appeared in this paired run; this is not a general flakiness study. The 18-test pass-count delta arose from the authorized deletion of 20 experiment-only test definitions and addition of two tests.

| Revision | Passed | Failed | Skipped |
| --- | ---: | ---: | ---: |
| Predecessor `26d40bb9045b994a5a5f56422df65bbfab153b48` | 2,476 | 81 | 7 |
| Cleanup `360517318b206e258a3a2c43e12eba53cd904803` | 2,458 | 81 | 7 |

The inherited failure groups were: 2 unavailable Docling assets, 20 unavailable locked dense artifacts, 38 unavailable locked Gold fixtures, 8 stale source digests, 9 stale source inventories and 4 trace-lifecycle persistence failures. Per-test IDs, signatures, skip reasons and private raw-log hashes are in the SP02B qualification record. No cleanup-attributable regression was established.

## P0, P1 and P2 findings

| Representation | Demonstrated capability | Limit |
| --- | --- | --- |
| **P0 — existing ParsedDocument** | Keeps source-ordered blocks and 56 flattened table blocks for the document. Appendix B is represented as 11 page-local table blocks with 237 row slots including headers (226 after subtracting one header per table). | A flattened table block does not retain a native cell grid, row/column IDs, cell spans or cell geometry. OCR is disabled. The original parse's zero warning count did not establish structural completeness. |
| **P1 — same-conversion native sidecar** | Docling 2.126.0 / Core 2.104.0 / Parse 7.23.1 native serialization retained 56 tables and 266 native headings. Across 2,708 serialized native elements, 1,537 bound to one existing parsed block, 1,171 remained explicitly unmapped, and none were ambiguous. The parsed projection was unchanged. Appendix B preserved all 474 cells, coordinates and bounding boxes. | All 11 Appendix B tables point to the native body root, not a native section-heading ancestor. The sidecar therefore separately reports the exact parsed block's section path (available for all 11 tables; eight distinct paths) and native parent ancestry (available for none). It does not equate these different relationships. |
| **P2 — pdfplumber comparator** | The isolated pdfplumber 0.11.11 run found the 11 main tables plus 12 running-header false positives and one boxed note. Against P0, 63/237 whole rows and 222/237 first-column values matched exactly; description text similarity averaged 0.969. It ran in 1.553 seconds on the 12-page sample. | Agreement with flattened output is not source accuracy. The method did not link continued tables. It remains an isolated comparator, not a production dependency. |

Appendix B's native grid has two columns per table, 237 row slots including table headers, 474 cells, all 474 with row/column boundaries and bounding boxes, and only 1×1 spans. There are 22 column-header cells and no row-header cells. Exact cell-literal matching against the associated flattened block yielded 365 unique matches, 109 ambiguous repeated strings and zero unmapped strings. The ambiguous cases remain unassigned; geometry is not converted into invented character offsets.

The deterministic header-based dictionary projector emitted 119 candidate and 107 unresolved Appendix B rows. Every row's acquisition-mode applicability is `unknown`: the source tables do not have an explicit mode column. These are row-structure candidates, not semantically accepted mnemonic definitions.

The adjacency/header rule emitted ten possible continuation pairs. Direct inspection of the frozen source pages confirmed only three continuations: physical pages 127–128 (B.3), 129–130 (B.4) and 131–132 (B.5). The other seven pairs are adjacent tables with different section headings. The API deliberately leaves all candidates unresolved and does not join any table.

### Appendix B count clarification

The earlier “20 literal rows” figure is not the full Appendix B row count. It was a line count for the flattened B.1 table block on physical page 125: 20 nonempty Markdown lines, comprising one header line, one Markdown separator line and 18 nonempty data lines. The native source inspection covers 11 tables on physical pages 125–135 and counts 237 row slots including 11 headers (226 slots after removing those headers; blank rows may remain among the data slots). The units and scopes differ, so these figures are not compared as if they shared a denominator. The earlier statement is preserved in the SP02 task record with this clarification rather than silently rewritten.

### Navigation

The separate SP02B pypdf 7.3.1 inspection found 193 PDF outline entries and resolved all 193 destinations. Normalized titles matched 189 parsed headings; title plus physical-page matched 187; two title matches had a page mismatch and four titles did not match. No named-destination collection or PDF PageLabels tree was found; the Appendix B printed labels are page content. A `mutool` outline check independently confirmed destination resolution. This supports optional navigation inspection, not adding a runtime dependency.

The earlier SP02B P0/P1 comparison also showed 237/237 row agreement between native and flattened projections. That is representation agreement, not source-level accuracy: there is no complete independently transcribed cell-level reference. Two non-MReX technical tables were previously smoke-checked (a cable-selection table and an assembly/operations table); they do not establish broad generalization.

## Deterministic terminology results

The existing deterministic seed still contains 5,636 candidate occurrences across 256 sections, with all 1,537 source blocks processed. The existing SP02 task contract packages all 5,636 cues, 1,095 source contexts and 1,095 private context bindings when no occurrence is already resolved. There was no model-assisted classification in this work, so no occurrence was accepted as a sense or expansion. Exact-label/expansion/context grouping produced 15 groups from 15 parenthetical candidates; it did not reduce the inventory. The package is a compact-ID input contract, not a semantic workload reduction result.

A source-inspected terminology sample was separately frozen after exploratory extraction. On the eight directly inspected pages, the extractor produced 15 candidates; 12 matched the manually identified source expansions. The sample contained 21 source-identified expansion occurrences. This yields 80.0% precision and 57.1% scoped recall for this small, post-exploration development check. Three candidates were false or incomplete. The sample is not blind, held out or independent, and makes no source-wide recall claim. Its manifest is private `source_inspected_terminology_sample_v1.json` (SHA-256 `753a7ae4d2a500aa8d6e4e5b5103615101f0cec73d8ae45d0688896aac4e00d8`). Unknown meanings, conflicts and unclassified observations remain unresolved; no spelling-only or fuzzy sense merge is performed.

## Implementation and resource observations

The new optional `parse_with_native_structure` path uses the same Docling conversion to produce the existing `ParsedDocument` plus a separately versioned sidecar. It binds source hash, parsed identity and bytes, parse configuration, parser stack, model artifact files, native payload and block crosswalk. Capture is opt-in; ordinary parse remains the default. Sidecar publication is immutable and atomically written. Source text and native geometry are never used to fabricate character spans.

Reusable analysis functions expose table/cell geometry, native headings, parsed section paths, unresolved continuation candidates, exact literal matching, Schwartz–Hearst abbreviation candidates, explicit-header dictionary rows, contextual grouping and existing SP02 unresolved-term task packages. They produce transient observations; they do not create a second persisted profile format or accept semantic senses.

The captured conversion took 970.624 seconds on CPU with the existing offline Docling model tree. Two earlier SP02B conversions took 61.535 and 64.671 seconds; those runs are not comparable because the environment and concurrent workload differed. Orphan-cell fallback warnings were visible in process output but were not durably counted. The capture record reports zero parser warnings; this does not erase the fallback warnings or establish structural completeness. Future capture telemetry should retain warning identities/counts.

No dependency was added. pdfplumber and pypdf remain isolated SP02B comparators; Docling's existing native representation provided the useful table grid. The frontier prototype and all source-derived outputs remain private. No source content, extracted term, cell, or profile text is included in this repository report.

## Qualification

- Focused SP02C, parser-identity, SP01 discovery/task, and Docling artifact tests: **52 passed**.
- Existing shared tests on cleanup baseline: **38 passed**.
- Same existing shared tests on SP02C candidate: **38 passed**.
- Ruff check and format check on all four changed Python files: passed.
- `git diff --check` and relative Markdown-link check: passed.

The terminology reference is a bounded development challenge, not source-wide semantic qualification. The frozen Appendix B reference checks page/table/row/cell counts and known continuation spans; it is not a complete cell transcription. Table/cell accuracy beyond literal association is not established. No representative non-MReX native capture was run in SP02C. No model-assisted term classification has been qualified.

## Historical next boundary and later completion

At the time this SP02C report was written, SP02D had not yet been executed.
The authorized provider-free integration is now recorded in
[SP02D canonical execution and materialization](SP02D_CANONICAL_EXECUTION_AND_MATERIALIZATION.md).
This later completion does not upgrade SP02C's terminology or semantic-quality
qualification and does not authorize G1.

SP02D followed the narrow boundary specified here: it preserved the optional sidecar through existing ingestion/artifact custody seams, verified loading and source binding using synthetic fixtures, and captured content-free warning/fallback telemetry. It added no general document model, automatic table merge, semantic enrichment activation, or change to existing ParsedDocument/passage/index identities. No additional source was captured. G1, model execution, source transmission, retrieval, reindexing, workspace mutation, Gold Lab operation, production activation and changes to frozen experiments remain unauthorized.

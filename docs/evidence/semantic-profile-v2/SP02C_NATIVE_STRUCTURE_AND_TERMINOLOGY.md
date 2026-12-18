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

## PF00–PF-BETA corrective qualification (2026-12-17)

This supplement records R1–R6 corrective work from accepted start
`80b989b3385258ee3de0153ff45ec0ff3dcc8c15`. It preserves the historical
SP02C/PF completion records and does not reopen `seneca-4ip.6`, `.7` or `.8`.

### Reconciled navigation and terminology

Navigation is now versioned as `source-native-navigation-projection-v2`,
implementation `source-native-navigation-reconcile-2`. `ParsedDocument` section
paths remain observations. Direct block membership is derived from exact,
source-bound heading boundaries; descendant coverage follows only the
accepted reconciled hierarchy. Page-only bookmarks do not establish exact
block membership. Stale destinations, numbering contradictions and conflicting
native/outline relationships remain observable but unresolved links are
excluded from accepted ancestry.

The projection reports availability, heading-observation representation,
hierarchy resolution and block coverage independently. Representing every
observed heading cannot by itself claim a complete structure or reliable block
membership. Regression fixtures cover parser-path sibling misnesting,
page-only destinations, stale destinations, numbering contradictions,
native/outline parent conflicts and uncertain descendant coverage for a
possible but unresolved parent.

Terminology applicability inherits only from reconciled direct or descendant
membership. Explicit row conditions remain separate; a nearby heading or page
does not establish acquisition-mode applicability. The regenerated private
projection contains 231 parser-observed dictionary records from 56 native
tables: 124 exact and 107 ambiguous flattened-text correspondences, 15
abbreviation candidates and zero explicit row-mode values. Although all 231
records inherit a section scope, that only establishes structural containment,
not a qualified definition or meaning.

The source-reviewed B.3 continuation across physical tables `#/tables/43` and
`#/tables/44` on pages 127 and 128 is represented by digest-bound relation
`logicalcont_f59e0da42ae15bbadbc95b76051e470e8de9ff7862f02b5a62aaaa8a5a0ce988`.
The physical table identities remain separate. No source-specific table IDs,
pages or row counts are embedded in production logic; adjacent tables are not
joined automatically.

The final private products are stored under
`/home/user/.local/share/seneca/qualifications/semantic-profile-v2/pf-corrective-r1-r6-20261217`
(directory mode `0700`, files mode `0600`).
The summary `qualification-summary-final.json` has SHA-256
`c94ec81ddafb9bad6978b1a83d7190203a2bf815ca048f2516412dbdae057c81`.

| Product | Identity | SHA-256 | Bytes |
| --- | --- | --- | ---: |
| Navigation v2 | `navproj_ad6ba916558cba3e333d2e17045ae5b35af806ce777d78c647e0b218c6780aa0` | `57dd2b27bb79059f6ae141d9570fe417ae024cf0e2972ebb319c5fe62b69051d` | 791,924 |
| Terminology v2 | `termproj_f98e0f7ec855831784ea791961b67ee288f6dbfa89d796253df713dfb34bef8a` | `9be16afdf1b5ebffc37f7ddb3fbc24e0e24ab23eb9f3c34c351611bb2bc76321` | 1,134,768 |

Navigation represents all 265 parsed heading blocks in 272 records. Hierarchy
and block coverage are partial: direct membership is 253 reconciled, 12 partial
and 7 unavailable; descendant membership is 217 reconciled, 40 partial and 15
unavailable. The 503 parser-path conflict occurrences remain observations.
The previous 231-candidate artifact's SHA-256
(`0c868dbfaaf91366f34a0f1c66e58b341eb6c2c97afd6c281a7a9fcd5724c8d6`) was
verified unchanged.

### Integrated source-inspection qualification

A disposable product fixture exercised the actual publication registry and
snapshot resolver, source vault, pinned parsed artifact, source-inspection
service/API, native analysis and `SourcePreview` component. It used the existing
verified MReX PDF, parsed artifact and native sidecar; no active publication or
workspace was changed.

| Publication fixture | API result |
| --- | --- |
| Bound native sidecar | HTTP 200; 1,453,596 response bytes; 4,417.885 ms direct service timing; 272 sections, 56 tables, 231 dictionary records and 15 abbreviation candidates |
| No sidecar | HTTP 200; 661,960 response bytes; 1,145.672 ms direct service timing; native structure explicitly unavailable, zero dictionary records and 15 parsed-text abbreviation candidates |

Chromium exercised native-structure loading, dictionary search and definition
display with applicability shown as unknown, physical-page navigation,
ambiguous flattened-text provenance and the explicit missing-sidecar state.
The UI had no page errors. The fixture had no
registered semantic profile, so that separate request returned HTTP 409; the
native inspection response was real and unaffected. No generator client was
constructed and no model call was made. Private browser observations and
screenshots are retained in the qualification directory above; no source text
or image is committed. The API/browser observation record is
`r5-api-browser-observation.json`, SHA-256
`2d65c8d1e4b32a7d93f29f8ef4bdc80460ce82598a3acdcd54a3683ce848a169`.

Capture enrollment is not exposed at the managed ingestion boundary. The
Docling parser offers `parse_with_native_structure`, and the snapshot manifest
can bind an optional sidecar, but current product ingestion does not invoke or
offer that option. A future minimal path for new sources would make capture an
explicit managed-ingest choice, stage and validate the sidecar with the parsed
artifact, then bind it through the existing publication transaction. For
existing sources, a separately authorized publication revision could reuse
the PDF and parsed artifact and add a verified sidecar binding through existing
custody. Neither enrollment nor publication was performed; the private MReX
sidecar is not attached to an active publication. The earlier audit observed
zero native-sidecar bindings in the current published corpus; this work did
not reopen or alter that publication.

### Matched regression results

The baseline and candidate used Python 3.14.5, pytest 9.1.1, the same locked
Python dependencies and matching tokenizer/Docling fixture assets. The broad
backend run excluded the same two modules on both revisions because both fail
collection when optional `torch` is absent:
`tests/unit/dense/test_dense_onnx_embedder.py` and
`tests/unit/test_cross_encoder_batching.py`. Collection-only checks confirmed
the same `ModuleNotFoundError` in both.

| Revision | Passed | Failed | Skipped | Duration |
| --- | ---: | ---: | ---: | ---: |
| Accepted start `80b989b3385258ee3de0153ff45ec0ff3dcc8c15` | 2,464 | 90 | 30 | 452.940 s |
| Corrected candidate | 2,472 | 90 | 29 | 471.540 s |

All 90 failed test identities are shared; there are no baseline-only or
candidate-only failures. The seven candidate-only tests are new passing
structural regressions. The one skip-to-pass difference is
`test_repo_ui_dist_is_local_when_present`: the full baseline run had no built
`ui/dist`; after supplying the candidate build to the isolated baseline
worktree, that test passed too. With assets matched, the baseline equivalent
is 2,465 passed, 90 failed and 29 skipped, plus the seven candidate-only
passing tests. The 90 inherited failures group into 53 missing ignored local
corpus/model or qualification artifacts, 15 stale committed digest/evidence
identities, 11 missing packages (`huggingface_hub` 8, `torch` 2, `docling` 1),
and 11 existing assertion/fixture expectation mismatches. Exact node IDs and
JUnit reports are kept privately; raw traceback text includes worktree paths
and generated IDs, so literal string equality is not the regression criterion.
Private JUnit report digests are baseline `7d643989743cc63fd7952238f0cf8d68e026c86925d0556a0a0665124607feb0`
and candidate `a0e34efbf96fca382509b8b46539996d1ea74c568b501286521592fc689b22e9`;
the private normalized comparison is `r6-backend-comparison.json` (SHA-256
`c46af1db2a551a258b821a93116e22097eded5418c12b6ada5e8950a5149be26`).

Focused backend suites passed **49 tests**. The complete frontend suite passed
**510 tests across 60 files** on its final run. An initial unconstrained run
had one five-second timeout in an existing conversation-workspace test; that
test passed on the full rerun. The changed source-inspection UI test passed
both tests. Frontend lint completed with one existing React Fast Refresh
warning. Frontend build and TypeScript compilation passed; Vite reported the
existing large-bundle advisory. Ruff lint and format checks passed on changed
Python paths using available Ruff 0.16.10; the project lock pins 0.16.6. No
dependency or lockfile changed. `git diff --check` passed.
The private frontend check summary is `r6-frontend-checks.json` (SHA-256
`2a6c4bb9632f051272a689e7b0319c566e45181689143adb88959f4ef4b48546`).

No inference, publication, Docling conversion, retrieval, index mutation,
active workspace mutation, Knowledge Memory capture or frozen experiment
change occurred.

## PF-BETA integrated closeout supplement (2026-12-17)

This is the final provider-free closeout from authorized starting candidate
`bdb872e162ef86a735d1555f753dbb0c00a52de2` on `research/ssc02-04`. It
supersedes only the test totals and product-demonstration status for this
increment; the earlier SP02C and corrective records above remain historical.
The verified `origin/main` baseline was
`3c8350cef54066f9853d1b8a3b288eca1643f6f8`, an ancestor of the starting
candidate.

### Demo A — Existing MReX sidecar enrollment

The demonstration used a private disposable copy of the existing verified
source and artifacts. Its pre-enrollment manifest records 18 copied artifacts.
All 18 are present and checksum-verified; only the disposable `workspace.json`
pointer changed during enrollment. The original source, history, snapshot,
corpus manifest, parsed artifact, native sidecar, chunks and dense/lexical
indexes were byte-identical to their pre-enrollment copies. No active workspace
or publication was touched.

| Bound item | Identity |
| --- | --- |
| Source / version / SHA-256 | `src_e6408dc2e10e4c5f816fff5ee5f8e9ae` / v1 / `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b` |
| Parsed artifact / SHA-256 | `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833` / `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e` |
| Native sidecar / SHA-256 | `docstruct_48b79153b520ecf8ab003ac5c2b55cd366fb4832e0243527988db0aa117b20c2` / `a218a3ce7885b0b6956aba244cee4ea1be495f118c5f9f99aafb594b57edd9d5` |
| Retrieval snapshot, unchanged | `snap_c0f8478af54ad69e916541ea3c952b4adafcd5351a2691567ff8a06f30b20564` |
| Selected inspection companion / SHA-256 | `inspcomp_629749f272a9c770b08c3badd1e602657a2426a172a68d04c4b128db2c1a34d0` / `7ba6178b29655f3aa99328022c7b3f31f0c58b6e71ff1eba8a0e221f618061fa` |

The sidecar had no standard capture receipt. Enrollment therefore recorded
`qualification_import` provenance and existing evidence references; it did
not manufacture capture provenance. The source-inspection API returned HTTP
200 before and after enrollment. The private response changed from 809,234
bytes (`srcinspect_76588d4fa4f30b748e7cd804951bb1a3a98870c640eb5581172c55c3aa9db618`,
SHA-256 `45c82d81f182445e9d4d29a9c332ef885df6eb141abf694eec22d12e68ef1721`)
to 1,593,062 bytes (7,064.45 ms observed,
`srcinspect_d63f3571658fa41dd18872fddcdfa4ce5cb16cddf4586ba7167a5f3fa2587be8`,
SHA-256 `6f165a693c53927d7c0300b987cc957a6ddf64daa3ee897b6f012b2de73961a1`).
The before-enrollment request was 4,378.53 ms and its response is also retained
privately.

The enrolled response contains 272 navigation sections and 193 outline
observations. All 265 observed parsed heading blocks are represented; structure
and block coverage remain partial. Direct block coverage is 253 reconciled, 12
partial and 7 unavailable; descendant coverage is 200 reconciled, 59 partial
and 13 unavailable. The 1.0 section is a root and 1.1/1.2 are its authored
outline children. Native inspection reports 56 tables, 231 parser-observed
dictionary records and 15 parsed-text abbreviation candidates. These remain
observations rather than verified definitions or applicability judgments.

Chromium verified the actual Sources UI before and after enrollment, including
refresh without changing the retrieval snapshot, native dictionary search,
page navigation and the unavailable-before/available-after state. No browser
page errors occurred. The API identity and values were also checked directly.
No conversion, chunking, embedding, retrieval, generation or Knowledge Memory
operation occurred. Private source-derived responses and screenshots remain
under `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/pf-beta-demos-20261217/demo-a`
(directories `0700`, files `0600`).

### Demo B — Fresh managed PDF capture and replacement

A separate disposable workspace ingested one 2,178-byte synthetic PDF,
`born_digital_reference.pdf`, SHA-256
`d81dc0d89641eb0cad9176051865e1ef13e8ee77f926f3f157e935eac08cfcbf`. The
successful managed Add Sources operation was
`wop_6dd8dcf6410a4270b85d01aa0fe4e1f5`; it performed one PDF conversion,
created one parsed artifact, one chunk set and one CPU ONNX embedding, and
completed the retrieval publication. It made zero generation calls. Total
observed operation time was 72,526 ms, including 18,229 ms Docling conversion
and 15,148 ms converter initialization.

The capture receipt is `doccap_19318d0683a0bc9da29c343044cdb1a7be50fde78d0a37fb5a4137c2ce493ca7`
(SHA-256 `153a793395a6dd17e328951d35602461e134ae6d27a6efaff09437d0c6746873`),
bound to parsed artifact
`parsed_f94220ecacfc7b99c9c586e1897cc329631c2cf7b99da70406b5c1a06ed3b426`
(SHA-256 `1898bfbf8571d102ffb68712364416a15c2bf0348d7a5ec9e40a02b82cc2fdae`)
and native sidecar
`docstruct_1409417eeef0a3de5dc71851f35f6950e129537c12eaad02c3d9f72ec7673501`
(SHA-256 `2d7cc0b50a594b89e85bd9016658f5ea47bb309d6b35ced47879d9375f913cfd`).
The receipt reports zero conversion warnings. This synthetic fixture had no
useful authored headings or native tables, so it verifies managed capture and
custody, not positive table extraction.

The subsequent successful source replacement operation
`wop_cb80b17f8e5649b5b028ca1d0b2d261f` reused the parsed artifact, chunk and
embedding (one each; generated counts zero) and retained the same retrieval
snapshot `snap_36a17693a472f29aa414548613f52c8c60ee4c8d20463edd5aed161090f8b269`.
The selected companion is
`inspcomp_7cc7e835ba40f1baf785b5a79ce31a202d43c6de274bbdf77dcc7cfdd8559d5e`
(SHA-256 `bde5f09925017f659e32cde0d218a1380b6823712ab73b519fed87b82dd6c4e6`).
The replacement completed in 2,805 ms. Qualification found and corrected a
binding-field typo before this successful replacement; the failed attempt was
preserved and did not replace the successful operation record. The workspace
finished at revision 5 with the same snapshot and verified companion binding.

The private browser and operation evidence is under
`/home/user/.local/share/seneca/qualifications/semantic-profile-v2/pf-beta-demos-20261217/demo-b`
(directories `0700`, files `0600`). The UI displayed captured native
availability, but the fixture had zero tables, zero headings and zero
abbreviation candidates. MReX Demo A supplies the positive structural
inspection example. No generation or mutation of a protected workspace or
scientific artifact occurred.

### Final backend comparison against the authorized starting candidate

The full locked backend command was run on `bdb872e162ef86a735d1555f753dbb0c00a52de2`
and the final code candidate with the same Python 3.14.5 / pytest 9.1.1
environment. The two optional-`torch` modules were excluded from both runs
because the environment lacks `torch`. The recorded runs produced:

| Revision | Passed | Failed | Skipped | Test cases |
| --- | ---: | ---: | ---: | ---: |
| Starting candidate | 2,471 | 90 | 30 | 2,591 |
| Final code candidate | 2,491 | 90 | 29 | 2,610 |

All 90 failing test identities are shared; no candidate-only or baseline-only
failed test identity was found. The candidate contributes 19 additional
passing test identities. One common static-bundle test passed only on the
candidate run because `ui/dist` was present there; it was skipped on the
starting-candidate run. A targeted repeat in an isolated baseline with the
same placeholder Docling provisioning files reproduced the candidate's
`test_ingest_pdf_via_pipeline` failure. Both fail because the environment does
not have the `docling` Python package (`ModuleNotFoundError` on direct import),
so this test is environment-blocked rather than a candidate regression.

The identical failure count and IDs do not make the suite an absolute PASS.
The 90 shared failures group by observed blocker as follows: 38 tests need
unavailable frozen Gold authoring artifacts; 14 need missing historical
benchmark chunk manifests; 5 need absent historical D2 workspace artifacts;
16 hit stale committed engineering-evidence source hashes; 1 checks a stale
source-inventory path set; 12 require unavailable optional imports (8
`huggingface_hub`, 2 `torch`, and 2 `docling`); and 4 are existing conversation
trace-terminalization failures. The two `torch`-dependent test modules that
fail collection without `torch` were excluded equally from both full runs.
The Docling ingestion test was additionally rerun in the isolated baseline
after copying the candidate's placeholder provisioning files; both revisions
then reached the same failure because the `docling` Python package is absent.
These remain environment, stale-evidence or inherited maintenance concerns,
not attributable PF-BETA regressions. No unrelated failure was repaired or
test assertion weakened. The complete frontend suite passed **512 tests
across 60 files**. TypeScript typecheck and production frontend build passed.
ESLint exited successfully with one pre-existing React Fast Refresh warning.
Ruff lint passed on changed Python files. Newly changed blocks were formatted
with the project Ruff formatter; whole-file format check still flags older
formatting in `journal.py`, `lifecycle.py`, `models.py`, `store.py`, and
`pipeline.py`, so no blanket formatting PASS is claimed. The final full-run
JUnit XML files and browser/source outputs remain private; no source-derived
text or screenshot is committed.

The full qualification preserved the protected original experiments and their
observations. No inference, retrieval, reindexing, Knowledge Memory capture,
production activation, merge or release operation was performed. Independent
SOL review remains pending.

## PF-BETA-R1 independent-review corrections (2026-12-18)

This bounded successor addresses IR-PFB-01 through IR-PFB-04 without changing
the companion architecture:

- Optional native-capture preflight or post-conversion validation failure is
  isolated from otherwise successful canonical ingestion. A parsed document
  produced by the one conversion is retained; preflight failure uses the
  ordinary parser exactly once. Required capture still fails closed.
- Managed sidecar inspection revalidates its capture receipt against the
  pinned receipt digest before using the sidecar.
- Companion availability is aggregated per desired document and verified
  binding. An unavailable new capture does not downgrade a valid retained
  binding for a reused parse; genuinely missing bindings keep the result
  partial.
- A flat native heading such as `1.1` remains an unresolved child when its
  numbered parent is absent; it is not promoted to a synthetic root.

Focused fault-injection and regression coverage passed **54 tests** across
`test_inspection_companion.py`, `test_source_inspection.py`,
`test_ingestion_pipeline.py`, and `test_source_native_navigation.py`.

The integrated managed-capture qualification used only the private synthetic
2,345-byte PDF (`SHA-256 2724425c5b5086f4b94be36d690c65854f68edeba6a2895a24c20e8eb0f0d073`).
The canonical add operation `wop_303e1255fb624cceac0198c92a46c555` produced
snapshot `snap_98d792d642b8ffcd4818ed8d9fab3f2dfdf738396175d0671a0a2e37d04a6ddb`
with one parsed document, three chunks, one native sidecar, and one capture
receipt. The final same-content reuse operation
`wop_da65fab14f8a48ffb6111788239171f2` retained that exact snapshot and the
verified structure, reused parsing/chunking/embeddings, and left the measured
conversion invocation count at **1**. An earlier intermediate reuse operation
reported `partial`; that exposed the mixed-outcome aggregation defect. The
corrected final reuse operation reports `available`. No second conversion was
used to reach either outcome.

The existing Sources UI was exercised in Chromium against the isolated
qualification server. It displayed the verified structure state, both
authored outline observations, `3/3` parsed headings represented, and the
native terminology table with its RSP/NMR row observations. The table rows
remain explicitly unresolved rather than presented as verified definitions.
The redacted browser receipt and screenshot digest are in the private
verification manifest; no source text or screenshot is committed.

### Matched backend regression qualification

The authorized starting candidate was `cf8aead361822cafbc072c921aef127a703e2000`.
Baseline and successor used the same Python 3.14.5 / pytest 9.1.1 environment,
test command, environment variables, model/test assets, and placeholder
Docling provisioning files. The two optional Torch-dependent modules were
excluded equally from both runs because Torch is not installed.

| Run | Passed | Failed | Skipped | Collected |
| --- | ---: | ---: | ---: | ---: |
| Starting candidate | 2,491 | 90 | 29 | 2,610 |
| Successor | 2,497 | 90 | 29 | 2,616 |

All **90 failure node IDs are identical** between the two runs; there are no
candidate-only or baseline-only failed identities. The successor adds six
passing tests. The exact shared node IDs, failure signatures, and each skip
identity/reason are retained in the private redacted manifest alongside both
JUnit records.

The shared failures are attributable to the same unavailable or stale
baseline inputs in both worktrees: 38 missing locked Gold authoring artifacts;
13 absent historical chunk manifests; 5 absent/stale D2 workspace artifacts;
8 stale engineering-evidence source hashes; 9 stale Slice 18D evidence
expectations; 12 unavailable optional imports (8 `huggingface_hub`, 2 `torch`,
2 `docling`); 4 existing conversation trace-terminalization failures; and 1
missing local CPU embedding artifact set. The 29 equal skips cover the absent
offline image, missing optional `onnx`/`torch` imports, unprovisioned local
exports and embedding assets, and the absent historical rerank artifact. The
excluded modules are `tests/unit/dense/test_dense_onnx_embedder.py` and
`tests/unit/test_cross_encoder_batching.py`; both require Torch during
collection. Failure identity equality is not an absolute suite pass.

The full frontend suite remains **512/512 across 60 files**; no frontend source
changed in this corrective slice. Typecheck and production build pass. ESLint
exits successfully with one existing React Fast Refresh warning. Ruff lint
passes for all nine changed Python files. The changed test file was formatted;
`ruff format --check` still identifies one pre-existing formatter difference
at `pipeline.py:874`, outside the changed hunk. `git diff --check` passes.

The private verification manifest records fixture, parsed/sidecar/receipt
digests, operation and snapshot identities, conversion counters, exact test
identities and exclusions, browser evidence, and before/after preservation
checks. Existing Demo A remained 28 files / 18,807,117 bytes with tree digest
`6390ec3bcb4968ca8b37d29947912c4a8eb24c763b4a379dc0975bce27f04682`; Demo B
remained 77 files / 1,103,175 bytes with tree digest
`403e561a971fa1677b098f83dc50c673645ec3dee586db00e925421cf52deff7`.
The original workspace at `127.0.0.1:8080` was not stopped or modified. The
isolated qualification server and browser were shut down after verification.

No retrieval or generation ran, and no production activation, workspace
mutation, Knowledge Memory capture, Gold Lab operation, merge, or release
occurred. Independent SOL review remains pending.

## PF-BETA-R2 independent-review corrections (2026-12-18)

The bounded successor closes the three remaining PF-BETA review edge cases:

- Optional capture now isolates failures while enumerating conversion warnings
  after the canonical parsed document has been constructed. A fault-injected
  parser test exercises the real parser boundary through `run_ingestion`: the
  optional path succeeds with one conversion and an explicit capture failure,
  while required capture fails closed. Neither path publishes a sidecar or
  receipt for the invalid capture; ordinary parser and source-identity failures
  remain outside this telemetry-only exception boundary.
- Companion completeness is determined from verified bindings for desired
  capture-relevant documents, not success-like status strings. Mixed outcomes
  remain partial when a desired document lacks a verified selected binding,
  including `existing_binding_retained`, `reused`, and
  `not_captured_reused_parse`. The positive retained-binding control still
  reports available, and no state sidecar is implicitly enrolled.
- Native-only numbered headings apply the document-local numbering safeguards.
  An unassociated `1.1` with no established parent remains unresolved while
  retaining its physical page; a `1.0` decimal root remains valid when that
  convention is corroborated by the same document.

The focused enrollment, source-inspection, ingestion, and navigation suites pass
**61 tests**. Ruff lint, Ruff formatting checks on the six changed Python files,
and `git diff --check` pass.

The matched backend command and assets were held constant against exact starting
candidate `cf1ab90e22ceed5f9a702f3f9d993a0ef8caf02d`: Python 3.14.5, pytest
9.1.1, the project environment, matching tokenizer and Docling test assets, and
the same built frontend asset. The two Torch-dependent collection modules were
excluded equally. The starting candidate records **2,497 passed, 90 failed,
29 skipped** (2,616 cases); the successor records **2,504 passed, 90 failed,
29 skipped** (2,623 cases). All 90 failed node IDs and all 29 skipped node IDs
match exactly; the seven added regression cases pass. This is not an absolute
backend-suite pass and does not resolve the inherited failures.

Demo A/B artifacts, the prior synthetic browser walkthrough, protected
experiments, and the R1 verification manifest remain unchanged. The browser
walkthrough was not repeated because this corrective changes no UI and the
existing integrated capture evidence remains applicable. No model inference,
source publication, retrieval, reindexing, production activation, workspace
mutation, Knowledge Memory change, Gold Lab operation, merge, or release was
performed. Independent SOL review remains pending.

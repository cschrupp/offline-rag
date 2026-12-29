# Deterministic terminology acquisition — WP1–WP6 handoff

## Disposition

Provider-free implementation and the frozen 24-question retrieval comparison are ready for independent review on `research/terminology-acquisition`. This is development evidence, not an independent efficacy qualification. No generation or query-rewriter provider was called. The separate six-question KDV regression stopped at its 30-minute local execution ceiling after four cells; the remaining twenty cells were not run.

The existing accepted research baseline is `63b2b1c0ec97b80653008fb969f5f1b1e9766aa6`. The experiment was bound to one immutable revision-10 snapshot, all 20 selected sources and 6,799 indexed passages. Recovery remained disabled. C3 and terminology acquisition were disabled by default in product configuration.

## Implementation

The implementation adds deterministic, source-bound terminology candidates to the existing retrieval and context assembly path. It does not add another query engine or index. The canonical direct dense/BM25/RRF/BGE path remains the source of protected direct anchors. Complementary child candidates are admitted through the existing bounded context assembler. Candidate terms are search hypotheses only; they are not generation evidence or validated semantic meanings.

The source scan reuses parsed artifacts and existing native dictionary projections. It verifies parsed-artifact checksum, source identity, parse configuration, snapshot, chunk set and source scope. Workspace-native candidates additionally require a verified inspection-companion binding, current source version, parsed digest and native-sidecar digest. Ranking is versioned as `term-value-idf-exact-corroborated-orthographic-v1`; acquisition/interleave is `terminology-complement-interleave-v1`. The deterministic ceilings are 128 documents, 25,000 parsed blocks, 100,000 term records, 100,000 child-mapping edges and 30 nominees per channel, with 30 unique complementary nominees total when C3 and terminology are both enabled.

The source scan found 23,021 parsed blocks and 62,438 candidate records over the 20-source scope. The pinned snapshot had zero enrolled native-structure sidecars, so this comparison exercised parsed-text occurrence and explicit-definition candidates, not native dictionary rows. The new path does not provide complete semantic acronym/mnemonic interpretation, synonym resolution, or a persisted comprehensive profile.

## Frozen comparison results

All four arms used the same exact query population, snapshot, 20-source scope, raw-query-v1 dense encoding, technical-v1 lexical analyzer, RRF-v1 (`k=60`), BGE reranker revision, direct reranker input ceiling of 30, child-only context, and 6,000-token context ceiling. Recovery, generation and rewriting were off. The reference freeze contains 96 source-verified reference children across 24 questions.

| Arm | Acquisition | Reference children in assembled evidence | Questions with any reference | Questions with all references | Mean / max context tokens |
| --- | --- | ---: | ---: | ---: | ---: |
| T0 | Direct retrieval | 16/96 | 12/24 | 6/24 | 1,134 / 1,976 |
| T1 | Direct + C3 | 29/96 | 20/24 | 8/24 | 4,844 / 5,986 |
| T2 | Direct + terminology | 65/96 | 23/24 | 14/24 | 4,824 / 5,991 |
| T3 | Direct + C3 + terminology | 60/96 | 23/24 | 14/24 | 5,650 / 5,998 |

The underlying dense, lexical, fused and direct BGE candidate observations were identical across the four arms: 11/96, 24/96, 23/96 and 23/96 reference children, respectively. The direct top-five anchor identities matched T0 in all 24 question groups. The assembled-evidence differences therefore measure the complementary acquisition and context-budget stage, not a change to the direct retrieval ranks. T3's combined nomination ceiling did not outperform terminology-only on this population.

Across T1, the 720 recorded C3 nomination entries included 81 direct overlaps, 633 assembled nominations and six nonfits. T2 recorded 544 terminology nomination entries: 61 direct overlaps, 322 assembled and 161 nonfits. T3 recorded 720 C3 nominations (including nominations stopped by the direct budget) and 315 terminology nominations; 228 terminology nominations assembled and 87 did not fit. All totals are development-set observations, not general recall estimates.

Observed mean / median assembly-path latency was 15.9 / 9.0 seconds for T0, 37.2 / 32.2 seconds for T1, 3.1 / 1.2 seconds for T2 and 10.8 / 6.5 seconds for T3. These timings are descriptive only: arms ran sequentially, exact-identity retrieval/reranker reuse was available, cold and warm costs were mixed, and per-cell reuse counters were not present in the retained observation rows. No comparative latency or compute-efficiency claim follows. The configured reranker device was CUDA with batch size 16 and consecutive batching; per-cell GPU telemetry was incomplete.

The exact original singular MReX sentinel completed T0–T3 in the separate KDV set. Those four cells remain retained as a partial historical regression. The next KDV cell was interrupted when the execution cap was reached; its failure is in the append-only attempt ledger and it is not counted as a completed observation. No authority is inferred to resume it.

The frozen plan retains SHA-256 identities for the code used in the retrieval execution. After that execution, tokenizer-backed API regressions exposed that the new checkpoint and extra-record arguments were being passed through the disabled product path. The final candidate now supplies those optional arguments only while terminology acquisition is enabled; the deterministic fixture also uses an identifier spelling recognized by the existing extraction contract. The matrix calls the snapshot-bound assembler directly, so those API-boundary corrections did not change its retrieval observations. The remaining post-execution changes in the assembly path are formatting-only.

## Qualification

- Focused provider-free suite with the verified local tokenizer artifacts: **90 passed**, zero skipped, one existing Starlette/httpx deprecation warning.
- Ruff lint on all changed Python files: passed.
- Ruff format check on eight changed/new Python files: passed. The two other touched legacy modules have the same existing whole-file formatting differences on baseline and candidate; no unrelated reformat was applied.
- Full backend runs, before restoring the ignored tokenizer artifact: baseline `63b2b1c` **2,083 passed / 67 failed / 490 skipped**; candidate **2,095 passed / 67 failed / 492 skipped**. All 67 failed test identities are shared; there are zero candidate-only failures. The 14 added test cases account for 12 additional passes and two skips in that unprovisioned run. Focused requalification with the exact tokenizer artifact then executed the relevant API tests successfully.
- The shared backend failures include missing local Docling/model/corpus artifacts, pinned evidence/exporter fixture drift and existing API/container/preflight assertions. The private JUnit XML and console records preserve exact identities and details. This is not an absolute backend PASS.
- `git diff --check`: passed.

The tokenizer marker and cache were copied from the previously qualified ignored local artifacts into both isolated worktrees; the pinned SHA-256 values matched. No dependency or tracked model asset changed.

## Primary evidence and audit access

The current WP1–WP6 experiment was retrieval-only; it produced no LLM prompt or response. Its exact question strings, source-bound passages, branch candidates, BGE observations, assembled context, frozen plan and interrupted-cell ledger are retained privately. Historical SP02 and KDV model interactions are preserved in the private audit package, with missing historical provider response bodies explicitly identified rather than reconstructed.

The local audit ZIP contains the frozen plan, full retrieval observations, append-only ledger, question/reference freeze, source inventory, Qdrant clone manifest, runner scripts, matched backend outputs, and byte-identical nested KDV-06C and SP02 forensic archives. Its index records exact archive checksums, the KDV archive's 226/226 and 169/169 checksum verification, and SP02's 350/350 package-artifact verification from its embedded evidence manifest. Source-derived content remains outside Git.

## Remaining dependencies

This increment does not validate semantic correctness of extracted meanings, comprehensive acronym/mnemonic coverage, cross-document sense resolution, or answer quality. It does not implement generated semantic profiles or query rewriting. Independent efficacy on previously unseen terminology, ambiguous names and cross-document cases remains necessary before any promotion. C3 and terminology acquisition remain disabled by default; no production activation, index mutation, workspace mutation, protected Gold Lab change, merge or further provider execution is part of this handoff.

## IR-TERM-01 corrective closeout — 2026-12-29

The retained 96-cell development matrix was not rerun. Its observation file, frozen question/reference set, snapshot and chunk manifests were reverified before analysis. The analysis produced a question-by-question T0–T3 membership comparison from the original retained observations and source-bound snapshot. Exact query strings, reference IDs, per-arm context use, gains/losses, terminology match evidence and source-occurrence excerpts are in the private review package; the analysis is descriptive and does not declare reference membership equivalent to relevance or answer quality.

Across the paired arms, T0→T1 gained 13 reference-child memberships and lost none; T0→T2 gained 49 and lost none; T0→T3 gained 44 and lost none; T1→T2 gained 38 and lost two; T1→T3 gained 33 and lost two; T2→T3 gained none and lost five. Four T2-only references were nominated by T3 but did not fit the 6,000-token context. One additional T2-only reference is absent from retained T3 nomination records; its precise pre-interleave position is unavailable, so it is reported as a retained nomination-stage omission rather than attributed to a particular policy rule. Additional assembled passages outside the frozen reference set remain unadjudicated for relevance.

The retained terminology records include 755 exact-identifier matches and 83 value-overlap matches. In a source-bound post hoc classification of mapped term-record/child pairs, 830 had an exact occurrence-local child context and 1,119 were only associated through a shared source block. These are pair counts across queries and arms, not unique passage counts. Source excerpts and matching record identities are retained privately.

IR-TERM-02 was investigated without changing ranking or allocation. In T3, 21 dual-channel nomination observations identify both C3 and terminology but retain no terminology `record_id` or `match_kind`. Each has a same-child T2 terminology nomination with those fields present. This is an observation-lineage omission in the retained dual-channel trace; it is not evidence of a changed rank or allocation and is not corrected in this increment.

### Ceiling enforcement correction

The base snapshot record scan and workspace-native projected records now share one 100,000-record ceiling. Base records fail before an over-limit append; native projection receives only the remaining capacity and checks before constructing the next record. Lookup rejects combined base-plus-native records above the ceiling before query scanning. Document/block and child-mapping ceilings are checked during their respective scans; lookup and each complementary input channel reject nominee counts above 30 before candidate processing. Exact-boundary and overflow cases, early-stop behavior, disabled-feature compatibility, and the combined base/native case are covered by provider-free tests. Ranking, stable tie-breaking, provenance checks and allocation order are unchanged.

The analyzed matrix used 62,438 records, 23,021 parsed blocks, up to 30 terminology nominees per query, and at most 602 mapped children. It is below the newly enforced ceilings; the correction therefore does not invalidate or require replay of the retained 96 cells.

### KDV continuation status

Four of the separate six-question KDV retrieval-only cells remain completed and preserved. They include the first cold T0 MReX cell (409.9 seconds total, with 399.4 seconds in reranker inference) and three cached treatment cells. The next cell's interrupted attempt remains in the append-only ledger and is not overwritten or counted as complete. Twenty cells remain outstanding; none were run during this correction. Based on those observations and the broader 96-cell timing distribution, a continuation budget of up to 20 cells and 30 additional wall-clock minutes is proposed. A rough feasibility estimate is approximately 12 minutes if the cold reranker cost is incurred once and warm execution resembles the retained matrix; it is not a guarantee. The continuation requires explicit Human authorization and must preserve the four completed cells and interrupted attempt.

### Scalability observation

The current snapshot-bound index construction scans verified parsed artifacts once and builds the block-to-child mapping in memory. The query path then scans in-scope records to construct corroborated variants and document-frequency statistics, tokenizes each record's values for scoring, and maps ranked records to children. Native sidecar projections are resolved and converted into bounded extra records through the existing workspace path. Snapshot-scoped pretokenized value sets and term-frequency statistics are possible reuse candidates inside the existing cache, but should only be materialized if measured query cost warrants them and must remain bound to snapshot, source scope and ranking-contract identity. No new persistent index or cache was implemented.

### Corrective qualification and evidence custody

The focused provider-free terminology, complementary-evidence API and hybrid retrieval suite passed **47 tests** with one existing Starlette/httpx deprecation warning. A matched full-backend run used the verified Python 3.14 project interpreter and identical tokenizer artifacts in detached predecessor `ad968971` and the corrective worktree. The predecessor recorded 2,568 passed, 79 failed and 7 skipped; the corrective worktree recorded 2,579 passed, 79 failed and 7 skipped. All 79 failed test identities and all seven skip identities/reasons are shared. Sixty-eight shared failures have matching normalized failure messages; eleven retain the same failed test identity and exception category but include run-generated IDs, object addresses, set rendering, or other per-run output variation. The corrective worktree adds eleven passing test identities. There are no candidate-only failed test identities. This is baseline-relative parity, not an absolute backend PASS.

An earlier baseline run without the tokenizer files is preserved separately and is not used for this attribution. Ruff lint passes for all changed Python files; Ruff format check passes for `terminology.py` and the updated test module. `query.py` retains eight pre-existing format differences in both predecessor and candidate; the only reported line shifts are from the new import, and no unrelated whole-file formatting was applied. `git diff --check` passes. The correction made no provider submissions. Exact baseline/candidate identities, failure details and skip reasons are retained in the private review package.

The private package includes the complete retained WP1–WP6 audit archive (including the prior KDV-06C and SP02 primary-evidence archives), the source-bound paired analysis, manifests and qualification results. The 96-cell retrieval matrix itself has no LLM prompts or responses. Historical model prompts and verbatim responses are available within the nested primary-evidence archives, with the previously documented SP02 raw-response gaps preserved rather than reconstructed. Confidential source-derived evidence remains outside Git.

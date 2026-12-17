# Semantic Profile redesign — implementation and qualification plan (SP01–SP10)

**Date:** 2026-12-13
**Status:** Proposed phased delivery plan; Human-endorsed direction, not live execution, implementation or production authority.
**Research baseline:** `53c4eccc6857762779f268dcca3e89303dc284a7` on `research/ssc02-04`.
**Design:** [Semantic Profile V2](SEMANTIC_PROFILE_V2_DESIGN.md); [References](REFERENCES.md), SSC-REF-01–22.
**Workstream:** existing seneca-4ip / seneca-4ip.1. SP01–SP10 are proposed work-package identifiers, not newly created Beads issues. Link to seneca-cw2 (recall), seneca-8yh (diagnostics), seneca-opd (runtime residency/cost). Preserve previous SSC evidence and all frozen Gold Lab artifacts.
**Historical result:** [MReX closeout](evidence/semantic-catalog-candidate-acquisition/SSC_CLOSEOUT_AND_GOLDLAB_PROPOSAL.md) remains negative for target acquisition. No attempt to rescue the known target by tuning is included.

**Current authority (2026-12-16):** The post-forensic revision 2 deterministic increment is authorized on `research/ssc02-04`. Execute PF00 → PF01 → PF02 → PF-BETA, using Beads `seneca-4ip.5` → `.6` → `.7` → `.8`. Preserve the prior SP02/G1 history: the fixed G1 experiment is **incomplete and retired**, not resumed. No provider inference, source transmission, embedding, retrieval, reindexing, reconversion, OCR, workspace publication, or Gold Lab execution is authorized. PF03A, PF03B, PF04, PF05, and PF06A–D remain deferred as recorded in Beads.

## 1. Objectives and sequencing

Make source identity, document meaning, technical terminology and navigation reliably available before changing retrieval. The discovery representation should be concise; the acronym/mnemonic inventory must be comprehensive over inspected content, independently searchable, and preserve contextual meanings and occurrences. The authoritative source remains the only evidence for grounded answers. Improve ordinary retrieval first; conditional rewrite is a secondary benefit. Keep provider-independent deterministic processing where possible.

Delivery dependencies:
SP01 contract -> SP02 matched-run preparation -> SP03 source-based model comparison -> SP04 ingestion/custody -> SP05 source inspection -> SP06 document catalog -> SP07 document-aware retrieval -> SP08 conditional recovery -> SP09 qualification -> SP10 integration/release.
SP05 UI wireframes and SP04 deterministic fixtures can be prepared after SP01, but final pipeline/prompt decisions depend on SP03. SP07 may be qualified independently of SP08; avoid delaying a proven first-pass improvement on an unproven recovery path.

There are four principal Human decision points, not one review for every minor implementation step:
- G1: accept the schema, source bundle, experiment protocol and specific provider/data transmission/call budgets before any model run.
- G2: accept source-level quality comparison and chosen pipeline before broad ingestion or UI integration. Separate authorization for each intended live enrichment scope.
- G3: accept the library audit, controlled retrieval design and engineering results before independent scientific execution and expert assignment issuance. Freeze actual workload and promotion criteria.
- G4: accept scientific results, migration/operational readiness and release scope before defaults, merge, deployment or packaging distribution.
Within authorized work packages, deterministic fixes/tests and private fixture-based qualification may proceed without repeated minor handoffs. Stop on scope drift, artifact mismatch, unrecoverable contract failure, budget exhaustion or unauthorized transmission. Preserve unsuccessful observations. No automatic live retry, model substitution, broad reingestion, production setting change, or frozen experiment mutation.

## SP01 — Formal contract and deterministic reference layer

Deliver a strict typed contract (Pydantic plus exported JSON Schema), profile envelope, per-product schemas, semantic invariants, canonical serialization and versioned prompts/representations. The V2 product name must not collide with existing `semantic-source-profile-v2` or `semantic-source-profile-enriched-v2`. Proposed new schema: `semantic-source-profile-discovery-v1`. Retain original schema readers, IDs and artifact bytes; no reinterpretation/migration by relabeling.

Inspect existing `src/offline_rag/ingestion/semantic_catalog.py` (ProfileField, SemanticSourceProfile, SemanticCatalogStore, identity, structural extraction), `semantic_enrichment.py` (provider adapter, exact counting, checkpoint store, budgets) and `app/workspace/semantic_catalog.py` (catalog resolution/selection and rewrite packing). Reuse rather than fork shared source/parse/provider abstractions. Introduce an explicit contract-dispatched reader and qualification-aware catalog selection, since current find_profile_for_source can select newer artifacts and load_or_build_semantic_catalog can create a successor catalog. Explicitly pin source/profile IDs per experiment and make discovery-contract adoption opt-in. Legacy behavior must remain unchanged when not enabled.

Define:
- document discovery record and compact rendered view; distinguish source title from derived search title and actual subject from incidental mention;
- source-authored TOC, heading tree, glossary and index, normalized navigation and locators; distinguish printed page from PDF page, extract from infer, preserve original parser tree even when corrected navigation is derived;
- term, contextual sense and source occurrence entities: exact spellings, kind, source expansion, meaning, quantity/units, equipment/revision/mode applicability, aliases and evidence. Acronyms and mnemonics required; unknown meanings retained. No arbitrary inventory cap. Separate units/part numbers/code categories and disallow false alias merges. External mapping separately qualified;
- field-level evidence and status semantics; missing vs unavailable vs inspected-not-found vs omitted vs conflicting; coverage per product and source span; quality review independent of schema validity;
- raw extraction evidence, normalized profile identity, generation receipt and reviewed qualification as separate immutable records. Hash semantic content and necessary source/contract identity separately from operational receipts/timestamps; preserve legacy hash algorithms;
- deterministic candidate identifier extraction from source text/tables/glossaries, with spans and occurrence IDs. Regex candidate matches are not authoritative acronym/mnemonic classifications. Support mixed case, digits, punctuation and context; avoid relying only on uppercase detection.

Deliver fixtures for multiple meanings of the same identifier, same meaning with many occurrences, same label across vendors, unknown definition, conflicting expansions, partial processing, absent glossary, broken heading hierarchy, tables, invalid locator, duplicate record, stale version, external mapping mismatch and input injection text. Use synthetic content, not proprietary manual excerpts in Git.
Acceptance: deterministic schema/round-trip/identity and invariant tests; precise field budgets and evidence policy; no false claims of completeness; legacy artifacts readable with unchanged identities; no inference needed.

## SP02 — Matched frontier/local experiment preparation

Use the exact authoritative MReX source and identity-checked parsed artifact, not the previous model profile. Prior source version and parse may be reused if verified against the pinned manifest. Create a private export of all permitted page/block-labeled text and tables, source-authored TOC/glossary/index, deterministic identifier candidates, and a manifest with source, parse, bundle, prompt, schema and partition digests; report omitted/unreadable spans. Authorize proprietary source sharing explicitly before frontier execution; keep original content, literal prompts and generated metadata out of Git.

Design a shared staged task: discovery first using a complete source or identical document partitions; concise navigation; terminology discovery and source-supported resolution; consolidation. If one model cannot fit the source, partition both identically with exact per-provider framing/output/safety counts. Do not impose the old per-section exhaustive extraction contract. Freeze budgets/call caps from measured preflight, not estimates alone. Separate raw model responses from deterministic normalization, using identical normalization for both arms. Include stop/repair rules and input isolation. No previous MReX profile, target question, target locator, retrieval ranks or other model output in either prompt. A fresh isolated frontier session or approved endpoint is preferable; current review context is contaminated. No silent use of PDF images by one arm only; compare text-equivalent inputs first.

Prepare an independent source-derived reference: critical identity/applicability, major topic list and a reviewed terminology reference (exhaustive if practical, otherwise a fixed stratified sample and clearly scoped recall denominator). Include table-based curve identifiers, acronym expansions, operational parameters, ambiguous senses and source occurrences. Record evidence; do not use either generated output as ground truth. Blind model labels where practicable. Export a common response schema and instructions for the frontier session and local runner. Provider-free dry run, synthetic schema/validation and exact tokenizer/context checks are deliverables before G1.

## SP03 — Model comparison and profile quality gate

After G1, execute exactly the authorized matched profile-generation plan for GPT-6.2 (or explicitly identified frontier model) and verified local Qwen4, independently. Record actual model/runtime identity, reasoning settings where known, local quantization/context/template and generation configuration. Record unknown frontier sampling, tokens or infrastructure details as unavailable, not invented. No repeat to obtain favorable results. Preserve both raw and normalized artifacts, per-stage receipts and omission records. If a frontier session cannot support the exact structured-output mode, report mode differences; distinguish matched model/workflow comparison from separately labeled best-achievable capability.

Compare both new profiles against the independent reference; use old MReX profile only as a historical third representation for descriptive comparison, not as model input or reference truth. Report precision/recall on reviewed reference denominators separately for label, contextual sense and occurrence; unsupported expansion rate; correct-definition/applicability/unit rate; conflict and duplicate rate; abstract atomic assertion support and major-topic coverage; navigation hierarchy and source locator correctness; profile size and token use by product; generation calls/time/cost/failures. Distinguish unknown expansions from false expansions, unreviewed from wrong, source-grounded from externally mapped. Show concrete paired errors and missed terms. Do not assert source-wide recall from a sample lacking a complete reference.

Proposed hard engineering gates: valid strict envelope; all supplied evidence IDs in scope; no unreported processing omissions; all critical identity/applicability values reviewed and supported or explicitly unknown; zero known unsupported critical claims or incorrect accepted technical definitions. For this pilot, report graded metrics and decide acceptable noncritical coverage/precision with the Human before scaling; do not invent universal thresholds or automatically prefer frontier quality. If frontier and local both fail a dimension, examine schema/task/source/parser first. If frontier materially outperforms local, consider a smaller task decomposition or targeted local repair in a separately matched follow-up, then approved frontier assistance only where justified. Prefer local operation if it meets accepted requirements. No retrieval experiment in this phase.

## SP04 — Production-shaped but inactive ingestion implementation

After G2, extend existing processing lifecycle rather than build a parallel ingestion service. Reuse verified ParsedDocument, provider adapter, settings, private checkpoints and canonical stores. Stage deterministic extraction, discovery, navigation, terminology candidate discovery/resolution, consolidation and validation. Discovery is an independently usable product, but mark the aggregate partial if other required products are incomplete. Build a qualified successor rather than mutate source or profile. Cache by source/parse/schema/prompt/model/partition/config identity; reuse exact stage outputs only. Input/response framing, output limits, provider error classes and redacted durable diagnostics; budget accounting before dispatch; preserve failed output, resumable checkpoint and cancellation. No endless schema retries.

Use deterministic merge for duplicate observations; semantic merge only with compatible sense/context and source support. Preserve conflicts and unknowns. Host generates IDs/counts/receipts. Scope checks precede generation and publication. Explicit staging vs accepted profile binding; atomic persistence, integrity checks, recovery from interruption, idempotency, concurrent jobs and stale-source invalidation. No inference in a read-only GET or automatic historical catalog promotion. No automatic provider network changes.

Tests: all SP01 fixtures plus mock provider schema failure, partial stage, timeout, malformed output, truncation, out-of-scope citations, prompt injection, attempt cap, cancellation, cache mismatch, crash/resume, concurrent publication, source replacement, disk fault, fallback, no implicit activation and preservation of legacy behavior. Actual model integration only in approved narrow scope.

## SP05 — Sources UX and terminology lookup

Extend existing source inspection surfaces and APIs, not a second application. Default view: actual/derived title, manufacturer/revision/type, scope abstract, main subjects, applicability and profile status. Navigation view: source TOC/section descriptions and jump to original location. Acronyms and Mnemonics views: exact and normalized lookup, type filter, meaning, units, tool/revision/mode, occurrence locators, provenance and unknown/conflicting/reviewed indicators; support same label with distinct senses. Keep term occurrence counts separate from definitions. External mapping status visible. Quality view: coverage per product, omissions, validation state, profile version, compare/correction history and regeneration options only under authorized action. Corrections create successor/overlay with custody, not edits to original source or sealed profile. No full 60k-token metadata dump as default.

Qualification: fixture-based backend/API and frontend tests, usability walkthrough on desktop/mobile narrow width, pagination/virtualization for long inventories, source opening and version/scope checks, no model call from viewing. Keep generated metadata clearly distinct from source evidence.

## SP06 — Document catalog and library audit

First audit read-only actual current workspace inventory versus historical rev10 20-source selection (Human reports 21 today). Record exact current snapshot and selected document/source versions, titles, source text size, section/child counts, existing profile status, and direct source-supported NMR mentions/topics. Report substantive NMR documents separately from incidental mentions; don't assume three. Inspect within-source original passage ranks as diagnostic only with separate authority; do not tune known MReX case.

After quality approval, enroll a small diverse set of representative documents, e.g. instrument manual, reference textbook, QC manual, then remaining selected library only under explicit call/time/storage budget. Stage document-discovery output for all first; complete mandatory terminology and navigation for approved scope and expose omissions. Avoid asymmetry when claiming description efficacy. Measure input/output costs and review workload, cache reuse and source/profile compression (compare same text representation). Each source profile bound to immutable source and parse; build new sealed catalog identity over exact approved profiles, no implicit latest pointer or active passage index change. Use snapshot-bound catalog store and preserve old catalogs. Implement independently searchable document discovery and typed terminology lookup with field-aware lexical/dense views; section view from validated navigation. Reuse compatible embedding vectors, not incompatible text/contract hashes. Maintain separate lexical statistics; no document keyword broadcast to every passage.

Acceptance: all selected documents accounted for, profile quality verified according to G2 criteria, version/scope integrity, distinct structural-only vs enriched coverage, measured indexing/storage costs and document-level source discovery evaluations on predeclared questions. Keep global passage indexes unchanged.

## SP07 — Document-aware acquisition, no LLM

Extend canonical hybrid retrieval before BGE, opt-in. Preserve direct dense+lexical+RRF path as a recall-protecting control. Compare raw and registered model-query-prompt-v1 query encoding, direct only vs document discovery aided, section/terminology assistance as separate incremental arms. Document relevance may prioritize or nominate scoped original passages; no hard document exclusion. Search terms/definitions and exact identifiers with context; related concept is not synonym. Map nominated records to original eligible child IDs with explicit document/section/occurrence scope. Use existing vectors for bounded local scoring; one final deduped pool, fixed BGE budget 30 initially, original question/text for BGE and unchanged evidence assembler. Preserve both provenance paths and log displacement/overlap. New allocation policy must define how the complete shortlist can influence final candidates (or explicitly measure saturation); top-10 vs top-30 rank-first is not necessarily a meaningful contrast when six slots saturate early. Predeclare thresholds/weights/limits on development cases other than known MReX target, not adjust to target outcomes. Do not introduce another evaluator or hardcoded term aliases.

Measure document relevance/rank, within-document vs global passage rank (oracle scope is diagnostic, not production), stage admission, original evidence coverage, new vs displaced relevance, latency and storage. Use cached exact observations and compare stage-wise before/after BGE. Separate retrieval efficacy and device/runtime costs under seneca-opd. Retain historical indexes/config and disable path equivalence tests. Controlled isolated engineering execution requires authority before real corpus retrieval.

## SP08 — Conditional query reformulation

Only after SP07 and profile quality are understood. Reuse existing R2 eligible insufficiency, one bounded recovery slot, deadline, scope, original-question reranking, grounding and terminal publication rules. Compact discovery rows for every selected source when feasible; rank section/terminology records for optional detail with independent policy ID and exact rendered token budget. Do not inherit nomination top-10 count or select from failed passages alone; no serialized JSON substring scoring. Preserve original intent and distinguish alternate plausible senses, explicit ambiguity and unknown terms; do not force source, manufacturer or a known answer. Model cannot treat metadata as evidence. Preserve no-rewrite initial result and original/recovery provenance.

Start with offline packing/exposure metrics, then separately authorized matched generic vs catalog-aware rewrite experiments on fixed initially eligible populations. Keep 16,384 operational ceiling for comparison unless separate capacity experiment justified; compare actual input, prefill, decode, latency, failure and answer quality. No automatic increase to 96K/128K. Test scope, failure and disabled inertness, deadline/slot, source leakage, intent drift, correct abstention and no premature memory capture.

## SP09 — Independent scientific qualification

Revise rather than execute the held six-arm Gold Lab proposal. Freeze profile-quality gates, population, source/profile/index identities, retrieval configurations, reference relevance, answerability and metrics before outcomes. Keep MReX and already-inspected Slice 9 cases historical/development only. Select representative independently authored questions (terminology mismatch, mnemonic/acronym, ambiguity, ordinary, compound, unsupported). Distinguish document discovery, section/term contribution, encoding, reranking and R2; minimize arms by reusing identical stage observations. Preflight actual deduplicated candidate-union and reviewer workload; approve before issuing assignments. Use existing Question Check, Review Runs, blind evidence judgments, applicability, consensus/adjudication and Results. No new reviewer/evaluator or edits to frozen FTE. Judge source coverage separately from evidence and answer quality; unsupported cases outside ordinary recall aggregates; unjudged not zero. Report paired family-level effects/uncertainty, pooled recall limitations, relevant displacement, failure/deadline rates, latency and cost. Predefine acceptable quality/cost/regression thresholds and zero scope/custody leaks; exploratory pilot not automatic promotion.

## SP10 — Integration, migration and release

Only after G4: selected opt-in capability, migration/compatibility plan, rollbacks to previous active profile/catalog/retrieval identities, preserve historical artifacts. Full backend/frontend regression, scientific custody and packaging independence; test local provider availability, no-provider fallback, source replacement, partial profile, interrupted processing, installation/upgrade/uninstall and resource constraints. Document settings, default selection, profile regeneration/correction and provenance UX. No unreviewed configuration changes, merge, deploy or distribution. Resume clean-host packaging qualification when architecture stabilized, not because this research reopened Gold Lab. Maintain operational telemetry without logging proprietary content. Record accepted commit, tests, limitations and release decision.

## Delivery and handoff discipline

One consolidated engineering handoff per principal gate or coherent work package, with candidate commit, exact artifacts/digests, reported vs executed tests, actual observed costs, limitations and requested authority. Keep references in REFERENCES.md and cross-link existing backlog/roadmap; register SP tasks in canonical Beads only when explicitly implementing planning changes. No scope implied by documentation commit.

**Historical next-work statement (2026-12-13):** The prior SP01–SP02/G1 preparation language above records the then-current proposal only. It was superseded by the 2026-12-16 post-forensic revision 2 and is not an instruction to resume G1.

**Current immediate work (2026-12-16):** Complete the deterministic PF00 source survey and documentation consolidation; implement the outline-first PF01 projection; implement native-cell-bound PF02 source-authored terminology; then integrate both products in the existing Sources workflow under PF-BETA. The machine-readable survey inventory is kept in private qualification custody; its aggregate report is [PF00_CORPUS_STRUCTURE_SURVEY.md](evidence/semantic-profile-v2/PF00_CORPUS_STRUCTURE_SURVEY.md). Existing source, parse, native sidecar, profile, passage, index, workspace, Knowledge Memory, and Gold Lab identities remain unchanged. The complete accepted revision 2 decisions and verified Appendix B.3 observation are in [SEMANTIC_PROFILE_V2_DESIGN.md](SEMANTIC_PROFILE_V2_DESIGN.md).

## PF-BETA — Deterministic source inspection and lifecycle closeout (2026-12-17)

Implementation is complete on the authorized `research/ssc02-04` branch and
awaits independent review. The increment extends the existing Sources page,
workspace lifecycle, managed ingestion, immutable artifact storage, and
publication coordination. It adds an inspection companion with independent
identity, explicit existing-sidecar enrollment, and a disabled-by-default
fresh-PDF-conversion capture option. Full evidence and limitations are in
[SP02C/PF-BETA qualification](evidence/semantic-profile-v2/SP02C_NATIVE_STRUCTURE_AND_TERMINOLOGY.md#pf-beta-integrated-closeout-supplement-2026-12-17).

### Narrow release dependency inventory

The release baseline was verified as `origin/main` at
`3c8350cef54066f9853d1b8a3b288eca1643f6f8` on 2026-12-17; it is an ancestor of
the implementation starting revision `bdb872e162ef86a735d1555f753dbb0c00a52de2`.
This inventory identifies the beta dependency closure only. It is not a
release branch or merge authorization.

| Beta dependency | Release-baseline equivalent / integration note |
| --- | --- |
| `src/offline_rag/ingestion/docling_structure.py`, `native_capture.py`, and the bounded changes to `docling_parser.py` | Reuse the baseline Docling parser and existing processed-artifact custody. The native sidecar/capture receipt are additional immutable artifact types; they do not redefine `ParsedDocument`. |
| `source_native_navigation.py`, `source_native_terminology.py`, and the source-bound portions of `semantic_source_analysis.py` | New deterministic projection/analysis code. Keep only behavior needed by the Sources inspection contract. `semantic_source_analysis.py` currently imports common locator/term types and the deterministic seed from experimental `semantic_profile_discovery.py`; this is the main avoidable release dependency. Before a narrow integration candidate, extract only those shared source-evidence primitives into an appropriately owned deterministic module and leave model-facing SP02 contracts out. |
| `app/workspace/inspection_companion.py`, `inspection_enrollment.py`, and `source_inspection.py` | New immutable companion, enrollment, and read-only service seams. Reuse baseline workspace records, snapshot resolver, publication registry, source vault, artifact writer/verifier, leases, mutation coordinator, and operation journal. |
| Bounded changes to `app/workspace/models.py`, `store.py`, `journal.py`, `lifecycle.py`, `app/ingest.py`, and `ingestion/pipeline.py` | Extend existing workspace persistence, managed-operation policy, rollback/recovery, and one-conversion parser path. Preserve the baseline's disabled-by-default behavior and publication transaction. |
| Bounded changes to `api/workspaces.py` and `WorkspacePage.tsx`; `SourcePreview.tsx`; API client, query keys, idempotency and types | Extend the existing workspace source-inspection API and Sources UI. Keep the existing PDF preview/page navigation and refresh primitives; no second application or state-management framework. |
| Focused tests for capture, companion custody, navigation, terminology, API, lifecycle and UI | Add beside existing parser, workspace, ingestion, source-inspection, and frontend tests. Include the OpenAPI route in the existing explicit route contract. |

Research-only paths to exclude from a beta integration candidate include
`semantic_enrichment.py`, SP02 task/experiment/execution/materializer modules,
model-facing SP02 schemas and their exporter, adaptive tool-execution code,
catalog-aware research retrieval representations, G1 diagnostics, private
qualification packages, and their launchers. Existing baseline semantic
catalog/recovery functionality remains untouched. No runtime dependency or
lockfile change is required. The narrow shared-type extraction above must be
reviewed as part of preparing an actual release candidate; until then, this
inventory is the dependency assessment, not permission to merge the research
branch.

### Current operation boundary

PF-CLOSEOUT, PF-ENROLL-01, PF-ENROLL-02, and the integrated qualification are
implemented and privately demonstrated. Review issues remain open pending
independent acceptance. Existing MReX source/parse/sidecar enrollment ran in a
disposable copy and preserved its retrieval snapshot and indexed artifacts.
One separate synthetic PDF was ingested once with native capture during the
fresh conversion; a later managed replacement reused the parse/chunk/vector
artifacts and carried the verified companion without another conversion.
Neither demonstration used generation. G1 remains incomplete and retired;
PF03+ and any production activation remain separately gated.

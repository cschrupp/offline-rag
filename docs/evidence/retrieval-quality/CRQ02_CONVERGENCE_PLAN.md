# CRQ follow-on — bounded retrieval quality to Semantic Profile convergence

**Date:** 2026-12-21. **Disposition:** Human requested planning and Beads registration; this record is a proposed dependency-ordered delivery plan, not live execution, implementation, merge, release or activation authority.

**Planning base:** CRQ-01 corrective candidate `74a6207e35fbe3871dd2c919283a379bb7104323`, documentation head `781113054090c09ee37fa2610539df521cf19739`. Main is the PF-BETA-only merge `ed61589518d8ec56961ccd2981c9ec8ddf3233fa` at planning time. Preserve these separate identities; no experimental cherry-pick wholesale. Before each work package, reconcile the active worktree and actual remote head, existing approvals, and Beads issue state.

**Evidence:** [CRQ-01 Knowledge Dilution V1](CRQ01_KNOWLEDGE_DILUTION_V1.md). **Former plan:** [SP01–SP10](https://github.com/cschrupp/offline-rag/blob/1d2f06a59360ee83c4c6c08439f73f7069ef9276/docs/SEMANTIC_PROFILE_IMPLEMENTATION_PLAN.md) and [Semantic Profile V2 revisions 2–3](https://github.com/cschrupp/offline-rag/blob/1d2f06a59360ee83c4c6c08439f73f7069ef9276/docs/SEMANTIC_PROFILE_V2_DESIGN.md#6-post-forensic-design-revision-2--source-native-deterministic-products). The research design is deliberately not present wholesale in the PF-BETA-only main/canonical CRQ branch. The old G1 is retired, not restartable. Do not mistake a research-only catalog/profile implementation for current product code.

## Current direction after KDV-03B

Prioritize acquiring enough complementary evidence to answer technical questions correctly and completely. Keep dense and lexical retrieval, RRF, BGE, the existing workspace runtime, and verified source citations. Document and section signals can nominate evidence alongside the direct path. They cannot exclude otherwise eligible passages. Use one deduplicated candidate pool and the existing evidence assembler, provenance checks, and Workspace Diagnostics.

| Development configuration | Exact reference text in assembled context |
| --- | ---: |
| Q0 raw retrieval | 3/6 |
| Q3 deeper instruction-aware retrieval | 5/6 |
| Parent-diverse candidate selection | 5/6 |
| BGE with 150 candidates | 5/6 |
| Qwen3-0.6B with 150 candidates | 4/6 |

These six known development cases measure exact reference coverage. Technical answer quality remains unmeasured. At depth 150, all six reference passages entered the pool, including MReX at RRF rank 68. BGE and Qwen put that passage at ranks 93 and 87 respectively, outside assembled evidence. Keep BGE and the current default budget. Retain deeper acquisition and instruction-aware encoding as development options, and preserve the positive and negative evidence. Reuse the completed CRQ-01 matrix. The private KDV-03B results JSON has SHA-256 `d46de592ebd98cd6ccb51046dd764e2f7b4bc5553fca42bf2d939eab8d556b3b`.

The revised sequencing below supersedes the historical KDV-04–08 scope and dependencies in sections 2, 3 and 5. Beads tracks current status. KDV-01–03 evidence is ready for closeout review. Keep KDV-02's T2 structured-output investigation open.

| Work | Existing Beads ID | Next milestone |
| --- | --- | --- |
| KDV-04 source and section acquisition | `seneca-4ip.24` | Start from retained Q3 branch lists. Audit source rank and concentration, section and terminology coverage, and complementary evidence. Compare bounded source aggregation, section discovery and source-local nominations through the existing retrieval seams. Measure direct candidate displacement and preserve provenance. Use additional local retrieval only if the retained data is insufficient and the run is authorized. |
| KDV-05 adaptive evidence assembly | `seneca-4ip.25` | Compare the current five anchors against section-aware assembly at the same 6,000-token ceiling using natural candidates. Consider separately measured 12,000 and conditional 24,000-token ceilings only after the equal-budget comparison and exact accounting for framing, history, output reservation and runtime limits. |
| KDV-06A early answerability control | `seneca-4ip.26` | Independently of KDV-04/05, prepare a separately authorized Qwen control using verified MReX and T2 context through the canonical generation and validation path. Separate evidence coverage, reasoning and structured-output failure. Reference injection is diagnostic only and is excluded from natural retrieval results. The control needs its own approved dispatch budget. |
| KDV-06B matched workspace answers | `seneca-4ip.26` | After viable acquisition and assembly treatments are selected, compare Q3/BGE/current assembly with the treatment on the six exact questions. Use fresh conversations, recovery off, pinned source and snapshot identities and matched non-treatment settings. Retain the maximum of 24 actual provider dispatches, including retries, subject to fresh execution authority. A comparison against the original product configuration is needed before claiming overall product improvement. |
| KDV-07 sufficiency and bounded recovery | `seneca-4ip.27` | Consider one evidence-informed additional search only if gaps remain after acquisition, assembly and answerability assessment. Reuse the existing coordinator, shared recovery slot and deadline. Any new sufficiency policy requires separate qualification. |
| KDV-08 convergence | `seneca-4ip.28` | Reconcile demonstrated benefits and limitations with PF06 and SP06–SP10. Preserve existing scientific and release gates. |

The first KDV-04 audit used the six retained top-150 Q3 lists. At depth 30 they represent 3–5 distinct documents per question, and a single document contributes as many as 25 passages in one case. The MReX sentinel's top 30 represents four documents with counts 12, 11, 6 and 1. The MReX manual contributes the single passage at rank 16 (page 7). It contributes 15 passages by depth 150, including the pages 64–65 reference at rank 68. Counts measure representation. Document-level relevance, section utility and technical complementarity still need assessment.

Judge product candidates on technical correctness, completeness, source support, citation correctness, appropriate abstention and robustness as documents are added. Score equivalent and complementary support alongside the exact reference. Keep candidate admission, RRF and BGE rank as diagnostics and report latency and resource costs separately. Reuse the established Stage A–D source order for collection interference. Start with 1 and 20 sources, then use 5 and 10 to localize degradation. Require held-out questions and independent adjudication for broader claims. Prior external application behavior informs the experiment design. Claims about those applications' internal mechanisms remain outside this plan.

This roadmap revision carries planning and retained-evidence review only. Live generation, newly executed retrieval, code integration, configuration activation and promotion follow their existing authority gates.

## 1. Product outcome and boundaries

The goal is correct, sufficiently complete, source-supported technical answers in the ordinary workspace experience, under practical local latency and resource constraints. Use fixed exact development questions including the singular MReX sentinel; improve factual retrieval, resistance to knowledge dilution, complementary evidence synthesis, citation accuracy and answer reliability. Do not optimize solely for the known passage, maximize tests or replace valid abstention with unsupported output. The six known cases are a small development regression, not scientific evidence; freeze an additional independently authored unseen set before selecting weights or generalizing results.

The already executed CRQ matrix shows 3/6 to 5/6 exact reference assembly; Q3 sentinel is fused rank 68 and misses BGE input 30; the earlier document-only evaluation also lost it after reranking. DBSF replay rank 61 and strict caps that harm NPHI argue against tuning one rank constant or hard-capping every source. Gemini's partial Q1 answers at 5 and 10 sources but complete core mechanism at 1 and 20 establish a useful observed external behavior reference, not retrieval mechanism proof, verified citations, or matched model efficacy. The previous T2 generation failed schema validation despite relevant evidence. These are the concrete reasons for the temporary CRQ sequence.

**One canonical pipeline.** Use the existing `app/query_runtime.py` snapshot binding/cache, `app/query.py` and conversation path, `hybrid/retrieve.py`, `rerank/retrieve.py` (including its candidate-selection seam), `context/assemble.py`, `generation/orchestrate.py`, settings/hash contracts, trace and Workspace Diagnostics surfaces. Reuse canonical parsed structure, `app/workspace/source_inspection.py`, inspection companion/enrollment, native navigation and authored terminology modules. Inspection availability is not retrieval availability; no unverified sidecar can be treated as a published profile or answer evidence. The older plan's `app/workspace/semantic_catalog.py` and `ingestion/semantic_catalog.py` are not present on the verified canonical candidate: review only needed dependency closure if/when catalog work is authorized. No whole research-branch merge, second query engine, ingestion service, parallel product workflow, extra evaluator/reviewer framework, or mandatory LLM-per-query layer. Additional relevance signals feed the same candidate pool and one canonical assembly/generation run. Diagnostic scripts may replay retained scores or invoke the real seams; do not turn them into maintained alternate production engines. Preserve canonical defaults and identities when treatments are disabled; do not silently change the approved generator, rewriter, settings, source scope or active index.

## 2. Historical dependency graph (superseded)

The graph below records the original CRQ-02 proposal only. It is retained for
planning history and is **not** the active dependency order. The current
direction at the beginning of this document supersedes its KDV-04–08 sequence:
KDV-04 now audits retained source/section evidence; KDV-06A answerability
controls proceed independently in parallel; KDV-05 remains conditional on a
viable acquisition/assembly direction. The actual work-item states are in
Beads.

```text
Existing PF-BETA + CRQ-01 + evidence (no redo)
             |
     KDV-01 failure isolation / performance ---- KDV-02 answer-contract readiness
             |                                         |
     KDV-03 cheap candidate policy pilot                |
             |                                         |
     KDV-04 canonical selected retrieval candidate -----+
             |                                         |
     KDV-05 matched ordinary-workspace answer pilot ----+
             |
     KDV-06 structural relevance / contextual indexing
             |        (conditional bounded isolated artifacts only)
             |
     KDV-07 dilution, complementarity, held-out development
             |
     KDV-08 converge into existing PF06 / SP06-SP07 backlog
             |
     Existing SP08 -> SP09 -> SP10 / release roadmap (gated)
```

KDV-02 may proceed provider-free alongside KDV-01. KDV-05 is the first answer milestone, not contingent on finishing every prospective enhancement: report the best evidenced current arm (even if sentinel remains unresolved). If KDV-03 establishes sufficient improvement by a simple setting, KDV-04 may be only integration/qualification of that setting rather than new algorithm code. KDV-06/07 need not expand architecture when the existing path already meets the selected objective; each conditional treatment needs a falsifiable reason. KDV-08 records convergence or evidenced remaining blockers, never automatic acceptance.

## 3. Historical Beads registration proposal (superseded)

The instructions below describe the initial proposed registration, before the
work items were reconciled into the existing Beads store. They are historical
and must not be followed as a pending registration request. Current issue
identities and states are listed in the supersession note under section 5.

**Stable registration keys KDV-01–08** are planning labels, not Beads IDs. Priority indicates sequencing, not authority. Register within the existing semantic-profile/retrieval workstream, after reading the live Beads store and reusing overlapping issues. Where existing issue scope already matches, add the proposed milestone and evidence link to that issue instead of creating a duplicate. No status change to accepted/suspended/frozen issues merely because this document exists.

### KDV-01 — Isolate passage admission/reranking and profile query cost (P0)

- **Depends on:** retained CRQ-01 and forensic evidence; actual authorized local retrieval/model scope. Related existing issues `seneca-cw2` (recall), `seneca-opd` (runtime cost), `seneca-8yh` (diagnostics), verify local descriptions first.
- **Work:** reproduce known pair identity using exact singular original query and pinned BGE; score known target child as a diagnostic oracle alongside fixed Q3 competitors. Score source-authenticated contextualized child, parent and bounded section variants (record the same text/representation, tokenization, effective truncation and model identity). Retain full ranks/scores/margins and compare direct/alternative supporting passages versus merely similar ones. Oracle injection never becomes a product candidate or evidence success. Reuse exact cached pair results where equivalence proven; do not rerun the 36-case matrix. Measure warm/cold CPU, real CUDA availability/device, per-stage latency, batch cost and per-pair token load using existing runtime. Include lexical stage, which was also slow in the CPU experiment. Obtain bounded local evaluation authorization and an explicit cost/time cap before real scoring.
- **Decision/closeout:** isolate admission, rank/representation, or both; identify feasible shortlisting cost; preserve prior failed runs. If contextual representation or a different reranker is warranted, identify specific hypothesis and comparator, not a model switch by default. If score/rank cannot be reconciled, report actual blocker. No generation/rewrite or index mutation.

### KDV-02 — Repair/qualify grounded answer contract readiness (P0; parallel)

- **Depends on:** canonical CRQ runtime and existing provider-free correction; separate authority for any provider call.
- **Work:** inspect the T2 historical HTTP-200 invalid structured output; exact defect is unknown, not a diagnosed schema field. Verify existing bounded private rejection detail, submitted/effective limits, dispatch accounting, failure classes, cancellation/deadlines, and reporting/serialization with provider-free fixtures; preserve original incomplete R0/R2 outcome. Resolve only demonstrated canonical defects. Do not weaken citation validation, groundability or terminal single-result publication. A minimal exact-evidence generation oracle may be proposed after readiness, separately budgeted or charged within an approved shared live budget; label diagnostic and do not count as retrieval success. No generator or rewriter substitution.
- **Decision/closeout:** ordinary workspace route produces usable diagnostics and the selected answer contract is ready for live qualification or has a precise blocker. Provider-free correctness does not prove provider schema acceptance. Live T2 success is established in KDV-05, not inferred here.

### KDV-03 — Evaluate machine-speed candidate selection and bounded depth (P1)

- **Depends on:** KDV-01. Use retained branch lists and known results first. Before new real executions freeze candidate policies, separate development/holdout evaluation and compute cap. Prefer a small number of hypotheses, not another exhaustive grid.
- **Work:** compare Q0/Q3 provenance and the canonical wider rerank admission comparator with a budget chosen independently of the known target (e.g. literature-guided moderate depth range only if profiling permits). Retain equal-weight RRF control and compare DBSF/normalized score fusion or source/parent grouping with relevance-weighted allocation; do not hardcode known terms/documents, tune weights on the sentinel, or apply rigid universal caps. Reject prior unproven 24+6 as a new default; examine nomination saturation and candidate displacement. The retained Q3 shortlist has rank 68 sentinel, strict caps hurt NPHI, and contextual BGE cannot score absent candidates. Score-based replays alone only show admission, so evaluate plausible pools with the same canonical BGE and assembly; reuse scores when valid. Assess target and equivalent evidence, preserved correct cases, source coverage, redundancy, latency and resource cost.
- **Decision/closeout:** select the smallest credible configuration/policy that improves relevant evidence and avoids regressions, or record that cheap policy alone cannot solve the problem and why. No blind parameter tuning. A bounded alternative reranker comparator is contingent on KDV-01 evidence and explicit model/dependency authorization, not automatic.

### KDV-04 — Integrate the selected minimal first-pass change in canonical query (P1)

- **Depends on:** KDV-03; explicit selected design/implementation authority. If no candidate passed, carry existing best documented Q3 comparator forward to KDV-05 and document unresolved target; do not call it a successful correction.
- **Work:** reuse the current hybrid/nomination/rerank/assembly seams and config hashes, preserve disabled-path equivalence and initial vs recovery provenance, one query engine and one runtime cache. Actual workspace API and UI tests verify snapshot/source selection, no cross-scope candidates, dedup, candidate budget, source/version identity, diagnostics and original evidence/citations. Existing `assemble_scoped_context` diagnostic handle does not currently supply the snapshot source-name mapping that nomination requires; confirm parity before relying on it for nomination evaluation, fixing the canonical seam only if the chosen authorized test requires it. No new trace format unless a concrete missing field is identified. Keep settings off by default, no index conversion or materialization for this package.
- **Decision/closeout:** reviewable minimal candidate, focused regressions and matched inherited-failure disclosure where needed. Product path works provider-free; no activation or merge.

### KDV-05 — Matched six-question product answer qualification (P1; outcome milestone)

- **Depends on:** KDV-02 and KDV-04 (or documented unchanged Q3 fallback after KDV-03). Human-approved generation endpoint/model/settings and dispatch budget, explicit live inference authority. Do not reopen the incomplete old R0/R2 run.
- **Work:** execute the already planned recovery-off baseline vs selected CRQ treatment via the canonical snapshot-bound ordinary workspace conversation route, beginning with fresh conversations. Same exact six questions, revision-10 scope, snapshot/indices, resolver and generator/limits except treatment. Record both submitted/effective query identities. Use the proposed shared 24 HTTP-submission ceiling across both arms including retries (12 nominal answer attempts, no rewrite); confirm actual authorization and preflight before dispatch. If any oracle call shares this campaign, count it in that same approved ceiling and explicitly reduce remaining budget; otherwise separately authorize. Preserve individual valid abstentions and isolated schema failures as measured outcomes, stopping for systemic provider/custody/budget/cancellation blockers rather than retrying until favorable. Count/verify evidence, citations, claim-level technical support, core correctness, completeness, latency and provider use. If possible use blinded domain review, accept equivalent source-supported passages, do not score unknown as false. Capture exact schema validation detail on failure. UI demonstration must not be claimed from an evaluation-only runner.
- **Decision/closeout:** actual evidence-based user-visible improvement or clearly measured remaining gaps including T2 and MReX. Qualification is development-only; do not infer statistical superiority or promotion. If sentinel remains unresolved, continue KDV-06 targeted structural hypotheses rather than repeated general live runs.

### KDV-06 — Operationalize source intelligence, then contextual indexing if justified (P1, conditional)

- **Depends on:** KDV-01/03 and KDV-05 decision; accepted PF-native scope and explicit incremental representation/implementation authority. This is the start of direct convergence to SP06/SP07 and PF06, not a new architecture.
- **Work A:** audit selected source metadata availability and actual verified bindings (parsed-only historical workspace; independent native companion availability is not enrollment). Evaluate authentic document, section, parent and authored terminology relevance via cheap precomputed representations and bounded within-source passage nomination; preserve global direct path, no hard exclusion except explicit user scope. Reuse same original chunk IDs and existing vectors where compatible. Use one deduped admission pool, declared treatment hashes and fallback for partial/ambiguous/missing metadata. Do not broadcast generic document keywords to every chunk or resolve aliases without provenance. Measure substantive source relevance, local/global ranks, candidate displacement, assembly, evidence, cost and metadata coverage. Compare to strongest existing alternative including wider BGE.
- **Work B, conditional:** if A and prior oracle identify representation loss, compare deterministic authentic contextual text at **index time** (distinct from contextual BGE) using isolated opt-in artifact identities, identical source/parse and explicit incompatible-vector invalidation. Separately evaluate dense and lexical effects; preserve original evidence text, page/locators and immutable baseline. Real embedding/reindexing only in an approved disposable scope and cost budget; no broad reingestion or protected workspace mutation. Use existing lifecycle/custody and not a second index engine. If deterministic context suffices, avoid generative enrichment; if not, formulate explicit question for existing PF03A/B, PF04/05 and SP02–SP04 quality gates, not a revival of G1.
- **Decision/closeout:** measured incremental contribution (or negative result) with canonical integration seam preserved and provenance/coverage clear. Any change to active retrieval/index schema or required sidecar binding needs separate design/activation authority.

### KDV-07 — Knowledge-dilution and evidence-complementarity development qualification (P1)

- **Depends on:** KDV-05 and KDV-06 decision. Predeclare staged subsets, evaluation design and sample budget; obtain local/model authorizations before execution. Keep a small unseen development set with separate labels from tuning cases; do not touch Gold Lab/frozen populations.
- **Work:** compare reference-present 1/5/10/20 source scopes in canonical runtime; use actual source and chunk counts (10 sources already comprise 98.6% of historical chunks). Preserve fixed exact question and fresh conversation/resolver; record scope effects on lexical statistics and eligible sources. Include matched baseline vs selected treatment within each subset as resources allow, and predetermined distractor order variation to distinguish source size/order effects where justified. Test factual lookups, terminology mismatch, ambiguous questions, multi-source complementary synthesis and unsupported cases. Measure per-source/candidate admission, distinct relevant evidence, duplication versus complementarity, BGE and assembly, answer correctness/completeness and citations plus latency. Compare content to Gemini only as descriptive external reference; no unverified assumptions about Google's internal model/ranking or citation correctness. Avoid repeating all arms or running a new large matrix if a smaller falsifiable comparison answers the question.
- **Decision/closeout:** report how information retention and answer coverage change with collection growth, held-out limitations and resource tradeoffs. Use declared rubric/independent technical review where practicable; keep reference match separate from correct alternative evidence. Prioritize meaningful user quality, not target-specific rank.

### KDV-08 — Reconcile with Semantic Profile gates and retire detour (P1)

- **Depends on:** KDV-01–07 completed, deferred with explicit evidence-based reason, or blocked with named dependency/next decision; no fictitious PASS. Existing plan's exact Beads issue descriptions take precedence over inferred mappings.
- **Work:** attach evidence to existing `seneca-4ip` / `seneca-4ip.1` lineage, `seneca-cw2`, `seneca-8yh`, `seneca-opd`, and existing PF06A–D/SP06–07 tasks as applicable. Verify PF-BETA disposition and do not repeat already accepted deterministic inspection. Record which former capability is satisfied, partially satisfied, still deferred or requires quality/activation authority. Use a single canonical design/evidence/Beads record and close only actual completed scope through existing governance. No wholesale port of historical research code.
- **Exit/convergence:** return to SP06 document catalog/library audit and SP07 no-LLM document-aware retrieval, with demonstrated canonical query improvements and qualified availability of source signals. SP08, SP09, SP10 and product/release plan continue through their existing gates below. If evidence is negative, preserve and re-enter the existing gated research branch for the specific unsolved requirement; do not declare success or keep extending CRQ indefinitely.

## 4. Explicit convergence to former plan

| Former work | Current evidence / intended reconciliation |
| --- | --- |
| PF00 / PF01 / PF02 / PF-BETA, SP01/SP05 deterministic inspection | PF-BETA-only main merged as authorized; verified source custody/inspection does not establish retrieval intelligence. Reuse it; no duplicate lifecycle, UI or inference. Confirm live Beads closeout by actual accepted records. |
| PF03A/PF03B, SP02/G1 | Existing prerequisite work for request-correlated private provider evidence and compact extraction contract remains deferred as originally gated unless KDV-06 shows genuine need. Retired fixed G1 run is not resumed. Any future matched source-based model comparison needs new explicit G1 authorization with actual source, task/contract, token/call budget and source-transmission approval. |
| PF04/PF05, SP03/G2 and SP04 | If source semantic enrichment is required, use existing research quality comparison and source-bound lifecycle decisions; only after G2 accept selected model/profile, staged bounded ingestion, custody/coverage, and permitted UI enrichment. Deterministic first-pass retrieval must not be blocked by unproven generated profiles. No automatic promotion. |
| PF06A–D / SP06 / SP07 | KDV-01–04 provide budget/representation baseline and canonical candidate evidence; KDV-06/07 provide document/section/terminology and contextual indexing/coverage evidence. Map exact PF06 subdivisions to live Beads descriptions; do not invent their identities. Preserve SP06 source inventory/version/availability audit, opt-in profile quality and sealed catalog identity; not all SP06 can be considered complete from deterministic pilot alone. SP07 preserves direct path, one pool, unchanged original evidence and measured incremental treatment. KDV-08 is reconciliation checkpoint, not blanket closure. |
| SP08 conditional recovery | Existing integrated opt-in R1/R2 infrastructure retained disabled. Only after first-pass quality and source representation are understood, predeclare bounded catalog-aware vs generic rewrite under existing one-slot scope/deadline/budget, original question preserved. If complementary coverage motivates new trigger semantics, it is separate design approval. No implicit generator substitution, forced answer, or unconditional rewrite. |
| SP09 scientific qualification (G3) | Independent new judged population, sealed identities, agreed evaluation/rubric, cost/regression criteria, and workload approval; reuse Gold Lab Question Check/Review Runs, preserve frozen experiments. Existing MReX and inspected six cases remain known development regression only. No benchmark reopening or assignment issuance without Human G3. |
| SP10 integration/release (G4), former M7 milestones | Select approved opt-in behavior, migration/rollback and compatibility, full regression with known limits, packaging/release readiness under existing Slice 18/M7 plan. Only explicit G4/merge/release authority activates defaults or distribution. Do not postpone existing independent work unnecessarily. |

**Conditional options retained:** score-based fusion (DBSF/convex combination), broader BGE, source/parent grouping, contextual indexing, alternate reranker/embedding, domain-grounded expansion, learned sparse retrieval, late interaction, larger context, recursive summarization, tree navigation; evidence-based priority as in CRQ01 report. No automatic sequence through every research option, no PageIndex parallel workflow. Every proposed material alternative needs a precise demonstrated need, a bounded experiment and explicit authority where applicable.

## 5. Historical Beads registration handoff (superseded)

**Historical state at the original planning session:** no Beads connector,
`bd` executable, local project checkout, or tracked `.beads` database was
available, so registration was still proposed. That statement is not current.
The issues were later reconciled into the existing `seneca-4ip` workstream:
`seneca-4ip.24` (KDV-04), `.25` (KDV-05), `.26` (KDV-06A/B), `.27` (KDV-07),
and `.28` (KDV-08). Their current states and dependencies are authoritative in
Beads. The revised sequencing in “Current direction after KDV-03B” supersedes
the earlier dependency graph and proposed KDV descriptions in sections 2–3.
Do not treat the historical numbered steps below as pending work.

When the local implementation agent runs this handoff in the existing Seneca checkout:

1. Inspect existing canonical Beads location, parent workstream and actual issue descriptions/status/dependencies (use installed `bd` commands/help, not guessed version-specific syntax). Do not initialize another store, create a new synchronization workflow, edit storage files directly, or use GitHub Issues as a surrogate.
2. Reconcile KDV-01–08 against existing matching issues before mutation. Register/update the minimum set under the existing retrieval/semantic-profile workstream: use KDV keys in titles or descriptions for idempotent lookup; attach this document and immutable evidence link. Existing reusable issues remain their existing IDs, scope and statuses. Mark proposed work open/planned according to local conventions; dependencies reflect actual prerequisites, and execution authorization stays separate. Do not alter closed/frozen artifacts or historical G1.
3. Record the dependency DAG in §2 using actual Beads issue IDs. KDV-02 is parallel to KDV-01. KDV-03 requires KDV-01; KDV-04 requires KDV-03; KDV-05 requires KDV-02 and KDV-04; KDV-06 requires KDV-05 and relevant earlier forensic evidence; KDV-07 requires KDV-05 and KDV-06 decision; KDV-08 requires the reconciled frontier. The existing SP/PF tasks remain existing nodes, with relevant dependency/relationship links rather than duplicates. Do not create hard dependencies that block independent previously approved work solely because a conditional research option exists.
4. Verify registration and idempotence by reading the created/reused issues and dependency graph. Return a compact KDV-key to actual issue-ID mapping, parent, dependencies, reused vs new, status and any conflict. Synchronize only by the repository's existing approved Beads workflow; avoid committing private corpus or database state to public Git.
5. Stop after registration. No implementation, local model scoring, inference, reindex, merge, production activation or scientific experiments are implied by registering issues. Request a single bounded next execution decision for KDV-01/KDV-02 if needed.

The plan is complete when it is reconciled into the actual existing Beads workstream, not when this Markdown document is committed. Maintain live task status only in Beads; this document is a planning/evidence reference, not a second issue tracker.

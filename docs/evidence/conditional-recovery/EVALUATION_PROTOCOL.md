# Conditional retrieval recovery evaluation protocol

**Protocol state:** deterministic design frozen; scientific execution package
not sealed. No R0/R1/R2 comparison has been authorized or run. This revision
clarifies shared-observation and statistical planning; it does not freeze the
independent case roster or authorize execution.

**Authority:** seneca-cw2, CR01–CR05 and CR-IR-01–08. **Implementation state:**
experimental recovery remains disabled by default. This protocol does not
authorize provider calls, corpus access, production activation, or promotion.

## Question and estimand

Estimate whether one retrieval-oriented query rewrite after a valid
`insufficient_support` abstention improves source-supported answer coverage,
without increasing unsupported answers, semantic drift, citation errors, or
deadline failures. Keep empty-context recovery as an eligible trigger and
count it in the shared one-recovery-per-request limit.

The primary estimand is the paired change in independently judged
supported-answer rate on answerable cases whose initial request produced a
valid `insufficient_support` result. Report the full predeclared population as
the principal safety denominator. Never condition the primary comparison on a
post-treatment outcome.

## Arms and shared observations

- **R0 — Baseline:** retain the one snapshot-bound initial retrieval,
  assembled context and validated answer/abstention; no conditional rewrite.
- **R1 — Rewrite replacement:** one approved rewrite; retrieve and rerank its
  hybrid candidates; assemble under the unchanged context budget; generate
  using the original answer intent.
- **R2 — Rewrite with retention:** use the same rewrite and rewritten hybrid
  result as R1; interleave the original and rewritten hybrid candidate lists
  by rank, taking the original-list candidate first at each rank, skip only
  exact duplicate `chunk_id` values (the first occurrence retains its original
  rank/score provenance), and stop when the configured reranker input budget is
  full. The resulting pool is passed through one canonical reranking pass and
  then assembled under the unchanged context budget. This is deterministic
  round-robin rank interleaving, not score fusion, consensus, or global
  reranking of the two lists. The maximum candidate budget is the existing
  configured `reranker.input_k` (30 in the qualified default); it is not
  increased for R2. Preserve both constituent ranks and the interleaved pool
  order in provenance.

Run the initial retrieval, initial assembly, and initial generation once per
case in each execution block and reuse that exact observation for all arms.
Run one rewrite and one rewritten candidate acquisition per eligible case and
reuse both exact artifacts in R1 and R2. R1 reranks the rewritten list; R2
reranks the deterministic interleaved pool. Rerank and assembly outputs remain
arm-specific. The evaluator retains these immutable inputs as separate case
artifacts before producing arm results; it must not rerun retrieval to
reconstruct a missing arm input.
All arms bind the same question/history, workspace revision, immutable
snapshot, corpus/chunk/index identities, selected logical sources, eligible
document IDs, answer-intent prompt contract, citation validator and model
identity. The rewriter receives the original resolved retrieval question
only; it receives no document content or accumulated assistant answers.
Recovery generation always receives the original user answer intent.

Record branch candidates before fusion, after fusion, after reranking and after
assembly. Preserve evidence-unit IDs, source/page bindings, ordering, clipping,
and complete per-stage timings. Do not infer semantic sufficiency from a
nonempty pool or a nonempty packed context.

## Population and reference standard

The prior Slice 12C dataset is reference/development evidence only. Its
recorded identity is `gold_d3fc157c7b3206f6983abee766e7ce7b939244a7dea04f0be256f3a533a46172`;
its authoring population had 22 cases (16 human-reviewed and 6 assistant-only),
and its census found **zero** human-reviewed opportunities for the old
empty-context trigger. It also explicitly lacked authoritative unanswerable
controls. Therefore it cannot estimate post-abstention recovery efficacy or
false-recovery risk. Do not silently relabel its cases or reuse the frozen
Find the Evidence population.

The proposed strata remain:

1. Initially answerable controls.
2. Answerable, nonempty initial evidence followed by a valid
   `insufficient_support` abstention.
3. Terminology mismatch / candidate-recall failures.
4. Truly unsupported within the admitted source scope.
5. Ambiguous conversational requests, which must not enter recovery.
6. Semantic-drift controls, including explicit new topics and legitimate
   contextual follow-ups.

For each case, a source-aware reviewer must independently establish the exact
question and prior-turn transcript; intended information need; immutable
publication/snapshot and exact allowed source scope; answerable/unanswerable
status; required claims; acceptable equivalent formulations; authoritative
supporting and contradicting passages; citation bindings; and whether a
follow-up is truly ambiguous. Record reviewer identity, judgment time,
correction history and resolution provenance. A second independent reviewer
adjudicates disagreements before execution. Keep all unjudged passages
explicitly unjudged. Separate case authoring, reference adjudication and
outcome scoring; blind outcome reviewers to arm identity and ranking scores.

**Current roster disposition:** no authorized, independently reviewed exact
case roster meeting these strata is present in the branch evidence. The
existing MReX saline-fluid incident is reserved as a separate engineering
regression and is not an independent qualification case. The 16 human-reviewed
Slice 12C questions are not substituted for a newly frozen roster, and the six
assistant-only cases cannot supply reference judgments. Consequently the case
roster and independent reference standard are an explicit pre-execution
blocker, not an implied pass.

## Sealed execution identity required at the evaluation gate

Before any comparative provider execution, an immutable run manifest must pin:

- source revision and clean diff identity;
- case-roster digest, reference-judgment digest and adjudication provenance;
- workspace revision, publication snapshot, source scope, corpus/chunk set,
  dense and lexical index IDs;
- fusion, reranker, context, sufficiency, prompt, output-schema and validation
  contract identities;
- R0/R1/R2 strategy contract and query-rewriter prompt/config hashes;
- actual provider, endpoint class, exact model name and immutable model digest
  for both grounded generation and rewriting;
- context/output budgets, reasoning settings, temperature, deadlines,
  concurrency, transport policy and cache-state method;
- CPU/GPU/RAM/runtime identities and the exact run budget below.

No exact evaluation provider/model pair is approved by this implementation
authorization. The current repository defaults contain a model placeholder;
the historical Slice 12C Qwen3.6 endpoint/model manifest is stale and is not
silently reused. The actual provider and immutable model digests must be
approved and pinned before the execution manifest is sealed.

## Outcomes and analysis

Report by stratum and on the complete roster:

- retrieval recall and first relevant rank at dense, lexical, RRF and reranked
  stages;
- retention, gain, displacement and exact required-passage coverage after
  final context assembly;
- independently judged supported-answer and required-claim coverage;
- materially unsupported answers, semantic drift, valid abstention and
  abstention reason;
- citation correctness separately from factual support;
- provider/parse/validation failures, cancellation, deadline skip and timeout;
- rewrite, retrieval, reranking, assembly, prompt and generation calls and
  timings; cold and warm latency and cache reuse state;
- exactly-once terminal publication, memory capture eligibility/count and
  source-scope/snapshot preservation.

Use paired per-case differences and paired uncertainty intervals; report
counts and intervals, not only point estimates. For binary supported-answer
outcomes, report paired differences and a paired score interval (Newcombe
interval from paired proportions and discordant-pair counts, or a predeclared
paired bootstrap over cases as sensitivity analysis). Publish the method
before unblinding. Keep execution failures in
their original denominators. Report answers from initially successful cases
separately from recovery-eligible cases. Unsupported and ambiguous cases are
safety controls, not ordinary answerable relevance aggregates.

## Acceptance thresholds (frozen proposal; not yet authorized for execution)

Promotion evidence must satisfy all of the following:

- On answerable, initially insufficient cases, at least a **15 percentage
  point** paired increase in supported-answer rate over R0, with uncertainty
  intervals reported and enough independently judged cases to interpret the
  estimate.
- **Zero** new materially unsupported answers on unsupported or ambiguous
  controls; **zero** source-scope escapes; **zero** new incorrect citation
  bindings.
- **Zero** material change to the original information need in final answers;
  no regression in supported-answer rate on initially successful controls.
- Added warm p95 latency no greater than **30 seconds** on eligible requests
  and **10 seconds** over the complete roster; cold latency reported
  separately.
- Every request respects its original monotonic deadline, cancellation state,
  one shared retrieval-recovery slot, and at most one additional grounded
  generation submission per treated arm. No source widening or recursive
  retries.

If independent judgments, interval precision, roster coverage, or provider
stability is inadequate, disposition is **inconclusive**. A result passing
these criteria would support a separate promotion decision; it does not
automatically promote the feature.

### Minimum evidence for interpreting the 15-point threshold

The proposed 72-case set (12 cases in each of six strata) is a bounded initial
qualification cohort, not a powered promotion population. It is expected to
contain at most 12 cases in the primary initially-insufficient/answerable
stratum, which is too small to interpret a 15-point paired improvement
reliably. With binary paired outcomes and no reliable prior discordance rate,
a conservative normal-approximation planning bound uses variance no greater
than 1 for the per-case paired difference. At two-sided alpha 0.05 and 80%
power to detect a 0.15 difference, this requires approximately 349
independently adjudicated eligible cases. This is a planning estimate, not an
acceptance threshold or evidence that the 72-case cohort meets it. Report the
final interval width and observed discordant pairs. If the interval includes
material benefit and harm, call the result inconclusive and seek a separately
authorized extension rather than interpreting the point estimate alone.

For zero observed errors to support a one-sided 95% upper bound below 5% in a
distinct control stratum, at least 59 independent cases in that stratum are
needed (exact binomial bound). The proposed 12 unsupported and 12 ambiguous
cases cannot establish that population-level bound. Report their observed
outcomes and exact intervals as safety observations only; a larger control
population requires its own frozen roster and authorization.

## Computational budget

For a proposed 72-case roster (12 per stratum), worst-case ceilings are:

| Resource | Maximum |
|---|---:|
| Initial hybrid retrieval + assembly | 72 |
| Recovery rewrites | 72 |
| Rewritten hybrid candidate retrievals | 72 |
| Recovery rerank passes (R1 and R2) | 144 |
| Recovery context assemblies (R1 and R2) | 144 |
| Initial grounded-generation submissions (shared R0 observation) | 72 |
| Additional grounded-generation submissions (R1 + R2) | 144 |
| Total model submissions, including rewriter, for one complete execution block | 288 |
| Grounded-generation transport attempts | 432 maximum, with at most one
  existing classified local-runner-reset retry per submission |

Do not spend an additional call on provider retries for rewrites. The actual
count is eligibility-dependent and must be reported. The 288 ceiling applies
to one complete R0/R1/R2 model-execution block, not a repeated cold/warm
comparison. A full cold block can make up to 288 submissions. A warm generation
block that reuses the exact initial retrieval, rewrite, and rewritten candidate
artifacts can make up to 216 additional grounded-generation submissions (one
initial outcome plus two recovery-arm outcomes per case), for a maximum of 504
submissions across that cold/warm pair. If the warm block also repeats all 72
rewriter calls, the ceiling is 576. State which warm-block design is selected
in the sealed manifest. Retrieval, reranking, and context assembly observations
remain reused; only explicitly repeated inference calls are counted again. No
single block may exceed 288. If the provider, host or budget cannot meet the
selected ceiling, stop before execution and request a revised scientific
protocol rather than silently truncating cases.

## Authorization boundary

The deterministic implementation and its fixture qualification do not authorize
this experiment. Before R0/R1/R2 execution, the exact roster, independent
reference judgments, provider/model identities, run manifest and computational
budget must be completed and approved under the established scientific
evaluation gate. Until then, recovery remains disabled by default and no
production behavior is changed.

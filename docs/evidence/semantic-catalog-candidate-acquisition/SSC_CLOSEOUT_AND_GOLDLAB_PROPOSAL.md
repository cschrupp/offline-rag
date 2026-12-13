# SSC MReX development closeout and Gold Lab study proposal

**Disposition:** MReX is closed as a target-known development investigation.
The semantic-catalog result is accepted at candidate
`1eddd8ba875b9a4cdc4ac80096f2a111d3be05db`. It does not establish target-
passage recovery, answer-quality improvement, or a production retrieval
recommendation.

**Scope of this record:** consolidate existing observations and prepare a
prospective exploratory Gold Lab study. No retrieval, reranking, generation,
enrichment, indexing, or workspace operation was run to prepare this record.
The prior experiment reports and private observations remain unchanged.

## 1. Cumulative MReX findings

All MReX observations use the known revision-10 Well Logging source as a
development regression. The authoritative passage is the MReX conductivity
discussion on pages 64–65. It is not an independent efficacy case.

| Stage or method | Observed result | What it establishes |
|---|---|---|
| Original passage retrieval, raw query | The exact page 64–65 child ranked dense 719 (cosine 0.423202) and lexical 141 (BM25 6.056735); absent from both direct top-30 branches and therefore absent before RRF. | An indexed passage can be missed at candidate admission despite being eligible. |
| Original passage retrieval, `model-query-prompt-v1` | Dense rank improved to 74 (cosine 0.422577); lexical remained 141. It still missed dense and lexical top 30. | A large relative-rank improvement did not cross the candidate cutoff. Absolute cosine was slightly lower; relative rank is the meaningful observation here. |
| Generic conditional R2 rewrite | One valid initial `insufficient_support` result triggered one rewrite and recovery. The MReX target was absent from both captured candidate cutoffs and assembled evidence. The final answer cited the MR Scanner source and supported that interpretation, but did not cover the MReX conductivity interpretation. | Rewriting changed the answer's topical interpretation but did not recover the known target. This is not a general recovery-rate estimate. |
| Catalog-aware R2 engineering result | The rewrite was more technically contextualized and related MReX evidence was retrieved, but the authoritative pages 64–65 passage was not recovered and the result did not fully support that interpretation. | Metadata improved contextualization in this one case, not target recovery or complete answer support. |
| Passage heading/description concatenation, E0–E3 | In the final token-safe run, 302/302 eligible passages received provenance-bound section headings/descriptions. Exact target dense ranks were 719, 565, 719, and 565 for E0–E3 on the original query; lexical ranks were 141, 141, 144, and 144. For the saved catalog rewrite, dense ranks were 156, 147, 156, and 147; lexical ranks were 85, 85, 63, and 63. The target was absent from every direct top-30 branch, RRF top 30, BGE pool, and assembled context. | This representation did not acquire the target under the tested budgets. It is a negative result for the tested concatenation design, not proof that metadata enrichment generally causes semantic dilution. |
| Independent semantic-section retrieval | On the original question, the described target section ranked dense 29, lexical 24, and fused 18 with instruction-aware query encoding. It was outside the frozen top-10 nomination window. Under raw encoding, its description ranked dense 835 and lexical 24, and did not enter fused top 30. | A positive intermediate section-discovery signal exists for the instructed query representation. It is not passage recovery. |
| Section-to-child nomination under frozen top-10 policy | The target section was not considered for nomination. C2/C3 added six other unique children, displacing direct ranks 25–30. The target had no BGE rank and was absent from all eight final assemblies. | The frozen nomination policy failed to acquire this target. The displaced candidates were not shown to be irrelevant. |
| Offline rewrite metadata packing | The existing packer used 15,430/16,384 input tokens and included 80 of 37,159 candidate values; the target description ranked 221, cost 528 value tokens, and was omitted at the sequential cutoff. A ranked-record comparison used 1,197 tokens but stopped at top 10, so the fused-rank-18 description was also omitted. Neither prompt was sent to a model. | The packing policies did not expose the target description. This is selection coverage, not evidence of rewriter behavior. |

No generation was run in the accepted section-catalog matrix. The matrix used a
saved rewrite as a fixed retrieval input; it did not invoke a rewriter. The
section rank 18 result is therefore a retrieval observation, not a model-use
or answer-quality result.

The first enriched-passage attempt produced no token-safe enriched
representations and is not the basis of the E0–E3 conclusion. Its original
report and observations remain preserved. The later final run produced
302/302 token-safe representations and is the basis for the table above.

The two completed experimental records remain the detailed source of truth:

- [Passage and section candidate-acquisition results](RESULTS.md)
- [Semantic Source Catalog research and boundaries](../../SEMANTIC_SOURCE_CATALOG.md)

Private machine-readable observations remain in their original local
directories. Their recorded digests are:

- Passage representation report:
  `6cbdab3a2cce7f0ef7cd2d73fc596d8182cdbe70543965d7e16d2971fae63763`
- Passage representation observations:
  `477721e4f863ba81509f5fd49a1eacb78b8942d68420092339e12d8d8fe685ad`
- Section-catalog observations:
  `202caba1724b06a140d51a8dfa35f5a6482f5518cd93e0c3287034529171021b`
- Section-catalog prompt-packing comparison:
  `3a37c2f3d4b9d5132616b1acb6a6f4a05bc71ab6614ad6fafca759fe9c66a010`

These digests identify retained local records; they do not make proprietary
metadata or source excerpts part of the repository.

## 2. Prospective policy separation

The completed experiment used independent fixed contracts for section
nomination and rewrite prompt packing only as experimental procedures. Future
work must give these policies separate versioned identities, inputs, budgets,
and observations. This is a prospective correction; it does not revise the
accepted experiment or its frozen top-10 result.

Use distinct identities such as `semantic-section-nomination-v1` and
`rewrite-catalog-selection-v1`; changing either policy creates a new identity
without changing the other.

### Passage nomination policy

The nomination policy governs whether semantic records can add original
passages to the canonical candidate pool. Its identity must bind the catalog
retrieval contract, section depth, child mapping rule, per-section fan-out,
maximum unique additions, direct-candidate retention/displacement, deduplication
and tie-breaking rules, final BGE input budget, and snapshot/profile/index
identities.

The accepted development policy was: top 10 fused sections, at most two
eligible children per section, at most six unique additions, preserve the first
24 direct candidates, then add nominees and backfill, with a final 30-passage
BGE pool. Report direct and nominated provenance separately, including both
paths for overlap. Any future depth comparison must freeze its depth values
before retrieval and measure admissions, judged relevance, and displacement;
it must not select a policy to capture MReX section 111.

### Rewrite metadata selection policy

Prompt selection is not a section-nomination policy. Its independent identity
must bind the metadata ranking method, compact per-source representation,
field eligibility and provenance rules, detailed-value ordering, source
coverage behavior, exact tokenizer, input ceiling, framing, output reservation,
and safety margin.

Keep a compact descriptor for every authorized selected source when it fits.
Then consider ranked, provenance-valid semantic records in order until the
exact Qwen4 operational input budget is exhausted. Do not stop after the
nomination policy's top 10 sections. Record all included and omitted fields,
token costs, coverage, and packing latency. The existing 16,384-token rewrite
input ceiling remains the experimental ceiling; actual rendered messages,
output reservation, and safety margin must be counted with the verified
Qwen4 tokenizer. Selection evidence alone does not establish that a rewriter
uses the selected metadata.

## 3. Gold Lab study proposal

### Objective and limits

Estimate whether a snapshot-bound semantic-section candidate channel improves
retrieval and assembled evidence over the existing direct passage pipeline,
and whether the result changes with query-embedding representation and
catalog depth. This is an exploratory retrieval study. It does not assess
grounded answer quality, conditional-rewrite efficacy, or production
promotion. The known MReX query and target are excluded from the efficacy
population and may be retained only as a separately labeled engineering
regression.

### Population and source review

Prepare 36 independently authored concept families, six per stratum:

1. Technical terminology mismatch.
2. Acronyms and instrument/technical identifiers.
3. Ambiguous technical names with multiple legitimate meanings.
4. Ordinary direct factual or semantic questions.
5. Compound questions requiring evidence for multiple independently stated
   requirements, including cross-source cases.
6. Unsupported or insufficient-evidence questions within a fixed source
   scope.

This size is a proposed exploratory population, not a frozen roster. With one
primary query per family, six arms with up to 30 candidates each create an
upper bound of 6,480 query/candidate occurrences before exact cross-arm
deduplication (and more review events if the same task receives independent
judgments). Any spelling variants are additional predeclared query instances
and increase that bound. The actual unique task count is unknown until
retrieval exists. Preflight that count before assignment creation; if it
exceeds the separately approved expert workload, stop and revise the
population or review design before issuing tasks. Do not trim cases or
candidates after seeing arm results.

Freeze exact query wording, source scope, intended information need,
requirement IDs, answerability, evidence references, and evaluation rules
before retrieval. Keep spelling variants nested under one concept family and
give the family equal aggregate weight. Do not expose target passage IDs or
judgment labels to retrieval, embedding, catalog ranking, nomination, or
reranking code.

Use canonical Question Check and evidence-judgment Games with independent
review runs. Reviewers see the same query-specific candidate union without arm,
rank, score, or policy labels. Reuse a judgment across arms only for the same
exact query/information need, source scope, snapshot, and candidate identity,
under the existing explicit equivalence authority. Keep retrieval occurrences
separate from judgment applicability. Reconcile disagreements through the
existing adjudication path; retain original grades and provenance.

For answerable cases, identify authoritative grade-2 evidence and relevant
supporting grade-1 passages. For compound cases, judge relevance against each
application-assigned requirement and record whether every requirement has
support. For unsupported cases, independently establish that the selected
scope lacks sufficient answering evidence. A grade-1 related passage may
exist; unsupported cases stay outside ordinary nDCG/recall aggregates and are
reported separately. Never turn unjudged candidates into grade zero.

### Existing judgment reuse

The existing Slice 9 GoldDataset
`gold_d3fc157c7b3206f6983abee766e7ce7b939244a7dea04f0be256f3a533a46172`
contains 22 cases on the `ics_modules` chunk set; the prior provenance audit
identifies a 16-case human-reviewed sensitivity cohort and six assistant-only
cases. The human-reviewed subset can be reused as an explicitly historical
development/reference cohort only when the exact question, information need,
scope, chunk set, candidate identity, and judgment provenance match. It is not
a held-out qualification set: these labels and the 9H-P comparisons have
already been inspected and reported. Exclude assistant-only cases from human
reference aggregates. The ICS source/chunk identities also do not match the
Well Logging revision-10 experiment, so those judgments cannot label MReX
candidates or be pooled with the new corpus.

The prior Slice 9H-P report found higher `model-query-prompt-v1` than raw
dense nDCG@10 on its human-16 sensitivity cohort (0.8457 vs 0.7477; n=16).
That is a useful reason to retain a paired query-representation factor, but it
is a small, already inspected fire-training pilot. It does not validate
semantic catalog retrieval or predict performance on technical well-logging
sources.

Where an existing sealed judgment exactly matches a candidate in a new
candidate union, the label may be projected through the canonical Gold Lab
applicability mechanism without editing its original dataset or ledger. A
candidate absent from that judgment pool remains unjudged until reviewed. If
new candidates must be judged, create a distinct review run/seal; do not
rewrite the historical GoldDataset. The frozen Find the Evidence experiments
currently have empty ledgers and pending judgment work, so they supply no
completed labels for this study and remain untouched.

### Paired retrieval matrix

Run the existing passage pipeline against the same immutable snapshot,
question, source scope, candidate depths, RRF configuration, BGE model,
context assembler, and token budgets in every arm. The query-representation
factor changes only the dense-query contract; lexical queries remain the same
literal query.

| Dense query representation | Direct only (catalog depth 0) | Catalog depth 10 | Catalog depth 30 |
|---|---:|---:|---:|
| `raw-query-v1` | A0 | A10 | A30 |
| `model-query-prompt-v1` | P0 | P10 | P30 |

Depths are predeclared experimental cutoffs, not tuned to MReX. For the two
catalog conditions, use the same capped nomination behavior: up to two
eligible children per section, at most six unique additions, keep the first
24 direct candidates, preserve direct ordering and provenance, then fill the
30-input BGE budget by deterministic deduplication and backfill. If later work
changes these limits, treat it as a new policy identity. Candidate nomination
and prompt metadata selection have independent budgets and no inherited
top-10 coupling.

At each stage record direct dense and lexical branch ranks; section dense,
lexical and fused ranks; eligible original-child mappings; nominations;
deduplicated final BGE input; direct-candidate displacement; BGE ranks; and
assembled original evidence. Do not globally rerank catalog and direct pools
before applying the predeclared acquisition policy.

The rewrite prompt selector is a separate offline exposure measure, not a
retrieval-arm factor in this first study. Compare the current packer with the
ranked-record, token-budgeted selector using the same frozen query and catalog.
Record per-source compact coverage, included metadata values, omissions, exact
token counts, and packing latency. Do not invoke an LLM rewriter or grounded
generator in this retrieval study. Metadata inclusion is not model utilization.

### Metrics and reporting

- Answerable queries: recall@10/@30, MRR, nDCG@10, and early precision from
  the reviewed candidate pool; report both query and equal-weight
  concept-family aggregates.
- Spelling variants: within-family target-rank spread and worst-case result.
- Ambiguous identifiers: coverage of each reviewed legitimate meaning; do
  not count an alternative relevant sense as a false positive.
- Compound questions: requirement-level coverage at direct candidate,
  final BGE pool, BGE output, and packed-context stages; report all-required
  coverage separately from any-requirement coverage.
- Candidate acquisition: target admission, newly admitted relevant items,
  items displaced, and displaced relevance. Preserve unknown judgments.
- Unsupported cases: retrieval observations and related-but-insufficient
  evidence separately. Retrieval-only runs cannot establish correct
  abstention or answer behavior.
- Costs: cold/warm dense, lexical, catalog, fusion, mapping, BGE, and assembly
  latency; catalog storage/build cost; exact query-encoding latency; and
  execution device/runtime. Keep BGE/device performance investigation under
  its separate workstream.

Use paired comparisons over identical cases and report case/family counts,
paired deltas, and family-clustered uncertainty intervals descriptively. With
36 families, call results exploratory; no significance or promotion claim is
implied. Preserve failed, missing, empty, and unjudged states in separate
denominators. Require zero source-scope leaks and no mutation of source,
snapshot, indexes, or sealed judgments.

### Metadata coverage and interpretation

The inspected Well Logging catalog has 3,173 structural section bindings and
3,143 deduplicated searchable records: 2,952 heading-only bindings and 221
section descriptions from one partial semantic profile; coverage is
asymmetric across the 20 selected sources. Report heading-only and
description-backed results separately. This corpus can support an exploratory
mixed-catalog study, but its present asymmetric enrichment cannot support a
general claim about semantic descriptions. A semantic-description efficacy
claim requires a separately selected, adequately balanced profile-coverage
population and its own frozen source/profile identities.

## 4. Engineering readiness and economics

The isolated experiments already reuse canonical pieces: passage dense and
lexical retrieval, `ReciprocalRankFusion`, the canonical BGE reranker, and
original-evidence context assembly. The semantic catalog is stored and served
through the existing snapshot-bound catalog seams. The bespoke scripts
`tools/ssc_enriched_passage_index_experiment.py` and
`tools/ssc_semantic_section_catalog_experiment.py` are research harnesses;
they are not production retrieval paths and should not be promoted as such.

The minimum future integration is a bounded catalog-candidate adapter in the
canonical retrieval execution path, carrying the catalog policy identity and
all source/section-to-child provenance into existing RRF/rerank/result
records. The direct-only behavior must remain byte-for-byte unchanged when the
catalog policy is absent. The Gold Lab native execution and saved-ranking
path should execute the frozen arms and then reuse canonical Games, judgment
ledger, scientific registration, and Results. Candidate union and judgment
applicability should reuse existing Gold Lab services; no new evaluator,
reviewer, or search engine is warranted.

Observed isolated costs provide planning inputs, not service guarantees:

- Section catalog: 3,143 records; dense Qdrant artifact about 32.5 MB, lexical
  index about 4.4 MB, and vector matrix about 12.9 MB. Dense materialization
  took 15.094 s and lexical construction 84 ms; the original section-vector
  generation duration is unavailable because those vectors were reused.
- Enriched-passage experiment: dense artifact about 168.4 MB and lexical
  artifact about 74.6 MB for 6,799 passages. It is a distinct representation
  and should not be assumed to scale linearly or be reused as the catalog
  index.
- Catalog/passage retrieval and mapping were inexpensive in the isolated
  run, but eight distinct BGE pools consumed 238.454 s on CPU. A same-pool
  repeat was 20.765 s; measured pool calls ranged 18.664–34.743 s. These
  observations show that BGE can dominate the experiment cost. They do not
  establish why, nor justify hardware changes. Keep synchronized device,
  residency, utilization, batch, and candidate-length analysis separate from
  semantic efficacy under `seneca-opd`.

Before study execution, adapt only the canonical runner boundary needed to
accept policy-specific nominated candidates, persist arm/policy identities,
and replay exact saved observations into the existing scientific package.
Reuse vectors, rankings, and BGE scores only when the full query, ordered
candidate, model, device-relevant execution contract, and artifact identities
match. Run deterministic custody and baseline-equivalence tests first. No
retrieval replay or live model call is part of this closeout.

## 5. Closeout

- MReX remains a separate, target-known engineering regression and is excluded
  from independent efficacy aggregates.
- The frozen top-10 nomination policy has a negative target-acquisition
  result; the instruction-aware catalog has a positive rank-18 section-
  discovery signal for the original question. Neither result demonstrates
  passage recovery.
- Passage concatenation was negative for the target in all tested E0–E3 arms.
  Semantic dilution remains a hypothesis, not a proven mechanism.
- Query-prompt encoding improved MReX's exact dense rank but not enough for
  top-30 candidate admission. Historical Slice 9H-P results are promising
  context, not validation of this catalog or corpus.
- No answer-quality benefit, production readiness, optimal nomination depth,
  or beneficial catalog-aware rewrite is established.
- No new inference, enrichment, reindex, production setting change, workspace
  mutation, Knowledge Memory capture, or frozen experiment modification was
  performed for this closeout.

The next decision is whether to authorize the bounded, independently reviewed
Gold Lab study and its minimal canonical-runner adapter. This document is a
proposal, not execution authority.

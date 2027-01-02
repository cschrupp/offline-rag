# Retrieval and semantic-profile research convergence

**Status:** provider-free source and retained-evidence investigation complete; TIE-01, SAQ-02, and GTS-01 prepared for independent review. This document does not authorize their execution.

**Baseline:** canonical main `a7b0eb6597b75b887bebde6c40e52e075de1e639`

**Working branch:** `research/convergence-20270101`
**Primary evidence:** retained in private custody; source-derived text and model interactions are not committed to Git.

### 2027-01-01 retained-only execution update

This dated addendum supersedes the execution-status statements below without
rewriting their historical preparation record. The authorized SAQ-02 run
executed 72 retained-context assembly operations (24 each for S0, S1, and S2)
in 15.006 seconds, with zero retrieval, embedding, reranking, generation, or
rewriter calls. S0 reproduced the retained historical assembly exactly for
24/24 questions. S2 passed independent order validation for 24/24 questions.
The private runner's S1 implementation omitted the non-requested stable-order
remainder before applying the nomination ceiling; all 24 S1 outputs are
preserved but invalid for scientific comparison. No S1 retry was run, and a
corrected replay requires a new disposition because the 72-operation
authorization was consumed.

For valid S0 and S2, descriptive exact-reference results were identical:
macro nomination recall 0.4685, macro assembled recall 0.7669, micro
nomination recall 0.5208, and micro assembled recall 0.6250 over the frozen
24-question development population and 96 references. S2 changed assembled
membership in one case, displacing one and adding two non-reference passages;
it gained or lost no exact reference. Mean assembled tokens were 5,650.2 for
S0 and 5,647.8 for S2 (maximum 5,998 for both). These measurements do not
establish passage usefulness, technical completeness, or general efficacy.
The exact contexts and source bindings remain in private custody.

TIE-01 now has an amended 11-dimension rubric plus a two-phase evidence/answer
assessment contract. A private evidence-side inventory records 40
question-level propositions, maps them across 18 exact contexts, and binds
153 exact quote spans to prompt handles and retained trace evidence-unit IDs.
The source-side inventory was prepared from source text in the retained
request evidence without loading answer bodies. It is limited to those
retained passages, is not a comprehensive source-wide inventory, and remains
nonblind because historical reviewer exposure is known. The pair prompts,
settings, and schemas were mechanically compared. No answer-side assessment
has been performed.
GTS-01's 36 exact request bodies remain prepared and unsubmitted. The
historical manifest query digest differs from the digest of the exact
transmitted query in all 18 pairs, while the query parsed from each prompt
matches its retained trace. These identities remain distinct. Current
PolyStrata/runtime and exact Qwen4 rendered-token preflight remain open; no
generation authority is implied.

The private closeout package is
`SAQ02_TIE01_GTS01_CLOSEOUT_20270101.zip` (SHA-256
`3285a24fde71ab9ee65ed03c3d431add707489ccb402bc08bcf3d1b1770dd6a2`). It
contains the original review archive byte-for-byte,
the 72 raw assembly records, frozen protocol, invalid-S1 finding, TIE-01
criteria amendment, GTS-01 readiness record, and reproducibility scripts.
Private source-derived material and prompt/response bodies are not committed
to Git.

### SOL disposition and SAQ-02-R1 corrective replay

SOL accepted SRI-01, SAQ-01, S0 and S2 as development investigations and retained
the procedural nonconformance for the temporary BAUER rewrite. SRI-02 remains
blocked. The original 72 contexts and the invalid S1 outputs remain in the
reviewed archive. The separately authorized R1 runner applied the frozen stable
partition before the 30-nominee ceiling. Five synthetic scheduling cases and
independent expected-order checks for all 24 frozen questions passed before
assembly. R1 completed 24 corrected S1 contexts in 15.218 seconds with zero
retrieval or model calls.

| Policy | Nominated exact references | Assembled exact references | Macro assembled recall | Mean context tokens |
| --- | ---: | ---: | ---: | ---: |
| S0 retained | 50/96 | 60/96 | 76.69% | 5,650.2 |
| S1 corrected | 54/96 | 68/96 | 82.72% | 5,673.8 |
| S2 retained | 50/96 | 60/96 | 76.69% | 5,647.8 |

Compared with S0, corrected S1 gained four nomination references and eight
assembly references, with zero reference losses. Assembled membership changed
for 19 questions, with 109 additions and 135 displacements. Compared with S2,
the same 19 questions changed, with 109 additions and 136 displacements.
All three arms assembled evidence for all 29 resolved requested-source
instances. The CCL question gained positioning and pre-testing material
without adding the requested expansion. In an OD case a frozen reference
entered while an explicit corroborating definition was displaced. The private
record includes exact passages, channel allocation, exclusions and targeted
technical inspection. These are retrospective development observations. SAQ-03
remains blocked.

TIE-01 retains the 40 proposition families and 153 original span bindings.
The private assessment refines 14 compound families into components, with 141
component observations across the 18 contexts. The blinded assessment procedure
uses opaque answer labels and freezes judgments before revealing arms. The
retained prompt evidence remains the scope of the inventory.

The historical manifest digests match the full user message including all
evidence in 18/18 cases. Transmitted-query digests continue to identify the
query alone. The original manifest builder was unavailable.

Read-only checks on the pinned LAN endpoint reported PolyStrata 0.1.66,
`qwen4-35b-a3b-ud-q4_k_xl`, Q4_K_XL in the reported path, 65,536 tokens, one
slot and the historical chat-template digest. The installed Qwen4 renderer
counted 2,315–8,617 message tokens across the 36 unchanged prepared bodies.
Each body reserves 1,200 output tokens and the proposed safety margin is 512.
Serialized response-format text measured 246 tokens on the local tokenizer.
Effective provider rendering, grammar overhead and loaded GGUF bytes remain
unverified. These local measurements do not qualify full runtime input counts.
The 36-entry counterbalanced ledger remains unsubmitted and GTS-02 is blocked.

### SAQ-02 closeout and GTS-02 admission

SOL accepted the corrected S1 replay at documentation candidate
`3d2581826e015d8cc43401ffe012dbd8a5925d59` and independently verified the
private archive SHA-256
`bd2fb2a055016e0a22b5066026d2c423ad6f473a47deebb2814372b7ecbc1f2f`.
The allocation investigation is closed. S1 assembled 68 of 96 reference pairs,
including 68 of the 70 pairs available in the retained candidate population.
Both controls assembled 60 of 96. S1 gained eight and lost zero exact
references against either control, with context membership changes in 19
questions. Displacement included useful as well as non-useful passages.
S1 leads this development comparison. Technical completeness and answer
quality require separate assessment. SAQ-03 remains held.

TIE-01 is accepted for development evaluation with the frozen two-inventory
framework. Reviewers inspect full passages and applicability conditions before
assigning support. New propositions identified after response review belong
in exploratory findings. The original invalid S1 and frozen evidence remain
in private custody.

The GTS-02 proposal specifies the historical Qwen4 LAN endpoint and a
120-minute campaign ceiling including shutdown. Endpoint approval is still
required by the proposal. The qualified CRBR-03 supervisor rejects execution
deadlines above 1,800 seconds and shutdown grace above 60 seconds. It cannot
admit the proposed campaign as one supervised run. The historical KDV runner
uses a 240-second provider HTTP read timeout with retries disabled. The GTS
runner must verify the effective timeout at dispatch and enforce its own
campaign deadline independently. Under the 120-minute proposal, incomplete
cells remain possible at the historical per-request timeout.

The first two ledger entries remain the frozen NPHI Arm A pair, with local
message counts of 2,822 and 2,944 tokens. They consume two of the 36 submissions
when authorized and are the embedded runtime qualification. Before dispatch,
bind the exact request hashes, runtime metadata and idle slot, and confirm the
exclusive operational window and a qualified campaign supervisor. Provider
framing is measured from returned usage where available. The ledger stands at
zero submissions.

### GTS-02 authorized execution stopped at the first cell

The private GTS-02 supervisor qualified a 7,140-second active ceiling and
60-second shutdown grace. Ten accelerated fixtures passed, covering the
unchanged default, limit rejection, normal and failed completion, cooperative
stop, forced termination, group cleanup, and no later dispatch after cancellation.

The approved LAN runtime passed its pre-dispatch checks for Qwen4, PolyStrata
0.1.66, the historical template digest, 65,536-token context, and one idle
slot. The exact frozen NPHI Arm A baseline request was sent once using the
verified 240-second HTTPX read timeout and zero retries. The runner then
raised a TypeError because it used the response object returned by HTTPX
`send(stream=True)` as a context manager. The original client stream was
lost. The runner stopped before the treatment request.

PolyStrata API Monitor entry `fc036a3ecf16` independently retained the response.
The monitor request matches the outbound body as JSON and its timestamp
matches the charged dispatch. The monitor recorded HTTP 200, finish reason
`stop`, 3,111 prompt tokens, 142 completion tokens, zero cached prompt
tokens and 9.119 seconds wall time. Its retained response passed the frozen
response schema and canonical handle validation when checked offline. The
289-token difference from the local message count is a single observed
difference and does not isolate grammar overhead. GGUF shard bytes were
unavailable through the verified local path.

One of 36 submissions is charged, 35 remain unstarted, and there is no paired
answer-quality result. The outgoing request, original runner, failure, monitor
record and monitor response are preserved separately. A proposed response
capture correction uses explicit response closing and passed synthetic HTTP
200 and 502 checks. Any further submission requires a new disposition on the
failed live gate and the treatment of the recovered baseline.

### GTS-02 continuation through ledger position 20

The corrected private runner completed five supervised loopback scenarios
before live resumption. The successful scenario executed all 35 remaining
positions through the production runner entry point. The HTTP error, invalid
citation, read timeout and cancellation scenarios tested persistent request
and wire-byte capture and verified that the next ledger position was never
dispatched. The original position-1 request was admitted using its outgoing
byte digest, the sole charged dispatch, the server monitor timestamp and
decoded request equality, plus offline schema and handle validation. The
original client failure and monitor-derived custody were preserved.

Live continuation started at position 2 and stopped at position 20, the
MReX T2 C-context baseline. Its HTTP 200 response was retained verbatim by
the corrected client. It finished with `stop` but omitted the required
`evidence_handles` property in its first answer block. Both the transmitted
schema and the canonical validator rejected the response. Read-only runtime
checks still matched preflight. Positions 21–36 remain unstarted.

The cumulative ledger is 20/36 submissions, 19 valid answers, nine complete
pairs, 97,758 provider prompt tokens and 4,338 completion tokens, including
the rejected cell. The continuation supervisor elapsed time was 212.903
seconds including preflight and shutdown. Retained monitor timestamps
correlated with all 19 continuation dispatches. Of the nine complete pairs,
the treatment used 122 additional prompt tokens in each and a median of 18
additional completion tokens. The median incremental latency was 0.561
seconds across eight pairs with comparable client timing. The monitor-timed
baseline pair is excluded from that latency statistic. These descriptions
do not establish answer-quality improvement. The nine complete pairs and
one unmatched validated answer are available for blinded review while the
remaining comparisons await disposition.

### GTS-02 final execution and blinded assessment

The prospective stopping-rule amendment first applied at position 21. A
fully captured model-output fault advances the charged ledger, remains
invalid under the frozen schema and does not halt the next dispatch.
Infrastructure, transport, custody, integrity and runtime failures still
stop execution. Five full-run loopback scenarios passed, including a mixed
run that continued after invalid output, invalid handles and truncation.

All 16 remaining frozen positions executed once and validated. The final
ledger records 36/36 charged and 35/36 valid responses: baseline 17/18,
treatment 18/18, with 17 complete validated pairs. The original position-20
rejection is preserved. The preliminary technical inspection found that its
readable T2 content addressed the central question, but failed the required
structured citation contract. The separate exploratory assessment does not
change its invalid status. Across all charged submissions, provider usage
was 189,698 prompt and 10,681 completion tokens. The final supervised run
took 244.227 seconds.

The arm-blind technical assessment was frozen before opening the mapping.
The instruction better preserved specific MReX operating conditions in
the saline C context and added grounded interpretation caveats in some gas
and T2 contexts. It could also blur instrument attribution and leave
explicit conflicts unresolved. NPHI and Archie required coverage was
equivalent. The median paired costs were 122 extra prompt tokens, 87 extra
completion tokens, and 1.292 seconds of additional latency across the 16
pairs with comparable client timing. The sample does not establish a
general reliability or answer-quality gain. Keep prompt promotion and
CRBR-04 held. Primary evidence and frozen assessments are delivered in
an incremental private archive with checksum-bound historical references.

### GTS-02 acceptance and GTS-03 repair feasibility

SOL accepted GTS-02 at `66ab580888a04bfa214e536b7d2c969eec5d58f7`.
The final incremental package and the 36-submission ledger remain unchanged.
Baseline accepted 17/18, treatment 18/18, with 17 complete validated pairs.
The treatment added 122 prompt tokens per pair, a median 87 completion
tokens and a median 1.292 seconds across comparable client timings.
Technical enrichment was context dependent. Instrument attribution and
historical conflict limitations remain. NPHI and Archie required coverage
was equivalent. The prompt remains a development candidate.

GTS-03 qualified two naturally rejected grounded answers with retained
exact outbound bodies: GTS-02 position 20 (missing block evidence handles)
and historical KDV-06C saline A (missing nullable abstention reason).
SP02 D2 and D4 retained rejected content but labeled their HTTP request
bodies reconstructed. They were excluded from the exact regeneration
comparison. The actual private runner passed four supervised loopback
scenarios before four frozen LAN submissions. R1 and R2 both passed
strict schema and handle validation on both cases. The review used opaque
answer labels and froze its observations before arm disclosure.

R2 preserved supported claims in both cases and made the T2 claims easier
to trace to their evidence blocks. R1 also recovered both contracts.
Compared with R1, R2 added 446 and 728 prompt tokens, with completion
changes of +28 and −103 tokens. Prompt cache reuse followed execution
order, so elapsed time differences do not isolate repair cost. These two
cases establish feasibility and leave incremental reliability unmeasured.

The candidate design places one optional repair attempt after deterministic
canonicalization and validation in the existing generation executor. It
retains the original context, schema, request deadline and attempt records.
It requires context and dispatch budget admission and publishes only a
fully validated result. Independent SOL review and separate implementation
authority are pending. SAQ-03, CRBR-04 and SRI-02 retain their dispositions.

## Scope and disposition

This increment reconciles the accepted CRBR-03 and AEA-R1 evidence with the semantic-profile and terminology roadmap. It completed SRI-01 with read-only artifact inspection and completed SAQ-01 using retained retrieval evidence. It prepared TIE-01 assessment criteria, three deterministic SAQ-02 replay policies, and exact GTS-01 paired request bodies from the retained KDV contexts.

No new retrieval, ranking, reranking, embedding, generation, rewriting, source repair, PDF conversion, OCR, index mutation, model download, workspace mutation, or production configuration change occurred in this increment. The 36 GTS-01 request bodies are private prepared artifacts and have not been sent.

The full original Semantic Profile V2 roadmap remains authoritative. This convergence work adds dependency information; it does not replace SP01–SP10, complete SP02, or authorize semantic-profile materialization.

## Baseline and implementation inventory

The current main baseline contains the canonical retrieval engine, PF-BETA deterministic source-native inspection, KDV context republication and grounded-answer canonicalization, and the CRBR-03 rendered-input observation correction. Complementary acquisition (C3), terminology acquisition, and conditional recovery remain opt-in; no defaults were changed here.

| Capability or lineage | Current status | Boundary |
| --- | --- | --- |
| PF-BETA deterministic navigation and source-authored terminology inspection | Merged in canonical main | Does not provide comprehensive model-generated profiles or change passage indexes. |
| KDV canonical convergence and C3 | Merged in canonical main | C3 remains disabled by default; accepted development observations do not establish general efficacy. |
| Deterministic terminology acquisition (`research/terminology-acquisition`, candidate `8e1a82d13e32adefb8247e164a965d26c77a7732`) | Completed development implementation and 96-cell comparison; not merged | Reuses the canonical retrieval path. It is not a comprehensive acronym/mnemonic profile and does not establish answer quality. |
| Semantic Profile V2 deterministic design and SP01 | Accepted on `research/ssc02-04` | The strict source-bound profile contract and deterministic preparation are not a completed generated profile. |
| SP02E | Accepted provider-free at `1b7496053775b855d460ab587b6354bde9514f9c` | Fixed and tool-assisted workflows were qualified with scripted providers only. |
| G1 and later SP02 diagnostics | Historical, incomplete; G1 is retired and must not resume | Small D1–D3 diagnostics provide feasibility observations. D4 failed validation. No comprehensive profile was produced. Preserve failed/rejected outputs and gaps. |
| PF05, profile-v2 materialization and legacy enrichment retirement | Deferred | Require qualified comprehensive profile outputs and independent quality evidence. |
| SP06–SP10 and PF06A–D | Planned / dependency-gated | Document catalog, terminology-aware retrieval, and profile integration are distinct from the already integrated PF-BETA and C3 capabilities. |
| CRBR-03 | Accepted single-query development investigation | Instruction-prefixed C3 acquired the exact MReX reference; no general superiority or answer-quality claim follows. |

The independent frontier-profile bundle remains an exploratory reference only. It was not supplied to Qwen4 and is not independent ground truth. The old MReX generated profile and all SP02/G1 artifacts remain historical records, not product data.

## Primary evidence custody

The following original archives were rechecked in this increment. ZIP CRC validation and each listed internal checksum passed.

| Evidence | SHA-256 | Verified internal entries |
| --- | --- | ---: |
| AEA-R1 retained evidence | `3ee99cd460a4afc601a3365c4a4a8d92cd811938de0d3da73c9a3c299e15c91d` | 482 |
| Astra independent review | `22ff9825a7b57b522f1271aebd7902c4b580b56fdbd671ba47fb60b3d0e944db` | 43 |
| CRBR-03 16-cell evidence | `a3fbb4d8da35e7f524c04c72fe6006ed872bce54f3c9dd8b02be8d1990afdc14` | 60 |
| KDV-06C evidence | `c757c75e188d93110e5dc93f4ecec9b715a553b085afde0ddb08b8465506fbec` | 226; nested prior review also 169 |
| Terminology WP1–WP6 audit | `9ab3f7cf3d7dd8b0e3e6317fb684c2abf4178fdb2e79d1bc261fb62c5be58d9f` | 20 |

AEA-R1 is retrieval-only and has no model prompts or responses. KDV-06C contains 18 completed cells, their full prompts and provider responses, a historical failed provider interaction, and the local interrupted attempt. The original KDV provider-submission ledger is exhausted at 19/19. The retained SP02/G1 packages preserve available requests, responses, errors, and explicit gaps; missing historical response bodies were not reconstructed.

The consolidated private review archive includes these original packages byte-for-byte, the corrected SRI and SAQ records, the 14 retained page images and render-manifest addendum, exact KDV request/response evidence, prepared GTS request bodies, and the retained SP02 forensic package. No model weights are included. The original SP02 package remains unmodified and carries its pinned source attachment, so the complete bundle stays in private custody and outside Git. Its checksum manifest is separate from this public aggregate report.

## SRI-01 — source representation integrity

### Verified corpus boundary

The pinned revision-10 identities are:

- Snapshot: `snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8`
- Corpus: `corpus_637fb05a149778894601c05fe990a2a8274c32e60a8989eba82c8a83d88f566d`
- Chunk set: `chunkset_99f0c5e3603a0cdf9be1781f2b67147e988eaefa6e32aa85d41baa3a1bdcfc0f`

Source bytes, parsed artifacts, and chunk artifacts verified 20/20 each. The pinned manifest totals 6,799 child passages and 3,931 parents; no identity or checksum errors were found. The automated inventory pass took 7.115 seconds. A zero parser-warning count did not establish structural or text completeness.

### Findings and limits

- The scan flagged 1,511 unique child records with one or more indicators: 1,463 control-character records, 90 replacement-character records, 25 private-use-character records, and 18 suspicious mapping-pattern records. Categories overlap. These are review indicators, not a count of confirmed corrupt passages.
- The BAUER source (`doc_016b2cc2cc3089cb267afcb4c4983f450c38a4f537853f48cd168827ccc4638e`) has visually readable sampled pages while multiple available text-extraction views are severely degraded. Its embedded font mappings include generic glyph names and lack the usual Unicode mapping evidence in the inspected objects. This is consistent with a font-to-Unicode mapping problem, but does not isolate responsibility between source font metadata and parser behavior.
- Visual checks show that some character flags can be benign in context; flags alone do not establish corruption. Other sampled material indicates mathematical-symbol and superscript loss. Flattened table text does not retain cell identity or geometry, so cell-level association cannot be claimed.
- The original private render manifest records 12 pages. Two additional page-image files were present in the review directory but absent from that manifest; an addendum preserves this discrepancy and hashes both files. There are 14 available reviewed page images, below the 60-page ceiling.
- Fifty-two flagged source-child identities intersect retained retrieval evidence. The stage-hit counts overlap: direct anchors 20, dense top-30 144, lexical top-30 56, fused top-30 76, BGE input 76, assembled context 56, C3 candidates 32, and terminology candidates 27. These are exposure observations, not unique-hit totals or evidence that a flag affected an answer.
- A prior derived SRI summary incorrectly reported zero parsed and chunk artifact verifications. It is preserved as superseded. The corrected pinned-artifact record is authoritative and verifies 20/20 for both artifact classes.

One transient deviation is recorded privately: a temporary BAUER copy was rewritten with `mutool clean -gggg` during inspection. The pinned original and workspace artifacts were not changed, the temporary copy was deleted, and no source text extracted from that copy was used as evidence. This did not meet the strict read-only intent and is disclosed rather than treated as a valid source comparison.

SRI-01 does not justify automatic glyph replacement, OCR, source normalization, reindexing, or a parser fix. The smallest next decision is whether the source-specific mapping evidence supports a narrowly scoped integrity signal or whether a better original source artifact is required. SRI-02 remains conditional and unimplemented.

## SAQ-01 — source-aware acquisition and retained evidence

### Retrospective source intent

The 24 AEA-R1 questions and six KDV development questions are held as separate populations. A query-text map resolves an explicit source identity in 23 of 24 AEA questions; one multi-procedure identity remains unresolved. The mapping includes 14 explicit single-source questions, two source-title aliases, four two-source comparisons, one three-source comparison, two document-wide absence questions, and one unresolved multi-procedure identity.

The map was created after the analyst had seen reference-level and aggregate results. The mapping decisions use query wording and source-authored title metadata, not reference child identities, but the map is retrospective and not blind or preregistered. The earlier v1 record is preserved unchanged; the v2 derivative states this limitation.

### Acquisition funnel and 6,000-token assembly

The 24 questions have 96 query/reference-child pairs across 85 distinct reference children.

| Arm | Acquisition | Assembled pairs | Macro per-query reference recall | Source/page groups covered | Mean context tokens | Questions with any / all references |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| T0 | Direct | 16/96 | 0.3283 | 14/36 | 1,134 | 12/24 / 6/24 |
| T1 | Direct + C3 | 29/96 | 0.4866 | 24/36 | 4,843 | 20/24 / 8/24 |
| T2 | Direct + terminology | 65/96 | 0.7942 | 33/36 | 4,824 | 23/24 / 14/24 |
| T3 | Direct + C3 + terminology | 60/96 | 0.7669 | 32/36 | 5,650 | 23/24 / 14/24 |

All four arms used the same retained direct branch observations. The dense, lexical, fused, and direct-BGE stages held 11, 24, 23, and 23 reference pairs respectively. Direct anchors were preserved. The differences above arise after the shared direct path, in complementary nomination and assembly; they do not show that every additional non-reference passage is useful.

| Pairwise comparison | Gained query/reference pairs | Lost pairs |
| --- | ---: | ---: |
| T0 → T1 | 13 | 0 |
| T0 → T2 | 49 | 0 |
| T0 → T3 | 44 | 0 |
| T1 → T2 | 38 | 2 |
| T1 → T3 | 33 | 2 |
| T2 → T3 | 0 | 5 |

Of the five T2-only pairs missing in T3, four were selected but did not fit the assembled context; one was excluded by the combined nomination schedule or ceiling. The 26 remaining pairs were absent from every retained protected-anchor, C3-child, and terminology-child acquisition pool. No change confined to scheduling or context packing can recover those pairs. One of the 26 appeared at lexical rank 16 but was absent from fused top-30 and was not a protected direct anchor; the other 25 were absent from every retained dense, lexical, and fused top-30 list. Lower ranks were not measured.

The target source itself was eligible in C3 for 23/26 missing pairs and had other same-source children in C3 for 23; terminology had other same-source children for 24. This does not establish that the exact reference was identified or nominated. Exact stage attribution remains unresolved for these cases. Disabled-channel `channel_share_zero` records are not nomination-capacity exclusions; the corrected private comparison keeps those causes separate.

The best fixed schedule under exact-reference membership is T2. The union over tested schedules reaches 67/96 pairs, only two more distinct reference child IDs than T2's 58. This is retrospective headroom within the retained candidate population, not deployable adaptive performance. Reference membership is not answer quality, technical completeness, or useful evidence.

### Representative source and acquisition findings

These examples are exact-reference and source-inspection observations from the frozen development population. They are not independent judgments of answer quality.

| Example | Direct T0 references | Combined T3 references | Source-bound observation |
| --- | ---: | ---: | --- |
| Single-document acronym case | 1/1 | 1/1 | The reference child is a protected direct anchor and is also nominated by both complementary channels. Added acquisition was not needed for this example's exact-reference coverage. |
| Workflow acronym case | 0/1 | 1/1 | Both complementary channels nominate the exact child. This reference child itself has no SRI anomaly flag; that does not characterize other source passages. |
| Explicit tool-system acronym case | 1/1 | 1/1 | The exact child is already a direct anchor and overlaps both complementary channels. |
| Cross-procedure definition comparison | 1/6 | 4/6 | T3 adds references from the two named procedures, but still misses two frozen reference children. That is partial source/reference coverage, not proof that the answer is incomplete. |
| Tabular orthographic-variant case | 0/3 | 0/3 | The retained reference children were absent from the assembled context even though a different child from the same source region was nominated. Flattened parsed text does not retain cell identity or geometry; any column/value relationship must be checked against source structure or the page. |
| Instrument/manufacturer heading case | 0/3 | 1/3 | T3 improves passage coverage but does not deliver all three reference children. Instrument and manufacturer applicability must remain attached to each technical claim. |
| Bounded-definition cases | 2/2 and 1/2 | 2/2 and 2/2 | The retained passages show queried identifiers used in technical contexts but do not provide an explicit expansion in those passages. This supports only a bounded statement about inspected text; reference coverage cannot establish document-wide absence. |

The 24-question set also contains cross-document comparisons, document-wide absence questions, instrument-specific queries, and questions that need multiple passages. Its source-intent mapping was made after prior exposure to reference and aggregate outcomes, so these are retrospective development observations, not a blind annotation set.

### NPHI stage check

The NPHI definition issue is not present in the AEA-R1 24-question population. In the retained KDV-06B direct versus source-local pair, the direct response cited one exact source passage and answered. That passage appears in the direct prompt but not in the final source-local evidence list or prompt. The source-local run had 28 evidence units, 5,656 context tokens, a `child_would_not_fit` context stop, and an insufficient-evidence abstention with no citations.

The exact upstream loss stage is not retained: candidate and reranked child-ID arrays for that source-local request were empty. The evidence therefore cannot tell whether the passage was never nominated/admitted or was dropped by final context packing. The observed context-budget stop is not bound to that particular child. In all three later KDV-06C NPHI arms, the exact direct-cited passage was in the prompt and the retained answers completed. This is a specific source-local evidence-delivery failure, not a general source absence or demonstrated model incapacity.

### KDV primary-evidence assessment

The exact singular MReX query does not name MReX. Exact MReX reference recovery and general technical answer quality must remain separate measures. Across KDV-06C, C3 added useful complementary evidence in some answers, but it did not uniformly improve synthesis. Other arms also supplied distinct caveats and implementation details; these require claim-level source and applicability assessment. T2, NPHI, and formation-factor responses were substantively equivalent across arms. Some technical bridges and instrument-scoped numerical claims were not fully established by all cited passages. The SP prompts included conflicting historical statements; the selected statement was supported by one supplied passage, while conflict handling remained a limitation. Exact claims and source passages are retained privately.

KDV-06C is a completed 18-cell development investigation, not independent efficacy evidence. The full prompts, injected evidence, schemas, raw outputs, citations, failures, and ledger are in the retained private archive. No retrospective numerical answer-quality score was added.

## TIE-01 — technical proposition evaluation

The private TIE-01 draft assesses answers as material claims linked to exact source passages. It keeps four layers distinct: source representation, acquired evidence, available technical propositions, and generated claims. Exact-reference recall remains a separate regression metric.

Per-claim records include the source span, proposition, applicability, value and units, operating conditions, citations, and support/contradiction relation. Independent dimensions cover question coverage, accuracy, instrument/manufacturer scope, numbers and units, complementary usefulness, evidence utilization, claim-level citation support, conflict handling, bounded absence/uncertainty, abstention, and token/evidence efficiency. No weighted composite score is defined. A citation counts only when its source passage supports the claim.

This matches the modular diagnostic direction in RAGChecker while retaining source review as the evidence authority; it does not adopt an automated judge as ground truth. Google’s Gemini Notebook product describes source-grounded answers with inline citations that link back to source passages, a useful transparency pattern rather than evidence of its internal retrieval algorithm. Anthropic’s contextual-retrieval and context-engineering publications support evaluating chunk context and treating context as a limited, high-signal resource. These sources inform evaluation design; they do not prove Seneca efficacy.

## Prepared follow-ups — no execution authority

### SAQ-02 retained-evidence replay

The private design defines exactly 72 contexts: three policies × 24 frozen AEA questions, each at the existing 6,000-token budget. It does not repeat the previous 3,000/6,000/12,000-token AEA-R1 replay.

- **S0:** reproduce the original combined interleave and require output equivalence first.
- **S1:** stable-partition only already-nominated complementary candidates so verified, explicitly requested source IDs are visited first; keep original interleave rank within each group.
- **S2:** preserve one opportunity for each resolved, explicitly requested source by taking its highest-ranked already-nominated child in query source-mention order, then fill by original interleave.

All policies retain five direct anchors, at most 30 unique complementary children, original within-channel ranking, source/snapshot eligibility, child-only assembly, deduplication and dual-channel lineage, skip-nonfit behavior, and the 6,000-token ceiling. No reference child is used for allocation. If a requested source has no eligible retained nominee, record that fact and do not invent a candidate. SAQ-02 is ready for review, not run.

### GTS-01 fixed-context synthesis comparison

The private preparation contains 18 exact retained KDV context pairs. It produces 18 baseline and 18 treatment request bodies. The sole treatment difference is an appended technical-completeness instruction covering conditions, limits, units, applicability, complementary evidence, conflicts, bounded absence claims, and the existing grounding/citation/abstention contract. The question, evidence, evidence order, schema, Qwen4 model identifier, temperature, 1,200-token output reservation, and chat-template settings remain identical. Historical request settings were invariant across all 18 contexts. The proposed paired order is counterbalanced 9 baseline-first / 9 treatment-first.

Exact Qwen4 input-token preflight remains required before execution; the treatment prompt adds tokens and its exact rendered count has not been asserted here. GTS-01 is prepared; GTS-02 would require a separate Human authorization for at most 36 fresh submissions, with no retries or prompt changes after freeze.

### CRBR-04 staged qualification

Preserve the accepted Q0–Q3 × T0/T1 design over the 30 frozen development questions: Stage A is Q0–Q3 × direct-only T0, followed by Stage B Q0–Q3 × C3 T1. This is 120 cells per stage, 240 total; Stage C (terminology and combined acquisition) remains conditional on A/B and SAQ-02/TIE-01 findings. The historical 240-cell design is a ceiling proposal, not an execution requirement.

If later authorized, batch each Q×T combination as a separate 30-question run under the already qualified 30-minute supervisor: four runs for Stage A and four for Stage B, each with the existing 60-second shutdown grace. Do not extend a run, silently fall back from CUDA, or restart a partial run as though it were complete. Record cold initialization, warm computation, device/memory observations, and exact stage reuse. Reuse only under complete canonical stage identity; if a legacy embedding lacks a reuse profile, execute independently and report the cost. No retrieval execution is authorized here.

## Dependency order and next decision

```text
SRI-01 findings ──> SOL review ──> conditional SRI-02 proposal
SAQ-01 retained analysis ──> SOL review ──> SAQ-02 (72 retained contexts)
TIE-01 criteria ──┐
                  ├──> SOL review + separate Human authority ──> GTS-02 (36 fresh calls)
GTS-01 requests ──┘
SRI-01 + SAQ-01 + TIE-01 + SAQ-02/GTS results ──> revise CRBR-04 execution scope
```

The immediate milestone is SOL review of SRI-01, SAQ-01, the TIE-01 criteria, and the exact SAQ-02/GTS-01 artifacts. The smallest next data operation is the retained-only 72-context SAQ-02 replay after review and explicit execution authority. No source-aware product implementation is justified until that replay establishes a reproducible policy benefit. GTS-02 and CRBR-04 remain separately gated. A future independent efficacy study must use previously unseen, source-verified questions spanning acronyms, mnemonics, ambiguous senses, instrument applicability, cross-document evidence, and insufficient-evidence controls.

Keep `seneca-cw2` and `seneca-9nk` open and `seneca-7vb` deferred. Keep KDV-07 deferred. Do not treat SP02, PF05, profile-v2 integration, comprehensive acronym resolution, or generated profile quality as complete.

### Beads reconciliation

The existing workstreams remain authoritative. The local Beads records were updated without synchronization or store initialization:

| Bead | Work package | Current disposition |
| --- | --- | --- |
| `seneca-cw2` | Retrieval-quality convergence | Open parent workstream |
| `seneca-cw2.2` | SRI-01 source representation audit | Investigation complete; ready for SOL review |
| `seneca-cw2.3` | SRI-02 conditional corrective | Blocked pending review and a narrowly supported correction |
| `seneca-cw2.4` | SAQ-01 retained acquisition analysis | Investigation complete; ready for SOL review |
| `seneca-cw2.5` | SAQ-02 retained source-aware replay | Prepared; held for review and separate execution authority |
| `seneca-cw2.6` | SAQ-03 conditional canonical acquisition | Blocked pending SAQ-02 evidence and separate implementation authority |
| `seneca-cw2.7` | TIE-01 proposition-level criteria | Prepared; awaiting review/freeze |
| `seneca-cw2.8` | GTS-01 fixed-context comparison preparation | Exact paired requests prepared privately; token preflight and review remain |
| `seneca-cw2.9` | GTS-02 controlled generation | Blocked on TIE-01 and GTS-01; separate Human authority required |
| `seneca-cw2.10` | CRBR-04 staged qualification | Blocked on SRI-01, SAQ-01, and TIE-01 review; no retrieval cells run |
| `seneca-9nk` | Adaptive Evidence Acquisition research | Open proposal/workstream; no new experiment or implementation authority |
| `seneca-7vb` | Embedding artifact modernization and model residency | Deferred |

Closing the SRI-01 and SAQ-01 execution issues records completion of their authorized investigative work, not independent SOL acceptance or authorization for downstream actions. KDV-07 remains deferred.

## External research references

- [RAGChecker: A Fine-grained Framework for Diagnosing Retrieval-Augmented Generation](https://proceedings.neurips.cc/paper_files/paper/2024/hash/27245589131d17368cccdfa990cbf16e-Abstract.html), NeurIPS 2024. Supports separate retrieval and generation diagnostics and claim-level review.
- Anthropic, [Contextual Retrieval in AI Systems](https://www.anthropic.com/research/contextual-retrieval). A tested method for adding chunk-specific context; its reported benefits are not assumed to transfer to Seneca.
- Anthropic, [Effective Context Engineering for AI Agents](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents). Discusses selective, token-efficient context and just-in-time retrieval, with an explicit efficiency/latency tradeoff.
- Google Workspace, [Gemini Notebook](https://workspace.google.com/products/gemini-notebook/) and [NotebookLM’s inline-citation fact-checking description](https://blog.google/innovation-and-ai/products/notebooklm-goes-global-support-for-websites-slides-fact-check/). These are product-facing grounding and citation patterns, not disclosure of the product’s internal retrieval method.
- [Long-Context LLMs Meet RAG: Overcoming Challenges for Long Inputs in RAG](https://arxiv.org/abs/2410.05983). Its reported passage-count effects support measuring context quality and size rather than treating more context as automatically better.

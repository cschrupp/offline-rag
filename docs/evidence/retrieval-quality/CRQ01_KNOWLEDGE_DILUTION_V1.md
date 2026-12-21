# CRQ-01 — Knowledge dilution and external product comparison V1

**Date:** 2026-12-20. **Status:** completed development observations and provisional technical assessment; proposed follow-on experiments, not implementation authority or production qualification.

**Subject:** CRQ-01 candidate `74a6207e35fbe3871dd2c919283a379bb7104323`, descended from `ea6beffb` and the conditional recovery candidate `6b1150ec`. PF-BETA-only accepted main was `ed61589518d8ec56961ccd2981c9ec8ddf3233fa`. This is a documentation/evidence record, not a change to the reviewed candidate, main, active scientist runtime, protected Gold Lab or release state.

## Objective

The product objective is a correct, sufficiently complete technical answer supported by verifiable source evidence, not simply more retrieval machinery or a higher individual passage rank. A broadening document collection should ideally retain access to relevant evidence and add complementary knowledge. Evaluate this property on fixed source scopes; it is not a claim that accuracy must be mathematically monotone with arbitrary distractors.

The development set is target-known and outside Gold Lab. The original exact sentinel is the singular `magnetic resonance noise in saline fluid`; retain its existing query identity, not the plural variant. The other five case IDs below bind exact questions, source blocks and private digests in the existing development manifest. Do not hardcode target-source identity, target-specific terms, weights or candidate rules. The scope is the same historical revision-10 snapshot of 20 sources and 6,799 indexed chunks where applicable. No independent expert judgment was conducted.

## Evidence custody

Per AGENTS.md, keep source-derived text, private filenames/source inventory, full Gemini answer transcripts, detailed source/passage identifiers, and raw retrieval observations out of public Git. The public record retains case labels, aggregate results, links to literature and cryptographic identities. The user-owned private bundle `seneca-knowledge-dilution-v1-private-evidence.zip` is retained outside Git; SHA-256 `156855572c8716bb1ffde8021d50bc3ce273c13a5ec36191237d127fa11df2f0`. It contains the original B/C/D attachments, the superseded incomplete B attachment, a normalized Stage A transcription from the human's chat (not a byte-exact Gemini export), source-addition order, exact case queries, the two prior ZIPs, and an internally verified SHA256SUMS. No source PDFs are included. The complete Stage B supersedes its incomplete copy for assessment, with both retained as provenance.

| Private evidence | SHA-256 |
| --- | --- |
| Six-case development manifest | `6b6413d01086565a80f24d77e673d54fc22d9fe668d801299abd8a71b1fa0a73` |
| Prior incomplete R0/R2 closeout (reported) | `01193359216192a0409a1790e7ab01a5be0d14189f093980da132937f801d4d0` |
| Forensic ZIP, 20261219T190439Z-4b2020e035 | `d17c7b4544b4cf7d5f467894abea62e71496dfdb3d0d35217687bce6fce6dc45` |
| CRQ-01 36-evaluation ZIP | `43e289c1e1d7f488bcf276b3d194ddf8f3c01bf8bf489114bf9c73b376c48fa4` |
| CRQ-01 evaluations.jsonl inside ZIP | `92ab8c86dd04b2c261b5d1d5cc269f58d40fbbd2a767f38b69314a314a2a0001` |
| Gemini B incomplete attachment | `e8afc6ccc2419e22353d69b14550dcf0576c1f489b4502b58f32b42f9a099cae` |
| Gemini B complete attachment | `8ed63eb18ece578b66ec8e2912aadfec4b47086eb6ed23142dc0c57026a787ce` |
| Gemini C attachment | `59df45d17d57b90eb37ce865f7676f0d7964230d6915c43eab9631a13735d663` |
| Gemini D attachment | `43ffe70098f16f073e06c90a83a0ccc28c12668aa7fb67a3fe75f4e2f418329c` |

Private workstation custody locations remain those in the original handoffs: `qualifications/retrieval-development-regressions/well-logging-v1.json`, `qualifications/cr-r0r2-sixcase-20261219T174656Z-adc97d74`, `qualifications/retrieval-failure-forensics/20261219T190439Z-4b2020e035`, and `qualifications/crq-01-local-20261220/run-20261220T061900Z` relative to the Seneca local data/share root. This record does not claim that the new private Gemini archive has already been copied to that workstation.

## 1. Prior Seneca observations

- PF-BETA established deterministic source inspection/custody, not retrieval benefit. The pinned historical runtime snapshot used parsed-only sources; the separately qualified native companions were not enrolled there. Do not assume inspection metadata was already a usable retrieval signal.
- The original R0/R2 live comparison was incomplete: five of 24 provider submissions. Both arms validly abstained from the exact singular sentinel with the target absent from evidence. R2 changed the pool but produced off-domain MRI/phantom vocabulary and did not recover the passage. T2 R0 retrieved the known evidence but failed structured output validation; specific raw failure detail was not retained. No later cases executed. Preserve those outcomes; do not resume with a reset budget.
- The deeper forensic investigation demonstrated two independent defects: global candidate acquisition/admission and within-reference-document reranking. Raw query global dense rank 719 and lexical rank 141; retained off-domain rewrite rank 461 and 80 respectively. In a reference-document-only diagnostic, the raw query reached RRF rank 20 and the rewritten query rank 7, yet neither survived the five-anchor final selection. Exact lower BGE score/rank was not captured. Restricting the source is therefore not sufficient evidence of a fix.
- Abstention when genuine answer support is missing is not itself a defect; the product defect is loss of relevant source evidence. Do not weaken grounding or the schema gate.

## 2. CRQ-01 local retrieval experiment (executed)

The retained ZIP and its JSONL were verified: 36 unique completed rows; six variants x six exact queries. No generator or rewriter calls; recovery disabled. The runner's final summary print failed after durable completion, not during execution. Run used an isolated copy of the pinned dense collection; reported before/after collection digest `c6114b701d27f8e7767b27109c47d6641e7f64303b4c0f3d1d550ddf4230bd5b`. All variants use 30 BGE input candidates, ten retained reranked anchors in the runner, five assembly anchors and 6,000-token context budget. No recorded context clipping. Comparison measures reference identity in assembled evidence, not technical correctness or citation accuracy.

| Case | Q0 raw/30 | Q1 instructed/30 | Q2 raw/256 | Q3 instructed/256 | Q3 + nomination | Q3 + contextual BGE |
| --- | --- | --- | --- | --- | --- | --- |
| mrex-saline-fluid-noise | no | no | no | no | no | no |
| mrex-t2-echo-train | yes | yes | yes | yes | yes | yes |
| gas-neutron-density-separation | yes | yes | yes | yes | yes | yes |
| wireline-nphi-meaning-and-units | no | no | yes | yes | yes | yes |
| well-logging-sp-history | no | yes | yes | yes | yes | yes |
| archie-formation-factor-determinants | yes | yes | yes | yes | yes | yes |
| Exact reference in assembled evidence | 3/6 | 4/6 | 5/6 | 5/6 | 5/6 | 5/6 |

27/36 is a descriptive count across repeated cases and treatments, not 36 independent cases. Instruction-aware query encoding and broad branch retrieval are demonstrated improvements on this development set. Q1 adds SP relative to Q0; Q2 adds SP and NPHI, Q3 retains those gains. Q3 is a promising comparison arm, not a selected production default. Nomination and contextual BGE changed inputs/scores but added no new reference successes. Their negative incremental result is not a general rejection of hierarchy or pre-index contextualization.

### Sentinel bottleneck in Q3

The exact passage appears at dense rank 74, lexical rank 141, RRF rank 68, and is absent from the 30-item BGE input. The two 256-item branches have 414 distinct candidates (98 overlap). The initial BGE pool has 12, 11 and 6 chunks from three competing sources, and only one from the relevant dedicated manual (fourth within that manual in fused rank). Only 22 distinct parents are represented among 30 input chunks. Six general section nominations displaced six direct candidates but admitted no additional candidate from the target manual in this case. Contextual reranking uses the same input pool, so cannot recover an excluded passage.

### Retrospective machine-speed replays (no fresh model execution)

Recombine the retained top-256 branch lists with deterministic ties; these are candidate-admission diagnostics, not canonical retrieval executions.

| Q3 case | Current RRF | DBSF replay |
| --- | ---: | ---: |
| saline-fluid sentinel | 68 | 61 |
| T2 | 1 | 1 |
| gas | 3 | 3 |
| NPHI | 22 | 24 |
| SP | 6 | 8 |
| Archie | 1 | 1 |

DBSF uses sample mean and standard deviation per returned branch (mean +/- 3 sigma, no score clipping, sum normalized contributions for available hits). It marginally improves the sentinel but still excludes it at 30. RRF equal-weight rank-constant values 10, 20, 60, 100, 120 yield sentinel ranks 88, 85, 68, 65, 65; at k=60, dense relative weights 0.5 and 2 yield 83 and 73. No tested setting solves admission. Strict per-document caps of 4/6/8 on retained fused results would admit the sentinel, but exclude NPHI at 30 even with refill. Parent dedup alone yields target rank 53. These illustrative replays must not be selected as target-tuned defaults.

### Performance

CPU-only, no CUDA: median evaluation 224.56 s, median reranker inference 189.89 s, median per-evaluation reranker share 82.3%; total 8,577.124 s, range 123.16–384.67 s. Median hybrid stage 44.11 s and lexical search 23.32 s. This is one particular CPU runtime, not product GPU latency or an accepted target. Warm/cold effects, per-pair token/batch costs, lexical search scaling, actual GPU availability/device choice, and fast-stage performance require measurement. Merely multiplying expensive cross-encoder candidates is not a default strategy.

## 3. Gemini Notebook external comparison (human-operated, 2026-12-20)

Separate black-box product development comparison, not a matched scientific Seneca-vs-Google experiment. The prescribed nested source order adds the known primary reference first, competing sources next, then remaining sources. Source counts and hypothetical Seneca chunk counts (not Gemini's own indexing counts):

| Stage | Sources | Seneca chunks | Cases submitted |
| --- | ---: | ---: | --- |
| A | 1 | 347 | Q1/Q2 |
| B | 5 | 2,820 | all 6 + duplicate SP |
| C | 10 | 6,706 | all 6 |
| D | 20 | 6,799 | all 6 |

The ten-source stage already includes 98.6% of the Seneca chunk population; stage D adds only 93 indexed chunks. Source count, content, chunk count and order are confounded. Later assessment uses the first SP answer and preserves duplicate; 20 unique stage-question pairs, 21 displayed answers. Exact source selections, source byte equivalence, web search disabled, fresh conversation per question, model identity/tier, internal retrieval/ranks, latency and citation targets were not independently verified. The staged notebook output includes user-visible search/status descriptions; they do not establish exact model call counts or implementation. Single observations cannot distinguish recovery from stochastic/context effects.

| Case | A | B | C | D |
| --- | --- | --- | --- | --- |
| saline-fluid sentinel | full | partial | partial | full |
| T2 | core correct* | core correct* | core correct* | core correct* |
| gas | n/a | core correct | core correct | core correct |
| NPHI | n/a | core correct | core correct | core correct |
| SP | n/a | core correct | core correct | core correct |
| Archie | n/a | core correct | core correct | core correct |

*The answers conflate relaxation time and decay rate in some statements; the central pore-size/fluid-property interpretation is responsive. Review the exact citation snippets and secondary quantitative claims before assigning a scientific label.*

18/20 fully responsive core judgments (including T2 caveat); 2/20 partial. This is a provisional content assessment, not verified citation precision/recall or a general accuracy percentage. Stage B's Q1 shifts from the operational attenuation mechanism toward another tool's QC thresholds and sodium interference. Stage C incorporates antenna loading, SNR and operational context but does not fully reproduce the original RF/spin-echo attenuation plus quantitative mitigation explanation. Stage D includes the original mechanism and complements it with other environmental and fluid effects. Partial answers are not wholly wrong; they provide related technical information. Neither exact target retrieval nor its citation identity is proven by answer text alone. The open-ended Q1 requires aspect-sensitive judgments, whereas the other five largely test specific fact recovery. No like-for-like answer comparison with the retrieval-only CRQ matrix is established.

## 4. Actionable lessons from related research and products

These are sources of tested patterns, not evidence that their published gains transfer to Seneca. Preserve the canonical pipeline; no separate PageIndex workflow or remote product dependency.

| Reference | Relevant established pattern | Seneca action / limitation |
| --- | --- | --- |
| [Qwen3 Embedding model card](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B), [paper](https://arxiv.org/abs/2506.05176) | Task-instructed query representation, unmodified document encoding; alternative rerankers | Retain instructed query comparator; compare alternate reranker only if isolated scoring justifies it. |
| [Qdrant hybrid and multi-stage queries](https://qdrant.tech/documentation/search/hybrid-queries/), [multi-representation](https://qdrant.tech/documentation/tutorials-search-engineering/multi-representation-search/), [grouping](https://qdrant.tech/documentation/search/search/) | Weighted RRF, DBSF, prefetch, multiscale representation and grouping | Fuse existing signals at machine speed; use canonical source scope. Current separate lexical backend means native engine capabilities do not imply an immediate drop-in migration. |
| [An Analysis of Fusion Functions for Hybrid Retrieval](https://arxiv.org/abs/2210.11934) | Evaluated normalized convex combination and RRF | Compare score-based fusion rather than invent arbitrary weights; tune only on separate judged development data and validate on untouched cases. |
| [Dense Hierarchical Retrieval](https://arxiv.org/abs/2110.15439), [LlamaIndex recursive retrieval](https://developers.llamaindex.ai/python/framework/integrations/retrievers/recursive_retriever_nodes/) | Document-level relevance, passage-level relevance, structural references | Use authenticated existing document/section/parent metadata and local passage ranking; preserve globally strong candidates and avoid rigid per-document caps. |
| [Anthropic Contextual Retrieval](https://www.anthropic.com/research/contextual-retrieval) | Chunk-specific context before dense and lexical indexing; wider reranking and context selection in its experiments | Test deterministic authentic context first on isolated artifacts, then separately test grounded chunk-specific contextualization if justified. Contextual BGE alone does not test this. Do not copy reported 150/20 settings as defaults. |
| [Azure hybrid/semantic ranking](https://learn.microsoft.com/en-us/azure/search/hybrid-search-how-to-query), [RAGFlow](https://github.com/infiniflow/ragflow/blob/main/docs/guides/agent/agent_workflow/basic_component.md), [Dify](https://github.com/langgenius/dify-docs/blob/main/en/self-host/use-dify/nodes/knowledge-retrieval.mdx) | Independent acquisition, reranker shortlist and downstream limits; weighted retrieval controls | Keep distinct controls and diagnostic observations; measure recall/cost tradeoffs, not arbitrary knob exposure. |
| [PageIndex](https://github.com/VectifyAI/PageIndex), [RAPTOR](https://arxiv.org/abs/2401.18059) | Hierarchical source navigation / retrieval over multiple abstractions | Reuse document structure precomputed at ingestion as relevance signals. Defer LLM-driven tree search and recursive generated summaries unless bounded experiments justify them. |
| [Gemini Notebook engine upgrade](https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-custom-personas-engine-upgrade/), [quality/speed upgrades](https://blog.google/innovation-and-ai/products/gemini-notebook/better-quality-speed-gemini-notebook/) | Multi-perspective information discovery and synthesis, selective reasoning paths per vendor descriptions | Treat observed answers as an aspiration for evidence completeness. Exact ranking implementation proprietary/unknown; do not infer it from status text. |
| [Late Chunking](https://arxiv.org/abs/2409.04701), [ColBERTv2](https://arxiv.org/abs/2112.01488), [HyDE](https://arxiv.org/abs/2212.10496) | Alternative contextual representations, late interaction, hypothetical query documents | Retain as conditional research options; extra indexing/model/latency costs, domain drift and grounding risks. No immediate pivot, live query rewrite or dependency addition. |

## 5. Proposed decision sequence (not yet authorized execution)

### P0 — Smallest experiments that identify the remaining failure

1. **Isolate BGE vs admission.** Score the known sentinel target against the already captured Q3 pool, using the exact original question, identical BGE/runtime and plain text. Measure actual raw score, relative rank/margins (compare with incumbent candidates), token lengths, effective truncation and score for verified parent/section context and contextual BGE input. Distinguish oracle injection from production candidate admission. Inspect representative top passages for independent alternative support versus irrelevant similarity. If target competes, admission is primary; if not, examine representation/reranker before broadening expensive BGE. Reuse existing scores where pair identity and runtime match; do not inject target into any production result.

2. **Profile rather than assume latency.** Decompose query embedding, lexical, vector, fusion, pair build, cross-encoder and assembly. Measure CPU cold/warm, batching, actual available GPU acceleration, token lengths and candidate cost. Measure a bounded wider reranking comparator if device/time capacity permits; do not blindly rerank 150 on CPU. Keep one canonical pipeline and a machine-speed candidate-selection budget. No new dependency/model substitution without authorization.

3. **Qualify answer output and T2 schema independently.** Preserve the earlier rejected response as historical unresolved, address structured-output diagnostics and, only with explicit authorization, run a bounded exact-evidence oracle generation and matched recovery-off baseline/treatment on the six questions. Good retrieval alone is insufficient. Score correctness, completeness, supported claims and citations; accept technically supported alternative passages, not only target identity. Do not bypass validation or force answers; valid abstentions remain valid outcomes. The previous interrupted R0/R2 run remains closed/incomplete.

### P1 — Machine-speed, source-aware candidate acquisition

4. **Exploit cheap cached observations first.** Reuse full ranked branch lists to compare established normalized fusion, parent grouping and source-aware allocation. Seek relevance-weighted document/section evidence rather than globally equal source quotas or target-driven weights. A protected portion of high-quality direct candidates plus evidence-driven diverse nominations is a candidate policy; prior 24+6 heuristic did not justify promotion. Document-level relevance must not be a hard filter that discards valid alternatives except explicit user-selected scope. Measure within-source rank, source diversity, redundancy, number of relevant reference and alternative passages admitted, displaced candidates and downstream support. Run the same comparisons across the six plus genuinely held-out cases where authorized; no tuning and testing on the same sentinel. Select the smallest policy that actually improves results, not more features.

5. **Make existing source intelligence operational.** Evaluate precomputed document/section/parent representations alongside passage retrieval with one bounded fusion/selection stage. Start with authentic parsed metadata available in the admitted snapshot and explicitly verified native/profiler artifacts where present, never assume private sidecars enrolled. Compare document/section signals against flat Q3 and a wider BGE shortlist; retain direct retrieval. If metadata is unreliable or absent, report fallback. Test document-aware contextual indexing (deterministic title, section, verified terminology, then optional chunk-specific sourced contextual text under separate compute authorization) against current index on isolated disposable snapshot/artifacts. Original evidence text and locators remain unchanged; no reindexing of protected workspace. Anthropic-style contextual indexing is distinct from contextual BGE. Track representation provenance, cost, reuse and query-time performance.

6. **Evaluate knowledge dilution and complementarity.** Mirror predeclared nested source subsets with each relevant source present; preserve exact questions and fresh-turn/resolver identities. Report source and chunk counts, acquisition/reranking/assembly, actual evidence and answer score. Where useful add predeclared distractor ordering and a held-out paraphrase/ambiguous query set to distinguish source count, content and density. Judge Q1 by coverage of the operational mechanism, alternative valid mechanisms, mitigation and supporting citations, not literal passage match. Assess redundant context versus complementary source support and distinguish fact lookup from genuine synthesis. Compare the existing fixed model/config and explicitly selected treatment, not Gemini internals. Gemini remains a behavior reference, not a target-tuning or scientific oracle.

### P2 — Conditional follow-ons

- Compare an instruction-aware reranker (e.g., Qwen3 0.6B) or efficient smaller/optimized BGE only if P0 shows ranking/latency warrants it; retain quality/custody and deployment constraints. Compare pre-index contextualization/alternative embeddings only on disposable artifacts.
- Domain-grounded query expansion/decomposition may preserve original query plus evidence-bound alternate formulations; prior generic rewrite drift is counterevidence against unconditional rewriting. Consider bounded recovery for inadequate evidence coverage only after robust support criteria and measured benefit, not simply to avoid an abstention.
- Keep late interaction/learned sparse retrieval, broader contextual windows, multi-level summaries and tree navigation in research backlog. No parallel product, LLM-intensive interactive search or premature promotion.

## 6. Disposition

CRQ retrieval-only result is positive but incomplete (3/6 to 5/6 exact assembled reference cases; sentinel still unresolved). Gemini answers exhibit non-monotonic completeness and full multi-source synthesis in the final observed stage. Actual Seneca answer benefit and citation correctness remain unmeasured. The next decision should be made after a small targeted scoring/latency investigation and answer-schema check, not a large new implementation or review loop. Do not discard the other research options; reprioritize them using evidence. No changes to models, production settings, canonical indexes, protected Gold Lab or release state are authorized by this document.

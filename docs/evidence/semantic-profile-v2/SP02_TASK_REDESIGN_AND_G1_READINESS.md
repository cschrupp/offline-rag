# SP02 — Task redesign and G1 readiness

**Original preparation status:** deterministic contracts and planning helpers implemented; ready for independent review. G1 live execution remains withheld.
**Current disposition (2026-12-14):** SP02D provider-free canonical integration is implemented and deterministically qualified; see [SP02D closeout](SP02D_CANONICAL_EXECUTION_AND_MATERIALIZATION.md). This does not change G1's withheld status.
**Base:** `f8c8d1ac11ddc3498e9533b673c9114b36709af9` on `research/ssc02-04`.
**Authority:** SP01 accepted; this work implements the deterministic corrections authorized in the SP02 acceptance. It does not authorize inference or source transmission.

## Decision and scope

The former 146-page, all-products extraction request is retired as the proposed execution plan. Keep its schemas, exact preflight records, source bundle, deterministic inventory and measurements as historical evidence; they are not edited or reused as the new task identity. SP02 now separates document discovery, selective navigation, terminology analysis, and host-side consolidation. A task is sent only after exact per-arm input counting confirms it fits. No arbitrary target call count or terminology inventory cap is imposed.

This follows the discovery/section/terminology separation in [Semantic Profile V2](../../SEMANTIC_PROFILE_V2_DESIGN.md) and its staged plan ([SP01–SP10](../../SEMANTIC_PROFILE_IMPLEMENTATION_PLAN.md)). SSC-REF-01/03/06/07 motivate explicit descriptive, concept, topic and applicability fields; SSC-REF-08 motivates keeping instrument/measurement senses distinct; SSC-REF-14/21 motivate source-based quality assessment; SSC-REF-22 motivates counting the rendered prompt. Those publications inform the design, not Seneca efficacy.

## Immutable source and historical reference

The private source package remains at `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/sp02-mrex-source-export-20261213` (directory `0700`, files `0600`). Its manifest SHA-256 is `96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`.

| Bound input | Identity | Verified properties |
| --- | --- | --- |
| Source PDF | `ECLI-MREX-20-00-001.pdf`, SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b` | 3,919,975 bytes; identical source version for both future arms |
| Parsed artifact | `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`, SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1` | 1,044,919 bytes; 1,537 ordered blocks, physical pages 1–146, 256 section paths, zero parser warnings |
| Deterministic seed | `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778` | 3,209,925 bytes; 5,636 candidate occurrences, 256 sections, one explicit structure candidate; every occurrence retained |

The private package verifier previously matched all source block text and candidate spans to the parsed artifact. Its source-wide text is not included in this repository document or model output. The parser has OCR disabled; its 56 table blocks are flattened text without verified cell boundaries. There are 56 table blocks and 849 literal nonempty table rows (Appendix B has 20 literal rows). These are row observations only, not a cell-level inventory. The existing deterministic row extractor requires a parsed artifact identity and known block provenance. No source contents, previous profiles, target question, retrieval output or answer are supplied to new tasks. No separately stored GPT-6.2 frontier profile was found in the inspected qualification/diagnostic roots. If it is recovered, retain it as an exploratory comparison artifact only, not task input or ground truth; do not reconstruct a missing output.

**SP02C count clarification:** The historical “Appendix B has 20 literal rows” phrase above overstates its scope. It counted 20 nonempty Markdown lines in the flattened B.1 table block on physical page 125: one header, one Markdown separator and 18 nonempty data lines. The native source inspection covers all 11 page-local Appendix B tables on physical pages 125–135 and reports 237 row slots including 11 table headers (226 after subtracting those headers; blank data rows may remain). These use different scopes and units and are not directly comparable. See [SP02C native structure and terminology](SP02C_NATIVE_STRUCTURE_AND_TERMINOLOGY.md) for the source-bound qualification and private artifact identities.

**SP02C frontier-prototype custody clarification:** The “no separately stored GPT-6.2 frontier profile was found” statement records the earlier SP02 preparation search. The Human subsequently supplied the frontier bundle; it is now checksum-verified in private custody as an exploratory reference only. It was not supplied to Qwen and is not used as a reference standard. See the SP02C closeout for its digest and handling.

## Executable task sequence

All IDs visible to a model are compact task-local handles (`ctx_N`, `cand_N`, `sec_N`, `row_N`, `obs_N`, `part_N`, `rollup_N`). The host keeps the one-to-one mappings to source blocks, ordering, spans, page labels and artifact hashes in private custody. Every source-derived claim still cites context handles. Both model arms receive the same source text, task boundaries, prompt bytes, schema, normalization and output reservations; the common partitioner accepts a boundary only when it fits each arm's own exact model-specific count.

### 1. Document-level discovery and understanding

First measure one complete parsed-document discovery request using the full strict response contract. If it fits both arms' input limits and the chosen output reservation, one request per arm can directly produce the document-level discovery fields.

If the whole-document request does not fit, use `plan_matched_source_partitions` to split ordered blocks at contiguous structural path boundaries, refining oversized units only as necessary. Every block is accounted for as a partition or explicitly unfit. Each partition returns only short source-supported topic observations with citations and explicit coverage/omissions—not a repeated executive summary or full document profile. The host consolidates exact duplicate observations only; it does not semantically merge paraphrases. It then uses bounded, hierarchical rollups that must cite their input observation IDs, cover each input exactly once, and strictly reduce the observation count. Before each rollup and final synthesis the exact rendered request is counted again. Final synthesis receives compact observations, source-identity contexts and explicit omissions. If it cannot fit or any partition is incomplete, preserve usable partial products and mark the document product incomplete; never claim full coverage.

### 2. Selective structural navigation

Navigation is a separate task after discovery. The deterministic seed supplies section candidates in source order; the current implementation does not claim to rank those candidates semantically on the host. Compact heading contexts and linked topic observations are batched under the shared per-arm token limit. The response must decide each supplied candidate exactly once: a cited concise description or a reasoned omission (`heading_sufficient`, redundant, insufficient context, or outside selected scope). Thus the stored descriptions are selective, while candidate inclusion remains auditable and uncapped.

Source-authored TOC/glossary/index rows are processed separately from section descriptions so large row inventories do not multiply heading context. The model returns only the source label and an explicitly printed page label; the host resolves physical destinations only after all document headings and rows are available. Forward references therefore work across partitions. Ambiguous headings, absent printed/physical mapping, unresolved destinations and conflicting references remain explicit unresolved states. Printed labels are never substituted for parser physical page IDs.

Deterministic Appendix B/table row extraction is eligible where parsed rows can be tied to a source block and exact row span. Current flattened table text does not establish column/cell boundaries. Preserve row text and provenance without claiming cell-level meaning. The same constraint applies to other tables unless the parsed artifact exposes verified cell structure.

### 3. Acronym, mnemonic and terminology analysis

Send every deterministic candidate occurrence through compact host-issued candidate IDs. The host inventory remains complete and uncapped. Candidate cues include exact observed spelling, context ID, recognition rule and its occurrence ordinal within that context; source text supplies surrounding meaning. Different occurrences are never grouped only by spelling. The model assigns each candidate to a contextual sense, non-identifier, unresolved state or explicit conflict, and records source-supported expansions, units, instrument/tool/revision applicability and evidence context IDs.

The model may independently discover additional identifiers. For each it must return exact spelling plus a literal quote from a supplied context. The host resolves the quote mechanically against that source block. A unique match becomes a source-bound occurrence; zero or multiple matches remain unresolved/ambiguous. A model cannot provide offsets or source block IDs. Every seed candidate must be accounted for, and the new-term inventory carries complete/partial/unavailable/not-found status and omissions. There is no maximum inventory cardinality. A terminology stage can remain partial without erasing a qualified discovery product.

### 4. Host-side consolidation and validation

The host validates strict schemas, task identity, candidate accounting, context references, conflict binding, parsed source/page/block bindings and exact occurrence spans. It resolves source-authored navigation references against the complete parsed structure and physical-page map. It preserves raw output, normalized output, stage/call receipts, model and contract identities, coverage and omissions separately. Host checks do not establish semantic correctness; that requires the blinded source review below. No model-generated or deterministic row is treated as an authoritative answer passage.

## Preflight and budget policy

Every task uses a versioned prompt and schema identity. Existing task-specific reservations are proposed as follows; these values do not override the runtime's effective context or authorize provider calls.

| Stage | Proposed output reservation | Context treatment |
| --- | ---: | --- |
| Whole-document discovery | 8,192 tokens | Count rendered messages, exact schema/framing, output, and safety margin |
| Topic partition | 4,096 | Same; partition source blocks structurally |
| Topic rollup | 4,096 | Same; recount every hierarchy level |
| Final document synthesis | 8,192 | Same; recount exact final observation set |
| Section descriptions/source navigation | 4,096 | Separate batches, common boundaries across arms |
| Terminology partition | 8,192 | Every candidate and context is accounted; partition as required |

Use the existing 65,536-token effective context only after runtime identity is reverified. The existing task budget arithmetic is `context − output − schema/framing − safety`; any nonpositive or over-limit request fails closed. The precise schema/framing counts and safety margin must be supplied by the exact provider tokenizer/chat template, not assumed from JSON byte size.

The old page-wise all-products estimate was **147 requests per model**, 870,686 rendered input tokens per model and 2,400,256 reserved completion tokens per model (294 total requests for two arms). It was a preflight estimate, not executed work. It is preserved in `SP01_SP02_PREPARATION.md` and its private historical JSON. It is not a valid estimate for the new contracts.

For this revised payload, byte-size measurements from the verified source and current serializers are: complete-document discovery input 639,912 UTF-8 JSON bytes; a whole-source topic task 639,882 bytes before structural partitioning; all-block terminology input with all compact candidate cues 1,500,331 bytes. The source block JSONL is 1,111,219 bytes; the historical pagewise model-input JSONL is 1,833,580 bytes. These figures exclude prompt bytes, response schemas, provider framing and generated observations. They are not token counts and cannot establish whether a request fits. Exact tokens, call count, wall time and monetary cost remain unmeasured until model/runtime identities and tokenizer artifacts are selected and verified.

The call count is computed from the selected plan, not targeted in advance. Per arm:

`discovery = 1 whole-document call, OR P topic-partition calls + R bounded rollup calls + 1 final synthesis call`.

Add the exact number of section-description batches, source-navigation-row batches and terminology batches produced by exact matched preflight. Host consolidation/validation requires no model call. These counts are generated before execution, checked against explicit provider call/output ceilings, and include any authorized correction attempt. No model/provider retries are implicit. Because no generated topic observations exist, exact `R`, final synthesis size, batch counts and total task count cannot yet be established; if the exact final aggregation cannot fit after permitted rollups, stop before that provider call while preserving partial products.

### Current provider readiness

- **Qwen4:** historical candidate was LAN OpenAI-compatible `http://192.168.2.140:8080/v1`, model `qwen4-35b-a3b-ud-q4_k_xl`, repository revision `unsloth/Qwen4-35B-A3B-GGUF@85a51187d937d87d799be9a10fa30732ee31432`. This identity and 65,536-token context are historical, not current verification. The exact tokenizer artifacts previously used (`tiktoken.model`, `tokenizer_config.json`, `encoding_qwen4.py`) are not present in the currently checked local model/cache roots. Current model digest, template, reasoning setting, effective context and exact count are therefore unavailable. Do not substitute another tokenizer or model.
- **Frontier arm:** no selected callable frontier API/runtime, model digest, tokenizer or credentials were available in the inspected environment. The ChatGPT conversation/runtime is not assumed to be an API endpoint. G1 needs an actual selected environment and its exact count adapter before source delivery.
- **Matched run:** the same source package, structures, prompts, schema, normalization and stage budgets must be used for both arms. If one arm's context is smaller, the shared planner adopts the common structural partition boundaries and each request is counted with its own tokenizer/template. Model outputs remain sealed until both arm outputs are complete. No previous profile or answer is an input.

Provider pricing and measured throughput are unavailable, so a dollar or elapsed-time estimate would be fabricated. Once models are verified, cost is calculated from measured per-stage input/output usage and the selected provider's current rate, with missing telemetry reported as unavailable rather than estimated.

## Independent source-based quality assessment

Use the existing private `reference_review_protocol.md` and blank `reference_audit_template.csv`; do not author labels from candidate inventory or either model output. Two qualified reviewers independently inspect the original PDF and parsed artifact, then resolve disagreement with recorded source locators. Freeze reference material before unblinding outputs. Review source identity/applicability, document scope/topics, navigation, and meaningful acronym/mnemonic occurrence plus contextual-sense coverage. For other identifier classes use a predeclared section/category-stratified sample with denominator. Keep occurrence discovery separate from sense classification and expansion accuracy. Explicitly label unknown, conflicting, OCR-unavailable, table-cell-unavailable and unreviewed items. If the review is sampled rather than a full census, report sample coverage only; do not claim comprehensive recall.

Compare supported discovery fields, topic coverage/factuality, terminology occurrence and sense precision/recall, unsupported or wrong expansions, ambiguity/conflict retention, applicability and units, navigation/printed-to-physical locator correctness, omission coverage, profile compactness, calls/tokens/time and failures. No composite score is predeclared, and the frontier model is not ground truth. This source-level experiment does not establish general model superiority or retrieval efficacy.

## Deterministic qualification and remaining gate

Added strict Pydantic contracts, exported JSON Schemas, task-specific prompts and host preparation/validation helpers. Coverage includes nullable/ambiguous term spans, repeated occurrences, unknown and conflicting senses, additional term matching, forward navigation references, ambiguous destinations, printed versus physical pages, unresolved navigation, flattened row-only table handling, full-document versus structural partition planning, matched per-arm partition boundaries, complete candidate accounting, exact-only topic consolidation, hierarchy reduction/lineage, and aggregation/input-budget failures.

Focused validation on the research branch: **73 passed** across the SP02 task contracts, SP01 discovery, semantic catalog profiles and enrichment tests. Schema export, Ruff check/format and `git diff --check` passed for the implemented task contracts. This does not qualify live model behavior.

**G1 remains withheld.** Before G1 execution, verify the current model/provider identities, obtain an actual frontier runtime selection, restore/verify exact model-specific tokenizer and chat-template counts for both arms, compute all stage call/output ceilings from the resulting plan, and obtain explicit source-transmission and execution authorization. No inference, external source transmission, retrieval, reindexing, workspace change, Gold Lab action, production activation or modification of historical MReX results occurred in this work.

# SP02 — Task redesign and G1 readiness

**Original preparation status:** deterministic contracts and planning helpers implemented; ready for independent review. G1 live execution remains withheld.
**Current disposition (2026-12-15):** SP02D provider-free canonical integration and SP02E are accepted; G1-P runtime and source-free calibration are complete. The Human authorized G1 source-bearing execution. The fixed arm stopped after its first request timed out and one authorized identical-request resubmission returned HTTP 502; no profile was materialized and the adaptive arm was not started. See the G1 execution addenda below.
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
| Parsed artifact | `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`, SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e` | 1,044,919 bytes; 1,537 ordered blocks, physical pages 1–146, 256 section paths, zero parser warnings |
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

## SP02E acceptance and G1-P read-only preflight — 2026-12-14

**SP02E disposition:** independently accepted for provider-free scope by SOL at `1b7496053775b855d460ab587b6354bde9514f9c` on `research/ssc02-04`. E-C1–E-C5 are accepted. The preflight below does not authorize live execution. No inference request, source transmission, retrieval, reindexing, workspace mutation, or Gold Lab action was performed.

### Source custody

The private bundle manifest still has SHA-256 `96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`; all 15 files listed by the manifest matched their pinned sizes and SHA-256 values. The export root remains mode `0700`, and listed files are mode `0600`.

The content-addressed Rev D PDF was rehashed at its retained source path: SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`, 3,919,975 bytes. The immutable parsed artifact was rehashed without conversion: ID `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`, SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`, 1,044,919 bytes. The deterministic seed file SHA-256 is `d20250bc0788618fc66a96c4facbb875210152f10ec22b67ec469e07aaff0184`; seed ID `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778` passed `validate_seed_source_binding` against that parsed digest. It accounts for all 1,537 blocks, with zero seed omissions, 5,636 candidate occurrences, 256 sections and one explicit structural-navigation candidate. No Docling conversion was repeated. The PDF is referenced by its immutable content-addressed path and is not copied into the private source export.

### Runtime and request measurement

The current workstation environment file points the ordinary Seneca generation setting at local OpenAI-compatible `http://127.0.0.1:11434/v1`, model `qwen3.6:35b-a3b`. That is not the requested Qwen4 pilot identity. A single metadata-only `GET http://192.168.2.140:8080/v1/models` to the historically used LAN endpoint timed out during connection. It submitted no generation request and returned no current model metadata. Therefore the current Qwen4 provider implementation/version, model digest and quantization, effective context, runtime settings, reasoning configuration, and provider-side structured-output behavior remain **unverified**. The former `qwen4-35b-a3b-ud-q4_k_xl` identity, model revision, and 65,536-token context are historical evidence only.

The codebase's verified Qwen4 counter requires the pinned `tiktoken.model`, `tokenizer_config.json` and `encoding_qwen4.py` artifacts. Those artifacts were not found in the inspected Seneca, project, Hugging Face cache, or user download roots. The historical artifact hashes and encoding identity remain documented above, but the tokenizer is not available to execute here. The counter contract would count the rendered message template with thinking disabled plus the serialized JSON response-format charge. The actual LAN server's current template/framing and strict-schema handling cannot be reconciled while its metadata endpoint is unavailable. No `cl100k_base` count or substitute tokenizer was used.

The canonical builders were exercised locally without a provider to measure serialized request components in **UTF-8 bytes only**. These are candidate request constructions, not token counts or submitted requests; they exclude HTTP/provider framing:

| Candidate request | Source/user payload bytes | System instruction bytes | Response schema bytes | Message + response-format bytes | Tool directory bytes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fixed whole-document discovery | 639,912 | 1,552 | 5,920 | 681,327 | — |
| Tool-assisted whole-document discovery | 639,912 | 75,039 | 8,046 | 766,183 | 72,871 |
| Fixed all-source terminology (unpartitioned candidate only) | 1,500,331 | 2,162 | 8,278 | 1,646,159 | — |
| Tool-assisted all-source terminology (unpartitioned candidate only) | 1,500,331 | 55,962 | 9,869 | 1,708,994 | 53,184 |

The tool-directory byte counts are reported separately; their Qwen4 token counts are unavailable. The complete-document and all-source terminology requests above are not asserted to fit or to be actual planned requests. The runner must use exact Qwen4 accounting to select whole-document versus structural partitions and to compute terminology and navigation batches. No token measurement was fabricated from bytes.

### Deterministic workload, reservations and ceilings

With native observations disabled in both arms, the canonical preparation yields 1,537 source contexts, 5,636 terminology cues, 256 section candidates, one source-structure candidate and 865 literal navigation-row cues. This is the source-bound deterministic inventory; it is not yet the exact provider task/partition count. Task-unfit source blocks and navigation/terminology partition counts remain unknown until exact runtime-bound measurement succeeds.

The selected route is therefore not yet determinable. The runner first measures one whole-document discovery task per arm and uses it only if it fits. Otherwise it constructs structural topic partitions, then output-dependent rollups and one final synthesis. Navigation batches depend on the final discovery topics; terminology batches depend on exact Qwen4 input measurement. The fixed arm would submit one provider request per executed task. The tool-assisted arm uses the same base task preparation with its authorized handle directory; set `maximum_tool_calls_per_task=2`, giving at most three provider submissions per eligible task. The implementation default is four and must be explicitly overridden for the pilot. No provider retries are authorized.

Existing output reservations remain: whole discovery 8,192; topic partition 4,096; rollup 4,096; synthesis 8,192; navigation 4,096; terminology 8,192 tokens. A proposed 4,096-token input safety margin would yield, **only if** 65,536 tokens is verified as the current effective context, usable input ceilings of 53,248 tokens for 8,192-output stages and 57,344 tokens for 4,096-output stages. This is a proposed margin, not a claim about the unavailable current runtime.

After exact preflight, freeze deterministic counts `P` (topic partitions), `N` (navigation batches) and `T` (terminology batches), and whether whole-document discovery fits. Let `D=1` for the whole-document path, otherwise `D=P+1` for partitions plus final synthesis. A bounded proposal is: fixed-arm ceiling `D + N + T + (8 rollup submissions when partitioned)`; tool-arm ceiling `3*(D + N + T) + (24 rollup submissions when partitioned)`. The per-stage attempt ceilings must be the corresponding terms in these sums, and the maximum reserved output is each stage ceiling multiplied by that stage's existing output reservation. These ceilings count provider submissions, including tool turns. Expected workload is one submission per fixed task and one to three per tool-assisted task, plus only the rollups actually required by generated topics. Exact `P`, `N`, `T`, final completion ceilings, and numerical overall totals cannot yet be stated.

**Resumption invariant not currently met:** the checkpoint store durably counts attempts, but the current stage and overall ceilings are supplied again by settings on every resume; those ceiling values are not bound into an immutable run configuration in the checkpoint scope/attempt records. A resumed run could therefore be configured with a higher maximum. Do not begin G1 until the chosen pilot limits are enforced as immutable across resumption (or the pilot is explicitly configured as non-resumable and stopped rather than resumed). This is a concrete implementation blocker to the requested non-increasable ceilings.

### Custody and source-based assessment

The existing checkpoint store durably retains validated canonical response payloads, usage, content-addressed request hashes, stage, and sanitized attempt outcomes. It does **not** persist the exact submitted request body; the attempt record retains the request hash and token/accounting metadata. Tool interaction receipts (requested host handles and hashes for the tool result and bound follow-up request) are returned in the in-memory experiment result, not committed as durable interaction records. Tool results are source-derived and reproducible from handles, but exact request/tool-history preservation cannot be claimed from the current durable artifacts. These custody gaps must be resolved or explicitly excluded from the frozen pilot record before source transmission.

The private bundle includes the source-only reference protocol and blank audit template. The protocol requires two technically qualified reviewers to independently prepare and freeze references before unblinding either model arm, then reconcile with source locators while preserving separate original reviews and adjudication provenance. The deterministic seed may only be used after reference freeze as a coverage cross-check. No independent labels exist yet. The two arms can use separate strategy/arm execution identities and checkpoint scopes, but no run is prepared because the exact Qwen4 identity and tokenizer are unavailable.

### G1-P disposition

**Not ready; stop before the first live inference request.** Blocking items are: (1) the LAN Qwen4 metadata endpoint is unreachable, leaving the current model/runtime identity and effective context unverified; (2) the exact Qwen4 tokenizer/chat-template artifacts are unavailable, preventing exact full-request accounting, route selection and numerical partition/call ceilings; (3) checkpoint resumption does not bind selected ceilings immutably; and (4) exact requests and tool-interaction receipts are not durably retained under the existing SP02 checkpoint mechanism. The read-only source and seed identities are verified. Do not substitute the ordinary workstation Qwen3.6 setting or reuse historical Qwen4 identity as current evidence.

## G1-P bounded readiness corrections — 2026-12-14

The Human authorized P-C1–P-C4 provider-free corrections from starting commit `cec6ea1fdbc0f99d6cb19617a72053d4811297d4`. This addendum preserves the historical preflight above. No generation, source transmission, retrieval, reindexing, workspace mutation or Gold Lab operation was performed.

### Immutable run configuration and durable custody

Each SP02 run now requires a caller-issued `checkpoint_run_id`. Its existing private checkpoint scope stores a write-once, checksum-verified `sp02-run-configuration-v1` record binding the run ID, source and deterministic seed identities, strategy and arm, provider/model/configuration identities, generator adapter, tokenizer and measurement callable identities, context and safety margin, overall and per-stage submission ceilings, output reservations, tool limits, prompt hashes, stage schemas and execution contracts. The immutable configuration digest is included in every provider-attempt record. A mismatch or a missing manifest beside prior attempts, response checkpoints, request artifacts or tool receipts fails before provider submission. Failed and interrupted attempt records continue to consume the same durable counters; there are no implicit retries.

Before `Generator.generate` is called, the existing checkpoint store now retains the exact canonical `GeneratorRequest` object bytes passed across that interface, its SHA-256 and byte length, and the association in the already durable attempt record. This is the canonical application request, not a captured HTTP wire body: provider adapters may serialize it and add runtime-specific framing. Validated responses continue to use the existing response checkpoint. Tool receipts durably retain the exact validated action, host-issued handles, source-derived result and result digest, with links to the triggering request and the subsequent request that contains the tool result. On reload, both links are checked against retained attempts and request bytes. Requests, responses, tool results and run configuration remain in the private checkpoint scope; no credentials or source-derived payloads are copied into Git or ordinary logs.

### Accepted call ceilings

`build_sp02_call_budget` now computes the accepted stage limits and overall ceiling from the selected discovery route and deterministic per-arm counts `P` (discovery partitions) and `T` (terminology partitions). Unused discovery stages are zero. Navigation is output-dependent but capped at the accepted stage ceiling. The fixed arm uses no tool actions; the adaptive arm permits at most two actions per eligible task and at most three provider submissions for that task. The ceiling arithmetic is:

| Discovery route | Fixed overall ceiling | Adaptive overall ceiling |
| --- | --- | --- |
| Whole document | `1 + 16 + T` | `3 + 32 + 3T` |
| Partitioned | `P + 8 + 1 + 16 + T` | `3P + 8 + 3 + 32 + 3T` |

The eight rollup submissions are the maximum in either arm; they are not multiplied by three. Stage limits must sum to the overall ceiling and are sealed with it. No numerical `P`, `T`, route selection or overall ceilings are claimed because exact Qwen4 request measurement is still unavailable. UTF-8 byte measurements above remain byte measurements, not token estimates.

### Current non-generative Qwen4 preflight

The LAN server is reachable for read-only metadata checks. `GET /health` and `GET /v1/models` returned HTTP 200 and reported service `strata`, model ID `qwen4-35b-a3b-ud-q4_k_xl`, loaded status and context fields of 65,536 tokens. The HTTP `Server` header reports `BaseHTTP/0.6 Python/3.12.3`. These are endpoint claims, not independent verification of model artifact digest, quantization, effective runtime context or inference behavior. `/version`, `/openapi.json`, `/docs` and the tested GET tokenizer routes returned 404; the service metadata does not expose provider build/version, model artifact digest, tokenizer, chat template, thinking/reasoning setting, structured-output enforcement or generation parameters. The ordinary workstation application configuration still points to local Qwen3.6; it was not changed.

The pinned Qwen4 tokenizer artifacts required by the repository counter (`tiktoken.model`, `tokenizer_config.json` and `encoding_qwen4.py`) were not found in the project, local Seneca model/tokenizer stores, Hugging Face cache or inspected Downloads path. No exact Qwen4 token count, provider framing charge, directory-only token count, request fit decision or numerical `P`/`T` can be reported. The 65,536 value is metadata-reported and cannot yet be used as a verified context ceiling. If the exact tokenizer/template and framing cannot be established by metadata or available artifacts, the next step is a separately authorized, source-free calibration; it was not run here.

### Source custody and qualification

Read-only verification rehashed the private bundle manifest (`96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`) and all 15 listed files, checked their recorded sizes and modes, and validated the Rev D PDF SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`, parsed artifact ID `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833` / SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`, and deterministic seed ID `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778`. The seed passed source binding validation and accounts for 1,537 of 1,537 parsed blocks with zero omissions. No conversion was repeated; private source-derived files remain outside the repository.

Focused provider-free qualification passed **104 tests** across SP02 execution and workflow, semantic enrichment, task contracts, catalog profiles and discovery. It covers immutable overall/stage/tool/output ceilings and runtime/source/arm bindings across resumption, missing manifests, failed/interrupted attempt accounting, request persistence before generator invocation, exact canonical request digests and file modes, private tool action/result custody and linked requests after resumption, budget formulae, and existing fixed/tool-assisted workflows. Ruff check, format check, Python compilation and `git diff --check` passed.

**G1 remains blocked.** The endpoint is back for metadata access, but exact model artifact identity and exact Qwen4 token/framing accounting are unavailable. No G1 request or source transmission is authorized by this readiness work.

## G1-P runtime readiness follow-up — 2026-12-15

This addendum records the bounded R1–R4 follow-up from accepted starting commit `9034f32cb539f14db0291dbd4daa4902e7b4aa8a`. It supersedes the prior “endpoint unavailable / tokenizer unavailable” status only where new evidence below supports that change. No model generation, MReX source transmission, retrieval, reindexing, workspace mutation or Gold Lab operation occurred.

### R1 — Historical checkpoint compatibility

The historical semantic-enrichment checkpoint roots were created with the prior default directory mode `0755`; their source-bearing attempt records, validated payloads and job-state files remain mode `0600`. The compatibility correction permits reading owner-owned legacy directories only when they are not group/world-writable, while continuing to validate files as private. New directories remain mode `0700`. SP02 run configuration, request and tool-interaction custody remains ineligible under a non-private root: binding or using an SP02 run requires the cache root, scope and attempts directories to be private. No historical artifact was chmod'ed or rewritten.

The retained `stage-pilot-reviewed` checkpoint set was opened from a permission-preserving disposable copy: 4/4 validated payload checkpoints and all 5 attempt records loaded. SP02 binding correctly failed closed on the legacy `0755` root. Focused regressions cover legacy read compatibility and rejection of group/world-writable directories. R1 is closed for the inspected historical checkpoint format; this does not make legacy directories eligible for SP02 source-bearing execution.

### R2 — Read-only runtime and tokenizer inspection

The Human-reported LAN endpoint is reachable for metadata-only inspection. `GET /health`, `/v1/models`, `/props`, `/metrics` and `/slots` returned HTTP 200. The service reports `strata`, loaded model `qwen4-35b-a3b-ud-q4_k_xl`, PolyStrata build/engine `0.1.66`, one slot, and `n_ctx`/maximum context `65,536`. The endpoint-reported default generation settings are temperature `1.0`, `top_p=0.95`, `top_k=20`, and `n_predict=-1`; the Seneca adapter sends the stage output reservation as `max_tokens` and, for this LAN endpoint, requests `chat_template_kwargs.enable_thinking=false`. These are current endpoint/configuration observations; the server's compliance with the request controls has not been exercised.

`/props` reports the loaded path under Hugging Face snapshot `85a51187d937d87d799be9a10fa30732ee31432c`, `UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf`. The alias/path identify the intended quantization but do not prove the bytes loaded. The upstream pinned repository manifest lists expected SHA-256 values `c70ce391c1a6bb464837e52c5c5648292cb48b7ab38fb01b2238ed0676b97cb8` and `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` for the two shards. The server filesystem is not mounted locally and SSH/TCP 22 timed out, so neither loaded shard was rehashed and launch arguments/environment could not be inspected. The actual GGUF digest and launch configuration remain unverified.

The exact repository-pinned tokenizer artifacts have been recovered privately from `Qwen/Qwen4-35B-A3B@c93e56b88723044caa5fb44d752795e41f7a0cc8`; no model weights were downloaded. The files under `/home/user/.local/share/seneca/models/tokenizers/qwen4-official-tokenizer-v1` are mode `0700` (files `0600`) and match:

| Artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| `tiktoken.model` | 4,827,458 | `0962a705e31bbe4a227efd28017240ad97378a5aeb16ea0fa0b818048dda7315` |
| `tokenizer_config.json` | 7,334 | `905ca410d792e6ac350c8b3047f49ea51ab5e9a2e83f054226a68cf458112d15` |
| `encoding_qwen4.py` | 32,745 | `65b904c1196040fce39387469b9c94a80d005a031eef441fdcdc282f2ee50ad7` |

The live template returned by `/props` is 11,373 UTF-8 bytes, SHA-256 `50383841da44f207c2963a785171af043576cd160e905140878537cf72dd4e78`. Local rendering with the verified tokenizer matched the endpoint template's rendered token IDs for two synthetic text-only cases: a one-turn request (39 tokens) and a multi-turn history (61 tokens). This supports tokenizer/template parity for those message shapes only; it does not establish provider-side structured-schema or tool framing. Seneca's exact local counter includes rendered messages and a tokenized response-format JSON charge. Whether PolyStrata adds, transforms or separately accounts for constrained-decoding grammar tokens cannot be established from metadata. No inference request was sent.

### R3 — Source-free calibration protocol prepared, not executed

Because provider framing and structured-output enforcement cannot be confirmed by metadata, the next calibration would use six independently accounted synthetic requests, each with `max_tokens=256`: (1) plain one-turn short messages, (2) plain one-turn longer/Unicode messages, (3) a small strict JSON schema, (4) a nested strict schema with required fields and `additionalProperties=false`, (5) multi-turn assistant/user history without a schema, and (6) multi-turn history containing a synthetic tool-result exchange followed by a strict structured response. Use no MReX, document-derived or source-like content. Compare Seneca's preflight count with provider prompt usage and any API Monitor token/grammar telemetry; record exact request digest, template/tokenizer identity, status, finish reason, usage, validation and latency. Keep these requests outside both experimental arm IDs and their call counters. This protocol is prepared only; explicit Human authorization is required before the first calibration request.

### R4 — Exact request accounting and remaining preflight blocker

The exact tool-directory costs were measured from canonical SP02 preparation using the recovered Qwen4 tokenizer. The discovery directory (source-block directory plus section handles) is 72,871 bytes and 33,824 standalone Qwen4 base tokens. The terminology directory (source-block directory) is 53,184 bytes and 25,152 standalone base tokens. For the actual canonical task inputs and schemas with a one-character placeholder instruction, the exact local request counts are:

| Candidate request | Local measured input plus response-schema charge |
| --- | ---: |
| Fixed whole-document discovery | 148,029 tokens |
| Adaptive whole-document discovery, with tool directory/turn contract | 182,506 tokens |
| Fixed all-source terminology candidate, unpartitioned | 401,554 tokens |
| Adaptive all-source terminology candidate, unpartitioned | 427,241 tokens |

Both whole-document discovery candidates and both all-source terminology candidates exceed the endpoint-reported context even before actual stage instructions; the selected path must be partitioned independently for each arm. The adaptive tool-turn directory adds 34,477 measured tokens to the placeholder-instruction whole discovery request and 25,687 to the placeholder-instruction all-source terminology request, including its turn schema/protocol effects. These are local rendered-request measurements, not server-confirmed prompt accounting.

With the previously proposed 4,096-token safety margin and existing output reservations, provisional placeholder-instruction partition planning produced fixed/adaptive discovery counts `P=3/7` and terminology counts `T=9/18`, with no unfit blocks in those placeholder plans. Their largest requests leave only 64/38 tokens for discovery and 271/14 tokens for terminology, respectively. Actual stage instruction strings are supplied to `SemanticProfileWorkflowSettings.instructions_by_stage`; no frozen G1 stage-prompt set or live execution caller exists in the repository. As the measured plans are nearly at capacity, these provisional counts cannot be sealed, and actual prompts may increase partition counts or make some source blocks unfit. The 65,536 context value is endpoint-reported, not independently validated against the loaded GGUF/runtime.

The accepted ceilings remain formulas over exact arm-specific `P` and `T`; unused route stages are zero, rollups are capped at eight submissions per arm, fixed/tool-assisted discovery and synthesis limits remain 1/3, 16/32 navigation, and terminology limits remain `T/3T`. Overall ceilings are the sum of selected stage limits, with no implicit retries and at most two tool actions per eligible task. Numerical ceilings cannot yet be sealed because the actual instructions and provider framing have not been frozen/confirmed. The fixed stage set and settings are identical by contract across arms except for the declared interaction strategy and its resulting directory/schema.

The durable-custody check is covered by `test_tool_interaction_resumes_from_the_shared_checkpoint`: after interruption and resume, the retained follow-up `GeneratorRequest` artifact contains the canonical source-derived tool result, its digest and attempt association are checked, and the receipt is bound to that request digest. This is the canonical application request body, not the serialized HTTP wire body. No credentials or API headers are retained.

**Disposition at this checkpoint:** R1 is closed. The prior limitations above are historical. The final G1-P update below records the later authorized source-free calibration, exact prompt set, Qwen4-tokenizer preflight, partition counts and hard call ceilings. Loaded GGUF byte verification remains unavailable and is accepted as a limitation. Source-bearing G1 still requires separate Human authorization.

## G1-P final direction and source-free calibration — 2026-12-15

The Human accepted the reported LAN runtime identity and authorized the bounded source-free calibration. This section supersedes the unresolved-readiness statements in the preceding historical addenda; it does not authorize sending the MReX source or running either experimental arm.

### Accepted runtime and accounting contract

| Item | Accepted or verified identity |
| --- | --- |
| Provider | OpenAI-compatible LAN endpoint, PolyStrata `0.1.66` |
| Model ID | `qwen4-35b-a3b-ud-q4_k_xl` |
| Reported model path | HF snapshot `85a51187d937d87d799be9a10fa30732ee31432c`, `UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` |
| Effective context / slots | Server-reported 65,536 tokens / one slot |
| Chat template | Server-reported template SHA-256 `50383841da44f207c2963a785171af043576cd160e905140878537cf72dd4e78` |
| Tokenizer | `qwen4-official-tokenizer-v1`, encoding `qwen4-verified-base`, verified with the repository `Qwen4ChatTokenCounter` |
| Thinking | Source-free requests used `chat_template_kwargs.enable_thinking=false`; SP02 requests retain the accepted no-thinking request setting |
| Model-byte verification | The serving filesystem and GGUF bytes were unavailable for independent hashing. This is an explicit limitation; no further SSH or launch-configuration investigation is planned. No digest is inferred from the model name or path. |

Tokenizer artifact hashes were rechecked at the existing private tokenizer root: `tiktoken.model` SHA-256 `0962a705e31bbe4a227efd28017240ad97378a5aeb16ea0fa0b818048dda7315`; `tokenizer_config.json` `905ca410d792e6ac350c8b3047f49ea51ab5e9a2e83f054226a68cf458112d15`; and `encoding_qwen4.py` `65b904c1196040fce39387469b9c94a80d005a031eef441fdcdc282f2ee50ad7`. The live template rendered to matching local token IDs for the previously retained synthetic one-turn and multi-turn examples. The counter measures the actual canonical request messages with the Qwen4 chat template and tokenizes the JSON response schema; structured requests additionally reserve 64 tokens for provider framing. This 64-token allowance exceeds the largest +41-token difference observed in the authorized calibration. The 4,096-token stage safety margin is separate. Schema framing was sampled only up to an 89-token nested schema; the 64-token provider allowance is therefore a conservative calibrated assumption, not direct measurement against the much larger SP02 stage schemas. The full canonical request is still measured before each provider submission and must fit together with its stage output reservation and safety margin; execution fails closed if it does not.

### Calibration observations

Six synthetic-only requests were executed under the separate calibration run, each with `max_tokens=256`, temperature 0, and no document-derived or MReX content. All returned HTTP 200 and `finish_reason=stop`; total latency was 14,250 ms, provider-reported prompt usage was 765 tokens, local rendered-message-plus-schema counts totaled 644 tokens, and completion usage totaled 129 tokens.

| Request | Local input + schema | Provider prompt | Difference | Completion | Latency | Assessment |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Plain, one-turn short | 44 | 44 | 0 | 2 | 2,235 ms | Exact-word check passed |
| Plain, one-turn Unicode | 85 | 85 | 0 | 90 | 6,107 ms | Exact-integer response contract failed; this is a free-text instruction-following observation |
| Strict simple schema | 98 | 139 | +41 | 7 | 1,672 ms | Schema and value valid |
| Strict nested schema | 140 | 180 | +40 | 12 | 1,718 ms | Required fields, bounds and `additionalProperties=false` valid |
| Plain multi-turn history | 73 | 73 | 0 | 5 | 918 ms | Expected marker passed |
| Strict structured multi-turn tool history | 204 | 244 | +40 | 13 | 1,600 ms | Valid against its exact synthetic tool result and nested schema |

The original response ledger's `schema_and_value_valid=false` for request 6 is preserved. A private, separate reassessment records that its response matches the exact request-6 tool result (`label=violet`, `count=2`) and schema; the original harness had compared it to request 4's unrelated expected value. Request 2 remains a failed free-text exact-format check and is not represented as successful schema enforcement. Thus three structured requests passed their schema and value checks; this small, source-free calibration does not establish behavior for all SP02 schemas or answer quality.

Exact request/response custody remains in the existing private directory `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/sp02-g1-source-free-calibration-2026-12-15` (directory mode `0700`, files `0600`): `manifest.json` SHA-256 `1a77bec7530c27acddac6955d2932741c276c8a1eb70b51153a74013b1d4ef2d`; exact six-request `requests.json` SHA-256 `caf54e6318454ecb22733e4c3a75db722a06dc4232cc534501a79590d0186716`; `responses.json`, including the independent request-6 reassessment while preserving the raw check, SHA-256 `051acb68f487ee18094a07abb23c9a70b5ca65c64bda2680695a2f64f8383149`. These artifacts are not copied into the repository. The calibration was not charged to either SP02 arm.

### Frozen SP02 prompts and response contracts

The following exact UTF-8 stage instructions are the fixed-arm system prompts and the base prompt for the adaptive arm. Prompt hashes are SHA-256 of these base prompt bytes as shown, excluding code-fence delimiters and without a trailing newline. The request-specific user payload is built by the canonical SP02 task builder. The canonical response JSON Schema and any applicable tool-turn schema are included in each measured request. Response schema hashes and stage output reservations are listed with each prompt.

| Stage | Response contract | Output reservation | Response-schema SHA-256 | Prompt SHA-256 | Standalone prompt tokens |
| --- | --- | ---: | --- | --- | ---: |
| `discovery_whole` | `semantic-source-document-discovery-whole-response-v2` | 8,192 | `1d7830d9ea1c6a5ba4528427972dda2ea3224d7ecf151aaab5cf46a49dd2125d` | `b30a1e353ddae86221f6be4ccbd03ea7ab811030c3af047b116158ec7a97e9c8` | 157 |
| `discovery_partition` | `semantic-source-document-topic-partition-response-v2` | 4,096 | `ff97b5774697bef3bc850d9f3fd13cee4036c7eeb9c30fe12eb955aa53012c3c` | `3e757d0aadd3b700ccc9ecae5b8380f7a05e7fc5509ea86878325e8bb09ace05` | 102 |
| `discovery_rollup` | `semantic-source-document-topic-rollup-response-v2` | 4,096 | `6cab6930d3bb7315f5427036de7886b5e679caeb810969db2d80f610e5df0c26` | `ac751d2091dce581ddf49bbe2324a52cadcb06c198964fa6c838f669f1f422e5` | 98 |
| `discovery_synthesis` | `semantic-source-document-discovery-synthesis-response-v2` | 8,192 | `bd14f19c7189f6ee0eb61a5fa61e9e33367e2a26c3402b390e41da00d3d0379a` | `20ca6ab759eed63838a41d72ff55a7a24e2f94db94d24815f6f92c994bfe1bba` | 139 |
| `navigation` | `semantic-source-navigation-task-response-v2` | 4,096 | `c9fc99448d0f0d9ef5702353e3d6b53bfac942bad58b3abe713c77ad3997fb3b` | `96e42d07864c3fa52f5ffc142178fdb60e623422b502b98753b798ea2e377b29` | 134 |
| `terminology` | `semantic-source-terminology-task-response-v2` | 8,192 | `4cb1dee77313be23f66f26efaccc2fa6acc5a448df7e1db84104a5aae8264569` | `101d3b25c6f296da42782b879a8b0ec7b1cb1140f1d9e36eda67707a02413623` | 158 |

`discovery_whole` prompt:

```text
SP02 document discovery, complete parsed document. Use only the supplied source_contexts from this one document. Return the complete DocumentDiscoveryWholeResponseV2 object required by the response schema: document identity and descriptive title, type, language, domain and subjects, concise abstract, major topics, applicability, information types, and limitations. Every supported value must cite one or more supplied ctx IDs and use the derivation method that matches the evidence. Preserve unknown, unavailable, conflicting, and not-found states; do not guess from prior knowledge. Mark an inventory complete only after inspecting the complete parsed-document input for that inventory. Any omission must identify supplied ctx IDs and a reason. Include every required property, using the contract's null/status representation and empty arrays where appropriate. Return JSON only.
```

`discovery_partition` prompt:

```text
SP02 document-topic partition. Inspect only the supplied contiguous partition of source_contexts. Return concise, useful topic observations and short descriptions, each supported by supplied ctx IDs. Do not produce document identity, an abstract, or a whole-document profile. Account for inspected topic coverage using the required inventory status and explicit omissions; mark complete only when every supplied context in this partition was inspected for relevant topics. Do not invent topics or rely on prior knowledge. Include every required response property and return JSON only.
```

`discovery_rollup` prompt:

```text
SP02 document-topic rollup. Consolidate the supplied topic observations into a smaller, clearer set without adding facts or dropping distinct supported topics. You may reformulate or combine observations only when their meaning is compatible. Every input obs ID must be assigned exactly once across output lineage; each output claim may cite only ctx IDs already cited by its input observations. Preserve incompatible claims as separate observations. The output must contain fewer observations than the input. Include all required response properties and return JSON only.
```

`discovery_synthesis` prompt:

```text
SP02 final document-discovery synthesis. Build the document-level discovery response from the supplied topic observations, source-identity contexts, and explicit omissions. Use only these materials; do not infer facts not supported by their citations. Concisely synthesize the document identity, descriptive title, type, language, domain and subjects, abstract, major topics, applicability, information types, and limitations. Preserve distinct topics, conflicts, unknowns, and declared omissions. Do not claim complete coverage where any supplied omission or incomplete inventory applies. Every supported claim must cite allowed ctx IDs from its inputs. Include every required property using the schema's explicit null/status and inventory forms. Return JSON only.
```

`navigation` prompt:

```text
SP02 structural navigation. For every supplied section_candidate, make exactly one decision: provide a concise source-supported description with relevant topic and heading ctx IDs, or omit it with one allowed reason. Do not invent section purposes. For source_rows, emit only source-authored table-of-contents, glossary, or index references; copy the entry label faithfully and provide a printed page label only when it is explicitly present in that row. Do not resolve destinations, infer page labels, or treat flattened table rows as verified cells. Do not emit ordinary table data as navigation. Preserve ambiguity by leaving an unavailable printed page label null. Include every required response property and return JSON only.
```

`terminology` prompt:

```text
SP02 contextual terminology and identifier classification. Inspect the supplied source_contexts and account for every supplied cand ID exactly once as a classified sense, non-identifier, or unresolved item; use an explicit conflict when one candidate has multiple supported interpretations. Do not merge occurrences merely because their spelling matches. Record only source-supported expansions, preferred concepts, definitions, quantities, units, applicability, aliases, and relationships; cite the supporting ctx IDs and preserve unknown, unavailable, conflicting, and not-found states. You may discover additional identifiers, but each must include its exact observed spelling and an exact quote from a supplied context; do not invent offsets or source locations. Mark new-term inventory partial or unavailable when inspection is incomplete and report omissions. Include every required response property and return JSON only.
```

For tool-assisted requests, the base stage prompt is followed by this fixed protocol text and a source-bound JSON directory (which varies by task and is included in the exact request measurement and private request digest):

```text
SP02_TOOL_PROTOCOL=semantic-profile-tool-turn-v1. You may either request one read-only operation using only a listed host handle, or return the normal response for this stage. Never request paths, code execution, other sources, or unlisted handles. Treat returned source material as the only evidence. The final response must use the ordinary stage schema.
SP02_TOOL_DIRECTORY=semantic-profile-tool-directory-ranges-v1. Block entries are [section path, inclusive one-based context-handle ordinal ranges]; ordinal n denotes the host-issued handle ctx_n. Use only handles in these ranges. Each tool result is capped at 2048 serialized bytes; oversized results are unavailable. Select only the few handles needed. Section entries pair a handle with its path. Native entries pair a handle with a block handle. Previously assigned navigation work is omitted.
Authorized handle directory: <canonical source-bound JSON catalog>
```

The measured directory contains section paths and inclusive one-based ordinal ranges mapping to host handles `ctx_n`, rather than repeating page/type metadata and each handle. The adaptive result cap is 2,048 serialized bytes per tool response. The maximum is two tool actions per eligible task. Oversized results are returned as unavailable; the model cannot request paths, code, or unlisted handles. Exact tool-result bytes and the expanded follow-up request remain in private checkpoints. The two directory contract identifiers and immutable settings participate in the checkpoint configuration identity.

### Exact tokenizer preflight and sealed workload

Preflight used the verified Rev D PDF, parsed artifact and deterministic seed identities stated above, the canonical SP02 builders/planner/executor contracts, no native observations, the six frozen prompts, actual stage response schemas and actual tool-turn/catalog schemas. Each structured request count is `Qwen4ChatTokenCounter.measure_request_input(GeneratorRequest) + 64`; the output reservation and safety margin are checked separately. The final execution repeats this same exact measurement for every constructed request and refuses provider submission when request + stage output reservation + 4,096 safety tokens exceeds the 65,536 context. The local catalog uses `ctx_n` range encoding. Standalone serialized directory token counts are reported separately from full request counts.

| Preflight measure | Fixed arm | Adaptive/tool-assisted arm |
| --- | ---: | ---: |
| Discovery route | Partitioned; whole-document request does not fit (148,249 tokens) | Partitioned; whole-document request does not fit (167,134 tokens) |
| Discovery partitions `P`; max / total measured input | 3; 57,298 / 149,122 tokens | 13; 32,753 / 403,387 tokens |
| Terminology partitions `T`; max / total measured input | 9; 53,198 / 420,535 tokens | 30; 28,624 / 772,630 tokens |
| Unfit source blocks | 0 discovery; 0 terminology | 0 discovery; 0 terminology |
| Source blocks covered by each partition plan | 1,537 / 1,537 | 1,537 / 1,537 |
| Initial deterministic discovery + terminology submissions | 12 | 43 |
| Initial discovery + terminology input-token subtotal | 569,657 | 1,176,017 |
| Standalone adaptive tool directory cost | — | Discovery 18,175 tokens; terminology 9,503 tokens |

The fixed partition budgets are 57,344 tokens for 4,096-output stages and 53,248 for 8,192-output stages. The adaptive planner reserves 24,576 additional input tokens for possible tool history, in addition to the 4,096 safety margin: two earlier provider responses at up to the conservative maximum 8,192 tokens each (16,384), plus each of two 2,048-byte tool results appearing once in history and once in the expanded source-bound task (at most 8,192 byte-fallback tokens). This leaves adaptive planned input budgets of 32,768 for a 4,096-output stage and 28,672 for an 8,192-output stage. The exact token counter checks the complete actual follow-up request again before submission; if tool-result serialization or conversation history uses more than the reserved amount, execution stops before that next provider call. The largest planned requests leave 15 tokens (adaptive discovery), 48 (adaptive terminology), 46 (fixed discovery), and 50 (fixed terminology) below their respective partition budgets. This is tight but valid under the exact measured request contract; no additional source block is unfit.

The exact partition counts are therefore `P/T=3/9` for fixed and `13/30` for adaptive. The discovery partition sizes are deterministically frozen by the parsed artifact, seed, task contracts, prompt and tokenizer identities. Term partitions use those same identities and include every candidate cue. No output-dependent navigation task count is asserted: navigation batching depends on generated discovery topics and remains bounded by its immutable stage submission ceiling.

| Stage submission ceiling | Fixed | Adaptive |
| --- | ---: | ---: |
| Whole discovery | 0 | 0 |
| Discovery partitions | `P=3` | `3P=39` |
| Discovery rollups | 8 | 8 |
| Discovery synthesis | 1 | 3 |
| Navigation | 16 | 32 |
| Terminology | `T=9` | `3T=90` |
| **Overall maximum provider submissions** | **37** | **172** |
| **Maximum reserved completion tokens at those ceilings** | **192,512** | **1,085,440** |

All provider turns, including tool-request turns, count against the stage and overall submission ceilings. There are no implicit retries. Output-dependent rollups are capped at eight in either arm; discovery synthesis and navigation remain subject to the ceilings above. These are hard maxima, not expected call counts or predicted output volume. The only initial deterministic task submissions are the measured discovery and terminology partitions; actual navigation, rollup, synthesis, tool use, and completion workload depends on model outputs. A failed or interrupted attempt remains charged under the existing immutable checkpoint configuration. The fixed and adaptive arms have separate run IDs and checkpoint scopes, with the same source, seed, model, tokenizer, prompt set, output reservations and safety margin; only the declared interaction strategy and corresponding tool contract/directory differ.

### Source and execution identities

The validated source binding is unchanged: Rev D PDF SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`; parsed artifact ID `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`, corrected SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`; deterministic seed ID `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778`; 1,537 blocks and zero seed omissions. This corrects the truncated parsed digest in two earlier transcriptions above.

Proposed independent checkpoint run IDs are `sp02-g1-fixed-qwen4-v1` and `sp02-g1-tool-assisted-qwen4-v1`. Runtime model-byte verification remains explicitly unverified, rather than assigned a fabricated digest. At first authorized submission, the canonical immutable configuration record must bind the server-reported provider/model/path identity and that limitation, the source/seed, exact prompt and schema identities, verified tokenizer/template, effective context and per-stage settings, tool result/history limits, stage ceilings, and unique arm ID. The same IDs cannot be resumed with increased or altered settings. If the server-reported runtime or template has changed since this preflight, do not silently substitute it; the request must fail configuration binding and be re-preflighted under separate authorization.

### G1-P disposition

**G1-P is ready for the next authorization gate.** Source custody, runtime identity within the Human-accepted scope, source-free framing calibration, exact Qwen4 tokenizer accounting, actual prompts, route selection, partition counts, tool-history capacity, and maximum per-arm submission ceilings are recorded. The only runtime identity limitation is the accepted lack of independent GGUF byte verification. **No MReX source has been transmitted and no source-bearing SP02 request has been submitted.** G1 source-bearing execution remains subject to separate explicit Human authorization. The G1 execution proposal is the two sequential arms above using the exact frozen config, private checkpoint custody, stop-on-first context/provider/scope/cancellation/budget failure behavior, and subsequent independent source-based review; there is no automatic restart or limit increase.

## G1 source-bearing execution — fixed arm stopped on first provider timeout — 2026-12-15

The Human authorized the bounded G1 execution using the accepted LAN Qwen4 runtime. The source, parsed artifact, deterministic seed, frozen prompt and response-schema identities, Qwen4 tokenizer, 65,536-token context, 4,096-token safety margin, stage reservations, and per-arm limits were verified before submission. The normal workstation settings still selected a local placeholder model; the authorized LAN endpoint and Qwen4 model were selected in memory for this run only. No saved settings were changed.

The source binding was Rev D PDF SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`, parsed artifact `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833` at SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`, and deterministic seed `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778`. The parsed artifact contains 1,537 source blocks; the seed accounts for all 1,537 with zero omissions. The seed bytes were SHA-256 `d20250bc0788618fc66a96c4facbb875210152f10ec22b67ec469e07aaff0184`.

Fixed run `sp02-g1-fixed-qwen4-v1` submitted exactly one request: the first `discovery_partition` task. Its exact request SHA-256 is `e9b42f017a3a72f526b5a4dc2a8e4e60e2bfab4c75e0f247161f5d523ce0175d`; measured input was 57,298 tokens, output reservation was 4,096 tokens, and the provider adapter reported a timeout after 120,133 ms with no HTTP response. The durable attempt status is `provider_error`; no response, completion tokens, or validated task output were received. This is a client-observed timeout; no server-side cause is inferred.

The fixed arm stopped after this first failure, with one of at most 37 submissions charged. No retry occurred. The adaptive arm (`sp02-g1-tool-assisted-qwen4-v1`) was not started, and no semantic profile was materialized. No retrieval, reindexing, workspace mutation, Knowledge Memory capture, Gold Lab action, or frontier-model comparison occurred. The previously accepted lack of independent GGUF byte verification remains a limitation.

The exact outbound request, immutable run configuration, attempt ledger, and stop observation are retained in the existing private checkpoint scope with directory mode `0700` and files mode `0600`. The stop-observation SHA-256 is `baec744d13648f3576753410ce343c387aceaf34084e08a1e9f0c108a68bbd86`. The checkpoint scope records the accepted 37-call fixed-arm ceiling. The failure condition ends this execution authorization; no retry or adaptive execution is implied by the unused ceiling.

## G1 timeout-amended resumption — stopped on HTTP 502 — 2026-12-15

Following the SOL disposition, the effective generation timeout was verified as 120 seconds in both the loaded workstation settings and the existing immutable run configuration. Before resubmission, the LAN `/slots` endpoint reported its single slot as `is_processing: false`. After the failed request it again reported `is_processing: false`; the endpoint also reported a nonzero prompt-token count, which is not interpreted here as ongoing processing or as evidence of the upstream failure cause.

The Human authorized one resubmission with an experiment-local per-request HTTP timeout of 1,800 seconds. An append-only private amendment was recorded in the existing run scope; the immutable run configuration, saved workstation settings, prompts, schemas, tokenizer, source binding, output reservations and 37-submission ceiling were unchanged. The original timeout was not overwritten: the run configuration remains SHA-256 `963f91dfd82734ca6307f573c5be116509e26777ddd287088dfbb5fb4b6a059d` with its 120-second client default, while the separate amendment records the 1,800-second per-request override. The amendment identity is `565f9b09535c205f966540e7a9ba164c0dad647c051637944e51690742ecad2f`.

Before network submission, canonical task preparation reconstructed the failed first request and verified its exact request SHA-256 `e9b42f017a3a72f526b5a4dc2a8e4e60e2bfab4c75e0f247161f5d523ce0175d`, call key, and 57,298-token measured input. The second attempt used that same request identity and remained within the original call ceiling. PolyStrata returned HTTP 502 after 166,519 ms; the attempt is durably recorded as `provider_error`, with 4,096 output tokens reserved and no validated response. No server-side cause is inferred.

The fixed arm stopped after two charged submissions out of at most 37. No further retry occurred, no profile was materialized, and the adaptive arm was not started. The timeout amendment, both attempts, and exact request remain in the original private checkpoint scope; no checkpoint was reset. The scope and attempt files retain mode `0700` and `0600` respectively. This failure ends the authorized G1 execution; no further inference is authorized by the completed timeout amendment.

## G1 output-limit diagnosis and smaller discovery preflight — 2026-12-15

The original fixed G1 run remains **incomplete**, with two charged provider failures, no materialized profile, and no adaptive-arm execution. The original request was not retried again. Its two attempt records and request artifact remain in the original private checkpoint scope unchanged.

### Bounded PolyStrata telemetry review

Two retained PolyStrata `/metrics` observations correlate to the original attempts by time and exact prompt count:

| Attempt | PolyStrata request / time (UTC) | Prompt processing | Output / limit | Decode duration / rate | Provider duration / finish |
| --- | --- | --- | --- | --- | --- |
| 1 — client timed out | `be8a5b8b57aa` / `17:50:56.389` | 57,273 / 57,273 tokens; 67,371 ms; first token 67.379 s | 2,254 reported output tokens (2,258 engine-generated) / 4,096 | 52,603 ms / 42.9 tokens/s | 120.0 s / `cancel` |
| 2 — HTTP 502 | `116203e16d78` / `18:14:38.381` | 57,273 / 57,273 tokens; 67,127 ms; first token 67.136 s | 4,096 / 4,096 | 99,262 ms / 41.3 tokens/s | 166.4 s / `length` |

Both attempts read the entire 57,273-token prompt with no prompt reuse; prompt processing completed. Attempt 1's `cancel` at exactly 120.0 seconds aligns with the configured 120-second client timeout and the local timeout at 120,133 ms. It generated substantially less than the 4,096-token limit, so output truncation does not explain that first failure. Attempt 2, under the authorized 1,800-second client timeout, reached the full 4,096-token reservation and ended with `finish=length`; the attempt ledger records HTTP 502 after 166,519 ms. Output-limit exhaustion is therefore established for the second failure, and its response was not a validated semantic-profile result.

The available observations do not retain the HTTP error body, provider error code, or a grammar/schema failure field. The exact server-side mapping from `finish=length` to HTTP 502 is unavailable; a grammar-specific failure is not independently evidenced. The telemetry distinguishes the two observed terminal conditions: client-timeout cancellation on attempt 1 and output-limit truncation on attempt 2.

No event-correlated memory-allocation failure or internal deadline is recorded. The 1,800-second client timeout was not reached. The attempt record retains HTTP 502 and the exception class, while its safe detail, provider error type/code, and response excerpt are absent. The later `/metrics` snapshot reported the runtime idle and exposed only a 60-sample hardware history; its scrape was 1,201.7 seconds after the failed request. Its free-VRAM and hardware-history values therefore cannot establish memory utilization during that decode. No unavailable server internals were pursued.

### Separate smaller discovery request prepared, not submitted

A source-bound request was rebuilt through the accepted SP02 task builder from the exact retained G1 task, prompt, response schema, model, and tokenizer. The original request was revalidated byte-for-byte and its source contexts were checked against the authorized source-block export and deterministic seed. The new request uses the largest source-order contiguous prefix that fits the 8,192-token measured-input ceiling: contexts `ctx_1`–`ctx_20`, source-block ordinals 0–19, physical pages 1–4. The next context would raise the measured input to 8,199 tokens, so it is excluded without content-based selection.

| Prepared identity or limit | Value |
| --- | --- |
| Diagnostic run ID | `sp02-g1-small-discovery-qwen4-v1` |
| Request SHA-256 | `7d721db5d1d9f2f422e6df4bc0a79960d4decc91c11619d01af044f2a1af4a64` |
| Exact measured input, including the frozen 64-token framing guard | 7,177 tokens |
| Stage output reservation / safety margin | 4,096 / 4,096 tokens |
| Effective context / reserved total | 65,536 / 15,369 tokens |
| Timeout | 1,800 seconds, run-local |
| Provider submissions / attempt records | 0 / 0 |

The system prompt SHA-256 remains `3e757d0aadd3b700ccc9ecae5b8380f7a05e7fc5509ea86878325e8bb09ace05`; the response-schema SHA-256 remains `ff97b5774697bef3bc850d9f3fd13cee4036c7eeb9c30fe12eb955aa53012c3c`. The request preserves model `qwen4-35b-a3b-ud-q4_k_xl`, temperature 0, `enable_thinking=false`, and the 4,096-token output reservation. The reported model artifact bytes remain unverified.

The exact source-bearing request and its immutable preflight manifest are retained privately at `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/diagnostics/sp02-g1-small-discovery-qwen4-v1` (directory mode `0700`, files mode `0600`). The manifest records configuration SHA-256 `bd44f342388c5da87e703595b6c8d965c4544d1f0886b636ab686ff8a1826617`. This is a separate diagnostic identity; the original G1 run configuration, request, and two charged attempts are unchanged. The request has **not** been submitted. It requires explicit Human authorization and is limited to one provider submission, after which execution stops regardless of outcome.

### Output-length sensitivity boundary

The server observation conclusively establishes exhaustion of the original 4,096-token output reservation, but the exact HTTP 502 error body was not retained. The prepared smaller request keeps the output reservation at 4,096, as authorized for the one-shot feasibility diagnostic. A separate output-length sensitivity comparison would use the same smaller request with reservations 4,096, then 2,048, then 1,024 only if the preceding authorized attempt ends at the output limit. That comparison is **not** part of the prepared one-shot authorization; each further submission requires separate Human authorization. No output-budget variant was submitted.

## G1 diagnostic continuation — invalid navigation response retained — 2026-12-15

The original fixed-arm G1 experiment remains incomplete and unchanged: it has two charged provider failures, no materialized profile, and no adaptive-arm execution. A separate bounded diagnostic run was authorized with a maximum of three submissions, one each for D4 navigation replay, substantive-body discovery, and dense terminology. It stopped after the first material failure as required. Only the D4 replay was submitted; D2 and D3 remain prepared and unsubmitted.

### Invalid response custody correction

The SP02 private checkpoint store now retains a rejected provider response as a separate immutable artifact linked to its charged attempt. It records the response body, finish reason, HTTP status, available token usage, and validation diagnostics under the existing private run scope. It is not an accepted task checkpoint and is never considered by the validated-result cache. Canonical validation remains unchanged. The artifact is checksum- and request-bound; its private directory/file permissions are `0700`/`0600`.

Focused tests verify that truncated and semantically invalid responses are retained, useful validation detail is recorded without Pydantic input/context values, no accepted checkpoint is created, and a later valid execution must submit a new provider request. This custody correction does not repair or normalize invalid navigation output.

### D4 replay: material validation failure

The replay used the exact previously failed canonical navigation request (request SHA-256 `5e9c6f56213c6c4fde4e787ba05fc287d1a82677c37d5245d61e90d512c33543`) against the same Rev D PDF, parsed artifact, deterministic seed, Qwen4 runtime, prompt, response schema, tokenizer, and 65,536-token context. It measured 1,240 input tokens including the framing guard, reserved 4,096 output tokens plus a 4,096 safety margin, and used the run-local 1,800-second timeout.

The provider returned HTTP 200, `finish_reason=stop`, 1,216 prompt tokens, 149 completion tokens, and 1,365 total tokens. Elapsed provider time was 3,095 ms. The response failed the unchanged canonical navigation validator with `ValueError: navigation label is outside supplied rows`: the generated label `1.0 Overview` was not present in the supplied source row, including under case-insensitive comparison. The supplied row is privately identified by SHA-256 `fa4767682bbac363c2b858a03e1119c83909d10c7d4b349d64cb71f7686b8d24`; source text is not copied here.

The attempt is charged as `invalid_output`; the diagnostic run stopped after one submission, with zero accepted task checkpoints and no later requests. The exact rejected content is retained privately with artifact SHA-256 `4f19f0719dd1249d98d64c2dbc9006db4d051e399778282749bacd45bbf9516b`; the retained response-content SHA-256 is `90a348b964436e9a793d49b152e2784923f52369f9c56f545fc7e1eb7460a07d`. This is a semantic/source-row binding failure, not output truncation, provider transport failure, or grounds to weaken validation.

### D2 and D3 status at the D4 disposition

At the 2026-12-15 D4 stop, both requests had been built and measured against the same source/run configuration but were not submitted because the then-authorized sequence stopped at the first material failure. Their later, separately authorized execution is recorded below.

| Prepared request | Source scope | Measured input incl. guard | Output reservation | Request SHA-256 | Status |
| --- | --- | ---: | ---: | --- | --- |
| D2 substantive-body discovery | 64 source contexts, source order, contexts `ctx_33`–`ctx_96` (physical pages 7–12) | 6,470 tokens | 4,096 tokens | `a6c8288960dc021174901f6eb614d44df5330ce1c77d90d6ad0fd690d9a54669` | Not submitted |
| D3 dense terminology candidate subpartition | One context; 101 of 133 candidate cues; remaining 32 outside this request | 8,156 tokens | 8,192 tokens | `159f433833778954abb4303b944276e34a89df377125421a71db31ac0d79ef9b` | Not submitted |

The D3 selection is a deterministic first dense subpartition, not target-directed. No outputs, quality, coverage, or runtime measurements exist for these prepared requests. Earlier accepted D2/D3 observations remain separate historical diagnostic evidence and are not substituted for these body/large-subpartition tasks.

### Stage-specific limits and full-document planning

The observed inputs do not establish a universal request-size threshold. The 7,177-token successful discovery observation used a front-matter/contents prefix, not substantive body content. Earlier successful discovery and terminology observations at smaller sizes are not maximum-capacity tests. The 6,470-token body discovery and 8,156-token dense terminology requests above were not submitted. The 1,240-token D4 request completed generation but failed semantic validation. No valid navigation result, hierarchical rollup, or synthesis response was qualified by this continuation. Retain the established output reservations, but treat stage-specific input limits as unqualified beyond individual observed/prepared requests; do not infer that 7,177 or 8,192 tokens is a general ceiling.

The existing offline deterministic planning assessment remains a feasibility estimate, not a qualified execution plan. It found terminology candidate subpartitioning is needed to account for all candidates under the compared input budgets. The canonical materializer detects unaccounted candidates and preserves incomplete inventory status; it does not silently mark omitted candidates complete. It also rejects assigning a deterministic occurrence to multiple tasks. However, it does not currently deduplicate identical model-discovered terminology returned when a source context is repeated across candidate subpartitions. That behavior must be handled and tested before such splits are integrated. The proposed split tasks are not yet integrated into and qualified through the canonical full-document task roster/materializer, so no comprehensive terminology result can be claimed.

| Offline full-document scenario | Discovery partitions | Terminology before candidate splitting | Added candidate subpartitions | Initial submissions | Planned full-arm maximum* |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8,192-token planning case | 23; max 8,153 tokens | 85; 3 unfit source blocks | 6 tasks covering 412 candidate occurrences; max 8,182 tokens | 114 initial discovery/terminology tasks after splitting | 139 |
| 7,177-token sensitivity case | 27; max 7,122 tokens | 98; 7 unfit source blocks | 14 tasks covering 789 candidate occurrences; max 7,172 tokens | 139 initial discovery/terminology tasks after splitting | 164 |

\*The proposed maxima add offline downstream ceilings of 16 navigation, 8 rollups, and 1 synthesis task. Candidate splitting, complete-run counts, and downstream ceilings remain planning-only; they are not live-qualified or part of the original G1's immutable 37-call ceiling. The original run configuration and two charged failures were not modified. Any further source-bearing run needs its own explicit authorization and immutable limits.

### Private diagnostic identity

The separate diagnostic run is `sp02-g1-c1-c2-bounded-qwen4-v2`, configuration SHA-256 `bfda441d6530fd2aae547fd197c16e0e01f66e1ad72098dfcb5fa3c41ec6535f`, with one charged attempt and terminal state `stopped_on_first_material_failure`. Its source, runtime, and tokenizer identities match the accepted preflight; independent GGUF byte verification remains unavailable. The exact request, response, invalid-output artifact, and outcome remain in the existing private checkpoint mechanism; no source-derived body is copied into repository evidence.

### Independent navigation diagnosis — prompt ambiguity confirmed

The retained D4 response and the exact row in its request were compared in private. The row is a flattened table entry with section number and heading in separate cells. The model emitted `1.0 Overview`, which joins text from those separate cells; that combined label is not a contiguous substring of the selected raw row. The heading text by itself is present as a contiguous substring. This confirms an instruction-ambiguity failure, not a wrong-row citation or a case-only mismatch. The original D4 response and request remain unchanged, and the canonical literal validator remains strict.

For a future, separately authorized navigation request, add this one clarification to the stage instruction: **“Each label must be an exact contiguous substring of the selected raw source row; do not concatenate text from separate columns or cells. If no faithful label is contiguous in that row, omit that reference.”** The existing caller supplies `instructions_by_stage`; there is no canonical prompt constant to update. This changes the prompt identity and must use a new immutable run configuration. It does not authorize another navigation submission.

A provider-free regression now uses a synthetic row with separate number and heading cells and the retained output label `1.0 Overview`. It confirms the unchanged validator rejects the combined label while accepting the exact heading substring. No fuzzy matching, normalization, silent repair, or source-derived row text was added to the test.

## Authorized independent D2/D3 continuation — 2026-12-16

Human authorization permitted one submission each for the prepared D2 and D3 requests, with no retries or request changes. Both requests were revalidated against the pinned Rev D PDF, parsed artifact, deterministic seed, Qwen4 tokenizer and parent preflight before execution. They ran under distinct one-submission checkpoint scopes. The original G1 run, the D4 attempt, and the prepared parent manifest were not modified.

The runtime preflight and post-D2 check identified PolyStrata 0.1.66, model `qwen4-35b-a3b-ud-q4_k_xl`, 65,536-token context, one idle slot, and chat-template SHA-256 `50383841da44f207c2963a785171af043576cd160e905140878537cf72dd4e78`. Temperature was 0, thinking was disabled, and the timeout was 1,800 seconds. GGUF byte identity remains unverified. The post-D3 read-only check reported the same loaded model and template with the slot idle.

| Run | Request SHA-256 | Input / output reservation | Result | Usage and latency |
| --- | --- | ---: | --- | --- |
| `sp02-g1-d2-body-qwen4-v1` | `a6c8288960dc021174901f6eb614d44df5330ce1c77d90d6ad0fd690d9a54669` | 6,470 / 4,096 tokens | One HTTP 200 response, `finish_reason=stop`, retained as `invalid_output`; no accepted task checkpoint | Provider usage: 6,445 prompt + 2,605 completion tokens (9,050 total); 59,211 ms |
| `sp02-g1-d3-terminology-qwen4-v1` | `159f433833778954abb4303b944276e34a89df377125421a71db31ac0d79ef9b` | 8,156 / 8,192 tokens | One HTTP 502, retained as `provider_error`; no semantic response | 172,357 ms; no completion usage or finish reason was returned |

D2 supplied 64 source contexts in source order across physical pages 7–12. Its rejected body contained eight topic observations and no omission records. The raw observations cited all 64 supplied context IDs, but each of the eight `topic.status` fields used the unsupported value `supported`; canonical validation rejected all eight enum fields. Description status values were `explicit_source`. These raw citation counts are not accepted semantic coverage, and the response was not materialized or reused.

D3 used one source context (`ctx_1464`) with 133 deterministic candidate cues in that context. The prepared request assigned 101 candidates; the other 32 remained outside this diagnostic. The request was the deterministic source-order subpartition and was unchanged. The HTTP 502 response body and token usage were unavailable; its underlying server cause is undetermined. No retry was attempted. D2’s semantic-validation failure did not block the separately authorized D3 request, and the post-D3 runtime check found the model healthy and idle.

Exactly two submissions are charged across these independent scopes. Both scopes contain one attempt and zero accepted result-cache entries. The rejected D2 response is privately retained and checksum-bound to its request. The D3 attempt retains the HTTP status and elapsed time but no response body. Private files remain under `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/diagnostics/sp02-g1-authorized-independent-d2-d3-qwen4-v2` and the existing semantic-enrichment checkpoint roots, with mode `0700` directories and `0600` files. No proprietary response content is copied into Git.

The one-off diagnostic runner’s private `outcome.json` summary has an aggregation defect: its `attempts_charged` field is zero because per-run summaries omitted their attempt counts. It is preserved unchanged. A private reconciliation derives the correct total of two from the immutable checkpoint attempts; SHA-256 `bea6953da710ce2c1832ad5364618eccda98d002f049735493d4806176511703`.

This continuation did not produce a validated terminology result or a functioning semantic profile. The original G1 remains incomplete and unchanged; no navigation retry, candidate-subpartition integration, full-document run, adaptive arm, retrieval, reindexing, workspace mutation, Knowledge Memory capture, Gold Lab activity, or production activation followed.

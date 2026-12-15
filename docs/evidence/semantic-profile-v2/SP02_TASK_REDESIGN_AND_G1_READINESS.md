# SP02 — Task redesign and G1 readiness

**Original preparation status:** deterministic contracts and planning helpers implemented; ready for independent review. G1 live execution remains withheld.
**Current disposition (2026-12-14):** SP02D provider-free canonical integration is implemented and deterministically qualified; SP02E is independently accepted for provider-free scope at `1b7496053775b855d460ab587b6354bde9514f9c`. G1-P read-only preflight is recorded below. G1 remains withheld.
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

Read-only verification rehashed the private bundle manifest (`96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`) and all 15 listed files, checked their recorded sizes and modes, and validated the Rev D PDF SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`, parsed artifact ID `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833` / SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1`, and deterministic seed ID `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778`. The seed passed source binding validation and accounts for 1,537 of 1,537 parsed blocks with zero omissions. No conversion was repeated; private source-derived files remain outside the repository.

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

**Disposition:** R1 is closed. Runtime metadata and exact local tokenizer artifacts are now available, but P-C4 is still incomplete: exact server framing/structured-output behavior, loaded GGUF bytes/launch configuration, and numerical `P`/`T`/call ceilings for frozen prompts remain unverified. G1 remains withheld. Do not submit the six calibration requests or transmit the MReX source until separately authorized.

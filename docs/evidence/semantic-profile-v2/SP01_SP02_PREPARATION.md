# Semantic Profile redesign — SP01 deterministic contract and SP02 preparation

**Scope:** deterministic SP01 implementation and SP02 matched-run preparation only. No model/provider call, source transmission, retrieval experiment, profile generation, reindex, workspace mutation, Gold Lab operation, or change to historical MReX results occurred.

**Design authority:** [Semantic Profile v2 design](../../SEMANTIC_PROFILE_V2_DESIGN.md) and [implementation plan](../../SEMANTIC_PROFILE_IMPLEMENTATION_PLAN.md), based on SSC-REF-01–22 in [REFERENCES.md](../../REFERENCES.md). The implementation follows the distinctions in SSC-REF-01/03/06/07/08 and prepares the source-grounded assessment described by SSC-REF-14/21. SSC-REF-22 motivates measuring the effective prompt rather than treating context capacity as usable information. These references inform the design; they do not establish Seneca efficacy.

Beads work packages: `seneca-4ip.2` (SP01) and `seneca-4ip.3` (SP02 preparation), under the existing `seneca-4ip` parent and linked to `seneca-cw2` and `seneca-8yh`.

## SP01 — Contract and deterministic reference layer

Added `src/offline_rag/ingestion/semantic_profile_discovery.py` with frozen, strict Pydantic v2 records for:

- Document discovery fields with separately preserved source title and descriptive title.
- Structural navigation: TOC entries, section records and source glossary/index records.
- Concepts, contextual identifier senses, source occurrences, conflict records, applicability, units and external mappings.
- Field-level evidence/status/review state, product coverage, omissions and execution provenance.
- Strict partition extraction and document aggregation responses, plus a separate deterministic source seed.

The discovery envelope is `semantic-source-profile-discovery-v1`, distinct from both historical `semantic-source-profile-v2` and `semantic-source-profile-enriched-v2`. The four exported schemas have unique `urn:seneca:<contract>` `$id` values and closed object shapes. Acronym and mnemonic inventories are required fields, have no `maxItems`, and preserve unknown meanings and conflicting senses. Host identities are separate from model-provided values. Source-bound validators check source/parse identity, permitted block scope, page identity, exact occurrence spans, structural provenance and quality coverage. Canonical profile identity is separate from runtime receipts. The existing profile builder, reader and legacy identity rules were left unchanged.

The deterministic extractor scans every parsed block, including table text, and emits section paths, structure candidates, parenthetical associations and unclassified identifier candidates. It never treats a syntactic match or parenthetical association as an accepted definition. Candidate inventories are not truncated. Its coverage label remains `partial_semantic_classification`; scanning every block is not equivalent to semantic classification or comprehensive term discovery.

### Deterministic qualification

`tests/unit/test_semantic_profile_discovery.py` covers strict schemas and stable schema IDs, required acronym/mnemonic inventories, no inventory cardinality cap, repeated and ambiguous senses, conflicts and unknown meanings, exact occurrence provenance, invalid source/page/span bindings, partial processing, table-text candidates, navigation candidates, content-based identities, deterministic repeatability and legacy profile identity behavior.

Actual source dry-run: 1,537/1,537 parsed blocks scanned in approximately 0.33 seconds. It produced 256 section paths, 5,636 unclassified syntactic candidate occurrences, 151 parenthetical associations and one deterministic explicit-structure candidate. These counts are extraction observations, not verified acronym/mnemonic counts or a complete TOC/index.

## SP02 — Private source package and matched comparison preparation

The source was verified read-only against its content-addressed PDF and parsed artifact:

| Artifact | Identity and size |
| --- | --- |
| `ECLI-MREX-20-00-001.pdf` | SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`; 3,919,975 bytes |
| Parsed artifact | ID `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`; SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`; 1,044,919 bytes |
| Deterministic seed | `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778`; 3,209,925 bytes |

The parser reports 1,537 blocks across physical page IDs 1–146, 256 section paths, 265 heading blocks, 603 text blocks, 613 list blocks and 56 table-text blocks, with zero recorded parser warnings. The PDF was not copied. `source_blocks.jsonl` preserves all parsed page/block text (including table text), at 1,111,219 bytes. The private input partition file repeats that content in the exact model payload projection.

The private directory is `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/sp02-mrex-source-export-20261213` (mode 0700; files mode 0600). Its manifest hashes every other file. Active manifest SHA-256: `96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`. The complete bundle is local-only; source contents and generated test fixture contents are not in Git.

The common prompt and strict machine schemas are versioned under `prompts/` and `schemas/`. The exact page payloads are in private `model_input_partitions.jsonl`; both model arms are to receive the same bytes. Repeated deterministic cues are grouped by exact spelling and recognition rule, retaining every source occurrence locator. Opaque host occurrence hashes are not sent to either model. A package verifier confirmed all 1,537 blocks appear exactly once, in page order, with source text unchanged; all 5,636 candidate occurrence spans and all 151 parenthetical associations are retained. Neither prompt contains a prior profile, target question, retrieval result, target rank or model output.

### Exact Qwen4 tokenizer preflight

The preflight uses the existing qualified `Qwen4ChatTokenCounter` implementation with the verified local tokenizer artifacts:

- Tokenizer: `qwen4-official-tokenizer-v1`, encoding `qwen4-verified-base`.
- Chat template: `qwen4-openai-messages-enable-thinking-false-v1`.
- Artifact SHA-256 values: `tiktoken.model` `0962a705e31bbe4a227efd28017240ad97378a5aeb16ea0fa0b818048dda7315`; `tokenizer_config.json` `905ca410d792e6ac350c8b3047f49ea51ab5e9a2e83f054226a68cf458112d15`; `encoding_qwen4.py` `65b904c1196040fce39387469b9c94a80d005a031eef441fdcdc282f2ee50ad7`.
- Effective context used for accounting: 65,536 tokens; page extraction output reservation 16,384; safety margin 2,048; strict response-schema framing is counted separately.
- All 146 page requests fit. Total rendered message input is 870,686 tokens per model; maximum page input is 41,962 tokens (page 145), schema allowance 4,709, output reservation 16,384, margin 2,048, and maximum total reservation 65,103 tokens.
- Proposed final aggregation output reservation is 8,192 tokens. Its schema plus safety leaves a 53,631-token maximum input. Exact aggregation content does not exist until extraction outputs do; the exact request must be recounted before the aggregation call. If it exceeds the ceiling, stop before that call; no lossy claim/evidence truncation or unbudgeted rollup is part of this preparation.
- Proposed maximum: 146 page extraction calls plus one aggregation call per model, zero retries. This is at most 147 calls and 2,400,256 completion tokens per model; at most 294 calls and 4,800,512 completion tokens across both arms. These are ceilings, not expected usage or latency.

Preflight identity and page details are in private `qwen4_preflight_grouped_candidates_v1.json`. Two earlier exact preflights are retained with superseded status: the first repeated redundant candidate fields and exceeded context on two pages; the second grouped nothing and exceeded context on one page. The active preflight groups identical candidate cues while preserving every occurrence, and all pages fit. This is a serialization compaction, not a term-inventory cap.

Historical Qwen4 candidate: LAN OpenAI-compatible endpoint `http://192.168.2.140:8080/v1`, model `qwen4-35b-a3b-ud-q4_k_xl`, repository revision `unsloth/Qwen4-35B-A3B-GGUF@85a51187d937d87d799be9a10fa30732ee31432c`. This historical identity is not a live verification: current model digest and effective context were not queried. Qwen4 must not be silently substituted if it cannot be reverified. The frontier model/provider has not yet been selected or exactly token-counted. No endpoint was contacted and no source data was transmitted.

### Independent source-based quality reference

Private `reference_review_protocol.md` and the empty `reference_audit_template.csv` define a source-only workflow. Two qualified reviewers independently inspect the original PDF and parsed source, without existing profiles, target history, deterministic candidate seed, model outputs or retrieval results. They freeze independent references before blinded output review; disagreements retain both original judgments and source-locator-backed adjudication.

The reference population covers source identity/applicability, document scope and topics, exposed navigation, and a source-wide occurrence census for meaningful acronyms and mnemonics. It records contextual senses, exact spellings, source-defined meaning, unknown expansion, conflicts, units, applicability and separate evidence spans. Other identifier classes use a predeclared section/category-stratified sample with explicit denominators. If a complete census is infeasible, report scoped sample recall only; do not claim source-wide completeness. OCR-disabled image-only text and unavailable table-cell relationships remain explicit source/parser limitations.

Evaluation reports separate occurrence and sense precision/recall, classification and expansion support, wrong applicability/unit, unsupported aliases, conflict retention, abstract/topic support, navigation and locator accuracy, omissions, unknown/unreviewed states, profile size, calls, tokens, timing and failures. Schema validity and locator validity are not treated as semantic support. No labels or quality scores have been authored in this preparation.

## G1 items still required

1. Human G1 authorization must identify the permitted provider/source-transmission scope and accept the call/output ceilings before any model call.
2. Revalidate the LAN endpoint, exact model digest, effective context and runtime settings; the model identity above is historical only.
3. Select the frontier model/provider and perform its exact model-specific token/schema preflight for the same source payload.
4. After extraction, count the exact aggregation request and enforce the 53,631-token input ceiling before calling.
5. Treat parser limitations (OCR disabled, text-only table representation and one detected structural-list candidate) as shared limitations for both text-equivalent arms; do not present the parsed structure as a complete source TOC/index.

No further material SP01 contract issue was found in deterministic qualification. SP02 preparation is ready for G1 review, not model execution.

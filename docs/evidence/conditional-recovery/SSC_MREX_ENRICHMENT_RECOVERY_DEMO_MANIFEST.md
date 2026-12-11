# SSC MReX enrichment and corpus-aware R2 demonstration — prepared manifest

**Status: PREPARED / NOT EXECUTED.** Deterministic and mocked-provider
qualification is authorized and in progress. This manifest does not authorize
live provider calls, source-content transmission, corpus/index mutation,
recovery activation, or production use. Obtain the separate live-execution
authorization before proceeding.

## Purpose and boundaries

Use one previously diagnosed development case to demonstrate the implemented
semantic-enrichment and catalog-aware R2 path. This is an engineering
feasibility observation, not an independent efficacy estimate and not a
production qualification. Do not supply target names, passage/page numbers,
candidate IDs, known successful rewrites, answer history, or source excerpts
as rewriter hints. Do not alter production settings or the frozen Find the
Evidence experiments.

The original query is exactly:

> magnetic resonance noise in saline fluid

The final answer intent remains that exact query. The experiment uses the
revision-10 Well Logging publication and indexes verified in
`MREX_ENGINEERING_DEMONSTRATION_MANIFEST.md`; reuse its immutable bindings and
identities rather than reingesting the source or rebuilding indexes:

- workspace `ws_464d92440ba343bf9372216e508e81b4`, revision 10;
- snapshot `snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8`;
- all-active source scope: 20 logical sources / 20 documents;
- corpus `corpus_637fb05a149778894601c05fe990a2a8274c32e60a8989eba82c8a83d88f566d`;
- chunk set `chunkset_99f0c5e3603a0cdf9be1781f2b67147e988eaefa6e32aa85d41baa3a1bdcfc0f`;
- dense index `denseindex_e636b40ba9d259827fe459899aafe19883dc7cc1e105288c003eafa18b489f17`;
- lexical index `lexical_eb183b87e6d02ca29f1c693eebed56734477c162f2312d5458fb446a4530ad13`.

The target identity is retained only for evaluator-side measurement, never in
enrichment or rewriter prompts: child
`chunk_474b6c1769f3355209ea5f9c1d189412d04a984726780378e90b2ec5cd90c4fe`,
parent `parent_b041aa8370b637537387eccba3161519d8cc2c6d3529c2622fb4e14e0b57cf33`,
pages 64–65.

## Provider candidate and unresolved preflight

The prior isolated QDI demonstration selected the private-LAN endpoint
`http://192.168.2.140:8080/v1` and model ID
`qwen4-35b-a3b-ud-q4_k_xl`, repository revision
`unsloth/Qwen4-35B-A3B-GGUF@85a51187d937d87d799be9a10fa30732ee31432c`.
That run observed a 65,536-token effective context. The endpoint host's model
shard bytes were not independently rehashed, and this record is not evidence
that the model is currently resident or available. Revalidate endpoint/model
identity and effective context under a new execution authorization; do not
substitute a local Ollama model.

The deterministic count contract currently available to the implementation is
explicit `tiktoken/cl100k_base` with message-framing overhead. It is not
independently verified as the LAN Qwen4 tokenizer. Before live execution,
confirm that this tokenizer is an acceptable conservative planning contract
for the selected model, or configure an available verified model tokenizer.
Do not claim exact model token counts from an unverified tokenizer. Record
provider-reported usage when returned and record unavailable telemetry as
unavailable.

## Proposed bounded runtime configuration

Use an isolated runtime settings copy only:

| Setting | Proposed value |
|---|---|
| Enrichment provider | Existing OpenAI-compatible adapter |
| Enrichment model | Exact LAN model ID and immutable repository revision above, after revalidation |
| Enrichment endpoint policy | `private_network`, exact endpoint approved |
| Source transmission | Explicitly enabled for this authorized demonstration only |
| Enrichment temperature | 0 |
| Enrichment model context | 65,536 only if reverified at launch |
| Enrichment output reservation | 1,200 tokens per call |
| Enrichment safety margin | 256 tokens, plus verified tokenizer contract |
| Maximum source excerpt per request | 6,000 configured tokenizer tokens |
| Maximum selected sections | 128 |
| Maximum enrichment calls | 160 for this document; stop on cap rather than raise it |
| Recovery strategy | R2, original/rewrite deterministic interleave, exact chunk-ID deduplication |
| Rewriter context | 65,536 only if the same runtime reports and accepts it |
| Rewriter output reservation | 256 tokens |
| Rewriter context safety margin | 256 tokens |
| Answer output reservation | 1,200 tokens |
| Candidate/reranker/context policy | Existing experiment budgets: 30 reranker inputs, 10 reranked results, at most 5 anchors and 6,000 evidence tokens |
| Deadline | Existing single shared request deadline; do not reset or extend |

The implementation preflights section batching and provider-call count before
the enrichment sequence. If the planned request count exceeds 160, source
scope or immutable bindings differ, the context/tokenizer cannot be verified,
or a checked parsed artifact is unavailable without reingestion, stop and
report the blocker. Do not create a new multi-gigabyte corpus copy. Use an
already established isolated qualification environment; keep its semantic
profile/catalog writes separate from the existing workspace owner. The dense
and lexical passage indexes are read-only inputs.

## Expected observations and record

Record before interpreting outcome:

1. Exact package/source/index identities and their checksum verification.
2. Enrichment prompt/output contract IDs, semantic config hash, provider/model
   identity, effective context, tokenizer identity, prompt/completion tokens
   when reported, elapsed time, calls, cache hits, storage bytes, and coverage
   for sections, source blocks, summaries, keywords, acronyms, mnemonics,
   named entities, alternatives, TOC and back-of-book index.
3. The catalog's exact catalog ID, source count, detail candidate/included/
   omitted counts, actual serialized prompt-token estimate, model context,
   output reservation and tokenizer contract.
4. Initial and recovery retrieval branch inventories, RRF/BGE ranks and scores,
   R2 additions/displacements, packed evidence IDs/order and total latency.
5. Initial/final structured outcomes, answer intent hash, citation validation,
   evidence support, request deadline, and confirmation that no conversation
   entry or Knowledge Memory record was created.

The plausible positive observation is that source-derived terminology helps
the generic rewriter issue a retrieval query that admits relevant evidence
from the fixed source scope. This is a hypothesis, not an expected success.
The target may remain absent, the model may select another legitimate
interpretation, or generation may abstain. Report these outcomes without
replaying, tuning prompts, changing retrieval budgets, or running a second
inference.

## Stop conditions

- Any mismatch in revision-10 snapshot, selected source scope, document or
  index identities.
- No approved private-LAN endpoint, immutable model identity, verified
  effective context, or accepted tokenizer contract.
- Enrichment calls exceed 160, semantic output fails strict schema checks, or
  profile coverage is incomplete. Incomplete enrichment may be recorded but
  cannot be described as comprehensive.
- Request cancellation, deadline exhaustion, provider error, invalid query
  rewrite, or recovery slot already consumed.
- Any attempted source/index/workspace mutation, out-of-scope transmission,
  Knowledge Memory capture, or frozen experiment access.

No live execution has occurred for this semantic enrichment follow-up.

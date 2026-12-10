# MReX isolated engineering demonstration — authorization manifest

**Status:** COMPLETE / MIXED DIAGNOSTIC OUTCOME. The isolated engineering
demonstration executed 2026-12-10; its evidence and limitations are recorded
below. No further inference or retrieval replay is required. This is not a
member of the independent 72-case population and is not a production
qualification.

## Fixed case intent

- Original question: `magnetic resonance noise in saline fluid`
- User answer intent: the exact same literal question
- Query rewrite input: the current admitted retrieval question only; no target
  names, page numbers, candidate IDs, answer history, or source text are sent
  to the rewriter.
- Expected target family: MReX conductivity-related passage on source pages
  64–65, identified in the prior incident. Its verified identities are
  recorded below. These identifiers are for evaluation and custody only; none
  is provided to the rewriter.

## Immutable execution binding

Use the existing Well Logging workspace revision 10 and the immutable
publication binding from the original QDI trace. The read-only preflight
verified the workspace record, source version, chunk artifact, dense and
lexical index manifests, lexical membership, Qdrant collection inventory and
the checksummed original QDI records. Do not reingest, rebuild, widen sources,
or use a newer publication.

Verified binding:

- Source revision of the original QDI diagnostics: `48c16ab820b249739718b6470a9810fd6d8b1be2`.
- Workspace: `ws_464d92440ba343bf9372216e508e81b4`, revision `10`, title
  `Well Logging`; current and trace-bound snapshot:
  `snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8`.
- Source scope: `all_active`, exactly 20 active logical sources and 20
  documents. SHA-256 of the sorted active `source_id` array, JSON encoded with
  compact separators: `e166fcb3b4244ec7ef8f8bfb8da8a3d22bc812e213ab5167b8a656183829de1f`.
  The original API trace is `trace_9ab13129dcc740499ca35028501c69bb`; its
  source IDs and document IDs match the current revision-10 workspace record.
- Corpus: `corpus_637fb05a149778894601c05fe990a2a8274c32e60a8989eba82c8a83d88f566d`.
- Chunk set: `chunkset_99f0c5e3603a0cdf9be1781f2b67147e988eaefa6e32aa85d41baa3a1bdcfc0f`.
- Dense index: `denseindex_e636b40ba9d259827fe459899aafe19883dc7cc1e105288c003eafa18b489f17`
  (6,799 indexed children; Qdrant collection has 6,799 points).
- Lexical index: `lexical_eb183b87e6d02ca29f1c693eebed56734477c162f2312d5458fb446a4530ad13`
  (6,768 indexed/eligible children; 31 zero-term children are excluded by its
  declared searchable-unit contract).
- Target logical source: `src_9d1474dcc9164f14ae7456da315fca27`, version 1,
  `ECLI-MREX-20-00-001.pdf`, content SHA-256
  `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`.
- Target document: `doc_006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b`.
- Target child: `chunk_474b6c1769f3355209ea5f9c1d189412d04a984726780378e90b2ec5cd90c4fe`,
  parent `parent_b041aa8370b637537387eccba3161519d8cc2c6d3529c2622fb4e14e0b57cf33`,
  pages 64–65, content SHA-256
  `da0c31b247b7e0560ecfcced4fa7b79a4f1fba7df9304dad507c48fdc99beaaf`.
- Target membership was independently confirmed in the chunk artifact, lexical
  document inventory, and dense collection payload. The original QDI evidence
  remains the authority for the recorded pre-RRF ranks and branch eligibility.

The original QDI artifact checksum manifest was verified: all 19 listed
artifacts matched their recorded byte lengths and SHA-256 values. Relevant
artifact digests are recorded in the local, access-restricted diagnostic
directory; the source excerpt and full prompt are not copied into this
repository.

Run in a disposable, isolated evaluation runtime using a copy of the
application settings with recovery enabled for this execution only. Use R2
(round-robin retention): original candidate list first, then rewritten list,
alternate by rank, deduplicate exact chunk IDs on first occurrence, stop at
the existing reranker input budget of 30, then apply the canonical reranker
and context budget (maximum 6,000 evidence tokens; five anchors; reranker
output depth 10). The prior QDI request assembled 3,713 evidence tokens and
rendered a 4,669-token model prompt; those values are a historical observed
request, not a prediction for this recovery attempt. Verify the complete
rendered request against the selected runner context and 1,200-token answer
reservation. Do not truncate evidence to make it fit. This choice demonstrates
candidate retention; it does not promote R2 or alter production settings.

Human selection and LAN transmission are authorized for this demonstration.
The selected endpoint is `http://192.168.2.140:8080/v1`, model
`qwen4-35b-a3b-ud-q4_k_xl`. The endpoint reports the model loaded at
`/home/user/.cache/huggingface/hub/models--unsloth--Qwen4-35B-A3B-GGUF/snapshots/85a51187d937d87d799be9a10fa30732ee31432c/UD-Q4_K_XL/`;
the immutable Hugging Face revision is
`unsloth/Qwen4-35B-A3B-GGUF@85a51187d937d87d799be9a10fa30732ee31432c`.
The endpoint reports a 65,536-token effective context and loaded status.
Hugging Face metadata for that exact revision records the two GGUF shard
SHA-256 values below. The endpoint host's shard bytes are not mounted here, so
their local byte-for-byte contents were not independently rehashed.

| Artifact | SHA-256 | Size |
|---|---|---:|
| `UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` | `c70ce391c1a6bb464837e52c5c5648292cb48b7ab38fb01b2238ed0676b97cb8` | 24,719,106,144 bytes |
| `UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf` | `419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4` | 11,520,258,240 bytes |

The `/health` and `/props` responses identify service build `PolyStrata
0.1.66`, one generation slot, `n_ctx=65536`, model alias above, and direct
chat-template support. Seneca's OpenAI-compatible adapter selects
`chat_template_kwargs.enable_thinking=false` for this private-LAN endpoint.
Use temperature 0, generation output cap 1,200, rewriter output cap 256,
generation timeout 240 seconds, rewriter timeout 60 seconds, and one shared
360-second request deadline. These are runtime-only experiment values; no
Seneca or server settings were changed. The fallback local-only alternatives
remain recorded for provenance, but neither is selected:

| Candidate | Immutable Ollama digest | Context evidence | Network scope |
|---|---|---|---|
| `qwen4:latest` | `2590105c1e3ff8b0af8a47323af2ad954b1d4d547ff93b56ec765f9967d397cd` | Effective 8,192-token runner context observed in the prior QDI generation trace; reverify runner before use. | Loopback only; not selected |
| `qwen3.6:35b-a3b` | `a7eb95c53bcf96b4bdd008d0fab4a5dac88047d9c1a7a9ab88ed453423fbd87c` | Current effective context not established by this preflight; verify runner before use. | Loopback only; not selected |

Use this same pinned model identity for initial answer, rewrite, and eligible
recovery answer. Do not substitute a model. Permit at most three total provider
requests (initial generation, one rewrite, one recovery generation). All
stages share the original monotonic deadline; stop recovery if the remaining
budget cannot accommodate it. The completed run used exactly these three
requests, with no transport retry.

The Human authorized use of this private-LAN endpoint for this one engineering
demonstration. The endpoint will receive the question and selected evidence
through the existing OpenAI-compatible generation and rewriting adapters.
This authorization does not permit any other external transmission or any
population experiment.

## Required record

Keep an isolated local result containing:

1. Initial answer/abstention and validation status.
2. Exact rewrite text, prompt-contract ID, semantic config hash, provider/model
   identity, provider-reported token usage when actually available, and rewrite
   latency. The current rewriter returns the validated query string and does
   not expose the provider response's `usage` object; absent a bounded
   response-usage capture, record rewrite token usage as unavailable (never
   estimate it from characters or tokenizers).
3. Dense, lexical, RRF, merged R2 candidate identities/ranks/scores, including
   candidates displaced by the fixed budget.
4. Canonical BGE ranks/scores and packed evidence-unit identities/order,
   source/page bindings, clipping and assembly latency.
5. Initial and recovery generation outcomes, citation validity, support
   completeness, prompt/completion tokens, finish reasons, provider errors and
   generation/total latency.
6. Confirmation that the final answer intent stayed byte-for-byte identical
   to the original question and all evidence remained inside the frozen source
   scope.

The isolated evaluation executor stores separate initial and recovery attempt
observations. It does not publish an ordinary conversation turn or capture
Knowledge Memory. Keep passage and answer text only in the access-restricted
local experiment artifact; ordinary traces remain content-free.

## Stop conditions and acceptance

- If the initial result is not a validated `insufficient_support` abstention,
  record it as the initial outcome and do not force recovery.
- Stop on provider/transport failure, invalid output, source/snapshot mismatch,
  cancellation, deadline exhaustion, invalid rewrite, or any citation/scope
  violation. Preserve both attempt observations if an initial result exists.
- A recovered answer counts as successful only if it fully answers the fixed
  intent, every material claim is supported by the assembled cited passages,
  and the citations include the authoritative MReX span where relevant.
  Citation validity alone is insufficient.
- Record a persistent abstention as an acceptable diagnostic outcome when
  evidence remains incomplete. Do not retune retrieval or make another call.

## Authorization record

The Human selected the LAN Qwen4 model and authorized this one R2 MReX
engineering demonstration on 2026-12-10. The exact immutable Well Logging
revision-10 snapshot, 20-source scope, and target identity were verified in
the preflight above. The authorized isolated execution is complete. No R0/R1/R2
population comparison, promotion, production setting change, workspace
mutation, or use of the frozen Find the Evidence experiment is included.

## Execution disposition

The binding preflight was read-only. The previously skipped
`tests/unit/app/test_conditional_recovery_product_api.py` cases were rerun
after restoring the exact local tokenizer cache from the qualified workstation
repository (cache blob SHA-256
`223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7`; marker
SHA-256 `9fa8a4650b73fd99d0d8208545d52df004df5a9598da6529be9f009409d294be`).
Result: **5 passed, 9 failed**. The nine failures are one failed-recovery case
and the eight deadline-stage cases; each expects the bounded
`conditional_recovery` diagnostics in the durable query trace, but the trace
has `internal_diagnostics: null`. This remains a deterministic qualification
blocker; no code was changed to hide or work around it. The other five tests
passed. `git diff --check` passes on this manifest update.

The selected provider/model and private-LAN transmission are authorized, and
the endpoint's immutable model-repository revision and expected shard digests
are identified. The scientist service was gracefully stopped for the isolated
run, then restarted with its captured systemd command, environment file and
working directory. It is ready on port 8080; the reviewer service remains
ready on port 48670. Workspace revision 10 and its current snapshot pointer
still match the verified binding. The focused API-test failures remain an
unresolved product-trace regression.

### Actual isolated R2 demonstration — 2026-12-10

- Request: the exact fixed question, `magnetic resonance noise in saline fluid`.
- Runtime: candidate `5a43e68474115e4ae29ba691a28bce54209bfe1c`; same
  revision-10 workspace, snapshot, all 20 selected documents, corpus, chunk
  set and dense/lexical indexes recorded above. Recovery was enabled only in
  the in-memory evaluation settings; no persistent setting changed.
- Provider: authorized LAN endpoint and pinned Qwen4 repository revision
  above. Effective context was 65,536 tokens. Direct output was configured
  through the existing adapter's `chat_template_kwargs.enable_thinking=false`.
  Both generation calls returned HTTP 200; no provider failure or transport
  retry occurred.
- Initial attempt: valid `insufficient_support` abstention, 4,953 prompt
  tokens, 23 completion tokens, 1,143 ms generation. Initial hybrid/rerank
  took 32,028 ms and context expansion 200 ms.
- Rewriter: exactly one request, 2,251 ms. The generated query was
  `magnetic resonance imaging (MRI) noise artifacts in saline solution fluid, sources of signal interference and noise in saline-based MR acquisitions, saline conductivity effects on MR signal-to-noise ratio (SNR), phantom imaging noise in saline-filled samples`.
  The current adapter does not expose rewrite token usage; it is unavailable.
- Candidate retention: both initial and recovery reranker pools contained 30
  candidates; 23 were shared, with 7 newly admitted and 7 displaced by R2.
  The known MReX target child was absent from both attempts' captured dense,
  lexical, fused, reranker-input, reranked and assembled evidence. Its exact
  rank in this live run is therefore unknown; no rank is inferred from
  absence at the recorded cutoff.
- Recovery retrieval/reranking took 9,677 ms and context expansion 23 ms.
  Five evidence units were assembled. The recovery generation used 6,800
  prompt tokens and 437 completion tokens, completed in 15,317 ms, and ended
  with `finish_reason=stop`. The complete request fit comfortably inside the
  reported 65,536-token context; no truncation signal was observed. The
  request's 1,200-token output ceiling and shared 360-second deadline were
  retained.
- Outcome: the recovered answer was schema-valid, kept the original answer
  intent byte-for-byte, and cited two assembled units from
  `Wireline Log Quality Control Reference Manual.pdf`, pages 104 and 105–106.
  Those passages support the MR Scanner environmental-noise explanation and
  every stated freshwater/saline-mud threshold. The cited evidence does not
  include the separate MReX conductivity passage on pages 64–65. Thus the
  answer is supported for the MR Scanner interpretation, but incomplete for
  the known MReX diagnostic; the target-recovery objective was not met. This is
  a mixed engineering result, not proof that candidate recall is fixed.
- Cost: 2 grounded generations plus 1 rewrite; total measured request latency
  was 60,653 ms (excluding model/resource initialization before the admitted
  query). Total measured generation usage was 11,753 prompt and 460 completion
  tokens; rewrite usage remains unavailable.
- Isolation: the evaluator called the snapshot-bound runtime directly; it
  did not call conversation publication or Knowledge Memory. The observation
  and summary are stored under a mode-0700 local directory, with mode-0600
  files. Observation SHA-256:
  `0f3c98558df55abb6ab0c9b2c105ded01443e15138638efc463851c8a4f6182b`.
  Summary SHA-256:
  `659373efdcec8693002700eb7b121d43f4c8b84c44520665a8ba4100b7e2a542`.
  Directory:
  `/home/user/.local/share/seneca/diagnostics/conditional-recovery-mrex-20261210T174137Z/`.

The deterministic API regression rerun remains **5 passed, 9 failed**. The
nine failures report `internal_diagnostics: null` in durable query traces for
one failed-recovery case and eight deadline-stage cases. The independent
snapshot-bound observation/persistence checks passed **4/4**. No code or
workstation generation settings were changed. No local Ollama inference was
used. The frozen Find the Evidence experiments and Knowledge Memory were not
accessed or modified by the run.

### Durable conditional-recovery trace regression closeout

The earlier 5-pass/9-fail result above is retained as historical evidence. Its
nine failures shared one root cause: the strict nested
`ProductTraceConditionalRecovery` schema omitted the emitted
`rewrite_latency_ms` field, causing validation of the bounded internal
diagnostic summary to fail and the trace serializer to store
`internal_diagnostics: null`. The schema now accepts this optional nonnegative
latency field. The focused API regression file, including the previously
failing recovery and deadline-stage trace cases, now passes **14/14**. No
recovery policy, inference behavior, production setting, or public trace
content was changed. Neighboring legacy query/conversation suites were also
run as a bounded compatibility check and retain separate failures documented
in the engineering handoff; they are outside this corrective's scope.

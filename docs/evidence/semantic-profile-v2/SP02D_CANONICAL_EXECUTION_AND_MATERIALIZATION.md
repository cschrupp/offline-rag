# SP02D — Canonical structure custody, shared execution, and materialization

**Status:** provider-free implementation and deterministic qualification complete; independent review pending. G1 remains withheld.
**Base:** `dbf3589e3d6a1e0621fe3b7c16c574e0c80fc21e` on `research/ssc02-04`.
**Authority:** SP02D.1 and SP02D.2 in the accepted SP02C disposition. No model inference, source transmission, retrieval, reindexing, workspace/Gold Lab operation, or production activation was performed.

## Delivered integration

The optional Docling-native capture now uses the existing `DoclingPdfParser`, `run_ingestion`, processed-artifact root, corpus manifest, and corpus state. Normal parsing remains the default. The opt-in path serializes native Docling structure from the same conversion that produced the canonical `ParsedDocument`; it does not change parsed bytes, block identities, locators, passage identities, or historical artifacts. Capture emits an immutable, versioned `docling-native-structure-sidecar-v1` and a content-free `docling-native-capture-receipt-v1`. Existing corpus records point to these artifacts by content identity and checksum.

The sidecar binds source and parsed bytes, parse configuration, parser stack, provisioned model-artifact tree, native payload, and same-conversion native-reference-to-parsed-block crosswalk. Unmapped and ambiguous references remain explicit. Immutable publication uses root-relative file operations, rejects symlink roots and leaves, and verifies the bytes already at a content-addressed destination. Model-artifact drift, source/parse mismatch, corrupted payloads, conflicting writes, and receipt mismatch fail closed. A repeated opt-in ingestion reuses a verified sidecar and receipt rather than converting again.

Capture-only telemetry is stored separately from `ParsedDocument` and contains durations for model-artifact hashing, converter initialization, conversion, block projection, native serialization, crosswalk construction, validation, artifact serialization/publication, and parsed-artifact persistence where measured. Warning counts and warning class names, table-Markdown fallbacks, and unsupported element-label counts are retained without source text. The ordinary parse path avoids model-tree hashing, native serialization, crosswalk construction, and warning collection.

SP02 task responses now share one provider-neutral executor in `semantic_profile_execution.py`. It uses the existing `Generator`, `TokenCounter`, request/schema counting helpers, and `_EnrichmentCheckpointStore`; it does not create a provider client, cache, or attempt ledger. Each request is identity-bound to its task, prompt, schema, provider/model/configuration, tokenizer, token/context limits, host-issued context/candidate scope, response model, and optional versioned validator. The executor checks cancellation and the call ceiling before submission, records the attempt first, rejects truncated or invalid structured output, keeps diagnostics content-free, and caches only fully validated responses. Interrupted attempts remain resumable and charged.

`semantic_profile_materializer.py` is the single SP02-to-SP01 projection seam. It verifies source identity and each task's model-visible contexts against private bindings and the exact parsed blocks. It checks discovery coverage, navigation headings/rows/references, candidate IDs and occurrence assignments, source-supported model-discovered literal occurrences, and all allowed context handles before building `SemanticDiscoveryProfileV1`. It retains conflicts, unknowns, omissions, unresolved occurrences, and partial product coverage. Acronym and mnemonic inventories remain partial when a deterministic candidate is unclassified, unresolved, unprocessed, or has conflicting identifier-kind interpretations; candidate accounting does not stand in for source-wide inspection.

Fixed and future tool-assisted scheduling can submit stage outputs through this same executor and materializer. The scheduling/tool loop itself is not implemented here.

## SP02C corrections retained

- Source-wide identifier task contexts include candidate-free blocks; candidate counts and inspected-source coverage are reported independently.
- Identifier searches match complete technical tokens, preserve exact spans for literal occurrences, distinguish case/whitespace-normalized lookup, and avoid prefix collisions and invented aliases.
- Native structural table cells retain row/column/span/geometry association independently from flattened-block text matching. Repeated text can remain structurally supported while exact character offsets remain unresolved.
- Section headings, table roles, and continuation evidence remain visible for contextual interpretation; uncertain cross-page tables are not automatically joined.
- The ordinary parser keeps one Docling conversion/block projection implementation and collects expensive native profiling details only on explicit opt-in.

## Qualification

Provider-free unit qualification covered task execution, context and candidate binding, malformed/truncated outputs, unsupported handles, partial and ambiguous terminology, source-wide candidate-free contexts, cancellation, provider-call budget exhaustion, interrupted-attempt resumption, sidecar/receipt identity and tampering, source/model drift, symlink rejection, concurrent immutable writes, interrupted publication, and ingestion-state reuse.

The previously authorized SP02C MReX artifacts were also reopened read-only, without another Docling conversion: parsed artifact `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833` matched SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1`; sidecar `docstruct_48b79153b520ecf8ab003ac5c2b55cd366fb4832e0243527988db0aa117b20c2` passed current source/parser/native-payload/crosswalk validation. Its 2,708 native associations include 1,537 exact block bindings and 1,171 explicitly unmapped elements. This verifies reuse of the retained native evidence, not model-artifact freshness against a newly provisioned tree.

Executed checks on the repository's Python 3.14 environment:

- 121 passed across SP02 execution/materialization, SP01 discovery/task contracts, source analysis, Docling artifact/parser identity, semantic enrichment/catalog profile, and ingestion pipeline unit suites.
- Ruff check and format passed for changed Python files.
- Python 3.14 compile check passed for changed runtime modules.
- Exported SP01/SP02 schemas: all 15 checked against committed JSON Schema artifacts; no missing or changed schemas.
- `git diff --check` passed.

These checks do not qualify model output quality, source-wide semantic recall, actual Docling native conversion behavior on an additional source, or fixed-versus-tool-assisted efficacy. The Docling-heavy integration conversion suite was not run to avoid repeating an expensive conversion solely for this provider-free milestone. No production request is wired to native capture or the SP02 execution path.

## Minimum viable SP02E recommendation

Use one private, one-document research harness around the accepted `ParsedDocument` and optional verified sidecar. Keep the existing fixed task plan as the control. In the tool-assisted arm, each model turn must still call `execute_semantic_profile_task`; use a strict, versioned action envelope for either a bounded request or a normal stage response. The host may expose only read-only operations over already-authorized source identities and host-issued handles (for example: fetch a supplied block, inspect a supplied section candidate, or retrieve a supplied occurrence context). It must not accept filesystem paths, widen source scope, introduce recursive search, or execute arbitrary code. Every tool request/result is charged to the same task call/token budget and checkpoint ledger. Final discovery, navigation, and terminology outputs must satisfy the existing SP02 response contracts and enter the same materializer.

First qualify the action envelope, tool argument binding, turn ceiling, cancellation/resume, and deterministic outputs with scripted providers. A bounded development-only live comparison requires separate G1 authorization and must compare fixed and tool-assisted strategies on identical source identity, allowed tools, stage schemas, output normalization, tokenizer, context budget, and output reservations. G1 remains withheld.

## Corrective disposition following independent review

The preceding sections record the original handoff at
`005c71d0fde9f602af7a78598b742c42bcbdbcf7`. Independent review found that the
executor accepted independently supplied messages and authority, optional
capture changed the canonical corpus ID, and reuse verified reserialized
objects instead of pinned stored bytes. It also called out duplicate
execution and materialization logic. The successor implements C1–C7 and is
submitted for independent review. SP02E and G1 remain gated.

| Scope | Corrective evidence |
| --- | --- |
| C1 and C2 | A typed stage input selects the response schema and renders the exact submitted messages. Response handles derive from that payload. The full request hash binds the checkpoint and attempt. The planner and executor share the request builder and mandatory rendered-input measurement callback. Execution checks any recorded plan count, output reservation and safety margin before using a checkpoint or submitting. The verified Qwen4 counter exposes a request measurement method with its existing schema charge. |
| C3, C4 and C7 | Native capture uses the same conversion and stores its companion references in current source state. Canonical manifest and corpus identity inputs use the original parsed artifacts. The corpus manifest reader still understands historical optional fields. Pinned parsed artifacts, sidecars and receipts are checked on the exact bytes read before decoding. The shared artifact I/O helpers retain descriptor-relative reads and immutable publication. |
| C5 | Legacy enrichment and SP02 use the same generator, attempt/checkpoint store, and structured response decoder with truncation handling. Legacy retries, normalization, correction messages and checkpoint identities keep their existing policy. SP02 records per-request status and sanitizes provider observations. The unused provider-error observation and duplicate result construction were removed. |
| C6 | Materialization accepts completed execution snapshots. It checks host contexts against the source, accounts for direct inspection separately from rollup and synthesis evidence, and checks ordered topic lineage. Terminology reuses the canonical candidate cue builder. Navigation resolves row bindings once. The projection is sealed and validated once. The profile identity incorporates the contributing call and response identities. |

The integrated synthetic fixture uses canonical ingestion, a scripted Docling
capture, canonical chunking, the existing partition planner, scripted
execution and SP01 materialization. Adding capture after chunking preserved
the corpus ID, original manifest bytes, and current chunking status. A
whitespace-only modification to each of the parsed artifact, sidecar and
receipt failed verification. Two independently measured partitions fed
rollup and synthesis. Removing lineage rejected the profile and marking a
partition partial produced partial discovery coverage. A separate
terminology task inspected candidate-free blocks. A schema-valid out-of-scope
response was rejected and had to be submitted again. Empty tasks and
measurement mismatches were rejected before submission or checkpoint reuse.

Validation used Python 3.14. The 11 focused suites for SP01/SP02, ingestion,
Docling identity and custody, chunking, semantic enrichment, catalogs and
Slice 12B passed **173 tests**. Ruff lint and format checks, 15 exported schema
comparisons and Git whitespace checks passed. The retained MReX parsed
artifact and sidecar passed exact byte-digest and decoded binding checks
read-only, covering 2,708 native associations. The regression fixture uses a
deterministic framing rule. Live provider framing and semantic quality remain
G1 qualification items. No fresh Docling conversion, provider call, or
retrieval or indexing experiment was executed. The full backend suite was
outside this focused run.

Production source diff excludes tests, documentation and generated schemas.
Relative to SP02C `dbf3589e`, the original candidate added 3,296 lines and
removed 79. The successor adds 3,388 and removes 116 against SP02C
and adds 828 and removes 773 against the original SP02D candidate.
The corrective net increase of 55 lines reflects explicit execution lineage
and pinned custody. The main ingestion loop shrank by 187 lines. The two
semantic policies retain separate stage-specific retry and completion
decisions around the common attempt store and decoder. They have different
accepted normalization and reporting contracts.

## C6 residual correction

SOL accepted C1–C5 and C7 on `f9aa37e3` within the provider-free qualification
boundary. The residual successor preserves incomplete terminology discovery
even when every source context was presented and the candidate inventory was
accounted for. Explicit terminology omissions reach the identifier inventories.
Discovery partitions that declare completion still exclude their explicitly
omitted contexts from completed inspection and retain the omission evidence.

The completed task snapshot retains the submitted model and the immutable
execution identity used by the existing checkpoint. Materialization checks
provider, model and digest, configuration, and selected experimental arm
across every contributing result. No profile schema or checkpoint storage
format was added. The integrated regression includes incomplete and
unavailable terminology, contradictory completion with an explicit
omission, and cross-arm, mixed-model and provenance mismatch rejection.
SP02E remains gated pending independent review. G1 remains withheld.

Qualification: 85 focused tests passed, including the integrated provider-free
acceptance case. Ruff lint, formatting and Git whitespace checks passed.

## SP02D acceptance and SP02E provider-free qualification

SOL independently accepted SP02D C1–C7 and R1–R2 for the provider-free scope
at `5e0bb40843c22ff07e55bc156857a73652d015ce`. The SP02E implementation below
is a subsequent provider-free candidate, submitted for independent review.
This addendum supersedes the earlier SP02E “gated” status only for deterministic
implementation and fixture qualification. G1 remains withheld.

### SP02E implementation

`semantic_profile_experiment.py` is a thin one-document scheduler for two
isolated strategies: fixed task inputs and bounded tool-assisted task turns.
It reuses the accepted SP02 task builders, structural partition and aggregation
planners, `execute_semantic_profile_task`, `_EnrichmentCheckpointStore`, and
`materialize_semantic_discovery_profile`. It does not add a provider, executor,
profile store, attempt ledger or general agent framework. The final normal
stage response in both arms uses the same canonical task response model,
validation and materializer. Strategy, source, deterministic seed, provider,
model digest, configuration, tokenizer and arm identity bind checkpoint scope.

Tool requests use the versioned `semantic-profile-tool-turn-v1` envelope and
strict discriminated actions. The available read-only operations inspect
already-authorized source blocks, supplied section candidates or verified
native structure using host-issued handles. The host rejects unknown
operations/handles, duplicate handles, extra fields, task-inappropriate
operations and attempts to name paths or execute code. Each provider turn,
including tool-request turns, uses the shared structured execution lifecycle
and counts against one arm-level provider-call ceiling. The default is at most
four tool requests per task, with an implementation hard cap of eight; each
request has at most 16 handles and a serialized result ceiling of 96,000 bytes.
The stage output reservation applies to every turn. Actual request history,
including the tool result, is included in the next canonical request hash. A
private interaction observation records hashes for the request, result and
subsequent request that contains it.

Cancellation before dispatch prevents local source access. The validated
request remains checkpointed and can be replayed under a resumed, uncancelled
run. Provider failures, invalid turns, budget exhaustion and cancellation do
not create a profile from incomplete task results. Discovery omissions remain
explicit through synthesis and materialization, including source blocks that
cannot fit a partition. Rollup-only tasks use their canonical response schema
because no tool operation applies to them.

### Provider-free qualification

The scripted-provider workflow exercised one complete fixed arm and one
tool-assisted arm over the same synthetic parsed source and deterministic
seed. It verified distinct arm/checkpoint identities and canonical materialized
profiles; actual tool-result binding into the next request; strict rejection of
unknown operations, handles and extra fields; per-task tool and shared provider
call ceilings; context accounting including interaction history; cancellation
before tool dispatch and safe checkpoint resumption; fixed checkpoint reuse;
partial discovery status; explicit omissions for unfit discovery partitions;
and canonical rollup response behavior.

Five relevant suites passed: **77 passed** across SP02 execution, the new SP02E
workflow, task contracts, discovery/materialization and source analysis. The
Python 3.14 repository environment has no installed pytest module. The tests
were run from a temporary Python 3.12-compatible copy because PEP 758 exception
syntax in the project requires Python 3.14; the four changed Python/test files
in that copy were byte-identical to this candidate. No repository source was
rewritten for the test run. Ruff checks and formatting, Python 3.14 compilation
of changed Python files, and `git diff --check` passed. No live provider call,
source transmission, retrieval, reindex, workspace change, Gold Lab action or
production activation occurred.

### Proposed G1 development pilot — not authorized or executed

The smallest useful live pilot is one fixed and one tool-assisted SP02 run on
the same MReX Rev D source, deterministic seed, stage response contracts and
selected provider/model. It is a development-feasibility comparison only; it
cannot establish general semantic quality, model superiority or retrieval
efficacy.

| Binding | Proposed pilot value or precondition |
| --- | --- |
| Source PDF | `ECLI-MREX-20-00-001.pdf`, SHA-256 `006510a0fcbf13aece059ce7b50b34928e358531d9c4e7672607e7d8f83d941b` |
| Parsed source | `parsed_6854b1153db4491d55e4729a05d97e219386a8b395e8d3f2c9d4a2233eb64833`, SHA-256 `fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1`; deterministic seed `spseed_04203f87cbf9ef801a318f3e0e234763c3737155b05466d4cf04d3227075c778` |
| Optional native source observations | Existing verified Docling sidecar `docstruct_48b79153b520ecf8ab003ac5c2b55cd366fb4832e0243527988db0aa117b20c2`, if selected; the same sidecar and authorized handles are bound in both arms |
| Provider/model | One exact provider, immutable model digest and configuration shared by both arms; arm IDs and checkpoint scopes remain distinct. The historical candidate was LAN OpenAI-compatible `http://192.168.2.140:8080/v1`, model `qwen4-35b-a3b-ud-q4_k_xl`, repository revision `unsloth/Qwen4-35B-A3B-GGUF@85a51187d937d87d799be9a10fa30732ee31432`. This is not a current endpoint/model-digest verification. No frontier API/runtime is selected. Reverify identities before any G1 request; do not silently substitute. |
| Token measurement | Exact provider/model tokenizer and rendered chat-template counter for every complete request, including system/user messages, tool schemas, response JSON schema, interaction history, framing and safety margin. Fail closed if unavailable. Historical Qwen4 tokenizer artifacts are not currently verified available. |
| Context/output | Reverify effective context; do not assume the historical 65,536-token limit. Existing output reservations: whole discovery 8,192; discovery partition 4,096; topic rollup 4,096; final synthesis 8,192; navigation 4,096; terminology 8,192 tokens. For every call, require exact measured input + stage output reservation + declared safety margin within context. |
| Tool limits | At most four tool requests per eligible task by default (hard implementation ceiling eight), 16 handles per action, 96,000 serialized result bytes; only the three source-bound read-only operations above. Every tool-request generation is an ordinary charged provider call. |
| Call ceiling | Before execution, freeze exact task/partition counts using the verified tokenizer. If there are `N0` tasks with no tool actions and `N1` tasks eligible for tools, cap the tool arm at `N0 + 5*N1` provider submissions with the default four tool requests plus one terminal response per eligible task; set the fixed-arm ceiling to its exact planned task count. Any stricter shared ceiling must be explicitly fixed before the first call. No implicit retries. |
| Custody | Use the private source package at `/home/user/.local/share/seneca/qualifications/semantic-profile-v2/sp02-mrex-source-export-20261213`, whose manifest SHA-256 is `96f87e0c36bbd34f1f40df3435ba5d72697e2f5fe0c240b530cee93112c1a488`. Preserve source-derived requests, responses, checkpoints and profiles outside Git with existing private permissions; repository evidence contains identities and aggregate outcomes only. |
| Assessment | Freeze the source-only reference using the existing private `reference_review_protocol.md` and `reference_audit_template.csv` before unblinding. Qualified reviewers assess source-supported discovery fields, topics, navigation, identifier occurrence/sense/expansion, omissions, conflicts, unknowns and provenance. Keep the supplied GPT-6.2 profile exploratory only, never as model input or reference truth. |

Report per-arm exact provider/model/config/tokenizer identities, task and tool
call counts, input/output usage when supplied, latency, cache/checkpoint reuse,
coverage and omissions, schema/materialization results, and blinded source
quality observations. Stop on identity or source-scope mismatch, unavailable
exact token counting, context overflow, provider failure, invalid structured
output, cancellation, or the frozen call ceiling. The source transmission,
live inference and G1 execution gates remain closed; the historical model
candidate and these proposed budgets are not authorization.

## SP02E corrective qualification

SOL's disposition on `c2a9525161898f4ce9d8c8881004dc943c781e11` required
E-C1–E-C5. This section supersedes the earlier pilot proposal and its
complete-run call-count formula. SP02D remains accepted within its provider-free scope.

- **E-C1.** Materialization checks the final discovery response against the
  executed source scope before admitting its topics as navigation lineage.
  Complete fixtures cover whole-document discovery and partitioned discovery
  with a reducing rollup and a reformulated synthesis topic. Navigation consumes
  the corresponding final topic in each workflow.
- **E-C2.** Planning and execution select the stage contract through the same
  request preparation. The hierarchical fixture verifies the measured and
  submitted rollup request match, including the canonical non-tool response schema.
- **E-C3.** The runner prepares source contexts, candidate cues, navigation
  rows and optional native observations once. It reuses prepared lookups and
  tool directories during planning. Navigation tracks sections and rows
  assigned by either direct or expanded inputs across all batch types. A
  scripted section batch acquires two rows and supersedes both planned row
  batches. The independent materializer still verifies source bindings.
- **E-C4.** Profile prompt and schema hashes are drawn from successfully
  submitted or validated checkpoint-reused requests. The hierarchy fixture
  reconstructs both hashes from recorded submissions, including cases where
  measured whole discovery and direct synthesis were ineligible.
- **E-C5.** The existing durable attempt store enforces optional stage caps
  alongside the overall arm cap. All submissions, including tool-request
  turns and failed attempts, count against both. Validated cache reuses cost
  no new submissions. The stage-cap fixture exhausts one discovery submission
  with a tool turn, then verifies a resumed run cannot submit another.

Read-only sizing used the exact retained 1,537-block, 256-section MReX parsed
artifact with SHA-256
`fe121d271a1f4560316f9ad6a34f3decc9580cee50802299ce1e6638c9aabe1e`.
This is the verified digest. The earlier SP02E table dropped the final character.
With native observations disabled, the old directory used 322,345 UTF-8 bytes
and 91,691 tokens under the locally available `cl100k_base` tokenizer. The
compact block-and-section directory uses 72,871 bytes and 27,129 tokens.
The block-only directory uses 53,184 bytes and 19,589 tokens. These are
directory-only measurements under a comparison tokenizer. Exact Qwen4 counts
require the verified Qwen4 tokenizer and rendered request, including framing
and schemas. The compact directory still carries a substantial context cost.

### Revised G1 pilot proposal

Run one canonical fixed arm followed by one arm using the same fixed task
preparation with adaptive, read-only source expansion. Use the pinned Rev D
source, corrected parsed digest and deterministic seed identified above.
Use one verified local Qwen4 provider/model digest, identical model
configuration, tokenizer/template, stage instructions, output reservations,
normalization and final profile validation in both arms. Disable optional
native observations in both arms for the first comparison. Keep checkpoint
scopes independent and private. The historical LAN Qwen4 identity is a
candidate pending current verification within a separately authorized preflight.

Measure the whole-discovery request in each arm and predeclare its canonical
partition fallback if needed. Preflight terminology inputs from the seed.
Measure the full rendered request, including provider framing, response schema,
and tool directory and history where applicable. Require measured input plus
output reservation plus declared safety margin to fit the verified effective
context. The existing stage reservations remain 8,192 for whole discovery,
synthesis and terminology, and 4,096 for topic partitions, rollups and
navigation. Measure each downstream request again before submission.
Topic count, reducing rollup workload, synthesis size, navigation batches
and adaptive turns depend on actual responses.

Use at most two tool actions per eligible task for this first pilot. The
proposed ceilings below count provider submissions, including tool turns.
Seal the integers from deterministic preflight and the stated downstream
limits before the first call. Choose the stage limits for the path selected
by preflight.

| Stage | Fixed cap | Adaptive cap |
| --- | ---: | ---: |
| Whole discovery | 1 if it fits, otherwise 0 | 3 if it fits, otherwise 0 |
| Discovery partitions | Preflight partition count if needed, otherwise 0 | Three times its preflight partition count if needed, otherwise 0 |
| Reducing rollups | 8 if partitioned, otherwise 0 | 8 if partitioned, otherwise 0 |
| Synthesis | 1 if partitioned, otherwise 0 | 3 if partitioned, otherwise 0 |
| Navigation | 16 | 32 |
| Terminology | Preflight partition count | Three times its preflight partition count |

Set each overall arm ceiling to the sum of its sealed stage caps. These are
upper limits. If a stage exhausts its allowance, stop and retain validated
checkpoints. Also stop on cancellation, failed scope or identity validation,
missing exact token accounting, context overflow, provider error, or invalid
structured output. There are no implicit retries. If preflight shows the
budget cannot support a useful comparison, return that blocker before inference.

For each arm retain exact outbound requests and validated outputs under
restricted local custody. Report unique source blocks shown, total block
exposures, duplication from repeated direct text and tool history, tool actions,
provider submissions, input and output tokens, latency, coverage, omissions and
quality separately. Use the existing private source-based reference protocol
and blind the source review to arm assignment. The supplied frontier prototype
remains an exploratory reference outside the prompts and reference judgments.
G1 remains withheld.

**Corrective regression result.** Seven targeted suites passed directly in
the research project's Python 3.14.5 environment with pytest 9.1.1. The suite
covered SP02 execution and comparison, task contracts, discovery, source
analysis, semantic enrichment and ingestion. Result: **120 passed**, including
**14 SP02E workflow tests**. The project environment was restored with `uv pip`
using the existing dependency declarations, with pytest and the Docling
distributions pinned to the lockfile versions for these checks. No dependency
declarations or lockfile changed. Two mocked PDF-path tests initially needed
the installed Docling distribution metadata. Both passed in the final run.
Ruff lint and format checks, Python 3.14 compilation and Git whitespace checks
passed. No live provider call or source transmission occurred.

## Correction to the Python qualification note (2026-12-17)

The SP02E provider-free qualification paragraph above incorrectly says PEP 758
exception syntax requires Python 3.14. PEP 758 makes the unparenthesized
multiple-exception clause valid in Python 3.14; it is consistent with this
project's `requires-python = ">=3.14,<3.15"` and Ruff `target-version = "py314"`.
The earlier Python 3.12 copy was a test-environment workaround, not a language
compatibility requirement. For PF00–PF-BETA corrective qualification, Python
3.14.5 and pytest 9.1.1 were available and focused tests ran directly in the
project environment. No syntax-only `pipeline.py` change is present in this
corrective diff, and the accepted starting file is unchanged by this work.

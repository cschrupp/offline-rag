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

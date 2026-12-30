# CRBR-02 snapshot-bound retrieval convergence

Starting candidate `8e1a82d13e32adefb8247e164a965d26c77a7732`. This increment covers the published snapshot path. Final convergence depends on the CLI compatibility decision below.

| Consumer | Before | This candidate |
| --- | --- | --- |
| Workspace, conversation and published corpus answers | Snapshot runtime called grounded orchestration, which called the assembler with a copied list of binding arguments | The runtime's bound retrieval operation validates those arguments and owns the assembler call |
| Published conditional recovery | Grounded orchestration ran the assembler for the initial and recovery attempts | Both attempts invoke the same bound retrieval operation |
| Native Gold Lab context arm | Snapshot handle called a dedicated assembly method | Snapshot handle exposes the same bound retrieval operation used for answers |
| Workspace Diagnostics | Read saved query traces | Reads saved traces with depth limits derived by the same resolver as retrieval |
| Completed CRQ, KDV and terminology studies | Multiple historical runners and artifact replays | Historical runners and records retain their original execution identities |
| Standalone stage CLI and legacy evaluators | Construct individual stages against current corpus artifacts | Await the prepublication diagnostic compatibility decision |

`SnapshotQueryRuntimeHandle.retrieve` accepts the literal retrieval question, a nonempty scope subset of the bound corpus, an optional cooperative checkpoint, and an optional global candidate observer. It returns ordered evidence and the existing canonical result metadata. The observer receives copies of the dense, lexical and fused populations. The runtime retains its own settings copy and rejects an injected embedder that declares a conflicting query encoding contract. Retrieval and trace projection share a single definition of branch depth, fused depth and BGE input depth. The retired assembly method, unused exposed orchestrator accessor and redundant entry references have been removed.

## Open compatibility decision

The README quick start and the Slice 3–7 contracts expose retrieval from intermediate ingestion/index states. Bare dense retrieval works with a dense index alone. The product publication contract requires a complete immutable snapshot with lexical and context artifacts. Requiring that snapshot for the existing commands would remove documented behavior. Treating mutable current pointers as a snapshot would weaken the accepted binding contract.

SOL should select whether prepublication diagnostics are retired or admitted through an explicit immutable partial artifact contract. Retirement is the smaller change. It makes the supported CLI and evaluation modes read published snapshots and keeps historical commands reproducible at their original commits. With either decision, the existing stage implementations can be reused. Existing CLI commands and live consumers are not orphan code.

The legacy Slice 8/12 benchmark entry points and Slice 14 authoritative runner also have independent admission. Their frozen evidence and readers stay in custody. Audit each executable command and its callers before retiring it or routing it through the selected supported mode.

## Proposed experiment after convergence

Use the exact singular sentinel `magnetic resonance noise in saline fluid` and the frozen revision-10 snapshot with all 20 sources. Cross raw and model query prompt encodings with branch depths 30 and 256, then cross each pair with direct, C3, terminology and combined acquisition. Keep BGE input at 30, direct anchors at five, child-only assembly at 6,000 tokens, and recovery off. Resolve the actual model adapters for each settings variant and submit each cell through the snapshot handle. There is no live execution authority in this increment.

Reuse requires complete stage inputs. An embedding identity needs the exact model input and prompt pooling contract, verified model and tokenizer artifacts, adapter and numerical profile. A branch identity also needs search configuration, cutoff, scope and pinned index. Fusion needs the ordered branch results and fusion contract. Reranker reuse needs the exact effective query, ordered pair inputs, verified model and tokenizer artifacts and scoring execution profile. Assembly requires the ordered candidates and channel lineages, evidence and policy identities, snapshot scope and exact token budget. A configuration hash derived only from declared settings is insufficient for reusable model results. This increment adds no cross-cell cache or claim of artifact equivalence.

Retain every cell's settings and identities, branch populations, source selection and local candidates, nominations and exclusions, ordered evidence and timing. Descriptive prior timing includes both warm and cold runs, including approximately 400 seconds for one cold reranker invocation. A subsequent authorization should cap the initial diagnostic at 16 retrieval-only cells and 30 wall-clock minutes, with a stop on the first material execution failure. That is a proposed cap, not a completion estimate. Historical requests and responses remain in the private discrepancy archive.

## Explicit modes successor

The Human resolved the earlier compatibility decision by authorizing verified partial artifact admission. The opening sections describe the first candidate and its historical review gate.

Both admission paths now use `RetrievalEngine` and its lazily constructed stage graph. The published runtime supplies the complete snapshot, authenticated context store and process-owned adapters. A diagnostic operation resolves the current selectors once, verifies immutable corpus and chunk manifest identities, verifies the required index bindings and backing artifacts, and then stops reading selectors. Candidate reads validate the actual chunk artifact bytes against the pinned manifest. Dense and lexical inspection do not instantiate the other branch or expand parent context.

| Mode | Prerequisites | Result |
| --- | --- | --- |
| Dense | Corpus and chunk manifests, dense index and verified backing, eligible child artifacts and embedding adapter | Existing dense ranking |
| Lexical | Corpus and chunk manifests, lexical index and verified backing, eligible child artifacts and analyzer | Existing BM25 ranking |
| Hybrid | Compatible dense and lexical bindings to the same chunk derivation | Existing fused ranking and optional copies of branch observations |
| Hybrid rerank | Hybrid prerequisites and an approved scorer | Existing candidate reranking |
| Hybrid rerank context | Rerank prerequisites, verified structure and appropriate tokenizer | Existing ordered evidence and rendering |
| Grounded product query | Complete published snapshot, supported product mode and canonical request admission | Ordered evidence followed by the established generation lifecycle |

C3 and terminology context experiments enter through the published snapshot handle with explicit settings. The partial diagnostic interface has no answer operation. Published answering, conditional recovery, Workspace Diagnostics and Gold Lab retain their accepted paths. Stage-level diagnostic settings and full-answer defaults are unchanged.

The product path's strongest guarantees were snapshot admission, injected resources and request controls. The legacy path's useful feature was operation-specific access before publication. The shared engine retains both. It preserves the existing encoder, analyzers, RRF implementation, cross encoder, source-local acquisition and context allocator. Benchmark variants borrow one dense backing and retain shared embedding when their representations and configured profiles match. Product runtime cache hits revalidate the bound identity, settings and adapters.

The retrieval CLI, retrieval evaluation CLI, grounded query evaluation CLI, Phase 4 dense diagnostic, Path B, historical Slice 12C runner and Slice 14 hybrid/rerank runner now delegate to the engine. The latter two compare admitted artifacts against their established preflight pins. The frozen Slice 14 Level C standalone live launcher and duplicate orchestrator builder were removed. Its executable historical identity remains at `b2dacc6004c6024ea954d1f03d8aa58313d2fa5f`. Its evidence readers, reporting and scripted fixture execution remain available. A new authoritative Level C campaign would need a compatible published snapshot and a newly qualified observation contract.

## Reuse and readiness

Opt-in computation observations carry resolved settings, exact admitted scope and artifact identities, global and source-local candidate populations, model inputs where the adapter can attest them, and complete assembly results. Ordinary traces retain their existing schemas. Observation records can contain confidential source material and belong in private custody.

Embedding and scoring reuse is limited to an explicitly supplied process-local run and the same loaded adapter. The key includes the exact effective input and query encoding or ordered scorer pairs and scoring configuration, alongside the adapter's verified profile when it is available. Unknown adapter profiles produce observations without reusable identities. Fusion, index search and context assembly are observed and recomputed. No persistent cache is used. This is deliberately more conservative than treating a matching model name, settings hash or saved rank list as sufficient for reuse.

The factorial settings helper produces all sixteen explicit configurations. The provider-free qualification covers those configurations with one synthetic snapshot, two deterministic encoding adapters and the shared scorer. It checks scope, evidence, channel configuration and reuse, plus invalidation for changed input, order, profile or adapter. That establishes executable treatment wiring. The retained MReX inputs were not submitted and the scientific cell outcomes remain unmeasured.

### Remaining live compatibility exception

Gold Lab's native context arm is migrated. Its separate, live `candidate-pooling-v1` executor remains pending. It uses the explicitly preflighted baseline and Arm H index IDs, takes tied dense hits in backend order and scores an already acquired fused pool of 50. The canonical dense stage applies a chunk-ID tie break. A two-hit synthetic counterexample confirmed that direct substitution reverses the candidate order. Existing pool outputs and failure-stage contracts therefore remain unchanged. A follow-up needs an explicit immutable artifact selector, a versioned tie-order contract and an admitted precomputed candidate input on the same engine before this executor can be removed. Direct adapter probes for model qualification are not corpus retrieval workflows.

## Final Gold Lab convergence

The exception above described candidate `166da6e4`. Both managed bootstrap and the CLI pooling workflow now use `CanonicalPoolArmExecutor`. It only selects arms, maps bounded stage errors and projects the frozen hit records. The previous executor's direct vector search, lexical backend, fusion implementation and scoring wiring were removed. The rest of the consumer inventory above remains valid, including the retired Level C live launcher. Adapter microprobes remain outside corpus retrieval. Existing default selectors and production tuning are unchanged.

| Requirement | Implementation and qualification |
| --- | --- |
| Explicit artifact admission | `ImmutableArtifactSelection` pins validated corpus, chunk, dense and lexical identities without reading current pointers. Both Gold dense indexes and their query encodings are independently checked. Current selectors delegate to the same verifier. |
| Dense order | `score-desc-chunk-id-v1` remains the default. The Gold arms request `backend-order-v1`, preserving the backend's order for the current result only. The policy appears in retrieval metadata and retained population identity. |
| Intermediate stages | The admitted operation issues immutable receipts for its ordered branch and fused outputs. It reuses only its own current receipts. Foreign, forged, stale, wrong-stage and closed-session receipts are rejected. The receipt identity includes source and index bindings, ranks, scores and the applicable policy. The retained scorer takes the fused top 50 and produces the top 20 without reacquiring evidence. |
| Gold compatibility | The private 55-child fixture compares the previous and new executors on the same artifact bytes. It covers all six ordered rankings and scores, all 50 exact scorer input identities, and initialization, vector-search and point-identity failures. Missing lexical artifact hints in the older posting format resolve only through the checked chunk manifest. Malformed backing artifacts can fail earlier under the stricter admission contract. |
| Settings immutability (F02) | The engine owns a copy of admitted settings. Public access returns defensive copies, and the snapshot handle no longer exposes a lexical stage. The existing runtime cache continues to reject changed configurations, adapters and bindings. |
| Cancellation (F03) | Diagnostic controls are checked at admission, embedding, search, fusion, scoring and assembly boundaries. They unwind through nested stage error handling with the original interruption. Synchronous in-flight backend or model calls remain noninterruptible until they return. |
| Formatting (F04) | The six files newly flagged in the prior handoff were corrected. Existing unrelated formatting remains outside this corrective diff. |
| Other consumers and readiness | Focused tests cover CLI and workspace retrieval modes, published recovery, terminology, C3 and all sixteen synthetic factorial cells. The corpus-specific MReX matrix and KDV continuation remain unexecuted. |

The Gold executor keeps admitted sessions only for its own active set of artifact identities and borrows the existing process Qdrant client on managed bootstrap. A binding change closes its prior sessions. All historical Gold evidence and identity files remain in their original custody.

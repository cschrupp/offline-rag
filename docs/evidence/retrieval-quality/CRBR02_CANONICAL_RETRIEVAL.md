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

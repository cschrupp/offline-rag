# KDV-05D canonical complementary evidence

KDV-05C is accepted as a development investigation. KDV-05D is a provider-free candidate for independent review. The dependency chain starts with KDV baseline `1c661d3c78f76705375e7b2b2986e305b342f87c` on canonical main `ed61589518d8ec56961ccd2981c9ec8ddf3233fa`. The three existing TBIND commits ending at `5f4a0482ebb0e43443c276f628ddbe2983ee7465` precede the C3 change and preserve the accepted R2 identity.

## Effective contract

Opt in with `retrieval_quality.complementary_evidence_enabled`. The default remains false. Activation requires child-only assembly with five direct anchors and a 6,000-token ceiling, an enabled reranker with input capacity 30, RRF k=60, and recovery disabled. Parent and neighbor strategies remain available with C3 off. The versioned context contract is `source-local-c3-v1`. Disabled configuration hashing omits the new flag. TBIND's parent-context identity is separate.

The first 30 global fused results identify eligible sources in first appearance order. Each source receives a scoped dense-30, lexical-30, RRF-30 search with the same effective query and bound indexes. Searches reuse the request's dense query vector. Within each source, the first result for each exact parsed section path is eligible. The top 30 representatives follow local RRF rank, source appearance order, document ID and chunk ID. This is the frozen KDV-05 nomination contract. A source without meaningful section metadata can contribute an empty-path group. There are at most 30 local searches and at most 30 nominations.

The direct BGE input, output and scores keep their existing path. The assembler checks selected nominees against source children from the bound chunk set, keeps the direct prefix, deduplicates by chunk ID, and skips only non-fitting complementary children. It preserves the existing citation and token accounting. It checks cancellation and deadline at local search boundaries and before and after assembly. Acquisition errors fail closed through existing retrieval error handling. Workspace Diagnostics reads retained source IDs, local ranks, outcomes, context budget and acquisition timing. Global candidates, BGE scores and assembled evidence remain independently visible.

## Observer-free deadline correction

IR-KDV05D-01 covers the canonical corpus `POST /v1/query` route, where C3 can run without a retrieval observer. The assembler forwards the available operation checkpoint when C3 is active. The regression expires the actual operation at the first source-local boundary. The reviewed candidate returned an answer because it missed the checkpoint. The corrected path returns `request_timeout` after the global dense search, before any source-local search or generation.

## Retained replay

Well Logging revision 10, snapshot `snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8`, 20 sources. The private replay used the canonical nomination function and ContextExpander with retained Q3 global candidates, BGE anchors, KDV-04 local ranks and the frozen KDV-05C record. It compared nominal candidate order, full evidence identities and content, token counts, and skipped IDs. All six C3 contexts matched the frozen replay byte for byte and kept 30/30 direct anchors. Exact coverage was 5/6 direct and 6/6 combined. No context exceeded 6,000 tokens.

| Case | Direct tokens | C3 tokens | Complements | Nonfits | Exact reference direct to C3 |
| --- | ---: | ---: | ---: | ---: | --- |
| MReX saline fluid noise | 1,827 | 5,974 | 14 | 12 | 0 to 1 |
| MReX T2 | 2,002 | 5,966 | 15 | 12 | 1 to 1 |
| Gas / neutron-density | 1,874 | 5,996 | 17 | 9 | 1 to 1 |
| NPHI | 1,583 | 5,895 | 24 | 2 | 1 to 1 |
| SP | 1,677 | 5,963 | 19 | 7 | 1 to 1 |
| Archie | 1,574 | 5,987 | 24 | 2 | 1 to 1 |

The singular MReX query is bound by SHA-256 `a461750b69808b4e99704b1d5a529464f9c4f94acd847c3957a1c64771752fe9`. Its pp. 64–65 child restores the conductive-fluid mechanism and low-resistivity salinity indicator. MReX p. 69 and the WLES salts/resistivity region remain absent. The historical 12,000-token replay also omitted them. Historical parent expansion at 6,000 preserved direct anchor lineage and returned 5/6 exact references. These are engineering reference and context observations. Equivalent source-supported evidence can satisfy the technical assessment. MR Scanner thresholds require independent MReX support before application to that instrument.

Retained acquisition and record hydration took 1.3–7.1 ms per case and assembly took 72.6–111.4 ms in one local run. The acquisition timing excludes real index searches and query encoding. Private result SHA-256 `e1c282194e7029576459c3b624aa209d7fe5b34e997c762d665b24529e10c0aa`. The frozen KDV-05C report and KDV-07 result remain in their original custody.

## KDV-06C-R1 context-binding correction — provider-free

The original KDV-06C admission returned HTTP 409 with `context_config_stale` before retrieval or generation. The historical revision-10 snapshot is bound to the pre-TBIND context contract, while the three answer-qualification arms use different current context contracts. The failed request and its evidence remain preserved; its generation ledger remains 0/18.

The bounded correction adds context-only republication to the existing workspace lifecycle. It resolves and revalidates the current snapshot and upstream artifact/configuration bindings, computes a new identity with the canonical context hash builder, and publishes it through the existing publication registry, workspace lease, corpus lease, managed-operation store, and publication journal. Source, parsed-artifact, corpus, chunk, dense-index, lexical-index, fusion, and reranker identities remain unchanged. The original immutable snapshot is retained. No ingestion, indexing, retrieval, or model generation is part of this operation. Strict conversation admission still rejects stale or cross-arm context bindings.

Provider-free qualification used isolated copies of the pinned revision-10 data. All three derivative snapshots resolved the same 20 sources and 6,799 children and reused the original corpus, chunk-set, dense-index, and lexical-index identities. Each arm's snapshot differed from the original only in its context configuration identity, passed canonical conversation pre-generation admission, and rejected a mismatched context. The original snapshot manifest and original data tree remained unchanged. The qualification recorded zero embedding, retrieval, reranking, and generation calls; the private equivalence manifest is retained with the existing KDV-06C qualification evidence.

That three-arm qualification was executed at candidate `5aea49ccda545ac0780bcdc5ba5fa3e847381f0d`. The later integrity successor changes only the already-matching-context managed-operation transition and adds qualification; it does not change derivative identity construction or publication. The original and three retained derivative manifests and current pointers were rechecked read-only, with their prior context identities and all non-context bindings matching the private manifest. They were not rebuilt or republished.

| Arm | Derivative snapshot | Context configuration |
| --- | --- | --- |
| A — parent, C3 off | `snap_c6d000b0a60f33a794c30504c6312e73986f5ecaa3da0d52bc0fb4763eae4b8b` | `ctxcfg_63ac80de1eea6eb0c11e0a92719f86232e20ba389d648702fd58506ea3e5c5b8` |
| B — child-only, C3 off | `snap_0938950dd2d06533e99538c55c958b432b84107b48300024929fa2875eac0f6b` | `ctxcfg_642e7cd3a2e8c3eb6ac13f91b7d43a3fa188cda1ef9dcb83c62429e39fd20402` |
| C — child-only, C3 on | `snap_cd225ce60f7208bdf5582f8169e9a5b1e4f52b286e63aea731eeeecc2377e4ae` | `ctxcfg_5aab3bf4b7a83fbe2f16a99d89f3edd431b844a42ee4d82c482ae2a5c6affba8` |

### Transactional integrity qualification

IR-KDV06C-R1-01 required checking whether a supported competing publisher can interleave between the workspace pointer check and corpus lease acquisition. The workspace mutation lease is acquired first and is held for the whole operation, matching the established workspace-then-corpus order. Workspace-managed publication paths require that same workspace lease. The only legacy API writer calls `assert_legacy_ingest_allowed` before it can acquire a corpus lease or publish, and that guard rejects workspace-owned backing corpora. A new regression injects a legacy `POST /v1/ingest` attempt during identity preparation: it receives `409 workspace_conflict`, and no competing pointer is published. The supported write paths therefore cannot alter the publication during this interval; no additional lock or lock-order change was needed. The actual context publication still occurs under `CorpusMutationLease`.

IR-KDV06C-R1-02 was qualified with six one-shot fault injections through the existing live exception handling and publication recovery path:

| Injected boundary | Recovered state | Operation |
| --- | --- | --- |
| Intent recorded, before publication | A — original revision and pointer | Failed |
| Derivative pointer written, before observation | A — original revision and pointer | Failed |
| Publication observed, before workspace commit | A — original revision and pointer | Failed |
| Workspace record written, before journal phase update | B — advanced revision and derivative pointer | Succeeded |
| Journal committed, before operation success | B — advanced revision and derivative pointer | Succeeded |
| Operation succeeded, before journal removal | B — advanced revision and derivative pointer | Succeeded |

Every injected case converged to matching workspace and corpus pointers, preserved the original immutable snapshot manifest and source history, removed the journal fence, and returned `clean` on repeated recovery. Source-version lists remained identical. The test forbids ingestion during all cases; the lifecycle path does not invoke retrieval, embedding, reranking, or generation. The pre-existing workspace corpus ownership regression was supplemented with the preparation-window attempt above.

Additional negative controls cover stale workspace revision, changed upstream embedding configuration, already-matching context, exact idempotent replay, B-versus-C complementary-evidence context mismatch, and rejection of an enrolled inspection companion when rebinding is unsupported. The already-matching case exposed and corrected a state-machine defect: the operation now advances through `RUNNING` before `SUCCEEDED`, without creating another snapshot or advancing the workspace revision.

Targeted qualification (`pytest -q tests/unit/app/test_slice16b_integrity_rework.py -k 'context_republication or context_republication_faults'`) reports 11 passed, 30 deselected. The full integrity-rework file reports 39 passed and two failures (`test_f7_failure_recovery_holds_corpus_lease`, `test_f12_pipeline_supersession_isolation`), matching the predecessor failures. Six related workspace suites report 83 passed and four failures in `test_workspace_turn_ownership`; those four identities and signatures also match the predecessor under equivalent tokenizer prerequisites. Ruff lint and `git diff --check` pass. Full-file Ruff format checking still reports pre-existing formatting differences outside this correction. No live generation was resumed.

## KDV-06C proposed matched answer qualification

Use these arms through the existing snapshot-bound query and workspace conversation path.

| Arm | Direct BGE | Assembly | C3 |
| --- | --- | --- | --- |
| A | Pinned Q3 | Parent with accepted TBIND | Off |
| B | Pinned Q3 | Child-only | Off |
| C | Pinned Q3 | Child-only | On |

Match six exact question identities, published snapshot, all 20 selected sources, dense query representation, fusion settings, BGE revision and input limit, generator identity and effective settings, context ceiling and deadline. Keep recovery off. Start each arm and case with a fresh conversation. Hold all non-treatment settings fixed. Compare A and B for granularity and B and C for complementary acquisition. Use the same reference and claim assessment criteria before inspecting outcomes. Track exact and equivalent evidence, completeness, technical correctness, claim-level citation support, invented claims, instrument applicability, conflicting evidence and justified abstention. Record direct/complementary evidence, displacement, tokens and latency. Treat the six known cases as development evidence.

Propose 18 actual generation dispatches across the three arms. Require separate authorization for the endpoint, model, source transmission and dispatch ceiling. Before execution, bind the existing provider submission callback to the shared dispatch counter. Deny transport retries that would create a second submission for a case and stop at the first infrastructure or custody failure. Pin the exact provider/model identity, effective tokenizer/framing and output reservation before live execution. Preserve all incomplete outcomes and assess answers without reuse of the exhausted KDV-06B authority.

## KDV-06C-R3 additional observations and minimal canonicalization — provider-free

These observations supplement the preceding historical assessments; they do not rewrite them. The original question asks about saline fluid without naming MReX. MReX reference-passage recovery and general NMR answer quality therefore remain distinct assessments. The retained source-local answer attributes numerical environmental-noise thresholds to the MR Scanner, and its wording does not establish that those thresholds transfer to MReX. It also supplies complementary evidence about conductive-fluid attenuation, signal-to-noise ratio, logging speed, and fluid-displacer mitigation. Sodium-resonance interference, environmental noise, and attenuation of the desired NMR signal are separate mechanisms. Both retained SP answers (direct and source-local arms) introduce an unrequested discovery date despite conflicting dates in the supplied evidence. Citation utilization and answer usefulness cannot be inferred from assembled evidence counts alone.

The grounded-answer v2 parser now applies one narrow normalization at the response boundary: when the parsed top-level object has exactly `abstain` and `blocks`, and `abstain is false`, it derives a separate object with `abstention_reason: null`, then runs the unchanged complete validator. The raw provider response, transmitted schema, prompt, settings, evidence-handle checks, and abstention validation are unchanged. Private diagnostics identify `response_canonicalization_applied` and the operation `insert_null_abstention_reason_for_answered_response_v1`; the marker is also carried by the strict internal trace summary.

The exact retained failed response was replayed offline from its private provider-response artifact. The provider envelope remains 2,337 bytes with SHA-256 `46a6e6bb16ba4464fcf757c7444647887c1e8e8bc925aed374ee283f8aaf98a5`; its unchanged model content is 1,665 bytes with SHA-256 `68ecb3069e22069370939536dc329175b86fca5e0a109391c3a6b45532d1a94e`. The narrowly derived object passes the existing block and citation validation for the retained prompt handles. The later live-generation run's original end-to-end failure and dispatch ledger remain permanently recorded and unchanged at 1/18. No provider call was made.

Provider-free qualification used the existing three derivative snapshots. Each arm still binds 20 sources and 6,799 children to the same corpus, chunk set, dense index, lexical index, and source-ID digest `e166fcb3b4244ec7ef8f8bfb8da8a3d22bc812e213ab5167b8a656183829de1f`. The three derivative snapshot IDs remain those recorded above. An independent byte comparison found the chunk-manifest, parsed-document, chunk, dense-index-manifest, and lexical-index-manifest contents identical across arms. The only intended experimental differences remain parent versus child-only context and C3 off versus on; all three configuration files retain the same generation and reranker settings, including the 6,000-token assembly ceiling and 1,200-token output reservation.

The previously qualified CUDA environment is the project Python 3.14.5 interpreter with PyTorch 2.14.0+cu130 (CUDA 13.0), sentence-transformers 5.7.0, transformers 4.57.6, tokenizers 0.22.2, and qdrant-client 1.19.0. CUDA availability and the NVIDIA GeForce RTX 2080 Super with Max-Q Design were verified locally. The retained CUDA execution record shows the sentence-transformers embedder on CUDA with `cuda_fp16_v1` / `torch_st_v1` and the BGE reranker on `cuda:0`, FP32, batch size 16. R3 made no embedding, retrieval, reranking, or generation calls. The LAN generation identity remains Qwen4 `qwen4-35b-a3b-ud-q4_k_xl`, PolyStrata 0.1.66, temperature 0, 65,536-token effective context, and 1,200-token output reservation; the GGUF byte digest remains unavailable in the retained runtime metadata.

The previously proposed 18 dispatches refer to the 18 fresh matched cells. Any later authorization must set a cumulative ceiling of 19 actual submissions, counting the already charged original failed generation, and must retain the one existing failure without retry. This preparation authorizes no further dispatch.

### Final provider-free qualification after tokenizer restoration

The repository-local pinned tokenizer prerequisites were restored from the existing ignored artifacts, without changing the repository or production dependency set. Both worktrees used `/home/user/projects/technical_rag/.venv/bin/python` (Python 3.14.5) and identical repo-relative tokenizer files: `offline-rag-tokenizer.json`, SHA-256 `9fa8a4650b73fd99d0d8208545d52df004df5a9598da6529be9f009409d294be`; tokenizer cache `9b5ad71b2ce5302211f9c61530b329a4922fc6a4`, SHA-256 `223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7`.

The matched command was:

```text
python -m pytest -q -rs \
  tests/unit/test_grounded_answer_v2.py \
  tests/unit/app/test_query_failure_observability.py \
  tests/unit/app/test_slice15e_product_query_traces.py \
  tests/unit/app/test_slice16d_b3_conversation.py
```

Against the authorized predecessor `e9078ddc52716fb9b6ecf9726ece8ee597591d71`, the result was 142 passed, 20 failed, 0 skipped. The candidate result was 152 passed, 20 failed, 0 skipped. The same 20 test identities and failure-summary signatures occur in both runs; the candidate contains ten additional passing tests, including the two API-path canonicalization regressions. The failure set is therefore baseline-relative, not an absolute suite pass. Several query-failure fixtures receive HTTP 409 `snapshot_unavailable` / `chunk_structure_unavailable` during snapshot binding before their injected execution fault is reached. No failure was changed or suppressed.

The identical failure identities were:

- `test_query_failure_observability.py`: `test_injected_execute_failures_persist_internal_classification` for `fault0-dense_query-dense_query_failure`, `fault1-rerank-reranker_failure`, `fault2-context_assembly-context_assembly_failure`, `fault3-generation-generation_failure`, and `fault4-unknown-unexpected_internal_failure`; `test_nested_grounded_answer_error_via_http`; `test_projection_failure_classified_via_breadcrumb`; `test_trace_persistence_failure_logs_only`.
- `test_slice15e_product_query_traces.py`: `test_answered_with_zero_citations_is_citation_invalid`; `test_cache_n_to_n1_keeps_inflight_n_and_binds_new_entry`; `test_health_responsive_during_blocking_query`; `test_openapi_includes_query_and_trace_only_as_new_additions`; `test_query_reuses_process_scoped_resources`; `test_query_runtime_cache_closes_owned_resources_on_shutdown`; `test_request_validation_extras_blank_length_and_trim`; `test_same_snapshot_query_runtime_cache_reuse`; `test_snapshot_pin_mid_flight_and_resolve_once`; `test_success_and_failure_http_contracts`; `test_trace_commit_before_response_privacy_and_commit_failure`; `test_trace_get_keeps_snapshot_and_rejects_unknown`.

The new provider-free tests `test_query_api_publishes_canonicalized_product_answer_and_trace` and `test_workspace_api_publishes_answered_response_with_missing_nullable_reason` run the omitted-reason response through the canonical `/v1/query` product API and the workspace conversation API, respectively, using the actual executor. The product API case uses a bound test handle and synthetic context to isolate route, projection, trace, and executor behavior from the shared fixture's structural-binding failures; it does not qualify real index assembly. The workspace case uses the existing seeded workspace test runtime. Both verify successful answer publication, source-bound public citation projection, and the canonicalization operation in the persisted internal product trace. The existing product-v2 executor test additionally verifies canonicalization diagnostics and citation-handle rejection after normalization. No prompt or transmitted schema changed.

The `AGENTS.md` Primary Evidence and Scientific Independence amendment remains preserved in the canonical main worktree as an uncommitted working-tree change; it is not part of this candidate. The original private provider response, evidence archive, three derivative snapshots, and 1/18 historical dispatch ledger remain unchanged. `seneca-4ip.26` remains open. Live generation, the 18-cell campaign, production activation, merge, and KDV-07 remain unauthorized.

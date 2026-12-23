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

## KDV-06C proposed matched answer qualification

Use these arms through the existing snapshot-bound query and workspace conversation path.

| Arm | Direct BGE | Assembly | C3 |
| --- | --- | --- | --- |
| A | Pinned Q3 | Parent with accepted TBIND | Off |
| B | Pinned Q3 | Child-only | Off |
| C | Pinned Q3 | Child-only | On |

Match six exact question identities, published snapshot, all 20 selected sources, dense query representation, fusion settings, BGE revision and input limit, generator identity and effective settings, context ceiling and deadline. Keep recovery off. Start each arm and case with a fresh conversation. Hold all non-treatment settings fixed. Compare A and B for granularity and B and C for complementary acquisition. Use the same reference and claim assessment criteria before inspecting outcomes. Track exact and equivalent evidence, completeness, technical correctness, claim-level citation support, invented claims, instrument applicability, conflicting evidence and justified abstention. Record direct/complementary evidence, displacement, tokens and latency. Treat the six known cases as development evidence.

Propose 18 actual generation dispatches across the three arms. Require separate authorization for the endpoint, model, source transmission and dispatch ceiling. Before execution, bind the existing provider submission callback to the shared dispatch counter. Deny transport retries that would create a second submission for a case and stop at the first infrastructure or custody failure. Pin the exact provider/model identity, effective tokenizer/framing and output reservation before live execution. Preserve all incomplete outcomes and assess answers without reuse of the exhausted KDV-06B authority.

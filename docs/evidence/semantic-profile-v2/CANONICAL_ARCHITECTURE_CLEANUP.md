# SSC / SP01–SP02 canonical architecture cleanup

**Status:** bounded cleanup implemented; G1 remains withheld
**Branch:** `research/ssc02-04`
**Starting revision:** `26d40bb9045b994a5a5f56422df65bbfab153b48`
**Authority:** Human authorization for cleanup and consolidation on this branch.

## Disposition

The completed MReX passage-enrichment and semantic-section candidate-acquisition
experiments are no longer maintained as executable runners. Their results,
manifests, private observations, source artifacts and evidence documents remain
unchanged. Git history preserves the exact executable implementations.

The superseded SP01 model-facing extraction and aggregation response family is
removed. It was not the canonical persisted profile: no application, catalog,
package or persisted-artifact reader consumed it. The discovery-first
`SemanticDiscoveryProfileV1`, deterministic seed, their provenance validators,
schema identities, and historical profile readers remain. No adapter or
compatibility alias was added for the deleted task response format.

SP02 source partition planning now has one implementation for one or more model
arms. A shared set of structural boundaries is accepted only when it fits each
arm's own exact input measurement. Schema and model framing are included once in
that exact measurement; they are not also subtracted as a separate token-budget
field. Final synthesis and intermediate rollup have separate input budgets.
Unfit source blocks and aggregation observations remain explicitly accounted.

## Removed components

| Removed component | Disposition |
| --- | --- |
| `tools/ssc_enriched_passage_index_experiment.py` and `src/offline_rag/evaluation/ssc_passage_enrichment.py` | Completed, negative MReX passage-representation experiment; executable runner and exclusive helper removed. |
| `tools/ssc_semantic_section_catalog_experiment.py` and `src/offline_rag/evaluation/ssc_semantic_section_catalog.py` | Completed MReX section-candidate experiment; executable runner and exclusive helper removed. |
| `tests/unit/test_ssc_passage_enrichment.py`, `tests/unit/test_ssc_semantic_section_catalog.py` | Tests exclusive to removed experiments; shared canonical planner and discovery tests remain. |
| `EXTRACTION_RESPONSE_CONTRACT`, `DOCUMENT_AGGREGATION_RESPONSE_CONTRACT`, `SourceExtractionResponseV1`, `DocumentDiscoveryAggregationResponseV1`, `validate_extraction_response_source_binding` | Superseded, unconsumed model-facing contracts and validator removed from `semantic_profile_discovery.py`. |
| `ExtractionClaimV1`, `ExtractionInventoryV1`, `ExtractionApplicabilityV1`, `ExtractionTopicV1`, `ExtractionDiscoveryV1`, `ExtractionNavigationEntryV1`, `ExtractionSectionV1`, `ExtractionGlossaryEntryV1`, `ExtractionIndexEntryV1`, `ExtractionNavigationV1`, `ExtractionOccurrenceV1`, `ExtractionRelatedConceptV1`, `ExtractionExternalMappingV1`, `ExtractionIdentifierSenseV1`, `ExtractionConflictV1`, `ExtractionTerminologyV1` | Obsolete extraction response field models; repository search found no consumers outside their own removed model family. Canonical profile field models remain. |
| `MatchedSourcePartitionPlanV2`, `plan_matched_source_partitions` | Duplicate planner representation and algorithm consolidated into `StructuralPartitionPlanV2` and `plan_source_partitions`. |
| `prompts/semantic-profile-extraction-v1.md`, `prompts/semantic-profile-document-aggregation-v1.md` | Prompts for the removed response contracts. |
| `schemas/semantic-source-extraction-response-v1.json`, `schemas/semantic-source-document-discovery-response-v1.json` | Generated schemas for the removed contracts. |
| Tests and fixtures constructing retired responses or matched planner outputs | Removed or migrated to canonical contracts; final-profile and shared partition behavior remain covered. |

The schema exporter now emits the canonical discovery profile and deterministic
seed schemas plus active SP02 task schemas. `schemas/README.md` describes the
current set. Historical Markdown may still name retired runners, prompts or
planner contracts because those documents record prior experiments and were
preserved without rewriting.

## Canonical components retained

- `SemanticDiscoveryProfileV1`, `DeterministicDiscoverySeedV1`, deterministic
  extraction, profile identity and final-profile/seed source-binding validation
  remain the authoritative SP01 records and validation path.
- `semantic_profile_tasks.py` retains versioned SP02 task contracts, prompts,
  source-context binding, structural row handling, literal occurrence
  resolution, navigation resolution and bounded discovery aggregation.
- `plan_source_partitions` handles both single-arm and matched multi-arm
  preparation. `plan_navigation_batches` remains the canonical multi-arm
  navigation packer; it was already shared and was not duplicated.
- `StageTokenBudgetV2` accounts for effective context, output reservation and
  safety margin. Exact rendered-input measurements, including model/schema
  framing, are compared against its usable input allowance.
- The operational semantic catalog, catalog-aware recovery path, opt-in
  ingestion enrichment and shared provider infrastructure remain active.
  Recovery is not activated by this cleanup.

## Consumers, persistence and compatibility

Repository-wide source/test/script/configuration searches found no remaining
consumer of the removed runners/helpers, response models, source-binding
validator or duplicate planner. Current code mentions of the retired schema IDs
are negative tests verifying the schemas are no longer exported or present.
Historical Markdown references are retained as evidence.

Persisted-artifact compatibility is preserved at the actual persisted-profile
boundary: semantic catalog readers and existing profile tests continue to
support historical profile identities. The removed extraction/aggregation
responses were task outputs, not registered persisted profiles, and had no read
path to preserve. The final SP01 profile and deterministic-seed schema
identities are unchanged. No persisted data, scientific record, source bundle,
index, workspace or frozen experiment was rewritten.

The completed executable experiments remain reproducible from Git history:

| Historical executable | Last commit containing implementation |
| --- | --- |
| Enriched-passage experiment runner and helper | `4ae05e3ed4e5507904f68efe11d4a1f9d465cac0` |
| Semantic-section candidate-acquisition runner and helper | `1eddd8ba875b9a4cdc4ac80096f2a111d3be05db` |

The superseded SP01 response models and prompts were introduced in
`f8c8d1ac11ddc3498e9533b673c9114b36709af9`; their last repository revision
before removal is the cleanup starting revision above. Git history is the sole
code-level recovery mechanism; no dormant compatibility implementation remains.

## Follow-up integration milestone

The current operational semantic-enrichment flow remains because the
discovery-first replacement has not passed G1 source-based qualification. A
future integration milestone is registered as deferred Beads item
`seneca-4ip.4`: after replacement qualification and integration review, retire
the legacy opt-in workflow and settings. Until then retain the current path and
supported persisted-artifact readers. This cleanup does not start that
milestone or authorize G1, production activation, or existing-workspace
migration.

## Change size

Counts are against the starting revision. Generated JSON schema files are
separate from executable source counts.

| Area | Added | Removed | Net |
| --- | ---: | ---: | ---: |
| Canonical Python source modules | 41 | 424 | -383 |
| Completed experimental Python runners/helpers | 0 | 5,600 | -5,600 |
| Tests | 56 | 734 | -678 |
| Generated JSON schemas | 0 | 1,437 | -1,437 |
| Superseded prompts | 0 | 78 | -78 |

Roadmap, backlog and schema documentation changes are tracked separately from
source code. No runtime dependency or lockfile change was made.

## Qualification

Focused deterministic SP01/SP02 and active catalog/recovery tests passed:

`135 passed, 1 warning` across the semantic-profile task contracts, canonical
discovery, semantic enrichment, catalog profile and bounded recovery API suites.

The complete available backend suite was executed once on the final cleaned
source: `81 failed, 2,458 passed, 7 skipped, 5 warnings` in 293.47 seconds.
This is not an absolute pass and is not a baseline comparison. Failures are
outside the changed source/test paths and are grouped as follows:

| Test group | Failed | Established cause / disposition |
| --- | ---: | --- |
| Docling PDF integration | 2 | Required local Docling model assets are absent; local model resolution failed. |
| Workspace turn ownership | 4 | Separate existing test group; cause not re-investigated in this cleanup. |
| Dense CPU feasibility and execution rework | 20 | GGUF/ONNX/OpenVINO feasibility and D2 rework suites; causes not re-investigated here. |
| Performance 14 authoritative runner and Level C | 32 | Existing qualification suites; causes not re-investigated here. |
| Performance 14C | 6 | Existing qualification suite; causes not re-investigated here. |
| Slice 16E engineering evidence | 8 | Existing evidence integrity suite; causes not re-investigated here. |
| Slice 18D indicator catalog | 9 | Existing indicator catalog suite; causes not re-investigated here. |

These group counts sum to 81. No baseline comparison was run, so these failures
are not labeled inherited or regressions. Seven tests were skipped by existing
conditions; this run did not emit per-test skip reasons. Other failure groups
are reported without attributing causes not established by this run.

Schema export, Ruff check and format on changed Python files, and
`git diff --check` passed. No model generation, source transmission, retrieval
experiment, index build, workspace mutation or Gold Lab operation was
performed.

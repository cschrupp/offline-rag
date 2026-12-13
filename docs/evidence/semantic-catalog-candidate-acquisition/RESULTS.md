# SSC semantic catalog candidate-acquisition experiment

**Result:** bounded MReX development regression; negative for the frozen
top-10 section nomination policy. No retrieval configuration is promoted.

## Identity and scope

- Starting revision: `4ae05e3ed4e5507904f68efe11d4a1f9d465cac0`
- Experiment: `ssc-semantic-section-catalog-556bf055ba1896c2c3dd1bded080a25a84073dc4027624a1214f7ad4a9d46d2d`
- Workspace revision 10: `ws_464d92440ba343bf9372216e508e81b4`
- Snapshot: `snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8`
- Selected sources: 20; selected-document identity digest:
  `8a56944b495b0546aab01a656f93882d1a663c09cdc8b6a8e870a28db7c2f7f8`
- Passage indexes: `denseindex_e636b40ba9d259827fe459899aafe19883dc7cc1e105288c003eafa18b489f17` and
  `lexical_eb183b87e6d02ca29f1c693eebed56734477c162f2312d5458fb446a4530ad13`.
- Existing passage vectors were read from the previously sealed E0 clone. The
  experiment verified all 6,799 child IDs, payload bindings and cached vectors
  against revision 10. The original indexes and source artifacts were not
  modified.

## Implementation

The experiment adds immutable section records from deterministic headings and
existing source-block-bound semantic descriptions. Record identities bind the
workspace revision, snapshot, source version, parsed artifact, profile, section,
pages, source blocks and eligible original children. Equivalent rendered values
are deduplicated while retaining every eligible child mapping. Catalog lexical
statistics are independent of passage BM25 statistics.

Coverage is 3,173 provenance-bound heading/section bindings, represented by
3,143 deduplicated searchable records. These include 2,952 heading-only
bindings and 221 partial-profile descriptions; the descriptions are schema
valid and source-block-bound but have not been human reviewed. The records map
to 6,784 distinct original children; 12 section bindings remain searchable but
have no eligible child. Coverage is asymmetric: 19 structural-only profiles
and one partial semantic profile.

Frozen nomination contract:

- Search the top 10 fused section records.
- Rank eligible children within each section by original passage-vector cosine;
  break ties by chunk ID.
- Nominate at most two children per section and at most six new unique children
  overall.
- Preserve the first 24 direct candidates, then insert new catalog nominees;
  retain direct order and backfill unused capacity from the remaining direct
  ranking.
- Keep all provenance paths for overlap without charging another slot.
- Rerank at most 30 original passages with the canonical BGE reranker and
  original user question; pass only original evidence into the unchanged
  assembler.

The nomination policy was frozen before target identity was inspected by the
allocator. The target was used only in post-execution measurement.

## Candidate retrieval result

The original question was “magnetic resonance noise in saline fluid.” The saved
catalog-aware rewrite was used as a fixed retrieval input (SHA-256
`b5d2b1f5ab9f01112ce7edab71f8a7b8a193864f979f25dee2c8374fd6172bfa`); its
literal text remains in the private local observations. No rewrite or
answer-generation call was made.

Passage target exact ranks and scores:

| Retrieval input | Query contract | Dense rank / cosine | Lexical rank / BM25 | Direct top-30 RRF |
|---|---|---:|---:|---|
| Original | raw-query-v1 | 719 / 0.423202 | 141 / 6.056735 | absent |
| Original | model-query-prompt-v1 | 74 / 0.422577 | 141 / 6.056735 | absent |
| Saved rewrite | raw-query-v1 | 156 / 0.491862 | 85 / 19.837906 | absent |
| Saved rewrite | model-query-prompt-v1 | 109 / 0.488186 | 85 / 19.837906 | absent |

The target has two provenance-bound catalog records: a heading-only record
(`semsection_b8d1deb2…`) and the described section record
(`semsection_fefe1942…`). Exact catalog ranks (dense and lexical scores are
cosine and BM25 respectively; RRF ranks beyond 30 were not collected):

| Retrieval input | Query contract | Heading dense rank / cosine | Heading lexical rank / BM25 | Heading RRF admission | Description dense rank / cosine | Description lexical rank / BM25 | Description RRF admission |
|---|---|---:|---:|---:|---:|---:|---:|
| Original | raw-query-v1 | 151 / 0.540092 | 28 / 5.550413 | not in fused top 30 | 835 / 0.465823 | 24 / 5.597160 | not in fused top 30 |
| Original | model-query-prompt-v1 | 145 / 0.369163 | 28 / 5.550413 | not in fused top 30 | 29 / 0.446785 | 24 / 5.597160 | rank 18 |
| Saved rewrite | raw-query-v1 | 1,022 / 0.411876 | 258 / 5.550413 | not in RRF branch union | 274 / 0.515332 | 24 / 11.988799 | not in fused top 30 |
| Saved rewrite | model-query-prompt-v1 | 1,201 / 0.332025 | 258 / 5.550413 | not in RRF branch union | 57 / 0.508152 | 24 / 11.988799 | not in fused top 30 |

“Not in fused top 30” means no exact fused rank was retained beyond the
configured cutoff. “Not in RRF branch union” means the record was absent from
both dense and lexical top-30 branches, so RRF had no candidate for it.

Only the described target section for the original question under
model-query-prompt-v1 reached the catalog RRF top 30, at rank 18. Because the
fixed nomination policy searches only the top 10 sections, it was not
considered for child nomination. The target never entered the final reranker
pool in any arm or query. It therefore had no BGE rank and did not enter any of
the eight assembled evidence sets. Each assembly retained five original
evidence units; the target passage on pages 64–65 was absent.

For each C2/C3 row the catalog contributed six other unique candidates,
displacing direct ranks 25–30. C0/C1 preserved the direct pool. This experiment
did not establish that the displaced candidates were irrelevant, nor did it
measure answer quality.

All eight assemblies retained five original evidence units. Their ordered
source/page spans were:

| Arm and retrieval input | Assembled original source pages, in order |
|---|---|
| C0 original | Wireline Log Quality Control Reference Manual 104; Well Logging for Earth Scientists 484–487, 466–469, 426–427; Principles and Applications of Well Logging 174 |
| C1 original | Well Logging for Earth Scientists 445–446; Wireline Log Quality Control Reference Manual 104; Well Logging for Earth Scientists 484–487, 466–469, 426–427 |
| C2 original | Same page spans as C0 original |
| C3 original | Same page spans as C1 original |
| C0 saved rewrite | Well Logging for Earth Scientists 445–446; Wireline Log Quality Control Reference Manual 104; Well Logging for Earth Scientists 484–487, 466–469, 426–427 |
| C1 saved rewrite | Same page spans as C0 saved rewrite |
| C2 saved rewrite | Well Logging for Earth Scientists 445–446; Wireline Log Quality Control Reference Manual 104; Well Logging for Earth Scientists 484–487, 426–427; ECLI-MREX-20-00-001 7–8 |
| C3 saved rewrite | Same page spans as C2 saved rewrite |

The MReX pages 7–8 in the final two rows are different from target pages
64–65. Exact evidence-unit and anchor IDs, ordering, candidate lists and BGE
scores are preserved in the private observation JSON.

## Offline rewrite-prompt packing

Both comparisons used verified Qwen4 chat/token accounting, an effective
65,536-token context and the 16,384-token operational input ceiling. All 20
selected sources remained represented in the compact source inventory.

| Packer | Prompt tokens | Details admitted | Target metadata outcome |
|---|---:|---:|---|
| Existing catalog packer | 15,430 | 80 metadata values of 37,159 candidates | Candidate rank 221; 528 value tokens; omitted at the packer's sequential admission cutoff |
| Ranked section records | 1,197 | Top 10 fused section records | Target description record rank 18; outside frozen top-10 selector; 287 value tokens; omitted by rank |

The 287-token count is the exact Qwen4 count for canonical compact JSON of the
target section headings and description only; it excludes enclosing source
inventory and chat framing. This accounting was corrected after execution
because the initial observation left the off-window target-value cost null. The
selection and retrieval outputs were not changed. Neither prompt was submitted
to a model, so this measures metadata selection, not model utilization.

## Cost and runtime

- Semantic records: 3,143; dense index: 32,494,146 bytes; lexical index:
  4,397,198 bytes; vector matrix: 12,873,856 bytes.
- Dense index materialization: 15.094 seconds; lexical build: 84 ms. The
  original section-embedding elapsed time is unavailable because the first
  process was interrupted before saving that measurement; vectors were
  subsequently reused and reverified, not recomputed.
- Query embedding model: `Qwen/Qwen3-Embedding-0.6B`, revision
  `97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3`, 1,024 dimensions. Query encoding
  took 148–242 ms each. Embedding and BGE ran on CPU.
- Paired passage/catalog retrieval and ranking: 1.508 seconds total. Candidate
  mapping for the catalog arms took 1.98–4.33 ms per row.
- Existing catalog packer execution took 7.684 seconds. A separate elapsed-time
  measurement for ranked-record packing was not retained.
- Eight distinct ordered BGE pools were scored. The cold baseline call took
  18.664 seconds; the same-pool warm diagnostic repeat took 20.765 seconds and
  produced identical scores. Remaining pool calls took 20.852–34.743 seconds;
  total scored-pool time was 238.454 seconds. One matrix row reused scores for
  an identical ordered pool.
- No generative model or query-rewriting provider was invoked.

## Limitations and disposition

This is one target-known development regression with asymmetric semantic
coverage. It is not independent retrieval qualification. Section discovery
showed a useful rank-18 signal for one query representation, but the frozen
top-10 policy excluded it and candidate acquisition did not recover the target.
Accordingly, no Gold Lab study proposal is prepared from this negative result.
The MReX finding remains a development regression, not evidence to tune or
promote retrieval. A broader, independently reviewed study is needed before
any change to the nomination contract is considered.

Private raw observations and prompt/metadata payloads are retained locally at
`~/.local/share/seneca/diagnostics/ssc-semantic-section-catalog-20261213T071019Z/`.
Key local artifact identities:

- Semantic catalog: `semcat_d23bf1b75a2e17ac482bfa756c5e1dfd717668339da04b78ac4f2cfdaeb20119`.
- Dense section collection: `sscsec_b07ccaae25068efde106d466` (identity SHA-256
  `b07ccaae25068efde106d46698938a91df521c747bf32dd496a808f2e458dc16`).
- Lexical section index: `ssc_sections_8028ddce80379874d8c964a8749e6a7158dee30c`
  (identity SHA-256
  `8028ddce80379874d8c964a8749e6a7158dee30cdf9332a0ab890f51ce6558ee`).
- Corrected observations SHA-256:
  `202caba1724b06a140d51a8dfa35f5a6482f5518cd93e0c3287034529171021b`.
- Corrected prompt comparison SHA-256:
  `3a37c2f3d4b9d5132616b1acb6a6f4a05bc71ab6614ad6fafca759fe9c66a010`.
- Semantic records SHA-256:
  `013527802208bd7a548d663566159031ff6dd6180e3517328878d2220e78c4c6`.
- Section vector matrix SHA-256:
  `d1160931d7c9c2727c983edd12fa0b6bd1718dc70263f117adf549fe69c9b3b0`.

These proprietary derived values and full per-candidate observations are not
committed.

An initial preflight process was stopped when it was found to have opened the
active local passage store for read-only validation/search. No writes were
issued to that store. The final completed matrix used only the identity-checked
read-only E0 clone and isolated experimental catalog indexes; no application
storage, original passage index, workspace, Knowledge Memory or frozen study
was modified.

## Deterministic validation

- `pytest tests/unit/test_ssc_semantic_section_catalog.py`: 12 passed.
- Ruff on the three changed Python files: passed; format check: passed.
- `py_compile` on the changed Python files and experiment script: passed.
- `git diff --check`: passed.
- Repository-wide Ruff check still reports 178 existing findings in unrelated
  paths; they were not changed as part of this slice.

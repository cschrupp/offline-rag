# Gold Lab scientific workflow qualification

Starting revision `689c1043`. The accepted native fixture procedure remains in the workstation audit directory under `increment-1-native-fixture`. The new native and historical fixtures use that procedure with the exact equivalence receipt and new Results view. Each uses a disposable data root and the real application API, SPA, ledger, and scientific seal services. The query engine was stubbed for the native context adapter check. No model or retrieval was run for the fixtures.

| Decision | Observed result | Qualification boundary |
| --- | --- | --- |
| D01 | Workspace and workspace-less historical packages use the same campaign publication path. Tests reject altered index backing manifests before publication and reject changed custody on consumption. Confined reads verify original historical records, source chunks and dependent manifests. | Native execution wiring currently fills hybrid-rerank/context arms programmatically from prepared product handles. The live native runner and additional native methods are outside the demonstrated scope. |
| D02 | Trusted, digest-addressed equivalence receipts bind exact scope, information need and query identities. Canonical ledger grades project across applicable queries independently of retrieved occurrences. | No reused or synthetic adjudication in the frozen campaign. |
| D03 | The frozen question is displayed unchanged in Question Check. Both fixtures use newly recorded disposable decisions. | Roster approval did not supply Question Check decisions for the 43 real review groups. |
| D04 | Canonical Chromium ran `goldpres_evidence_sweep_spatial_grid_5_v1` calibration against a registered synthetic dataset. Two keyboard-submitted grades matched, including grade zero. Registration-time authority remained hidden until commit. No HTTP mutations occurred. | This is local calibration evidence. Production submission and resumption for this presentation await Human ALLOW_PRODUCTION. |
| D05 | Partial seals withhold Results. Completed seals survive reload and validate the registered positive dataset on read. Missing and modified dataset bytes fail closed. A completed all-zero fixture has a valid seal without a positive dataset. | The frozen campaign remains held and unsealed. |
| D06 | A directed experiment comparison is bound to the selected seal and two distinct recorded arms. Results have a deterministic content identity. The UI can record a separate Human recommendation with rationale and rollback implications. | A recommendation has no application path to runtime configuration. |
| D07 | Canonical common-depth metrics, paired successful and failure-adjusted summaries, family weights, linked-cluster sensitivity, per-query completion, and cost provenance are exposed. Unsupported cases remain separate. | Historical costs lack a comparable recorded or derived basis for some arm pairs. No cold-start or unobserved cost is estimated. |
| D08 | Results show frozen requirements and explicit uncertainty where evidence cannot be credited. | The requirement-level exact-span verification path is still incomplete. A packing hash, child grade or anchor identity alone never earns credit. |

## Browser and campaign records

The browser fixtures accepted the question, committed grade zero, registered a partial seal, restarted the server, resumed the pending task, committed a positive grade and registered the completed seal. The observed paired nDCG@1 difference was +0.5 in both fixtures. The second query did not retrieve the positive in either arm, so this also checks a denominator independent of each arm's retrieval.

- Native result identity `goldresult_9d42b6464371a25b26529b5162a97952b3e181980b4aefee10b0f4ed39abcc49`.
- Historical result identity `goldresult_551263a4d893a6e320e647bb048b3d17c5df01ba489472a33666813581a6a886`.
- Sweep calibration artifact SHA-256 `3306d2cd11d86c830ef45fe705bfa22b1b172b739fed2f0d3405b767a126ea24`.
- Frozen manifest SHA-256 `9ae0b870788ba6689b970d23ea52ace6ff6dd74e7ca16b1ca4520ac5b8a661f4`.
- Isolated historical campaign `goldcamp_feacc5bd0d28a35e6c35aafe807ab875`.
- Admitted package SHA-256 `feacc5bd0d28a35e6c35aafe807ab875d52f76870651dca47514e6508ade2b48`.
- Admission receipt SHA-256 `42f8b278314a973543ac1c07c4d05d23659028cddf33100df64fd298b1e536c6`.

The admission reconciled 36 families, 70 exact queries, 350 saved A–E rankings, 43 review groups and 1,995 pending absolute tasks. It retained the original byte hashes and checked candidate membership against the frozen group definitions. The ledger contains zero records. The original frozen files, rankings and review workload remain intact. No frozen retrieval was repeated and no frozen effectiveness results were produced or exposed.

Local browser procedures, screenshots, and raw admission and calibration receipts are under `~/.local/share/seneca/qualifications/query-planning/gold-lab-audit-20261203/`. The three updated browser directories are `increment-1-native-verification/`, `increment-1-historical-verification/`, and `increment-1-sweep-calibration/`. The frozen import script is `admit-frozen-study.py`. Its admission uses an isolated Gold Lab store and the existing immutable corpus and indexes.

Focused validation ran 106 backend tests and 24 frontend tests. TypeScript checking, the Vite production build, Ruff lint/format of changed Python paths and `git diff --check` passed.

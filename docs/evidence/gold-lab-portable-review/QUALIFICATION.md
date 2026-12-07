# Gold Lab H02–H04 qualification

The follow-on starts at `d57245067391f613e1c5486c0e38d77264fdf9b6`. The independently integrable Review Run candidate is `0328bd3538b2b295282769190b47ceb59dad1242`. A merge-tree preflight against canonical `616fbb6008a58e00ac4514d665f8d2ffdb643482` produced `f31fb8f176ed5c6c91fc0cb21876523d9a537ce7` without conflicts.

## Observed browser qualification

Chromium exercised a disposable historical study, the scientist instance and two independently stored reviewer instances. The test processes ran in a Linux network namespace with only `lo` and an empty route table. Review-only startup had no models, original indexes or generation provider. Every assignment and response exchange used browser downloads and file inputs. All judgments were deterministic fixture grades.

| Check | Observation |
| --- | --- |
| Assignment custody | Two overlapping runs exported independently. Browser import opened the originating run identity. Assigned excerpts retained source context with candidate order based on identity. |
| Resumption | Alice restarted the reviewer instance after one Question Check decision. The same assignment resumed with one completed question. |
| Canonical Games | Both reviewers completed frozen Question Check and Rapid Fire. Alice corrected a grade. Both returned evidence grades of zero. |
| Return and registration | The scientist attested, imported both files, completed each run, and sealed both. The ledgers contained seven and six events. |
| Scientific selection | After a scientist restart the browser reopened both seals. Two overlapping passages were jointly judged. Exact agreement and linear weighted Cohen's kappa were both 1.000. Calibration against the explicitly approved Alice seal gave the same agreement. |
| Consensus and Results | The browser registered consensus and evaluated B minus A. The independently expected means were A = 1.000 and B = 0.000 for nDCG@1 over both eligible paired cases. The unsupported control remained outside those relevance aggregates. |
| Workspace coexistence | The same scientist process rendered ten representative workspace catalog records from a read-only metadata copy. Richs docs displayed revision 20, all 21 source labels, its Knowledge control, and Training Mode. The workspace backing stores and the owner process were left alone. This qualifies catalog and UI coexistence. |

The experiment package digest is `e6759dbab1c3ee199274e65fda71ea7e97ae928da62b0c2723c12430bd7257cd`. The [browser receipt](browser-receipt.json) records the run, package, seal, analysis and result identities. Its SHA-256 is `453942bf1cbbe3ade3ef5952a4d056b9c364eaf3fcb58cb5e286307220ebfeb9`. The [reviewer](offline-rapid-fire.png), [scientist import](imported-response.png) and [study Results](study-results.png) screenshots are from the same run.

## Custody and compatibility checks

- The portable response adapter validates canonical task IDs, request fingerprints, query fingerprints and ledger supersession using the existing fold. The API regression exercises repeated acceptance, an explicit zero, a correction, rejection and later acceptance. The old grade returns to the effective state when the same question is accepted again.
- The API regression exercises duplicate assignment and response imports, assignment substitution, a path-shaped run ID, required scientist attestation, a wrong reviewer or assignment, an unfinished completion claim, an unassigned case and divergent history. Injected response-publication failure preserves the last committed prefix.
- A Review Run with an issued assignment receives grades through its import path. The returned prefix, completion declaration and scientist attestation are published in one receipt. Existing local ledgers and canonical comparison primitives remain the execution and evaluation authority.
- Both Find the Evidence records were independently checked after the browser run. Each retained 36 families, 70 exact queries, 350 arm records, 43 groups and 1,995 pending judgments with an empty ledger. The held experiment digest is `feacc5bd0d28a35e6c35aafe807ab875d52f76870651dca47514e6508ade2b48`. The review-enabled experiment digest is `1331cf3c8e81786871fba9ce0e43d405f48fb6c7d81930e5036e872bd912416c`.
- The focused application suite passed 55 tests and the full frontend suite passed 504 tests. The broad application suite recorded 853 passed, one skipped and [25 failed](parent-reproducible-app-failures.txt). All 25 failed on the accepted Review Run parent when rerun by exact test ID. Ruff lint and format, Python compilation, the UI production build and `git diff --check` passed.

The [walkthrough](WALKTHROUGH.md) covers local use. This candidate qualifies manually exchanged files and experiment Results driven by the selected seal and comparison direction. Runtime retrieval against the representative catalog, external reviewer access and integration remain separate.

## H02–H04 and UX01–UX07 evidence map

The exact-candidate Chromium receipt and selected screenshots from the scientist/reviewer browser run are retained in [`ux-final/`](ux-final/). The receipt was captured on 2026-12-06 after build `c99cf1ff7dbd43ea2be3b2d3e0a13a57480a4d45`; its SHA-256 is `a1ec9557826a3bd4403c7768302ba9a2180b04c5abacdb48bc4e6b3cf813ede7`.

| Requirement | Qualified behavior | Evidence |
| --- | --- | --- |
| H02 portable collaboration | Independent assignment export/import, review without inference/index/network, response export/import, restart/resumption, duplicate and conflicting-history checks, custody and atomic publication. | Browser receipt, assignment/response digests and network namespace in `browser-receipt.json`; API regressions in `tests/unit/app/test_gold_lab_portable_review.py` and `tests/unit/app/test_slice16f_d_gold_lab_api.py`. |
| H03 completion | Run overview shows remaining Games; completion and response export are explicit; the scientist imports, completes and seals the review before evaluation. | `ux-final/reviewer-import.png`, `ux-final/question-check.png`, `ux-final/evidence-judgment.png`; Human walkthrough closure below. |
| H04 Results | Selected seals drive agreement, calibration, consensus and paired experiment Results. | `ux-final/agreement.png`, `ux-final/results.png`; identities and expected fixture metrics in the browser receipt. |
| UX01 | Gold Lab landing page provides scientist study, reviewer assignment, assignment import, response import and Quick Play entry points. | Browser route assertions in the retained UX receipt; route and landing implementation in `ui/src/pages/GoldLabHomePage.tsx`. |
| UX02 | Study run list exposes state-appropriate export, download, local review, resume, response import, evaluate, inspect, archive and delete actions. | `ux-final/study-runs.png`; implementation in `ui/src/features/goldLab/shell/GoldReviewRuns.tsx`. |
| UX03 | Run creation offers create-and-export or create-and-review-local shortcuts on the same run model. | Study run screen and API/UI regressions; same component as UX02. |
| UX04 | Run state, progress and next action are visible; local judgments explain why independent assignment export is unavailable. | Study run screenshot, browser receipt, and eligibility tests in `tests/unit/app/test_gold_lab_portable_review.py`. |
| UX05 | Imported reviewer assignment guides Question Check and evidence review, supports resume and response return, and omits scientist scientific-management controls. | Reviewer screenshots and offline review-only receipt; `ui/src/features/goldLab/shell/GoldAssignmentReview.tsx`. |
| UX06 | Completion leads to seal registration and Results tied to the selected seal; deletion eligibility follows durable references. | Results screenshot, receipt, and seal/custody regressions in both Gold Lab API test files above. |
| UX07 | Qualification UI displays build and role; the installed Linux workstation launcher starts the isolated review-only service and opens the browser. | Candidate header observed in Human screenshots; launcher is `scripts/workstation/seneca` (`offline-review`) and installation is `scripts/workstation/install.sh`. |

The final browser run was a disposable two-reviewer fixture. The Human separately completed the portable `test4` walkthrough, including import assistance described below. These are distinct observations and are not presented as a single experiment.

**Distribution limitation:** the review-only runtime itself starts without inference models, indexes or network access. `seneca offline-review` is qualified for a matching installed workstation release. The current workstation installer still asks for an already-installed Ollama model when provisioning the application; a self-contained model-free expert installer/archive has not been built or qualified. For an expert handoff, provide the matching installed application/release and assignment file through the organization's approved offline transfer method; do not expose the service externally. External reviewer access remains outside this candidate.

## Human portable-review walkthrough closure

The Human completed the product walkthrough: assignment export, offline review, response export, scientist-side import, review completion and scientific evaluation. Response import required assistance because the assignment belonged to `test4` on the originating scientist instance at `127.0.0.1:48671`, while the first import attempt was made on a separate scientist instance at `127.0.0.1:48673`. The latter correctly rejected the response because it did not own the originating campaign. The response was then validated against the issued assignment and imported into the originating `test4` run; the Human confirmed completion of the remaining review and evaluation workflow.

This is a usability limitation in helping a scientist find the assignment's originating instance, not a custody defect. Assignment-origin validation remains strict. The Human walkthrough is complete with this assistance qualification; it does not authorize integration or deployment.

## Final verification and preservation audit

**Workspace coexistence limitation:** the ten-workspace observation above used a read-only copy of workspace catalog metadata. It did not open existing corpus/index backing stores or operate against the actual user data root, because another process owned that storage. This establishes that the catalog UI renders the representative entries without altering them, but does not qualify end-to-end runtime coexistence with the real workspace stores. That remains explicitly unverified.

On 2026-12-07, both frozen Find the Evidence experiment files were rehashed in the qualification data root. The held experiment remains `feacc5bd0d28a35e6c35aafe807ab875d52f76870651dca47514e6508ade2b48`; the review-enabled experiment remains `1331cf3c8e81786871fba9ce0e43d405f48fb6c7d81930e5036e872bd912416c`. Each remains 36 families, 70 exact queries, five arms, 350 saved rankings, 43 review groups and zero ledger records. The held campaign is still held. No retrieval observations or expert judgments were added.

The final code candidate's frontend suite passed 504/504 tests, and the production UI build passed. The app suite reported 853 passed, one skipped and 25 failed; the failing test IDs are exactly the parent-reproducible list in `parent-reproducible-app-failures.txt`, with no new failure relative to that recorded baseline. The portable-review and relevant Gold Lab API suites passed 16/16. Targeted Ruff lint and format checks passed for all changed Python files, and Python compilation passed. UI lint reported one Fast Refresh warning in `GoldResponseImport.tsx` and no errors. A whole-repository Ruff check still reports 179 findings outside the changed Python files; those unrelated findings were not modified. `git diff --check` passed.

The final candidate includes a documentation/evidence-only closeout after the tested code commit; it does not alter application code.

## Canonical integration

Human authorized PR #24 to integrate the accepted Review Run and portable
collaboration candidate. PR #24 merged at canonical main commit
`6157936d3c2c551801709204cc9855a27540d095`, from base
`616fbb6008a58e00ac4514d665f8d2ffdb643482` and accepted head
`e83ef9546d018d599a29c66822f68b4152dae776`. The merge preserves candidate
ancestry, including Review Run ancestor
`0328bd3538b2b295282769190b47ceb59dad1242`; the integrated tree matches the
accepted candidate tree.

Both PR hosted required checks passed: Backend deterministic regressions and
Frontend deterministic checks (lint, typecheck, tests and build). The exact
post-merge main CI run is
[47757976378](https://github.com/cschrupp/offline-rag/actions/runs/47757976378).
Both post-merge jobs passed: frontend deterministic checks completed at
05:42:31Z, and backend deterministic regressions completed at 05:45:09Z.

The pre-integration regression assessment remains baseline-relative: the
focused portable/Gold Lab API suite passed 16 tests; the broader app suite had
853 passes, one skip and 25 failures, matching the recorded parent failures in
`parent-reproducible-app-failures.txt`. The frontend suite passed 504/504 and
the production build passed. This is not an absolute full-suite pass. Targeted
Ruff and formatting checks for changed Python files and Python compilation
passed. Whole-repository Ruff still reports 179 findings outside changed
Python files.

Preservation was rechecked after integration. Held experiment digest:
`feacc5bd0d28a35e6c35aafe807ab875d52f76870651dca47514e6508ade2b48`;
review-enabled experiment digest:
`1331cf3c8e81786871fba9ce0e43d405f48fb6c7d81930e5036e872bd912416c`.
Each retains 36 families, 70 exact queries, five arms, 350 saved rankings,
43 review groups, 1,995 pending judgments and zero ledger records. The held
status is unchanged.

The Human walkthrough is accepted with the recorded wrong-instance import
assistance. Assignment-origin validation was not weakened. Runtime coexistence
with the actual workspace corpus and index backing stores remains unverified:
the prior check used read-only workspace catalog metadata because the real data
root had another active storage owner. The model-free clean-computer Offline
Review package is registered as `seneca-7yk` and remains a separate packaging
task, not authorized for implementation. Real expert assignments, production
activation, external service exposure, retrieval reruns and runtime policy
changes remain outside this integration authorization.

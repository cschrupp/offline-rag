# Guided Scientific Workflow qualification

**Authority:** seneca-mal, SOL acceptance of GSW01–GSW07 with IR-GSW-01–07 and subsequent Human implementation authorization.

**Baseline:** `68a381175c74c93dc261ff3d52d1100a45d54777` (bibliography PR #26). See the [annotated references](../../REFERENCES.md) for the published research, documented interaction patterns, and proposed adaptations. The results below describe Seneca qualification separately.

| Requirement | Implementation and qualification |
| --- | --- |
| GSW01 / IR-GSW-01–02 (UX-01, UX-02, UX-04, HCI-06–07) | Study Overview exposes the frozen population and links to creation, resumption, response import, evaluation, and Results as appropriate. The FTE descriptive companion is versioned and keyed by the precise experiment digest. Generic studies disclose an unavailable approved objective. |
| GSW02 / IR-GSW-07 (UX-06–07, HCI-04–05, HCI-12–13) | Home, study list, study tabs, offline assignments, response import, offline overview, and Evidence Sweep use the existing guide and preferences. Study guide state is derived from the same review data as the controls. Core actions and restrictions remain in the primary view. |
| GSW03 / IR-GSW-03–04 (UX-01–04, HCI-01, HCI-08) | Effective task progress separates Question Check, judged evidence, ready evidence, blocked evidence, and exclusions. Scope and independent reviewer attribution are explained at the controls. Question Check correction is exercised through the application API, including exclusion and restoration of an explicit zero. |
| GSW04 / IR-GSW-05 (UX-05–07, SCI-01, SCI-04) | Independent offline exchange uses existing origin validation and a recovery message that retains the chosen file. The Chromium fixture checks a failed wrong-instance import followed by successful import into the origin. Assignment policy and reviewer blinding remain canonical. |
| GSW05 / IR-GSW-06 (UX-03, UX-08, SCI-02–06, IR-01–04) | Analysis presents the questions answered by individual evaluation, agreement, calibration, and consensus. Calibration offers explicitly approved references. Results retain the selected scientific input and existing directed comparisons, denominators, missing observations, and cost provenance. |
| GSW06 (UX-06–07, HCI-01, HCI-12–13) | Assigned work is split by activity. The offline overview distinguishes ending a session, completing the review, and returning a progress or completed response. Restart/resumption is exercised in Chromium. |
| GSW07 (HCI-09–13) | Use the automated fixture receipts and Human walkthrough separately. The Human should start at Gold Lab, create and reuse a reviewer identity, repeat and hand off reviews, recover a wrong-origin import, and interpret Results with the guide collapsed as well as expanded. Record discovery, action choice, feedback comprehension, errors, and assistance. |

## FTE descriptive authority

The Human-approved December 3 freeze records the campaign plan SHA-256 `f98ce7ed82d38b84c9858b62ac9b195b3b243aa0c91162975ff5e522c8c402c3`. The plan, its recorded digest, and all 70 query IDs, literal strings, hashes, and family memberships were checked against the admitted historical experiment. The shipped companion binds its objective and four directed contrasts to experiment SHA-256 `1331cf3c8e81786871fba9ce0e43d405f48fb6c7d81930e5036e872bd912416c`. The UI reads counts from the validated experiment, not the companion prose. The companion is scientist-facing and is not part of a portable assignment.

## Automated scope

- Disposable scientist and offline reviewer instances exercised the UI round trip with a loopback-only network namespace. Independent scope, Question Check, grade corrections, restart, response return, individual evaluation, agreement, explicit reference approval, calibration, consensus, and Results used existing services.
- A disposable FTE admission reused the exact experiment and read the immutable backing artifacts. It reported 7 source documents, 36 families, 70 queries, 5 arms, 350 saved rankings, 43 pending Question Check tasks, and 1,995 candidates awaiting Question Check. No FTE judgments were submitted. Chromium exercised the objective and planned contrasts, desktop guide collapse, and narrow-screen keyboard disclosure.
- Both original FTE campaigns were checked against the retained checksums. This candidate ran separately from the Human dress rehearsal.

Human usability acceptance is pending. The workload-scale browser check covers admission, display, and starting state, not completion of a 2,038-task human review.

## Scientific Analysis and Results corrective

The follow-up to the Human walkthrough separates analysis of human judgments from evaluation of retrieval. It applies the task guidance and interpretation principles in UX-03, UX-08 and SCI-02–06. Scientific Analysis explains the method, prerequisites and expected output for each objective before showing its input controls. Calibration uses the approval attached to the exact saved review and filters out the run under calibration. The name on the approval records attribution. Existing server validation still controls eligibility.

Results uses the approved FTE campaign plan to prefill B against A, C against B, D against C, and D against E. The UI checks that both arm IDs exist in the recorded experiment before offering a planned contrast. The selected relevance reference, comparison direction, and interpretation of metrics and denominators are visible during evaluation. Seal identities remain available in technical details. An existing completed review at the current ledger watermark avoids an unnecessary save.

A disposable Chromium run exercised the portable round trip, approval filtering, same-run exclusion, calibration, agreement, consensus and Results with known fixture grades. A separate disposable FTE admission exercised all four planned selections, executed E → D, and opened custom comparison controls. The latter used one synthetic review group with repeating grades 0/1/2 to test the interface. Its results are illustrative and have no standing as expert evidence. These checks qualify behavior and do not replace the Human walkthrough.

## GSW-R08 independent assignment review

The scientist assignment page shows an action beside the existing run conflict. On loopback, the action opens the workstation's registered Seneca Offline Review launcher. The desktop handler executes the fixed `offline-review` command without an assignment argument. The reviewer selects the original file in the independent workspace. The installed launcher reuses its dedicated data directory across sessions.

Disposable Chromium qualification exercised scientist export, origin conflict, visible recovery action and filename, independent assignment import, judgments, restart and resumption, response export, wrong-origin rejection, and response import into the originating run. The Human later completed the portable review workflow, with response import requiring assistance because the selected reviewer service did not own the originating assignment. Origin validation was preserved.

Closeout found that the scientist browser at port 8080 was serving the candidate frontend with an older backend (`8fdbcff3cf5e6aadfedb8b0be95df81a272e5e7a`). That backend did not provide the structured conflict reason required to display the in-page recovery action. The corrective workstation launcher now writes a desktop entry whose `Exec` command dispatches reliably through `xdg-open`; a regression invokes the real desktop-file handler with an isolated XDG profile and checks the exact fixed launcher arguments. Final live qualification must use the matching candidate backend and frontend. The frozen FTE retention checksums passed.

## Final closeout runtime check

The launcher dispatch correction is in commit `4f1f98b1a9ebaecb330766496d7ca5789c8cb619`. The final scientist and reviewer services were started from the same final source revision and frontend bundle; both bind only to loopback. The scientist uses the existing workstation data root; the reviewer uses its existing separate Offline Review data root. The installed `seneca-offline-review` URI handler was invoked through `xdg-open`; it started the review-only service, opened the reviewer page, and retained its existing imported run and 2,038 tasks.

Before and after the scientist restart, the workstation retained the same 10 workspace IDs, revisions, source counts and snapshots; the same scientific study; all three reviewer identities; and the open rehearsal run `goldcamp_08031822861b4dfeb60782bf06d2becf`. Its task state remained 3 Question Check decisions and 1 evidence judgment, with 40 questions and 1,994 candidates still pending. The rehearsal label explicitly excludes it from expert evidence. The reviewer instance retained `goldcamp_d2f037a8757246c6911ab78817880c36` and all 2,038 assigned tasks. No retrieval was run.

The eight frozen campaign metadata checksums passed. The frozen experiment packages still contain 36 families, 70 queries, five arms and 350 saved arm records each; their judgment ledgers remain empty. The review-enabled copy retains its explicit hold. No experiment bytes or judgments were changed.

On this successor, focused backend and workstation regressions passed (63 tests); the Guided Scientific Workflow frontend set passed (86 tests); frontend lint, typecheck and production build passed. The full frontend suite was attempted but did not complete cleanly: an unrelated, untouched Slice 16D-B3 conversation test failed with the test environment's `Not implemented: navigation to another Document` behavior and the runner did not exit. The installer package test also retains one brittle assertion expecting an older literal build command; `build_package.sh` is unchanged from the canonical baseline. The exact candidate still requires Human confirmation of the refreshed import-conflict screen; the previous generic message came from the mismatched 8fdbc backend.

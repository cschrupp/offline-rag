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

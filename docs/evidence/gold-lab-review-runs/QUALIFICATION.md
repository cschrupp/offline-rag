# Gold Lab Review Runs

Human authorized workstation-local checkpoints 1 and 2 under RR01–RR06.
The candidate starts from canonical main `616fbb6008a58e00ac4514d665f8d2ffdb643482`.
The existing Gold Lab campaign remains the execution and judgment custody unit.
The Review Run feature branch is independent of the running expert application.

## Scientist workflow

1. In Gold Lab, open **Advanced Gold Lab**, select the project, then open its
   **Scientific study**. Held studies retain their existing hold. A study
   preserves its original experiment package and blind candidate baseline.
2. In **Review runs**, enter a stable reviewer identity, display name and run
   label. Assign the full experiment or select complete review groups. For
   independent parallel review, create one run per reviewer. For a rehearsal or
   a repeated review, create another run with the same reviewer identity and
   a new label. A network retry reuses its creation receipt.
3. Open a run and use the existing Games. For a frozen study, Question Check
   considers the suitability of the wording. Evidence is available after
   acceptance, including where the study intentionally tests unsupported
   questions. The expert sees no retrieval arms, ranks or scores. Resume from
   the run page and complete its assigned work before closing.
4. Register an individual scientific seal in the completed run. Use **Compare
   recorded arms** in that run for individual evaluation. In the study,
   **Compare completed review runs** selects exact seals for agreement,
   calibration or consensus. Calibration requires explicit approval of the
   chosen reference from the local scientist. For disagreements, record the
   resolution in a separate completed adjudication run scoped to the disputed
   groups and select its seal. Consensus reuses unanimous grades and selects
   adjudicator judgments only where a decision is required.
5. Delete a disposable unreferenced run through the study. A referenced run
   can be archived after completion. Its scientific seal and Results remain
   accessible. These controls are for a trusted workstation-local operator.

## Deterministic qualification

| Contract | Expected and observed |
| --- | --- |
| RR01–RR02 | One admitted historical fixture study remained idempotent. Explicit creation produced fresh campaign identities, including a second run by Alice. Each run referenced the study bytes and retained its own scoped baseline and ledger. Replaying a deleted creation receipt returned conflict. |
| RR03 | A assigned left and overlap, B assigned overlap and right. Only overlap entered agreement. Two independently graded candidates yielded a grade matrix with one 0-to-1 disagreement and one 2-to-2 agreement, exactly 0.5 agreement. Individual Results retained two assigned queries. Consensus Results included three queries and counted the unsupported control separately. |
| RR04 | The disposable rehearsal was deleted. A competing delete could not remove a run while its seal was being published. A referenced run rejected deletion and could be archived. Its individual Results identity remained stable after archival. |
| RR05 | Closed runs produced exact individual seals. Agreement binds both seals, reviewer identities and ledger watermarks. Calibration rejected a missing reference approval and accepted the exact approved reference. |
| RR06 | The original grades remained independent after a run-local correction to explicit zero. A disagreement prevented consensus publication until an explicit sealed adjudication run resolved it. The consensus companion retained both contributing seals and the resolution provenance. |

The actual Chromium fixture discovered the study through Gold Lab, created
two overlapping runs and one rehearsal, opened frozen Question Check without
Edit, accepted a fixture question, and resumed after a server restart. It
populated the remaining disposable fixture grades through the canonical
application API, then registered individual and consensus seals and exercised
agreement, archive and delete in the browser. The browser used two matching
grades over the one shared group to test unanimous consensus. The API fixture
separately exercised disagreement and resolution. [Browser receipt](browser-result.json).
Screenshots and the loopback fixture driver are retained under
`~/.local/share/seneca/qualifications/gold-lab-review-runs/`.

## Scope

The run's reviewer identity is attribution supplied by the local operator.
The existing Gold Lab API uses the ready application runtime and provides no
reviewer-specific access grant. The new routes inherit that trust boundary.
Checkpoint 3 must qualify verified reviewer identity and run-specific grants
before external delivery. No service was exposed externally.

Existing Find the Evidence campaigns and frozen observations are outside the
test fixtures. No historical retrieval, real expert adjudication, model
migration, production integration or retrieval configuration change was used.

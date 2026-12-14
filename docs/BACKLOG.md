# Seneca engineering backlog and deferred registry

**Status:** LIVE PLANNING / NON-AUTHORIZING\
**Canonical reference:** `main` (see Git for current tip)\
**Updated:** 2026-12-07

This document is the live queue for work that remains after the Human-accepted
Slice 16 closeout and the post-L6 parser-stack corrective.

Backlog registration is **not** implementation authority. Every executable
tranche still requires its normal design / implementation / execution authority.
Historical accepted or sealed evidence is not rewritten merely because a later
backlog item exists.

## 1. Current disposition and active queue

### Tranche dispositions

```text
S16K-R01 — CLOSED / HUMAN ACCEPTED
S16K-R02 — CLOSED / 16K-C HUMAN ACCEPTED
S16K-R03 — CLOSED / NOT_REPRODUCED; historical root cause not established
16K-E    — CLOSED / HUMAN ACCEPTED
16K-F    — COMPLETE / HUMAN ACCEPTED — SCOPED BETA
BETA-GAME-01 — COMPLETE / HUMAN ACCEPTED / PROMOTED
BETA-GOLD-POOL-01 — COMPLETE / INDEPENDENTLY ACCEPTED / PROMOTED
BETA-GAME-02 — COMPLETE / HUMAN ACCEPTED / PROMOTED
BETA-GAME-02B — COMPLETE / HUMAN ACCEPTED / PROMOTED
BETA-CONV-01 — DESIGN COMPLETE / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED / PROMOTED
               IMPLEMENTATION IR-005 CODE-REVIEW ACCEPT / PRESERVED / UNPROMOTED
               LIVE ACCEPTANCE NOT SUCCESSFULLY COMPLETED
BETA-CONV-01A — ARCHIVED AFTER NEGATIVE DEVELOPMENT-ONLY FEASIBILITY PILOT
                NO HELD-OUT EVALUATION / ACTIVATION / PROMOTION
BETA-CONV-01B — CLOSED / NATURAL-LANGUAGE ROUTER NO-GO / ARCHIVED
BETA-CONV-01C — COMPLETE / HUMAN PRODUCT ACCEPTED / PROMOTED
                EXPLICIT ACTIONS / NO FREE-TEXT ROUTER
BETA-CONV-02 — DEFERRED / NOT AUTHORIZED
Slice 17 — COMPLETE / HUMAN ACCEPTED / PROMOTED
REL-01 — COMPLETE / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED / PROMOTED
         REL-01 delivered CPU image only; public CPU/CUDA container split and
         universal workstation distribution authorized under 18C; implementation
         and qualification complete / HUMAN ACCEPTED / PROMOTED at c296e21a
Slice 18A — COMPLETE / HUMAN ACCEPTED / PROMOTED at 8431c134
Slice 18B — REVISION 2 COMPLETE / HUMAN ACCEPTED / PROMOTED at f5eda171;
             REAL-HOST SYSTEMD-USER / WSL LIFECYCLE DEFERRED
Slice 18C — COMPLETE / HUMAN ACCEPTED / PROMOTED at c296e21a
Slice 18D — COMPLETE / HUMAN ACCEPTED / PROMOTED at 8591aacc
Slice 18D-R — IMPLEMENTATION COMPLETE / AUTOMATED QUALIFICATION PASS / INDEPENDENT AND HUMAN REVIEW PENDING
Slice 18E — Storage Location & Data Root Selection — PLANNED / NOT AUTHORIZED
Slice 18F — Canonical Documentation & Portfolio Narrative — PLANNED / NOT AUTHORIZED
Slice 18G — Public Release & Demo Assembly — PLANNED / NOT AUTHORIZED
Milestone 7 closeout — NOT AUTHORIZED
seneca-pp4 Increment 1 — COMPLETE / INTEGRATED at 6157936d; post-merge CI status in qualification record
seneca-5je Review Runs + portable collaboration — COMPLETE / INTEGRATED at 6157936d
seneca-7yk Offline Review distribution — OPEN / IMPLEMENTATION NOT AUTHORIZED
Chunk Duel and alternate Evidence Sweep — UNAPPROVED
```

See [`docs/slice18_release_plan.md`](slice18_release_plan.md) for the canonical
remaining Slice 18 plan. Planning status does not authorize implementation.

Status statements in historical slice records below retain their original
time-specific meaning. Slice 17 opened on 2026-11-09 from canonical `main` at
`5a793766bb4ecd88278cd0bf3a892572ec30f67a` and has since completed and been
promoted. REL-01 has also completed; the present canonical reference is
`0a1b5a45bff94ae12c8fe8d423c825572bc1c480`.

16K-F functional acceptance is complete. Performance on the available
replacement corpus is **EMPIRICALLY_CHARACTERIZED / ACCEPTED_DESCRIPTIVE**;
there is no outstanding full-corpus performance gate for the current beta.
The original 39-primary / approximately 7.5–8k-child, 60-minute figure was a
preliminary engineering usability objective based on estimated workload size,
not an empirically calibrated full-corpus threshold. The exact historical
population is no longer reproducible. Preserve its original specification as
historical provenance; it is superseded as the current-corpus comparator and
was neither met nor failed by run_002. See
[`docs/evidence/16k_f_execution/16K_F_HUMAN_CAMPAIGN_CLOSEOUT.md`](evidence/16k_f_execution/16K_F_HUMAN_CAMPAIGN_CLOSEOUT.md)
and its linked sanitized `RUN_002_EVIDENCE_INDEX.md`.

### Remaining beta path

```text
16K-F accepted closeout
    -> promoted by pure fast-forward to main at eb1b3ba0415e05bf91d5e9e6171e087eedd473a9
    -> 16K-G regression/CI handoff COMPLETE / HUMAN ACCEPTED
    -> BETA-SETTINGS-01 user-editable generation configuration
    -> BETA-SETTINGS-02 user-editable Gold Lab Authoring configuration COMPLETE /
       ACCEPTED / PROMOTED at 6ff215702056b5708547cdc3a275aad08b0d75dc
    -> BETA-GAME-01 Quick Play and BETA-GOLD-POOL-01 complete / promoted
    -> BETA-GAME-02 contextual guidance and accessible game experience COMPLETE /
       HUMAN ACCEPTED / PROMOTED at 5518e37a190b573a4658c2374acea88b525bebe9
    -> BETA-GAME-02B game identity, visual polish and contribution rail
       COMPLETE / HUMAN ACCEPTED / PROMOTED at
       76b168c7ffc1258cd744bc3b095759d7b059d175
    -> BETA-CONV-01 intent-aware conversation operations DESIGN COMPLETE /
       INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED / PROMOTED at
       b61570f0815aaaa44d632d82c1fc50f63c673884;
       deterministic implementation IR-005 code-review ACCEPT at
       64b5883311338689f291f181e47686fc1a9e3906; live acceptance not completed
       successfully; preserved on locked archive branch; unpromoted
    -> BETA-CONV-01A LLM task planning archived after a negative feasibility
       pilot; no held-out evaluation, activation, or promotion
    -> BETA-CONV-01B natural-language router NO-GO after unseen Spanish mixed
       source-plus-transformation safety failure; candidate archived and not
       promoted; see `docs/evidence/beta_conv_01b/BETA_CONV_01B_CLOSEOUT.md`
    -> BETA-CONV-01C explicit conversation actions, preserving the existing
       deterministic grounded free-text path
    -> BETA-CONV-02 analytical synthesis DEFERRED / NOT AUTHORIZED
    -> Slice 17 COMPLETE / HUMAN ACCEPTED / PROMOTED at 3fb65e34
    -> REL-01 COMPLETE / HUMAN ACCEPTED / PROMOTED with evidence at 0a1b5a45;
       REL-01 delivered CPU image only; public CPU/CUDA containers and universal
       workstation distribution were later completed under Slice 18C
    -> Slice 18A COMPLETE / HUMAN ACCEPTED / PROMOTED at 8431c134
    -> Slice 18B workstation distribution Revision 2 COMPLETE / HUMAN ACCEPTED /
       PROMOTED at f5eda171; real-host systemd-user / WSL lifecycle validation
       deferred
    -> Slice 18C Universal Workstation Distribution & Release Optimization —
       COMPLETE / HUMAN ACCEPTED / PROMOTED at c296e21afa740aa8fa7199d88ffda68c59d1be03
    -> Slice 18D Product Metrics Audit & Explainability — COMPLETE / HUMAN ACCEPTED / PROMOTED at 8591aacc
    -> Slice 18D-R Engineering Portfolio Explainability & Presentation — IMPLEMENTATION COMPLETE / AUTOMATED QUALIFICATION PASS / INDEPENDENT AND HUMAN REVIEW PENDING
    -> Slice 18E Storage Location & Data Root Selection — PLANNED / NOT AUTHORIZED
    -> Slice 18F Canonical Documentation & Portfolio Narrative — PLANNED / NOT AUTHORIZED
    -> Slice 18G Public Release & Demo Assembly — PLANNED / NOT AUTHORIZED
    -> Milestone 7 closeout — NOT AUTHORIZED
```

See [`docs/slice18_release_plan.md`](slice18_release_plan.md) for scope and
sequencing. This roadmap does not authorize any of these slices.

Original Slice 16G is already accepted; 16K-G names the separate regression
handoff and must not be confused with that completed slice. The 16K-G handoff
itself did not authorize Slice 17; a separate authority opened Slice 17 on
2026-11-09. Historical statements below describing the prior unopened state
are retained as provenance.

### BETA-GAME-01 — Quick Play and reusable activity decks

**Priority:** P1 before beta acceptance\
**Status:** COMPLETE / HUMAN ACCEPTED / PROMOTED\
**Branch:** `implementation/beta-game-01-quick-play`

Provide a workspace-centered expert workflow over existing Gold Lab projects,
baselines, campaigns, tasks, managed operations, and append-only judgments.
Deck identity is bound to the published snapshot, corpus/chunk-set identities,
and versioned generation/selection policies. Selection is improvement-oriented;
Quick Play is not a representative benchmark. Production play is limited to
Question Check and Rapid Fire. Keep administrative project/campaign management
available under Advanced Gold Lab. Do not change Gold scientific semantics,
publication authority, relevance scale, or ledger guarantees. Slice 17 remains
NOT AUTHORIZED.

### seneca-pp4 — Gold Lab scientific workflow and Review Runs

Increment 1 (`da1c85e398fcd87ed860a45d5d2ebb2b50d2b673`) and the accepted
Review Run/portable collaboration candidate
(`e83ef9546d018d599a29c66822f68b4152dae776`) are integrated by PR #24 at
canonical main merge commit `6157936d3c2c551801709204cc9855a27540d095`.
The merge preserves accepted ancestry. Hosted PR backend and frontend required
checks passed; post-merge main CI is recorded in the qualification record. The
Human portable-review walkthrough is complete, with assistance needed to
return a response to its originating isolated scientist instance; assignment-
origin custody remains strict.

The two Find the Evidence campaigns remain unchanged: 36 families, 70 frozen
queries, 350 saved arm records, 43 review groups, 1,995 pending judgments and
empty original ledgers. The held campaign remains held. Real workspace
corpus/index backing-store coexistence has not been qualified because the
existing storage owner was not interrupted. Model-free clean-computer packaging
is separately registered as `seneca-7yk` and is not authorized for
implementation by this integration. No real expert assignments, external
exposure, retrieval rerun or runtime configuration change is authorized by
this integration. Increment 2 remains outside scope. See the
[portable-review qualification](evidence/gold-lab-portable-review/QUALIFICATION.md),
[Increment 1 qualification](evidence/gold-lab-increment-1/QUALIFICATION.md),
and [expert handoff](evidence/gold-lab-increment-1/EXPERT_HANDOFF.md).

### BETA-GOLD-POOL-01 — Qualified query-prompt support for Gold pooling

**Priority:** P0 beta blocker
**Status:** COMPLETE / INDEPENDENTLY ACCEPTED / PROMOTED
**Branch:** `implementation/beta-gold-pool-01-query-prompt`

Restore the existing Gold six-arm `dense-model-query-prompt-v1` path on the
qualified CUDA FP16 and CPU ONNX FP32 runtimes. Preserve raw-query defaults,
qualified representation and index identities, registered-prompt validation,
complete-six-arm reviewability, and no-fallback behavior. Add a scoped P1
query-contract amendment, production-adapter/factory/local-pooling regressions,
and privacy-safe failure diagnostics. The consumed failed Quick Play operation
is historical evidence and is not retried by this work.

The implementation was accepted at `4ea5c92a9082621f167e8fcd2a64d085534633f9`
and promoted by fast-forward. Physical CUDA execution remains unverified; no
live Quick Play retry or Slice 17 work is implied.

### BETA-GAME-02 — Game experience and contextual help

**Priority:** P1 before beta acceptance\
**Status:** BOUNDED IMPLEMENTATION AUTHORIZED / ACTIVE\
**Branch:** `implementation/beta-game-02-experience`

Provide a context-sensitive How to play guide on every Gold Lab screen,
including Quick Play, production Question Check and Rapid Fire, completion
states, and Advanced Gold Lab. Keep instructions concise, responsive, keyboard
accessible, neutral about correctness, and free of withheld Gold metadata.
Preserve all existing game, mutation, persistence, and production-eligibility
contracts. No new games, scientific changes, or Slice 17 work are authorized.
See [`docs/beta_game_02_experience.md`](beta_game_02_experience.md) and the
user-reported beta QA record at
[`BETA_QA_LIVE_2026-11-04.md`](evidence/beta_game_02/BETA_QA_LIVE_2026-11-04.md).

### BETA-GAME-02B — Game identity, visual polish, and contribution rail

**Priority:** P1 beta UX improvement
**Status:** COMPLETE / HUMAN ACCEPTED / PROMOTED
**Branch:** `implementation/beta-game-02b-visual-polish`
**Base:** canonical `main` at `5518e37a190b573a4658c2374acea88b525bebe9`
**Accepted subject:** `76b168c7ffc1258cd744bc3b095759d7b059d175`

Improve Quick Play with distinctive Question Check and Rapid Fire activity
cards, an independently collapsible contribution rail, and the accepted
contextual guide rail. Reuse the existing `gold-contribution-v1` API as the
only score authority. Refine the two game presentations and source-reading
ergonomics without changing game semantics, Gold scoring, judgment mutations,
or production eligibility. No new games, backend changes, or Slice 17 work.
The scoped handoff is preserved in the implementation memory and result record
under `docs/beta_game_02b_visual_polish.md` and
`docs/evidence/beta_game_02b/IMPLEMENTATION_RESULT.md`.

### BETA-CONV-01 — Intent-aware Conversation Operations

**Priority:** P1 beta capability
**Status:** DESIGN COMPLETE / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED / PROMOTED
**Implementation:** IR-005 CODE-REVIEW ACCEPT / PRESERVED / UNPROMOTED
**Live acceptance:** NOT SUCCESSFULLY COMPLETED
**Implementation subject:** `64b5883311338689f291f181e47686fc1a9e3906`
**Preservation branch:** `archive/beta-conv-01-deterministic-router` (locked,
administrator enforcement enabled, force pushes and deletion disabled)
**Design promotion baseline:** canonical `main` at
`dfc045f4178db41f723feb0483e8f163a801bc40`
**Accepted design subject:** `b61570f0815aaaa44d632d82c1fc50f63c673884`

Distinguish source-grounded questions and contextual follow-ups from explicit
summarization, rewriting, simplification, and translation of clearly identified
current-message or visible-conversation text. The accepted scoped amendment to
Amendment A2 preserves retrieved sources as factual authority; a
conversation transform is labeled as not independently source-verified, has no
citations, and performs no retrieval. Missing or ambiguous transform targets
must clarify. Preserve `/query`, source scope, immutable snapshot binding,
strict-offline execution, conversation lifecycle, and all existing grounded
answer/citation contracts. BETA-CONV-02 analytical synthesis and Slice 17 remain
outside this design. The single design document is
[`docs/beta_conv_01_intent_aware_conversation_operations.md`](beta_conv_01_intent_aware_conversation_operations.md).

### BETA-CONV-01A — LLM Task Planning Architecture Amendment

**Priority:** P1 beta conversation capability
**Status:** DESIGN IR-002 ACCEPT / HUMAN ACCEPTED / IMPLEMENTATION AUTHORIZED
**Authority:** Human design/documentation and archive-creation handoff, 2026-11-05
**Design branch:** `design/beta-conv-01a-llm-task-planning`, directly from
`dfc045f4178db41f723feb0483e8f163a801bc40`
**Implementation:** AUTHORIZED behind default `legacy`, including preserved-code
integration and focused regression tests. **Model evaluation, activation and
implementation promotion:** NOT AUTHORIZED.

Propose one structured local-model interpretation call replacing deterministic
intent interpretation plus contextual resolution, followed by deterministic
reference/scope/option validation and the existing specialized executors.
Preserve scientific grounding, strict-offline configuration, bounded client
history, transformation provenance, trace readability, source selection and
immutable snapshot binding. Whole-conversation summary is recognized but
unsupported until a coverage contract is separately accepted. The observed
live request “give me a summary of this conversation” and its structured-output
failure do not establish which generation stage failed.

The single [architecture amendment and development memory](beta_conv_01a_llm_task_planning_amendment.md)
contains preservation/protection status, typed plan, comparative 300-request
evaluation proposal, proposed safety/latency gates, explicit legacy/planner
modes with offline-only paired shadow comparison,
rollback and later merge-based integration. The design branch excludes the
unpromoted application implementation. The baseline-reproduced API lifespan
stall remains an incomplete verification item; it is not a PASS. Additional
games remain deferred and BETA-CONV-02 remains unauthorized. At the time this
historical 01A record was written, Slice 17 had not opened; it has since
completed and been promoted.

### BETA-CONV-01B — Natural-language Conversation Lane

**Status:** CLOSED / NO-GO FOR BETA / ARCHIVED\
**Candidate:** `d8ae2c9074bdd928a6599ec25dd9d9d2eb98f2b8`\
**Archive branch:** `archive/beta-conv-01b-conversation-lane`

The frozen unseen-router check routed one Spanish mixed source-plus-
transformation request into the conversation-only lane in both repetitions.
This violates the grounding safety boundary. No canonical M2 API smoke,
activation, or promotion occurred. The candidate remains experimental reference
code; do not merge it as dormant production code. The transcript-only executor
showed bounded feasibility when the operation was known and fixed, but this did
not qualify learned free-text intent routing. See
[`BETA_CONV_01B_CLOSEOUT.md`](evidence/beta_conv_01b/BETA_CONV_01B_CLOSEOUT.md).

### BETA-CONV-01C — Explicit Conversation Actions

**Status:** COMPLETE / HUMAN PRODUCT ACCEPTED / PROMOTED / NO FREE-TEXT ROUTER\
**Branch:** `feature/beta-conv-01c-explicit-conversation-actions`\
**Starting `main` SHA:** `7377871a5b96758129d2eb4e504a6b50c8d5162c`

Expose application-owned summarize, simplify, and translate actions for
completed assistant answers, plus a bounded recent-conversation summary. Keep
typed free-text requests on the existing deterministic conversation resolver
and grounded source pipeline. Transformations use exact bounded transcript
targets, fixed operation/language instructions, synthetic user turns, no
retrieval or citations, explicit conversation provenance, and fail-safe
truncation handling. This tranche did not include learned routing,
whole-corpus synthesis, or citation-preserving transformation. The accepted
implementation preserves the known translation terminology limitation
(`blue ledger` rendered as `libro azul` in the live Spanish sample); this is
non-blocking and remains a translation-quality follow-up. The independent 01B
closeout record is included in the promoted lineage (`711dc1cb`).

## 2. Historical queue snapshot

The following entries preserve planning and governance context from earlier
stages. Their live status is superseded by the current disposition above.

### S16K-R01 — Post-L6 governance reconciliation

**Priority:** P0\
**Status:** CLOSED — INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED\
**Implementation authority:** NOT IMPLIED

**Reconciliation subject:** `d60e253ce28eb5227983a53ec70a221b8dfdc28c`\
**Independent review:** `S16K-R01 IR-001 — ACCEPT`\
**Human acceptance:** ACCEPTED

The post-L6 CUDA profile-aware policy and workspace raw-byte corrective are
ancestors of canonical `main`. That establishes canonical code presence, but it
does not establish dedicated Human acceptance or tranche-specific promotion.
The parser corrective has a separate, explicit IR-002 / Human acceptance /
promotion closeout; that later fast-forward carried these earlier commits as
ancestors and does not retroactively close their acceptance gates.

History and live evidence were checked for this reconciliation candidate:

| Tranche | Technical subject / result tip | Repository-recorded disposition | Canonical / promotion history |
|---|---|---|---|
| Post-L6 CUDA profile-aware product policy | Candidate `5e08fb710113ab2289254192be7a680898a8ca96`; smoke/result tip `83971b9fa74409cffb5a3a7b772a699f687eb132` | `IMPLEMENTATION COMPLETE / READY FOR INDEPENDENT REVIEW`; no dedicated implementation IR or Human acceptance record was found | Ancestor of `main`; no tranche-specific promotion authority or closeout record found |
| Workspace raw-byte ceiling corrective | Candidate `736af75aebb09526993264e5ee7344d384b4e64f`; governance pin `d9ddc4cd54b3b3966bfae28044439378ddee031f` | `IMPLEMENTATION COMPLETE / READY FOR INDEPENDENT REVIEW`; the earlier result says promotion was not authorized. No dedicated repository IR or Human acceptance record was found. An earlier review acceptance is reported in this conversation, but is not durably recorded in the reachable repository history. | Ancestor of `main` through the later parser-stack fast-forward; this does not replace the earlier “promotion not authorized” record or create tranche-specific promotion authority |

Accordingly, the candidate records implementation and canonical presence for
both tranches, but does not claim repository-verified independent acceptance,
Human acceptance, or dedicated promotion for either. The raw-byte review
acceptance reported in conversation remains explicitly distinguished from a
durable Git disposition. Existing implementation-result and historical
ROADMAP entries remain unchanged as provenance.

IR-001 accepted the reconciliation subject with findings F001–F006 closed.
The review confirmed scope purity, both lineages, the later parser-promotion
boundary, historical provenance preservation, and the documentation-only
verification posture. The reviewer noted that the candidate had been committed
to `main` before review; this governance record is a successor commit and does
not treat that sequence as prior acceptance.

Human acceptance was granted for the exact reconciliation subject above. This
acceptance closes R01 only; it does not accept the underlying CUDA policy or
raw-byte implementation tranches. This successor commit records the acceptance
and closure.

Completed reconciliation scope:

- identified the exact technical subjects and repository-recorded IR / Human dispositions
  for the post-L6 CUDA product-policy implementation;
- identified the exact technical subject and repository-recorded IR / Human disposition
  for the workspace raw-byte corrective;
- reconciled `ROADMAP.md`, `README.md`, and `docs/BACKLOG.md`;
- preserved historical implementation-result text as provenance;
- left L5 evidence, capacity measurements, and product-limit semantics unchanged.

Exit condition:

```text
live governance projection is internally consistent
+
no unverified ACCEPT / HA claim is introduced
+
IR-001 ACCEPT and Human acceptance recorded for the exact reconciliation subject
```

### S16K-R02 — 16K-C Human-disposition normalization

**Priority:** P0\
**Status:** CLOSED — HUMAN ACCEPTED / SEQUENCING GAP RECORDED\
**Authority:** `S16-K-C-FIRST-USER-CAPACITY-MODEL-IMPLEMENTATION-HA-001`\
**Technical subject:** `219c8551d208530ec93c5697ca5591ad52bfb228`

16K-C implementation is complete and independently accepted by IR-002. Human
acceptance is now recorded for the exact technical subject above under the
bounded HA authority. This closes the missing 16K-C Human gate.

Historical sequence finding:

- 16K-C IR-002 acceptance-record successor:
  `33a031b6a1bbda0b3b80fa96c8bff0fdfcece06f`
- 16K-D was subsequently authorized with that commit as its exact parent.
- Therefore, 16K-D proceeded before 16K-C's required Human acceptance was
  durably closed. This is a historical sequencing governance gap.
- The later 16K-C acceptance does not rewrite that sequence and does not by
  itself invalidate independently accepted 16K-D evidence.

This R02 closure is documentation-only. It authorizes no implementation,
scientific execution, additional 16K-D work, or 16K-E/F/G tranche.

### S16K-R03 — Fireground CUDA / historical HTTP-500 disposition

**Priority:** P0\
**Status:** CLOSED — BOUNDED `NOT_REPRODUCED`\
**Accepted subject:** `d7e85fe4aa68520ebc6e1879996b60461655eede`\
**Historical root cause / fix:** NOT ESTABLISHED

The bounded current-main disposition did not reproduce the historical
Fireground CUDA/cublasGemmEx failure. This closes the R03 investigation with a
bounded `NOT_REPRODUCED` result; it does not claim the historical defect was
identified or fixed. The approximate-populated-corpus limitation remains part
of the result. Production code was not changed, and promotion was not
authorized.

The following fixture details are retained as provenance for the historical
incident, not as evidence that a current defect remains open:

Known Fireground fixture provenance:

```text
Fireground_Operational_Guides.pdf
bytes: 6,796,067
sha256: 01bea4d628ffea01aab164535c81392a8b42b9a587f9b6295f302a9938f2f0c2
```

### 16K-E — Ingestion worklist / progress / metrics UX

**Priority:** P0\
**Status:** CLOSED — COMPLETE / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED\
**Accepted technical subject:** `37883b7a90d5f5b73077aa72d478e5b9c38b1b52`\
**Closure evidence:** [`16K_E_CLOSURE.md`](evidence/16k_e_ingestion_worklist_progress/16K_E_CLOSURE.md)

The accepted implementation reuses the 16I / 16K-B operation architecture and
delivers the bounded ingestion worklist, progress, metrics, terminal summary,
and refresh/reconnect presentation. Historical planning notes describing
pre-implementation gaps are superseded by the closure record. 16K-F has since
closed as scoped beta acceptance and is promoted to `main`. At the time of
16K-F closeout, 16K-G was the next regression-handoff tranche and Slice 17 had
not yet opened. Separate authority opened Slice 17 on 2026-11-09.

### 16K-F — Real beta-corpus acceptance

**Priority:** P0\
**Functional acceptance:** COMPLETE / HUMAN ACCEPTED — SCOPED BETA\
**Performance status:** EMPIRICALLY CHARACTERIZED / ACCEPTED DESCRIPTIVE\
**Active full-corpus latency SLO:** NONE ESTABLISHED\
**Closeout:** [`16K_F_HUMAN_CAMPAIGN_CLOSEOUT.md`](evidence/16k_f_execution/16K_F_HUMAN_CAMPAIGN_CLOSEOUT.md)\
**Sanitized evidence index:** [`RUN_002_EVIDENCE_INDEX.md`](evidence/16k_f_execution/RUN_002_EVIDENCE_INDEX.md)

Human acceptance covers the 38-source replacement-corpus cold/warm evidence,
17/17 robustness cases, grounded retrieval, largest eligible PDF, managed
Markdown smoke, and the single 1,296-child proxy. Metrics are descriptive for
the replacement workload. The original 39-primary / approximately 7.5–8k-child,
60-minute figure was a preliminary planning objective; the estimated corpus
was not a verified, permanently reproducible roster, and its full-corpus
performance was not empirically calibrated. The original design itself
cautioned against linear extrapolation from the 1,296-child incident. Preserve
that design and its objective as historical provenance. It is not an active
acceptance gate, and no pass/fail claim is made against it.

### 16K-G — Slice-17 regression handoff

**Priority:** P0\
**Status:** COMPLETE / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED\
**Accepted subject:** `7de798850febff22a1a548b9e2795b07ba0ea81d`\
**Closeout:** [`16K_G_CLOSEOUT.md`](evidence/16k_g_regression_handoff/16K_G_CLOSEOUT.md)\
**Handoff:** [`16K_G_REGRESSION_HANDOFF.md`](evidence/16k_g_regression_handoff/16K_G_REGRESSION_HANDOFF.md)\
**Design:** `docs/slice16k_beta_ingestion_readiness_design.md` §12

Produce the bounded handoff that separates:

- deterministic contracts appropriate for normal Slice-17 CI; from
- hardware-specific / empirical qualification that must remain scheduled or
  manually executed rather than generic PR blockers.

Candidate deterministic guarantees include managed-operation lifetime,
FAILED-vs-INTERRUPTED semantics, recovery A/B, worklist and metrics schemas,
progress monotonicity, capacity validation, OCR-required error mapping,
idempotency, cache identity, and atomic publication.

Real CUDA throughput is not automatically a generic CI gate.

The handoff is independently reviewed and Human accepted. The 16K-G closeout
did not authorize Slice 17; separate authority opened it on 2026-11-09, as
recorded in the current disposition above.

### BETA-SETTINGS-01 — User-editable generation configuration

**Priority:** P1 before beta acceptance\
**Status:** COMPLETE / HUMAN ACCEPTED / PROMOTED\
**Accepted technical subject:** `3841e70db09b7fd12512a2502729a27512cad446`\
**Implementation memory:** [`beta_settings_01_user_generation_configuration.md`](beta_settings_01_user_generation_configuration.md)

Introduce deployment-selected `operator` and `user` ownership modes for
existing generation Settings. Operator mode remains the default and preserves
environment locks. User mode treats generation environment values as bootstrap
configuration and lets persisted product Settings take precedence after save.
The change is limited to generation configuration and preserves restart-before-
activation, strict-offline endpoint validation, API-key safety, and existing
operator deployments. BETA-GAME-01 is separately authorized; conversational
fluency and Slice 17 remain separate.

## 3. Separate robustness / release backlog

These items are real work but are **not** part of the mandatory 16K-E->F->G
sequence unless a later authority explicitly moves them there. BETA-HARDEN-01
is a P0 beta blocker and takes priority before beta acceptance.

### GPU-RESIDENCY-01 — CUDA model residency and memory release policy

**Priority:** P1 — reliability / resource-lifecycle follow-up\
**Status:** REGISTERED / POLICY OPTIONS NOT SELECTED\
**Implementation authority:** NONE

This reconciles the existing GPU-residency diagnostic work and R03 residual;
it does not claim a new diagnosis or duplicate the historical HTTP-500
reproduction task. The accepted constrained-free-VRAM and residency/allocator
campaigns did not reproduce the historical failure. The accepted residency
campaign was negative and did not satisfy the M0–M2 eligibility gate. API
process embedding-model tensor residency remains `not_established`; host-level
GPU memory could not be attributed to the API PID in the WSL observation path.

Keep these resource states distinct:

- **Model-weight residency:** live CUDA tensors retained by the model object.
- **PyTorch allocator cache:** process-local reserved blocks, including blocks
  not currently allocated to live tensors; `empty_cache()` does not release
  live model weights.
- **External/device ownership:** driver-reported memory held by other processes
  or device/runtime allocations not attributable to Seneca's model tensors.

Options for a future bounded product-policy decision:

1. **Resident:** retain the process-scoped model after first use; favors low
   repeat latency and current lifecycle simplicity, with sustained GPU memory
   occupancy.
2. **Idle eviction:** release model references after a frozen idle interval;
   could reduce live weight residency but adds reload latency and requires
   race-safe coordination with active work. Allocator-reserved memory may remain
   until separately released, and external memory is unaffected.
3. **Worker isolation:** host embedding in a separate process and terminate or
   recycle that worker to release its process-owned CUDA context and tensors;
   strengthens ownership boundaries at additional process and handoff cost.

No option is selected. A future authority must choose and measure the desired
latency/resource tradeoff before implementing unload, allocator, or model
selection behavior. This item does not authorize `empty_cache()`, model
unloading, device migration, worker isolation, or changes to runtime lifecycle.

### BETA-HARDEN-01 — Large-PDF admission and failed-operation recovery

**Priority:** P0 — beta blocker\
**Status:** CLOSED / HUMAN ACCEPTED / PROMOTED

Technical implementation subject: `7ebf56796779449090fb85b4a0ac6c944c01f1f1`.
Durable result: [`docs/evidence/beta_harden_01/IMPLEMENTATION_RESULT.md`](evidence/beta_harden_01/IMPLEMENTATION_RESULT.md).
Independent review: IR-001 — ACCEPT. Human acceptance: ACCEPTED.
Fast-forward promotion tip: `793ef6d75388052d3790864b218acdcb3953ffd5`.

A valid `SOURCE_ADD` can fail before ingestion because the large-PDF CUDA
pre-admission check requires at least `7,156,531,200` bytes of effective GPU
capacity (about 7.16 GB decimal). Retries under unchanged host conditions then
receive the same admission rejection. Separately, the failed-operation tray
retains terminal cards after their operation references have been removed from
local storage.

The backend releases the workspace mutation lease and operation-capacity handle
in `finally`; the observed retry loop is caused by the admission policy and UI
state reconciliation, not a permanently poisoned CUDA runtime.

Corrective scope:

- remove or revise the obsolete large-PDF CUDA pre-admission threshold so a
  valid PDF of at most 90 MiB is not rejected solely by that gate;
- retain upload limits: PDF 90 MiB; other supported text files 25 MiB;
- rely on the corrected CUDA embedding path (`use_cache=false`, token-aware
  batching, direct FP16, and bounded CUDA OOM recovery);
- preserve atomic publication and safe terminal failure on genuine runtime OOM;
- keep CPU fallback deferred;
- consume detached `run_in_executor()` future exceptions so managed failures do
  not emit `Future exception was never retrieved`;
- make `ActiveOperationsBootstrap` remove terminal operations from rendered
  state when their active-operation references are forgotten;
- prevent failed operation cards from accumulating after reconciliation or
  dismissal;
- return source mutation controls to a usable state after an operation fails;
- improve capacity-error copy if any legitimate admission rejection remains.

The user-facing upload-limit copy for both Add Source and Replace Source is:

```text
Maximum upload file size: 90 MiB for PDF, 25 MiB for other text files
```

Indexing, cache identity, publication, and workspace rebuild semantics remain
unchanged.

Acceptance target:

1. Trigger a controlled failed `SOURCE_ADD`.
2. Verify the previously published workspace remains intact.
3. Verify the mutation lease and operation-capacity handle are released.
4. Verify the failed operation is surfaced once.
5. After terminal reconciliation or dismissal, verify its card neither remains
   nor reappears.
6. Verify Add / Replace controls are usable again without restarting Seneca.
7. Verify a subsequent valid `SOURCE_ADD` succeeds in the same process.
8. Verify no `Future exception was never retrieved` warning is emitted.
9. Verify a valid PDF larger than 25 MiB and at most 90 MiB is not rejected
   solely by the obsolete CUDA pre-admission threshold.
10. Verify genuine CUDA exhaustion still fails safely without partial
    publication.

The bounded implementation was separately authorized. This status grants no
Human acceptance, promotion, or authority for downstream beta work.

### TEST-STARTUP-01 — Diagnose managed-operation TestClient startup hang

**Priority:** P2\
**Status:** RESOLVED FOR SUPPORTED CI EXECUTION / SANDBOX LIMITATION DOCUMENTED

Selected managed-operation recovery tests can wait indefinitely while entering
`fastapi.testclient.TestClient`. A faulthandler trace shows the test thread
waiting for the AnyIO portal startup handshake; it does not identify which
application startup activity is responsible. The focused recovery-test batch
and isolated cases timed out without an assertion failure.

The same process-recovery behavior passed through a live API restart: a
non-terminal source-add was interrupted during PDF parsing, startup marked it
`INTERRUPTED`, the prior publication remained intact, and a subsequent source
add succeeded in the recovered process. Therefore this test-infrastructure
issue does not currently block beta.

The exact
`test_managed_add_survives_simulated_deadline_and_publishes` test passed in
hosted PR run `42574304259` and remains in the required backend CI lane. Its
fixture uses a fake tokenizer and replaces only the tiktoken-artifact readiness
probe; the real FastAPI lifespan and remaining startup checks run. In the
restricted Codex sandbox it can still stall at the AnyIO cross-thread startup
handshake; prior API verification identified a sandbox wake-socket `EPERM`,
while the current thread dump locates the wait but is not itself a syscall
trace. No production startup or recovery code changed. No product recovery
defect was established. Reopen the investigation if this test fails in a
future supported CI environment.

### ROBUST-01 — Native PDF parser process isolation

**Priority:** P1\
**Status:** REGISTERED / DESIGN NOT OPEN / IMPLEMENTATION NOT AUTHORIZED

The `docling-parse` 7.23.1 upgrade closes the known Shupe crash fixture, but a
future native parser SIGSEGV can still terminate the API process because PDF
conversion executes in-process.

Target direction:

- execute native PDF parsing behind a subprocess/process boundary;
- translate abnormal child exit into a durable operation failure;
- preserve atomic publication;
- keep the API healthy after parser child failure;
- retain useful diagnostics without exposing unsafe internals publicly;
- preserve parser identity/provenance and strict-offline behavior.

Recommended timing: before public/release hardening, but it need not block
16K-E/F/G unless evidence changes.

### CI-BASELINE-01 — Repository-wide green-baseline normalization

**Priority:** P1\
**Current status:** CLOSED / Slice 17 COMPLETE / HUMAN ACCEPTED / PROMOTED.
The following records the historical CI-baseline concern and its disposition.

Slice 16 explicitly did not claim a fully green repository baseline. The
completed Slice 17 inventoried the pre-existing lint/full-suite debt,
classified intentional exclusions, and established deterministic CI.
Historical performance observations must not become new SLOs. The candidate
workflow and bounded local qualification are recorded in
[`Slice 17 implementation result`](evidence/slice17/IMPLEMENTATION_RESULT.md).
The full post-correction Ruff inventory contains 156 remaining diagnostics,
listed by file, line, and rule in
[`the Slice 17 Ruff inventory`](evidence/slice17/RUFF_REMAINING_DIAGNOSTICS.md).
These are explicit baseline debt, not hidden exclusions; the required CI lint
lane remains bounded to its selected paths. Full-pytest baseline failures are
also documented in the implementation evidence.

### Slice 17 — Regression CI and Repository Baseline

**Current status:** COMPLETE / HUMAN ACCEPTED / PROMOTED at
`3fb65e34f5b45ddf695d82bfd0d9badd34b9ee2d`. The material below records the
historical implementation authority and result.\
**Started from:** canonical `main` at
`5a793766bb4ecd88278cd0bf3a892572ec30f67a`\
**Branch:** `feature/slice17-regression-ci`

Slice 17 proceeds in five bounded tranches: 17A baseline inventory, 17B
deterministic backend CI, 17C frontend CI, 17D REL-03 profile-isolation
regression, and 17E startup-hang disposition and closeout. The first commit is
design/status documentation only. Inventory results must precede workflow or
test changes. No generic CI lane may require models, external credentials,
GPU/CUDA, private corpora, or empirical performance thresholds. See
[`docs/slice17_regression_ci_design.md`](slice17_regression_ci_design.md).

### REL-01 — Container image size / CPU-CUDA release variants

**Current status:** COMPLETE / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED /
PROMOTED with qualification closeout at
`0a1b5a45bff94ae12c8fe8d423c825572bc1c480`. REL-01 delivered the CPU release
image only; its original scope did not include a CUDA image. At REL-01 closeout,
the bounded public CPU/CUDA container split and universal workstation
distribution were assigned to 18C (then PLANNED / NOT AUTHORIZED) and are now
COMPLETE / HUMAN ACCEPTED / PROMOTED at `c296e21a`. The material below records
REL-01's completed scope and original rationale.

The authorized REL-01 tranche measures the current image, establishes a locked
CPU-only production dependency selection, adopts a Python builder/runtime
image, and qualifies the packaged app using the existing compute resolver.
REL-01 did not deliver the planned public CUDA artifacts; developer/local CUDA
installs and the qualified CUDA profile remain supported. The public CPU/CUDA
container split and universal workstation package were planned under 18C at
REL-01 closeout; their current status is recorded below.

The existing ~10.3 GB image measurement is historical context, not a directly
comparable size gate. REL-01 records current baseline and candidate sizes using
the same Docker image-size metric. The work preserves accepted topology and
`/data` / `/models` boundaries. GitHub issue #1 remains open for its broader
CPU/CUDA packaging wording; this tranche does not automatically close it.

### REL-02 — Portfolio release / public claims package

**Priority:** downstream\
**Status:** Slice 18A–18D COMPLETE / HUMAN ACCEPTED / PROMOTED, with 18D at `8591aacc`. Slice 18D-R is IMPLEMENTATION COMPLETE / AUTOMATED QUALIFICATION PASS / INDEPENDENT AND HUMAN REVIEW PENDING. Slices 18E–18G
are PLANNED / NOT AUTHORIZED. Milestone 7 closeout is NOT AUTHORIZED. Real-host
systemd-user and WSL lifecycle checks remain deferred.

The remaining work is separated into:

- **18C:** COMPLETE / HUMAN ACCEPTED / PROMOTED at `c296e21a`.
- **18D:** audit metric correctness, provenance, and explainability; 18D-R
  adds a portfolio-facing Summary ahead of the detailed Evidence surface.
- **18E:** Storage Location & Data Root Selection.
- **18F:** reconcile canonical public documentation from accepted behavior and
  audited metric semantics.
- **18G:** assemble the GitHub release/demo and final public claims.

The 18B real-host systemd-user and WSL lifecycle checks remain deferred from
18B. See [`docs/slice18_release_plan.md`](slice18_release_plan.md) for scope and
sequencing. Claims must remain backed by accepted evidence.

### REL-03 — Hosted Portfolio Demo Profile

**Priority:** P1 for Slice 18 portfolio release
**Status:** REL-03-P0 IMPLEMENTED / INDEPENDENTLY ACCEPTED / HUMAN ACCEPTED /
LIVE QUALIFIED / PROMOTED

The accepted implementation is `ac55095fb9ded47123fa56d52b42502f5fd3a43e`;
the sanitized bounded qualification is
`5a793766bb4ecd88278cd0bf3a892572ec30f67a`. See
[`REL03_P0_LIVE_SMOKE.md`](evidence/rel03_p0_live_smoke/REL03_P0_LIVE_SMOKE.md).
This does not claim hosted deployment or authorize deployment work under
Slices 18C–18G.

Provide an explicitly operator-enabled hosted Seneca demonstration profile for
portfolio/job-search use while preserving the canonical local, strict-offline
product unchanged.

**REL-03-P0 — External inference demo-profile seam** externalizes only model
inference for grounded answer generation, explicit BETA-CONV-01C conversation
actions, and Gold Lab authoring. Ingestion, Docling, tokenization, embeddings,
lexical retrieval, Qdrant, fusion, reranking, context assembly, citation
construction/validation, Gold human adjudication/truth, recovery rewriting,
semantic judging, and evaluation metrics remain local and are not redirected.

Dependency order:

```text
REL-03-P0 external-inference seam
    ↓
Slice 17 profile-isolation regression CI
    ↓
REL-01 CPU release image
    ↓
Slice 18 Cloud Run + Secret Manager + hosted demo
```

REL-03-P0 does not authorize Slice 17, REL-01 implementation, Slice 18,
BETA-CONV-02, Cloud Run, or public production hosting. REL-03 is a portfolio
release-profile concern, not an active beta release blocker. Slice 17 is now
authorized separately; this REL-03 contract does not itself grant that
authority. See
[`docs/rel03_external_inference_demo_profile.md`](rel03_external_inference_demo_profile.md).

## 4. Registered later candidates

### SSC01–SSC05 — Semantic source catalog and corpus-aware retrieval

**Status:** SSC01 complete; SP01 deterministic contract accepted; SP02D
provider-free implementation complete on the research branch; SP02E
tool-assisted harness proposed; G1 live execution withheld; SSC05 planned
**Beads:** `seneca-4ip` (linked from `seneca-cw2` and `seneca-8yh`)
**Scope:** [`SEMANTIC_SOURCE_CATALOG.md`](SEMANTIC_SOURCE_CATALOG.md)

Preserve the MReX engineering demonstration as a mixed diagnostic outcome.
No additional inference, query tuning, retrieval replay, reingestion, index
mutation, production retrieval change, recovery activation, or GraphRAG is
authorized. This work does not block the independent `seneca-mal` closeout or
`seneca-7yk` model-free reviewer packaging gates.

SP02D integrates optional native structure custody through canonical ingestion
and provides one provider-neutral execution/materialization path for fixed and
future tool-assisted task strategies. Its provider-free qualification is
recorded in
[`evidence/semantic-profile-v2/SP02D_CANONICAL_EXECUTION_AND_MATERIALIZATION.md`](evidence/semantic-profile-v2/SP02D_CANONICAL_EXECUTION_AND_MATERIALIZATION.md).
G1 live execution and source transmission remain withheld.

**Future integration milestone — replace legacy opt-in enrichment:** after the
discovery-first Semantic Profile v2 replacement passes its separately
authorized source-based qualification and integration review, retire the
superseded operational enrichment workflow and settings. Retain the current
opt-in implementation and persisted-artifact readers until then. No existing
workspace migration is included in this milestone by default.

### POST-M7-01 — Answer-level user feedback / continuous evaluation

**Status:** PLANNING REGISTERED / DESIGN NOT OPEN / IMPLEMENTATION NOT AUTHORIZED\
**Source:** `docs/slice16g_gap_registry_addendum.md`

Keep observational thumbs/reason feedback separate from Gold, benchmark truth,
automatic training data, and automatic regression-fixture promotion.

### 9G — Production gold / publication readiness

**Status:** DEFERRED / NOT AUTHORIZED

Do not resume merely because Gold Lab exists. Resume when the target corpus is
substantially complete/stable and publication-quality benchmarking is approaching.

## 5. Explicitly deferred / do not reopen by default

The following are **not** active queue items merely because they remain open or
historically unimplemented:

- Evidence Sweep — DEFERRED BEYOND CURRENT BETA / NOT PRODUCTION-APPROVED;
- Chunk Duel — DEFERRED BEYOND CURRENT BETA / NOT PRODUCTION-APPROVED;
- 320 px + 200% zoom observation — deferred/not required for accepted 16H;
- legacy FakeGenerator supersession debt — deferred/not required;
- 64/128 active-source envelope experiments — require separate contract/config
  authority;
- Question Bank replace-import — not authorized; merge-import is accepted;
- 16K-D full 1296 FP32 confirmation, default promotion, alternate models,
  further quantization, and mechanical D3/D4/D5 continuation — closed/deferred;
- future >=512 MiB per-source large-PDF target — research/product target only,
  not current policy;
- LangGraph recovery orchestration / NeMo Guardrails / Slice 13C/13D — deferred
  under Milestone 6 dispositions;
- enterprise auth/RBAC, multi-tenant policy, distributed Qdrant, permanent
  purge/GC, factual conversational memory as evidence, LMS integration,
  GraphRAG/multi-agent expansion — outside accepted Slice-16 scope.

Reopen any of these only when new evidence or a new product objective justifies
its own design/authority.

### Slice 18B — Workstation Distribution

**Status:** REVISION 2 COMPLETE / HUMAN ACCEPTED / PROMOTED at evidence head
`f5eda171925b791f94589637eb690a0de125aefb`; real-host systemd-user and WSL
lifecycle validation deferred.

**Branch:** `feature/slice18b-workstation-distribution`

**Native-Windows spike:** `spike/slice18b-native-windows-portability`

The accepted distribution targets Linux x86-64 and Windows 11 + WSL2 Ubuntu
x86-64 with the locked CPU release dependency graph and existing AUTO compute
resolver. It reuses the production API, configuration loader, model
provisioners, and compiled UI. Mutable WSL state must remain on the Linux
filesystem. The user-owned service contract is systemd user; no PID-file or
`nohup` fallback is permitted. Runtime remains loopback-only and strict-offline
after explicit provisioning.

Revision 2 qualifies runtime behavior through the existing Docker release
(18B-R) and validates a built end-user archive and installer contract (18B-P).
Real-host systemd-user and WSL distro lifecycle validation remain explicitly
deferred; the sandbox limitation is not reported as a pass. Native Windows
remains a separate feasibility spike without an installer or service. CUDA
workstation/container distribution is planned under 18C; hosting,
TLS/authentication, backup/restore, and Slices 18C–18G remain outside the
accepted 18B scope.

## 6. Downstream roadmap after active residuals

```text
16K-F scoped beta closeout accepted and promoted to main
        ->
16K-G regression handoff COMPLETE / HUMAN ACCEPTED
        ->
Slice 17 — Regression CI COMPLETE / HUMAN ACCEPTED / PROMOTED
        ->
REL-01 CPU release packaging COMPLETE / HUMAN ACCEPTED / PROMOTED
        ->
Slice 18A — COMPLETE / HUMAN ACCEPTED / PROMOTED
        ->
Slice 18B Revision 2 — COMPLETE / HUMAN ACCEPTED / PROMOTED
Real-host systemd-user / WSL lifecycle — DEFERRED_REAL_HOST_VALIDATION
        ->
18C — Universal Workstation Distribution & Release Optimization — COMPLETE / HUMAN ACCEPTED / PROMOTED at c296e21a
        ->
18D — Product Metrics Audit & Explainability — COMPLETE / HUMAN ACCEPTED / PROMOTED at 8591aacc
18D-R — Engineering Portfolio Explainability & Presentation — IMPLEMENTATION COMPLETE / AUTOMATED QUALIFICATION PASS / INDEPENDENT AND HUMAN REVIEW PENDING
        ->
18E — Storage Location & Data Root Selection — PLANNED / NOT AUTHORIZED
        ->
18F — Canonical Documentation & Portfolio Narrative — PLANNED / NOT AUTHORIZED
        ->
18G — Public Release & Demo Assembly — PLANNED / NOT AUTHORIZED
        ->
Milestone 7 closeout — NOT AUTHORIZED
        ->
End-to-end beta QA → release blockers → Human beta acceptance → RELEASE
```

Slice 17, REL-01, Slice 18A, and Slice 18B Revision 2 are complete, Human
accepted, and promoted. Slice 18B's real-host systemd-user and WSL lifecycle
validation remain deferred. Slice 18C is complete / Human accepted / promoted at `c296e21a`; Slice 18D is complete / Human accepted / promoted at `8591aacc`; 18D-R is implementation complete / automated qualification pass / independent and Human review pending; Slices
18E–18G are planned but unauthorized, and Milestone 7 closeout remains
unauthorized. See
[`docs/slice18_release_plan.md`](slice18_release_plan.md) for the canonical
planning definition.

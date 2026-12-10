# Conditional recovery deterministic qualification

**Candidate basis:** implementation branch based on
`9945eaa147a39e0b8337198687cfe463aabd2f00`.

**Scope:** deterministic implementation and provider-free application
qualification only. No live model call, R0/R1/R2 comparison, production
activation, workspace publication, or Knowledge Memory mutation occurred.

## Product-path evidence

`tests/unit/app/test_conditional_recovery_product_api.py` qualifies the actual
FastAPI conversation endpoint with deterministic fake providers and isolated
temporary workspaces. It covers:

- R1 and R2 successful recovery following an application-validated
  `insufficient_support` abstention;
- exact snapshot and selected-document/index/corpus bindings across recovery,
  including a workspace-current-publication change during the admitted request;
- original answer intent retained while only the retrieval query changes;
- one rewrite, one recovery retrieval and one additional generation;
- one terminal query trace and one conversation trace; provisional abstention
  is not published as an extra turn and does not enter Knowledge Memory;
- one eligible terminal-answer memory capture; no capture on abstention,
  provider failure, cancellation or deadline failure;
- provider correlation on the trace and recovery-attempt identity on rewrite
  diagnostics;
- recovery cancellation/deadline stop points before and after rewrite,
  hybrid retrieval, reranking, context expansion, and final recovery
  generation;
- shared recovery slot when the empty-context trigger recovers and the
  resulting generation still returns `insufficient_support`;
- experimental strategy remains inert while recovery is disabled.

Failure traces preserve `generator_invoked`, adapter invocation count,
query-trace correlation ID, recovery attempt ID, stage, outcome, provider
failure class and HTTP status when observed. The provider receives only opaque
correlation IDs in headers; no prompts or passage text are added to metadata.
The UI states that a single additional search may occur when the feature is
enabled and reports completed/skipped recovery in the existing recovery
details. The synchronous endpoint does not claim to stream live per-stage
progress.

The bound snapshot handle remains leased for the complete operation. Recovery
uses the admitted index/snapshot bindings and the already resolved source
document scope; a concurrent current-publication pointer change cannot widen
or replace it. Missing/retired snapshot and stale binding failures remain
fail-closed in the existing snapshot runtime and product-query tests.

## Resolver and safety regression evidence

Existing `tests/unit/app/test_slice16d_b3_conversation.py` tests retain the
standalone-topic bypass, technical named-topic transition, genuine contextual
follow-up, ambiguous follow-up, malformed resolver output, source-scope
binding, and admitted-snapshot behavior. The conditional-recovery implementation
does not change resolver prompt or resolution semantics. The standalone query
identity remains the normalized current question when resolver context is not
used.

`tests/unit/test_slice12b_recovery_runtime.py` includes a focused regression
for one recovery slot, eligible versus ineligible abstention reasons, deadline
skip, immutable binding arguments, exact attempt correlation header, rewrite
authorization and model/endpoint/network policy rejection. The broader legacy
runtime tests include nine baseline failures described below.

## Baseline-relative failures

The bounded combined command

```text
PYTHONPATH=src:. python -m pytest -q \
  tests/unit/test_slice12b_recovery_runtime.py \
  tests/unit/app/test_slice16d_b3_conversation.py
```

completed with **113 passed, 9 failed**. The nine failures are:

1. `test_non_empty_initial_skips_rewrite_and_second_retrieval`
2. `test_disabled_recovery_skips_rewrite_on_empty`
3. `test_enabled_empty_recovers_and_generates_with_original_query`
4. `test_noop_rewrite_accepted`
5. `test_persistent_insufficiency_after_recovery`
6. `test_rewrite_failure_no_recovery_retrieval`
7. `test_recovered_context_latency_used_in_generation_provenance`
8. `test_recovery_execution_failure_no_retry`
9. `test_lineage_mismatch_fails_closed`

Each fails before its assertion because the fixture's mocked assembler accepts
only `query` and `corpus_name`, while the canonical orchestrator supplies the
already-existing admitted-binding arguments (`check_ready`, index IDs, corpus
and chunk-set IDs, and document scope). The same call contract exists in the
accepted base implementation at 9945eaa, and the tests in that base contain
the same narrow mocks. These are baseline fixture incompatibilities, not
recovery behavior failures. They were not repaired in this slice. The other
113 tests in this bounded combined run passed. This is not an absolute suite
PASS.

The eight `test_bound_model_abstention_gets_one_scoped_recovery` parameter
cases initially needed their fixture to enable the new feature explicitly;
that test-only configuration was corrected. All eight now pass and assert the
intended trigger and slot semantics.

## Current qualification results

The following targeted command passed on this candidate:

```text
PYTHONPATH=src:. python -m pytest -q \
  tests/unit/app/test_conditional_recovery_product_api.py \
  tests/unit/test_grounded_generation.py \
  tests/unit/test_local_runner_reset_retry.py \
  tests/unit/test_slice12c_recovery_eval.py
```

Result: **93 passed**. Starlette emitted its existing `httpx` deprecation
warning.

The standalone API file passed separately with **14 passed**. The resolver
behavior suite `tests/unit/app/test_slice16d_b3_conversation.py` passed with
**92 passed**. The combined legacy-recovery/resolver command reproduced the
same **113 passed, 9 failed** result and the same nine fixture incompatibilities
listed above.

Frontend qualification on this candidate: `npm --prefix ui test --
--reporter=dot` completed with **508 passed across 59 files**;
`npm --prefix ui run lint` completed with **0 errors and 1 existing
react-refresh warning**; `npm --prefix ui run build` succeeded with the
existing large-chunk advisory. Ruff check passed for all changed Python files,
and Ruff format check passed for the four files formatted in this slice. A
format check of `tests/unit/test_grounded_generation.py` reports existing
formatting differences also present in the 9945eaa baseline; the changed hunk
does not overlap those lines, so the file was not reformatted wholesale.

## Scientific gate status

No scientific efficacy conclusion can be drawn from these deterministic
fixtures. They prove orchestration and custody behavior only. `EVALUATION_PROTOCOL.md`
records the exact eligibility, thresholds, shared-observation rules and cost
ceilings, plus why the old Slice 12C cohort cannot qualify post-abstention
recovery. The exact independent case roster/reference standard and exact
approved provider/model digests remain unresolved; therefore the evaluation
protocol is not represented as sealed for execution. R0/R1/R2 remains gated.

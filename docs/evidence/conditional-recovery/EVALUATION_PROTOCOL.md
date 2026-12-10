# Conditional retrieval recovery evaluation

Status: protocol proposed for acceptance. The case roster, independent judgments
and runtime manifest must be sealed before any comparative execution.
Authority: seneca-cw2, CR01–CR05 and CR-IR-01–08.

## Population

Freeze at least 12 independently reviewed cases in each primary stratum:
initially answerable, answerable with nonempty insufficient initial evidence,
technical terminology misses, unsupported within the selected scope, ambiguous
follow-ups, and semantic drift controls. Define strata using previously retained
observations and independent source review; do not exclude cases based on their
new baseline outcome. Include empty-context controls and selected-source subsets.
Seal exact question and history, allowed information need, publication, source
scope, required claims and passage judgments. Track overlapping secondary tags.
Keep the historical MReX case in a separate engineering regression report.
Preserve unjudged passages and allow blinded adjudication under the existing
Gold Lab rubric. Do not use frozen Find the Evidence cases for this study.

## Shared execution

Use the snapshot-bound product runtime. Save one initial retrieval, evidence
packet, and validated answer or abstention per case for all arms. R0 returns
that observation. Generate one bounded rewrite per eligible case and use its
one hybrid result in both recovery arms. R1 reranks rewritten candidates only.
R2 alternates original and rewrite hybrid ranks, original first, backfills
vacancies, deduplicates exact chunk IDs, and stops at the same reranker input
limit. Both arms rerank against the original resolved need and use the same
anchor and context budgets. Both generate against the original answer intent.
Each arm uses the original per-request deadline without resetting the budget.
For replayed observations charge each arm the actual shared stage durations.
Run separately identified cold and warm blocks. Control prompt cache reuse or
report the cache state as unknown.

Seal code, dataset, index, publication, query representation, retrieval and
generation settings, transport policy, provider endpoints, approved model IDs
and available model digests before execution. Report stage timings and attempted
as well as completed calls. Each treated request has a maximum of one rewrite,
one additional retrieval/assembly and one additional grounded submission.
Report transport attempts separately.

## Proposed decision criteria

- On initially insufficient but answerable cases, require at least a 15-point
  increase in independently judged supported-answer rate for the proposed arm,
  measured against R0 with paired uncertainty intervals.
- Require zero new materially unsupported answers on unsupported or ambiguous
  controls, zero source-scope escapes, and zero new incorrect citation bindings.
- Require zero newly material changes in information need in published answers
  and no regression on initially successful cases.
- Require additional warm p95 latency at most 30 seconds on eligible requests
  and at most 10 seconds across the full population. Report cold separately.
- Require the configured request deadline and call ceilings to hold for every
  case. A timeout or operational failure remains in the original denominator.

Report per-stage required passage recall and gain, retention and displacement.
Blind reviewers to arms and score factual support and coverage separately from
citation binding. Report full-population and eligible-attempt effects, per-stratum
counts, cold/warm cost, invalid rewrites, deadline skips, missing observations
and failures. If intervals or independent judgments are inadequate, retain the
result as inconclusive. Passing the protocol would support a separate promotion
decision.

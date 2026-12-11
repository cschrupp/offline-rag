# Conditional recovery case authoring and review workflow

**State:** workflow preparation only. No 72-case roster, relevance labels, or
independent reference judgments are asserted to exist. This document does not
authorize retrieval or generation.

## Population to prepare

Create 72 cases as an initial qualification cohort: 12 each for initially
answerable controls, nonempty-but-insufficient answers, terminology/candidate
recall failures, unsupported-within-scope controls, ambiguous requests, and
semantic-drift controls. Treat this as a bounded initial cohort; the protocol's
power and rare-error limits require more independent cases before promotion.
Keep the historical Slice 12C set and MReX separate as development/reference
material.

Each case record must freeze, before retrieval execution:

- exact user wording and, for contextual cases, the preceding user/assistant
  turns needed to establish intent;
- the independently written information need and each required claim;
- workspace, revision, immutable snapshot, source scope, document IDs and index
  identities;
- answerable / unsupported / ambiguous classification and the reason;
- acceptable equivalent answers and known conflicting passages;
- target passage identities and exact source/page spans, held out from retrieval
  and ranking;
- case family and spelling/wording variant family, so aggregates can weight
  concept families equally;
- reviewer identity, review time, correction history and adjudication source.

Do not let the rewriter, retrieval, reranking, packing, or generation code see
reference target IDs or target lists.

## Use canonical Gold Lab for independent reference judgments

1. Prepare a new Gold Lab scientific study for the frozen evaluation package.
   Do not reuse or alter Find the Evidence.
2. Run the existing canonical candidate-authoring and pooling path against the
   already-authorized source snapshot. Candidate pools must include retrieved
   passages and the independently verified support / contradiction passages.
   Preserve actual occurrence identities and query-to-candidate provenance.
3. Create two independent Review Runs with separate reviewer identities and
   ledgers over the same frozen study population. Use canonical Question Check
   only to assess wording suitability; it is not an evidence relevance grade.
4. Use the existing Rapid Fire evidence judgment (or the qualified Evidence
   Sweep presentation) for candidate support labels. The expert assesses the
   passage against the exact frozen question and requirement; no generated
   answer, arm, rank, score, or other reviewer's grade is shown.
5. Record requirement-specific support separately in the frozen case sheet.
   One grade for a passage does not prove that it covers every required claim.
   For compound cases, judge each required information item and each packed
   evidence span. If span-level support cannot be tied to the packed unit, mark
   it unknown; do not infer it from a chunk-level grade.
6. Preserve grade 0 explicitly, as well as grade 1/2, unjudged, excluded,
   correction, and Question Check history. Do not synthesize ledger entries.
7. Have a separate qualified adjudicator resolve disagreements while
   preserving both original judgments and the resolution provenance.
8. For unsupported controls, each reviewer must audit the entire declared
   source scope (not only the retrieved candidate pool) and record the audit
   method and scope. A collection of grade-0 candidate judgments is not proof
   that no supporting source passage exists.
9. Seal each Review Run's exact completed projection. Use an explicit consensus
   seal only for cases whose reference decision required adjudication; keep
   individual reviewer seals available for sensitivity analysis.
10. Blind outcome reviewers to arm names, ranks, retrieval scores, and whether a
    passage came from an initial or recovery branch. Unblind only after the
    case/reference seal and outcome labels are fixed.

Gold Lab currently supplies the campaign/Review Run lifecycle, canonical
Games, portable assignment/response exchange, judgment ledger, scientific
seals, evaluation selections, and agreement/reporting services. The case
compiler that converts this frozen case sheet into an immutable R0/R1/R2
execution manifest remains the bounded scientific preparation step. Do not
replace the Gold Lab ledger or create a parallel reviewer/evaluation app.

## Case and reviewer workload

The 72 initial cases imply 144 independent first-pass case reviews for two
reviewers, before corrections or adjudications. Candidate-passage workload
cannot be truthfully estimated until the actual A/B pools are generated and
unioned. Reuse one passage judgment only where the exact question, information
need, scope, reviewer, and approved equivalence identity all match. Do not
reuse across merely similar wording if the requested information differs.

Do not recruit or issue real assignments until the case roster, candidate
inventory, assignment scope, source identity, independent reference protocol,
and run manifest are frozen and separately authorized.

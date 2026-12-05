# Find the Evidence expert handoff

**State** · Held. Awaiting Human integration authorization and a separate campaign handoff decision.

| Record | Identity |
| --- | --- |
| Accepted implementation | `da1c85e398fcd87ed860a45d5d2ebb2b50d2b673` |
| Canonical main at integration preflight | `e54bc767a07c36841905ea8ab6d1bfb65f637991` |
| Held campaign | `goldcamp_feacc5bd0d28a35e6c35aafe807ab875` |
| Held package SHA-256 | `feacc5bd0d28a35e6c35aafe807ab875d52f76870651dca47514e6508ade2b48` |
| Frozen population | 36 concept families, 70 exact queries, 350 arm records, 43 review groups, 1,995 pending absolute relevance tasks |
| Judgment ledger | Empty |

## Operator setup

1. After integration authorization, verify that the integrated application includes the accepted commit in its ancestry and passes readiness checks. Use the isolated qualification environment containing the original immutable artifact roots. Keep `raw-query-v1` as the retrieval default.
2. Confirm the campaign package digest, frozen population counts, source binding and empty ledger before opening the campaign at `/gold-lab/campaigns/goldcamp_feacc5bd0d28a35e6c35aafe807ab875`. That route identifies the held reference campaign. It does not admit expert writes.
3. Resolve expert campaign admission before inviting reviewers. Increment 1 pins the hold at admission and exposes no release action for the existing campaign. Do not edit the held package or its campaign record. If the Human approves a separate review-enabled admission, use the canonical historical admission flow with the same frozen baseline, original saved executions, queries, review groups, scope and authority receipts, and record the distinct campaign and package identities. No retrieval or re-ingestion is needed. Verify that the new ledger starts empty and that campaign operations honor the approved presentations.
4. Share the resulting review-enabled campaign route only after explicit handoff authorization. Experts use Question Check on frozen wording, then Evidence Sweep for five-card batches or Rapid Fire for single-card review. Accept or explicitly exclude questions through canonical Question Check. Grades are 0 for irrelevant, 1 for supporting and 2 for direct evidence. Reviewing a candidate does not require knowing the retrieval arm, rank or score.
5. Resume from the ledger on later visits. Keep comparative results sealed until adjudication is complete and the campaign is closed. Use the [requirement receipt procedure](REQUIREMENT_RECEIPTS.md) only for legitimate retained evidence. Historical support without sufficient provenance stays unknown.

Evidence Sweep approval covers only `goldgame_evidence_sweep_v1` with
`goldpres_evidence_sweep_spatial_grid_5_v1`. The alternate presentation and
Chunk Duel remain ineligible. See the [qualification evidence](QUALIFICATION.md).

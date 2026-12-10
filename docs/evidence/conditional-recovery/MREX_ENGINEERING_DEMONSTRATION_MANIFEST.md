# MReX isolated engineering demonstration — authorization manifest

**Status:** prepared, not authorized or executed. This is an engineering
regression demonstration, not a member of the independent 72-case population
and not a production qualification.

## Fixed case intent

- Original question: `magnetic resonance noise in saline fluid`
- User answer intent: the exact same literal question
- Query rewrite input: the current admitted retrieval question only; no target
  names, page numbers, candidate IDs, answer history, or source text are sent
  to the rewriter.
- Expected target family: MReX conductivity-related passage on source pages
  64–65, as identified in the prior incident. Resolve the exact document ID,
  source content hash, child/parent chunk IDs, and evidence-span identity from
  the original incident record and revision-10 publication before the run. Do
  not substitute a guessed identifier.

## Immutable execution binding

Use the existing Well Logging workspace revision 10 and its immutable
publication snapshot from the original incident trace. Before execution,
resolve and record the exact workspace ID, snapshot ID, corpus/chunk-set IDs,
dense/lexical index IDs, selected logical sources and document IDs. Require the
snapshot to contain the verified MReX document and page-64–65 target. If that
exact published binding is unavailable or its target identity cannot be
verified, stop; do not reingest, rebuild, widen sources, or use a newer
publication.

Run in a disposable, isolated evaluation runtime using a copy of the
application settings with recovery enabled for this execution only. Use R2
(round-robin retention) as the proposed demonstration arm: original candidate
list first, then rewritten list, alternate by rank, deduplicate exact chunk IDs
on first occurrence, stop at the existing reranker input budget, and apply the
canonical reranker and context budget. This choice is for demonstrating
candidate retention; it does not promote R2 or alter production settings.

The selected generation and rewrite provider/model digests must be recorded
from the Human's explicit selection in the run manifest. Use the same selected
grounded model for initial and recovery answer generation. Do not start if the
chosen model digest or endpoint identity is unavailable. Capture the monotonic
request deadline, cancellation state, zero extra retry beyond the existing
classified transport policy, and all actual model call counts.

## Required record

Keep an isolated local result containing:

1. Initial answer/abstention and validation status.
2. Exact rewrite text, prompt-contract ID, semantic config hash, provider/model
   identity, token usage and rewrite latency.
3. Dense, lexical, RRF, merged R2 candidate identities/ranks/scores, including
   candidates displaced by the fixed budget.
4. Canonical BGE ranks/scores and packed evidence-unit identities/order,
   source/page bindings, clipping and assembly latency.
5. Initial and recovery generation outcomes, citation validity, support
   completeness, prompt/completion tokens, finish reasons, provider errors and
   generation/total latency.
6. Confirmation that the final answer intent stayed byte-for-byte identical
   to the original question and all evidence remained inside the frozen source
   scope.

The isolated evaluation executor stores separate initial and recovery attempt
observations. It does not publish an ordinary conversation turn or capture
Knowledge Memory. Keep passage and answer text only in the access-restricted
local experiment artifact; ordinary traces remain content-free.

## Stop conditions and acceptance

- If the initial result is not a validated `insufficient_support` abstention,
  record it as the initial outcome and do not force recovery.
- Stop on provider/transport failure, invalid output, source/snapshot mismatch,
  cancellation, deadline exhaustion, invalid rewrite, or any citation/scope
  violation. Preserve both attempt observations if an initial result exists.
- A recovered answer counts as successful only if it fully answers the fixed
  intent, every material claim is supported by the assembled cited passages,
  and the citations include the authoritative MReX span where relevant.
  Citation validity alone is insufficient.
- Record a persistent abstention as an acceptable diagnostic outcome when
  evidence remains incomplete. Do not retune retrieval or make another call.

## Authorization requested (not granted here)

Before live inference, Human authority must select one listed provider/model
pair, confirm the exact immutable Well Logging revision-10 snapshot/scope and
target identity, and authorize this one R2 MReX engineering demonstration.
No R0/R1/R2 population comparison, promotion, production setting change,
workspace mutation, or use of the frozen Find the Evidence experiment is
included.

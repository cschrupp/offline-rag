# UX-01 — Knowledge and Study Experience

**Implementation branch:** `corrective/ux01-knowledge-study-experience`  
**Design basis:** accepted main `e86a5e3b5f5cd254a6a0e8b5312db80816e43b01`  
**Status:** bounded review corrections implemented; local browser UAT partially complete; independent review pending

## Product split

Seneca keeps one Conversation Mode and the existing Training Mode. Conversation
remains the source-grounded workspace: selected-source answers, contextual
follow-ups, and evidence inspection. Its Knowledge rail is a compact,
independently scrollable view of topics, study aids, and recent learning. A full
library opens as an overlay on the same workspace route, so the conversation,
draft question, source selection, and evidence state stay mounted.

Training Mode remains the place for active learning: source-linked mnemonic
creation, simplification and combination; structured concept review; study-aid
preview and revision; flashcard creation; and recall practice. Existing answer,
citation and evidence reveal controls, saved prompts, presentation controls,
and memory review remain in the shared Training Mode.

```text
Conversation Mode                         Existing Training Mode
┌───────────────────────────────┐          ┌──────────────────────────────┐
│ Sources │ Conversation │Knowledge│ --→   │ Guided study aid / review    │
│         │ grounded answer      │          │ originals → concepts → cue  │
│         │ ⋯ Create / Study     │          │ preview → save → practice   │
│         │ Follow-up composer   │          │ answer/citation reveal       │
└───────────────────────────────┘          └──────────────────────────────┘
                   └── Full Knowledge Library overlay ──┘
```

An answer action carries its question, selected workspace, submission-time
source IDs, and source-backed text/citation lineage into Training Mode. A topic
action carries the same workspace and current source selection. Leaving
Training Mode returns to the same conversation component and its existing
state. Study-aid source lookup continues to use the selected-source API; it
does not treat memory text or generated answer prose as factual authority.

## Low-fidelity layouts

### Conversation and compact Knowledge rail

```text
┌───────────────────────────────────────────────────────────────────────────┐
│ Workspace · Conversation                                                │
├─────────────┬──────────────────────────────────────┬────────────────────┤
│ Sources     │ Question and grounded answer          │ Knowledge          │
│             │ citations / evidence                 │ [Create material]  │
│             │ answer menu:                          │ [Open full library]│
│             │   Create study material               │ [Topics | Aids |…] │
│             │   Study this topic                    │ searchable topic   │
│             │ Follow-up composer                    │ related records    │
└─────────────┴──────────────────────────────────────┴────────────────────┘
```

The rail has a fixed heading and creation/library controls; only its content
scrolls. Record details and provenance use progressive disclosure. Topic
groups reuse stored topic identity and query-time relationships. They do not
merge records or claim uncertain associations are identical topics.

Grounded answers show whether the cited discussion was saved, was already
captured, was skipped because memory is paused or the answer lacked a verified
citation, or could not be saved. This status is informational and does not
change delivery of the validated answer.

### Full Knowledge Library

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Knowledge library                         [Return to conversation]   │
├──────────────────┬───────────────────────┬───────────────────────────┤
│ Search            │ Paginated inventory   │ Selected item             │
│ Material type     │ Topic / origin        │ Text and revision history │
│ Topics            │ Preview               │ Current/historical source │
│ Discussions       │ Previous / Load more  │ Study / Edit / Forget     │
└──────────────────┴───────────────────────┴───────────────────────────┘
```

The compact rail's 24-record conversational recall is not called a complete
inventory. The library uses deterministic SQLite pagination, search, and
category filtering, and retains workspace isolation. Closing the overlay
returns to the still-mounted conversation.

### Guided study material in Training Mode

```text
┌──────────────────────────────────────────────────────────────────────┐
│ Training Mode · selected topic                         [Exit]        │
│ 1. Select originals: WALLACE WAS HOT [+ another original]             │
│ 2. Review: [concept] [definition] [source/version/evidence reference]  │
│    [Find definitions in selected sources] [mark unknown/incomplete]   │
│ 3. Preview: original cue / derived phrase / per-concept coverage       │
│    [Save study aid]                                                   │
│ 4. Saved aid → source-linked flashcard / reveal / recall practice      │
└──────────────────────────────────────────────────────────────────────┘
```

The guided editor uses structured concept rows, keeps the source's original
mnemonic distinct from the derived aid, displays verified citations, and
marks unknown definitions incomplete. Existing idempotent save/revision and
practice APIs remain authoritative. No mastery score is added.

Training Mode can open the full Knowledge library. Closing the library returns
to the still-mounted Training Mode, including its selected topic and practice
state.

### Narrow-screen layout

The source, evidence, and Knowledge panels are opened as accessible drawers;
the Knowledge library becomes a full-screen stacked list/detail view. Study-aid
concept rows stack vertically and preserve keyboard/pointer access. The same
workspace route remains mounted through Conversation/Training transitions.

## WALLACE WAS HOT source-path investigation

The Module 1 source supplied for this investigation has SHA-256
`c3084e336e87f2bbcc915a3c12b0e9bbd6128d8c34298637abbfb0ea6ac390cc`. The
active source bytes in Richs docs revision 20 match this checksum. The
published snapshot was `snap_c23b1385457fbaa30533556c61a6598d1d720f2394157c57b377beb732178ef7`.

Page 9 is preserved in parsed blocks and chunking: the heading and three-column
table appear in the parent and child chunks. The columns retain the seven
WALLACE factors, three WAS factors, and three HOT factors. Page 10 retains the
description of training, pre-fire planning, and long-term memory. The lexical
manifest has exact postings for `wallace`, `was`, and `hot`; `wallace` points
to the target child chunk. In the retained all-source request, that child was
fused first, reranked first, and included in the assembled five evidence units.

The exact retained all-source trace (`trace_159d90ddcfb744a9848a25422b0424c3`)
ended in a structured `model_abstain` / `insufficient_support`, after 14.157 s
context assembly and 3.535 s generation; five evidence units and 6,316 prompt
tokens were recorded. The raw provider body was not retained, so this evidence
supports a model support decision but cannot establish why the model judged
the competing context insufficient. It does not show loss in parsing,
chunking, lexical indexing, fusion, reranking, or evidence assembly.

A separate no-history Module 1-only query used the same publication and
question and returned a grounded answer containing all 13 factor names with a
citation to the source's pages 9–10. This is an exploratory scope comparison,
not proof that every broad-context abstention is erroneous. No retrieval depth,
ranking, chunking, parser, context-budget, or grounding changes are justified by
these observations. The UX surfaces the source-linked answer's study action;
WALLACE WAS HOT is the primary guided workflow. The supported source lookup
and structured coverage cap were extended to 13 factors so all supplied
factors can be represented without truncation. No factor definitions are
hardcoded into the application.

## Candidate review corrections and local browser UAT

The bounded R01–R03 corrections bind library mutations to workspace, immutable
record ID, and expected revision; invalidate study-aid previews on material
edits; save the reviewed payload; clear source provenance when a verified
concept is edited; and require explicit acknowledgement of incomplete
coverage. Adding saved material that would exceed the three-original limit is
rejected with an explanation instead of silently dropping groups.

The source lookup was exercised against the retained page-9 excerpt in an
isolated copy of Richs docs revision 20. The provider grouped the three table
columns, so the bounded table reader uses the cited excerpt to enumerate the
source's 13 exact labels. It preserves slash-separated labels, attaches the
same page-9 source/version/evidence reference to each, and leaves every
definition blank. The source-backed question about the 13 size-up factors
returned an answer with the Module 1 citation. Its answer action opened
Training Mode with the topic and Module 1 source selection carried forward.
Preview and save succeeded; the saved aid remained available after reopening
Training Mode in the isolated copy.

This UAT also exposed composition limits that should remain explicit:

- The deterministic cue for thirteen factors repeats their initials and is
  not a meaningful simplification. No generated phrase was accepted as a
  better aid.
- Two source-checked flashcard attempts were rejected because no exact
  statement was verified in the selected evidence. No unsupported card was
  saved, but a practice card was not completed.
- ALVESCOUP and WASSPOC expansions were not verifiable in the selected source
  publication. They were not combined or presented as source-grounded
  definitions; that real-definition acceptance case remains open.
- Library pagination and return to the still-mounted Training Mode were
  exercised across the oldest available page. At a 390-pixel viewport the
  document had no horizontal overflow, and keyboard Tab navigation reached
  interactive controls. Browser captures containing real workspace content
  were retained only in the local temporary UAT directory, not in the public
  repository.

The browser exercise used a cloned data root and candidate source checkout.
The supported workstation service, original publication, memory records,
model configuration, and review VM were not changed. These observations are
exploratory product UAT, not independent real-document acceptance of every
mnemonic or practice workflow.

## Preservation checks

- Grounded answer parsing, citation validation, selected-source scope,
  snapshot identity, inference recovery, and memory capture are unchanged.
- No source bytes, publication, historical memory record, or review VM was
  modified by the design or implementation work.
- Browsing and filtering use local SQLite; they add no model calls.
- Source mnemonic lookup and flashcard creation continue to use the existing
  explicitly invoked generator and citation-bound workflows.

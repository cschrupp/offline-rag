# Relevance-aware evidence selection screen

**Decision: retain rank-priority. All three score-only candidates failed the evidence preservation gate.**

The workstation service uses the repository's data directory. It contains the Richs docs revision 20 query traces. We screened traces for all 21 active sources on the Qwen3.5 4B 8K alias. After excluding 35 traces with another or unrecorded model, two failed or other outcomes, and 14 duplicate observations, 12 distinct observations remained. The current context hash, immutable chunk manifest, and reproduced ordered evidence-unit IDs matched in all 12. Eleven originally answered and one abstained. A separate WALLACE attempt recorded a local runner connection reset and did not count as a quality outcome.

Each alternative kept the original reranked order and used the same structural expander and hard budget.

| Rule | Contexts changed | Traces that lost cited evidence | Total context tokens saved |
| --- | ---: | ---: | ---: |
| Rank-priority | 0 | 0 | 0 |
| Keep nonnegative logits, fall back if none | 8 | 4 | 16,741 |
| Keep scores within four logits of the top score | 6 | 2 | 12,252 |
| Keep one anchor only if the first gap is at least four logits and more than twice every later gap | 2 | 1 | 10,222 |

In the WALLACE abstention, all three alternatives kept the Module 1 page 9–10 parent containing the mnemonic and removed the other four units. The production context token counter reported 217 tokens instead of 5,272. This replay establishes what would reach generation. It makes no new inference calls. The separately accepted local ablation found an answer with the authoritative passage alone and an abstention with all five units.

On the answered ALVESCOUP trace `trace_7435b76097cc4eccad5c28f00f6918d7`, the second-ranked anchor scored about −6.086 against the first anchor's +0.180. The evidence expanded from rank 2 was the answer's sole cited unit. Its heading spells out the mnemonic in spaced groups and the passage lists the actual expansion. All three policies removed that passage from the assembled context. The other lost citations are screening flags. A prior citation alone does not establish an answer-critical label.

The eight controlled cases encode intended support at explicit ranks and cover direct lookup, distractors, multi-document synthesis, unequal complementary evidence, conflicts, acronym lookup, unsupported questions, and uniformly low scores. They measure selection precision and recall independently from the scores. Every alternative loses needed support in at least one case. The dominant-gap rule loses the lower-scoring complementary passage even with a large decisive-looking gap. These fixtures are selection checks. They do not estimate generator accuracy or generalize to another cohort.

The retained Slice 9H-P results contain judged chunk IDs and ranking order, but no per-candidate logits in the inspected reranker report. The inspected Gold Lab authoring pools have scores or candidate metadata but lack complete human relevance labels. Neither supplied a matched score-and-judgment replay for these rules. Unjudged passages in the real traces were not counted as irrelevant. The screen therefore reports citation retention and context size for real traces, and precision and recall only on fully labeled controlled inputs. A new local generation comparison, full answer-quality gate, and workstation activation were not reached because the actual ALVESCOUP counterexample fails the evidence preservation prerequisite.

A narrower next candidate could use positive evidence that the exact requested definition or enumeration is self-contained in one source, including a conflict check and rank-priority for comparative, ambiguous, or multi-document requests. Test that design against both acronym traces before repeating browser UAT. An exact mention by itself would not establish that the entire answer is present. Maximum context safety remains a separate open question.

## Reproduce

Use an existing environment with Seneca's tokenizer installed and a local copy of the original data, model assets, and settings. Run from this worktree.

```bash
PYTHONPATH=src python docs/evidence/relevance-aware-context/replay.py \
  --data /home/user/projects/technical_rag/data \
  --models /home/user/.local/share/seneca/models \
  --config /home/user/.local/share/seneca/app/config/base.yaml \
  --workspace ws_fdd77b77611448eb93cdc239d2610281
```

The script reads the retained traces and chunk artifacts. The saved results contain IDs, scores and aggregate measurements, without source passages or model responses.

# Structural sufficiency screen

The existing mnemonic verifier recognizes lists for study material extraction. Treating its output as proof that all other evidence can be dropped failed the sufficiency gate.

The replay used the 12 retained revision-20 observations from [the score screen](REPORT.md). Three exact “What does … stand for?” requests were identified by their stored question hashes. The existing context expander reproduced their ordered baseline evidence IDs. All three had 30 input candidate IDs. We resolved their parent text from the immutable chunk manifest and checked the text with the existing structural enumeration function, independent of rank and scores.

| Request | Distinct candidate parents | Recognized inventories | Source support |
| --- | ---: | ---: | --- |
| WALLACE WAS HOT | 25 | One 13-entry inventory | First packed unit, Module 1, pages 9–10 |
| ALVESCOUP | 29 | None | The second packed unit lists the expansion under the spaced name |
| WASSPOC | 24 | None | The second packed unit is the historical cited expansion |

A controlled unmarked list with two entries and a nearby declaration of three factors returns two entries with the completeness flag set. Marking a bullet list as clipped correctly declines verification. A competing inline expansion is unrecognized, so absence of a second recognized list cannot establish absence of conflict. A bare mention is correctly declined. The controlled multi-document and complementary cases from the score screen require general rank-priority fallback. The unsupported control has no sufficient list.

The verified WALLACE inventory supports its answer. It does not establish that the same code can reliably detect competing inventories in the candidate set. We stopped before live generation comparison, policy implementation or activation. Rank-priority continues to cover the unsupported, conflicting and multi-document cases.

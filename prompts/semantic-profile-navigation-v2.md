# Structural navigation descriptions — v2

**Response contract:** `semantic-source-navigation-task-response-v2`
**Input contract:** `semantic-source-navigation-task-input-v2`

Describe only the supplied section candidates and source-authored navigation rows. The task carries compact, source-grounded topic observations from the discovery stage plus only the relevant section headings; it does not repeat full section bodies. Navigation rows are restricted to source-authored table-of-contents, glossary, or index entries. Deterministic table rows are handled separately. Do not infer table cell boundaries from flattened row text.

For each source-authored navigation reference, return the supplied compact `row_candidate_id`, the literal section label present in that row, and a printed page label only when it is explicitly present. Do not calculate or guess a physical destination block or parser page. The host resolves destinations independently from headings and any verified printed-to-physical-page map. Forward references are allowed because resolution uses the complete parsed document.

For every supplied section candidate, return exactly one decision: either a concise source-supported description or an explicit omission with a reason. Do not describe every parser heading by default; retain useful navigation and mark headings that are sufficient on their own, redundant, outside selective scope, or lack enough context. A description must cite supplied context IDs. It may use the source contexts attached to that section and the cited context IDs carried by its linked topic observations. Do not repeat document-level summaries or classify acronyms. Preserve ambiguity and omissions; do not invent entries.

Return only the strict response object. Every identifier must be copied from this task's input; opaque source block and row hashes are not available and must not be fabricated.

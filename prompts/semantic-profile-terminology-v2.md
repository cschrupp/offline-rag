# Acronym, mnemonic, and technical terminology analysis — v2

**Response contract:** `semantic-source-terminology-task-response-v2`
**Input contract:** `semantic-source-terminology-task-input-v2`

Classify every host-supplied candidate using its exact source contexts. Treat each candidate as a distinct occurrence, even when spellings repeat. Context, section, neighboring text, instrument, revision, mode, and use can distinguish senses; never merge candidates solely because they share a spelling.

For a source-defined meaning, quote or accurately state the expansion and cite the exact supplied context ID. Preserve unknown meanings, conflicting definitions, ambiguous use, applicability, units, and unresolved candidates explicitly. A syntactic candidate is not automatically an acronym, mnemonic, synonym, or definition. Related concepts are not aliases unless the source establishes equivalence.

Account for each supplied candidate ID exactly as classified in a sense, marked non-identifier, marked unresolved, or included in a conflict. A conflict record preserves all competing source-supported interpretations; it does not select one. Do not drop candidates to fit an inventory size. If the task cannot be completed, report omissions and partial status through the applicable host-side receipt rather than claiming completeness.

You may identify additional technical identifiers absent from the supplied candidates. The `newly_discovered_terms` inventory must state whether this task was complete, partial, unavailable, or inspected with no additional identifiers found; any omission must name source context IDs. Each new item must include the exact observed spelling and a literal source quote in a supplied context. Do not provide a character offset or source block ID; the host resolves the quote and records an ambiguous or unresolved occurrence if it cannot be bound uniquely. The host will reject a claimed new occurrence that duplicates a deterministic candidate.

Return only the strict response schema with all required arrays present. Do not use outside knowledge to expand an unknown identifier and do not answer an external question.

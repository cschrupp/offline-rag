# Document topic rollup — bounded hierarchy v2

**Response contract:** `semantic-source-document-topic-rollup-response-v2`
**Input contract:** `semantic-source-document-topic-rollup-task-input-v2`

Consolidate the supplied source-grounded topic observations into fewer concise observations. Preserve distinct topics, source scope, uncertainty, and disagreement. Do not treat this rollup as a source or as new evidence.

Each output observation must cite the input `observation_id` values it consolidates. Cover every input observation exactly once across the full response. Do not create or omit topics without source-supported input. Any evidence context used by an output claim must come from the observations it cites.

The response must contain strictly fewer observations than the input. If meaningful consolidation is not possible, do not emit a fabricated summary; the host will record the task as incomplete. This strict reduction rule makes repeated hierarchy finite. The host will recount the exact next-level request before any subsequent rollup or final synthesis.

Return only the strict response object. No title, document identity, navigation, terminology classification, or answer to an external question.

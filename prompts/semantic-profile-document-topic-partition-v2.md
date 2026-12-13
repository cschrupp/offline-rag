# Document topic observations — partition task v2

**Response contract:** `semantic-source-document-topic-partition-response-v2`
**Input contract:** `semantic-source-document-topic-task-input-v2`

Use only the supplied source contexts. Extract concise, source-supported observations about what the document discusses and what a reader can learn from the supplied scope. A topic is an observation about the source, not an answer to an external question.

For every observation, cite one or more supplied `context_id` values in both the topic and description claims. Do not invent source block IDs, page numbers, character offsets, headings, acronyms, definitions, or relationships. Do not infer content from context IDs. Preserve uncertainty and conflicting statements as such.

Return only the complete response object required by the response schema, including its `partition_id`. Include an `observations` inventory with an explicit status and omissions. Report `complete` only when every supplied context was considered for this task; otherwise report `partial` and describe omitted scope. Empty complete inventories are invalid. Do not add document identity, title, applicability, navigation, terminology, or an executive summary here. Whole-document requests use their separate whole-document prompt and response contract.

Keep each topic and description concise enough to support later document-level synthesis. Do not repeat full source passages.

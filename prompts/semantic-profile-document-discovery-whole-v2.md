# Complete-document discovery observations — v2

**Input contract:** `semantic-source-document-discovery-whole-task-input-v2`
**Response contract:** `semantic-source-document-discovery-whole-response-v2`

Use the complete supplied parsed source to produce the document-level discovery record: source and descriptive titles, document type, publisher/manufacturer, document number, revision, language, domain, subjects, concise abstract, major topics, applicability, information types, and limitations. This is document discovery, not a user-question answer, terminology inventory, or section-by-section summary. Use only the supplied source contexts.

For every topic and description, cite one or more supplied `context_id` values. Do not invent source block IDs, page numbers, character offsets, headings, acronyms, definitions, or relationships. Preserve uncertainty and conflicting statements. Do not infer that an unmentioned subject is absent.

Every supported field and inventory item must cite supplied `context_id` values through its evidence fields. Use explicit unknown, unavailable, inspected-not-found, omitted, or conflicting statuses as appropriate; do not turn unmentioned content into a negative claim. Report omissions by context ID and reason. Mark the discovery record complete only if every supplied context was considered; otherwise preserve partial coverage. Keep the abstract descriptive and concise; do not repeat passages.

Return only the complete strict response object. Include all required fields and no extra properties.

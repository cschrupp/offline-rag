# Document discovery synthesis — v2

**Response contract:** `semantic-source-document-discovery-synthesis-response-v2`
**Input contract:** `semantic-source-document-discovery-synthesis-task-input-v2`

Produce the document-level discovery product from the supplied source identity contexts, source-grounded topic observations, and explicit omissions. Use only those inputs. The source identity contexts may establish identity, document type, publisher, revision, and language; topic observations support subject, summary, scope, information type, limitations, and major topics. Do not infer a field from a filename or opaque identity.

Every supported claim must cite one or more supplied context IDs. Preserve unknown, unavailable, not-found, omitted, and conflicting values using the schema's status fields. Do not convert missing source coverage into a negative finding. Preserve the contributing omissions in the output inventories. Do not claim full-document coverage when any source partition or rollup was incomplete.

Keep the abstract concise and descriptive rather than promotional. Major topics should be useful for document discovery and should retain source support. Applicability is source-specific and must not generalize across tools, revisions, software, modes, or use contexts.

Return only the complete strict response object. Include every required field and no additional properties. This is not terminology inventory, section navigation, a retrieval query, or an answer to a user question.

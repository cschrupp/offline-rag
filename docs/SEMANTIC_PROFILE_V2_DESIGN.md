# Semantic source profile v2 — discovery, navigation and technical terminology

**Recorded:** 2026-12-13  
**Status:** Human-endorsed design direction; proposed v2 format and model comparison protocol. Not runtime implementation or live execution authority.  
**Baseline:** `53c4eccc6857762779f268dcca3e89303dc284a7`, `research/ssc02-04`.  
**References:** [REFERENCES.md](REFERENCES.md), SSC-REF-01–24 (committed).
**Historical evidence:** [SSC closeout](evidence/semantic-catalog-candidate-acquisition/SSC_CLOSEOUT_AND_GOLDLAB_PROPOSAL.md), [catalog results](evidence/semantic-catalog-candidate-acquisition/RESULTS.md), [original SSC design](SEMANTIC_SOURCE_CATALOG.md).

**Revision history:** Revision 1 (2026-12-13) defined the discovery-first profile proposal and matched-model plan. Revision 2 (2026-12-16) supersedes its immediate implementation sequence after the source-structure forensic review. It does not rewrite prior research or change historical experiment identities. The fixed G1 run is incomplete historical evidence and is retired; it will not be resumed.

## 1. Decision

A semantic profile is a compressed, structured, provenance-bound representation of document meaning, scope, applicability, organization and terminology for discovery and navigation. It is not a reconstruction of the source or authoritative evidence. Preserve the partial v1 MReX artifact and every historical result unchanged. The proposed Gold Lab retrieval study remains held while profile quality is reconsidered. No additional MReX optimization, reindex, production activation or study execution is authorized.

## 2. Logical format

V2 is the product/design name only. The existing stored schema already uses `semantic-source-profile-v2` and the enrichment contract `semantic-source-profile-enriched-v2`. Reserve the proposed distinct identifier `semantic-source-profile-discovery-v1` for the new strict envelope, subject to SP01 acceptance. Never reinterpret existing v1/v2 artifacts under the new contract. See [implementation plan](SEMANTIC_PROFILE_IMPLEMENTATION_PLAN.md).

Five linked information products share source/version/parse identities. They may be stored separately but must be inspectable as one logical profile. Only the compact discovery view is included by default at query time.

| Product | Granularity | Required purpose |
| --- | --- | --- |
| Discovery | Document | Identify subject matter, type, equipment, scope and reasons to consult it. |
| Navigation | Section | Authoritative structure and concise descriptions of meaningful topics. |
| Terminology | Concept/sense and occurrence | Mandatory acronym and mnemonic discovery, contextual definitions, vendor/tool applicability, units and locators. |
| Retrieval views | Derived representation | Independently select discovery, section and terminology views. |
| Quality/custody | Profile/field/assertion | Record provenance, review, conflicts, omissions and execution identity. |

### 2.1 Discovery record

Required fields: source_identity, original_title, descriptive_title, document_type, publisher_or_manufacturer, document_number, revision, language, primary_domain, secondary_domains, primary_subjects, secondary_subjects, abstract, major_topics, applicability, information_types, limitations, navigation_ref, terminology_ref, quality_ref. Preserve authoritative title separately from derived search title. Identity, publisher, revision and applicability must be source-supported. Use specific justified subjects, not an indiscriminate list. Abstract communicates source scope and substantial topics, not incidental identifiers or numerical tables. Do not infer negative scope from uninspected content.

Initial editorial targets: compact discovery view 150–350 rendered tokens; abstract 150–250 words; 5–15 primary subjects and 5–20 justified secondary subjects; one sentence per major topic. Optional 400–800-word overview for complex documents. These are starting ranges, not hard optimality claims. Document justified exceptions rather than silently omit important information. Applicability captures manufacturer, instrument/family, revision, software and acquisition mode where supported.

### 2.2 Navigation record

Preserve actual TOC, headings, section identifiers, printed/physical page locators and source block ranges. Reconcile parsed hierarchy against source TOC and numbering where possible; distinguish extraction from inference or correction. Preserve ambiguity. Section descriptions explain the information need addressed, normally one or two sentences of approximately 50 words or less. Merge fragmented parser sections only with explicit traceability. Preserve source-authored indexes and glossaries. Do not summarize every parser heading by default or replace source locators.

### 2.3 Mandatory acronym and mnemonic inventory

Both inventories are required in every logical profile. They may be empty only with an explicit inspected-not-found, partial or unavailable status. Aim for comprehensive discovery of meaningful observed terms in the inspected source, not exhaustive generation of speculative expansions. No arbitrary top-N truncation of these inventories. Token budgets restrict retrieval views and model stages, not preservation of known identifiers.

Distinguish concept, contextual sense and literal occurrence. Preserve exact case and spelling; a label can have multiple senses. Separate acronyms, curve mnemonics, acquisition/software parameters, diagnostic codes, product identifiers, part numbers, units and chemical formulas. Ordinary capitalized words are not technical identifiers by default. Deduplicate only if meaning and applicability match.

Required fields per sense: stable host-assigned sense identity; observed label; normalized lookup label; identifier kind; exact source expansion (nullable); preferred concept/measurement (nullable); concise definition (nullable); quantity/property kind and source units (nullable); manufacturer, tool, revision, acquisition mode and use context as supported; verified aliases and typed related concepts; optional external mapping, version and authority; source occurrence references and separate definition evidence references; field-level status and human review state. An observed identifier with an unknown expansion is useful and must not be discarded. Conflicting candidate interpretations remain in the audit, not accepted aliases.

PWLS and its vendor/tool catalog (SSC-REF-08) are important external mapping authorities. They do not cover every acquisition parameter or legacy mnemonic. Map only with verified applicability, pin standard/version and distinguish source meaning from external mapping. Do not conflate related quantities such as resistivity and salinity. No external vocabulary in a source-only model comparison unless supplied identically to both arms.

### 2.4 Retrieval views

Compact document discovery should distinguish an NMR instrument manual even when the filename is a cryptic document number. Document relevance can prioritize or nominate sources, not silently exclude them. Preserve global passage retrieval as a recall-protecting control. Independently searchable section and terminology views may be useful. Use relevant terminology, not all occurrences, in rewrite prompts; nomination and prompt-selection budgets remain distinct. Original passages and locators are the only authoritative evidence for answers. No retrieval change is authorized here.

### 2.5 Quality and provenance

Each factual/derived value or array member carries value, status, evidence locators and derivation method. Status distinguishes explicit_source, derived_supported, unknown, conflicting, unavailable, inspected_not_found and omitted. Human review is separate from source grounding and schema validity. Source locator validity is not proof of assertion support. Preserve raw extraction output privately, separate from normalized profile. Host records source and parse hashes, exact input/prompt/schema/config identity, provider/model/build, scope, processing coverage and omissions, stage failures/corrections, tokens, timing and output identity. A terminology-stage failure must not erase a qualified discovery record.

### 2.6 Common output shape (proposed logical contract)

This is a logical field contract, not yet a strict provider JSON Schema. Freeze the machine-readable schema and canonical ordering before either model run. All semantic fields/array members use the value/status/evidence wrapper; the abbreviated example below omits repeated wrappers for readability. Host assigns IDs and artifact hashes. Models must not invent identities or execution receipts.

```json
{
  "schema_version": "semantic-source-profile-discovery-v1",
  "source_identity": {"source_sha256": "<host-bound>", "parsed_sha256": "<host-bound>"},
  "discovery": {
    "original_title": {"value": null, "status": "unknown", "evidence": []},
    "descriptive_title": null,
    "document_type": null,
    "publisher_or_manufacturer": null,
    "document_number": null,
    "revision": null,
    "language": null,
    "primary_domain": null,
    "secondary_domains": [],
    "primary_subjects": [],
    "secondary_subjects": [],
    "abstract": null,
    "major_topics": [],
    "applicability": [],
    "information_types": [],
    "limitations": []
  },
  "navigation": {"toc": [], "sections": [], "source_glossary": [], "source_index": []},
  "terminology": {"acronyms": [], "mnemonics": [], "other_identifiers": [], "concepts": [], "conflicts": []},
  "quality": {"coverage": {}, "field_status": {}, "omissions": [], "validation": "unreviewed"}
}
```

Empty arrays are not evidence of absence. Each terminology sense includes the fields defined in §2.3. Host derives compact retrieval views, counts, hashes and execution receipts.

## 3. Generation order

1. Extract authoritative title/cover, TOC, headings, source glossaries, candidate identifier occurrences and structural/page/block map deterministically.
2. Prioritize coherent document discovery with evidence.
3. Produce selective topic navigation descriptions; consolidate intermediate summaries rather than accumulating them.
4. Discover acronym/mnemonic occurrences throughout inspected content, reconcile senses, retain source-defined meanings and unresolved ambiguity. Separate discovery coverage from definition accuracy.
5. Validate factual support, schema, locator correctness, topic coverage, applicability, inconsistency and redundancy; report partial status and omitted scope.
6. Only after profile qualification consider separate index views and document-aware retrieval diagnostics.

## 4. Matched frontier versus Qwen4 comparison

Purpose: measure quality and economics of producing the **same metadata format**, not retrieval efficacy. MReX is a development source; the frontier model is not ground truth.

### Source and experimental controls

- Use the authoritative `ECLI-MREX-20-00-001.pdf` version and its immutable parsed artifact, with verified checksums. Neither the old profile nor prior answers substitute for the source. Obtain authorization for any proprietary source transmission to this chat or a frontier endpoint. Keep actual source/output in private custody, not Git.
- Both models receive identical page/block-labeled source text and permitted extracted structures, identical prompt, schema, evidence rules and editorial targets. Freeze source/input/prompt/schema digests. If visual tables matter, provide the same compatible text representation or separately label a multimodal capability comparison. If either model cannot fit the complete source, use identical partitioning and aggregation; never silently truncate. Record model-specific token counts.
- Frontier: GPT-6.2 in a fresh authorized context, or explicitly identified available frontier model. This conversation has seen the MReX target and prior metadata; a fresh isolated session is preferred. Disclose any prior exposure and unavailable model settings. Qwen4: pin actual model revision, quantization, template, context, settings and provider/runtime. No substitution.
- Neither arm receives the previous profile, target question, target page, ranks or the other output. Complete both independent outputs before cross-exposure. One bounded attempt per predeclared stage; any repair policy must be frozen and symmetric. Preserve failures; no favorable retries. Keep raw output, normalized profile and validation receipts separately.
- Compare intrinsic source-only extraction first. Test PWLS-assisted terminology resolution separately, with the same frozen external vocabulary for both models.
- Blind model labels for human technical review when practical. Establish reference assertions, major topics and terminology inventory independently from both generated outputs. Review critical identity/applicability fields, all conflicts and a declared terminology sample or full inventory. Source evidence and human domain judgment, not frontier agreement, determine correctness.

### Metrics and interpretation

| Dimension | Measure |
| --- | --- |
| Document discovery | Supported title/type/domain/applicability; primary-topic precision and reference coverage; abstract factuality and discovery usefulness. |
| Acronyms | Observed-label and contextual-sense precision/recall against reviewed reference; unsupported expansions, duplicate senses and unresolved expansions reported separately. |
| Mnemonics | Label/sense precision and recall; correct curve vs parameter classification, measurement quantity/units, instrument applicability and occurrence locators. |
| Terminology consistency | Contradictory definitions, false synonyms, wrong cross-tool merges, redundancy. |
| Navigation | Correct hierarchy/locators, topic coverage and concise descriptions. |
| Provenance | Locator validity and source support for reviewed assertions. |
| Conciseness | Bytes/tokens by product, distinct senses versus occurrences, redundancy, compact view size and source/profile ratio on comparable representations. |
| Cost | Calls, stage failures, coverage, wall time, input/output tokens, device/runtime and available monetary cost. |

Use explicit denominators, unknown and unreviewed counts; unknown expansion is not a fabricated wrong expansion. No arbitrary composite score. Report concrete missed and erroneous terms, and whether local quality is adequate for Seneca. A single source cannot establish general model superiority or production retrieval benefit. If quality is satisfactory, inspect the full source inventory and compare document relevance, within-document versus global passage ranking. No new Gold Lab assignments or retrieval runs until separately approved.

## 5. Historical next action (revision 1; superseded by §6)

Freeze the strict schema, matched prompt and authorized source bundle; then produce independent frontier and Qwen4 outputs. The current design file is a proposal, not execution authority. Preserve prior profiles and historical experiments. No new inference or production change has been performed by this documentation work.

## 6. Post-forensic design revision 2 — source-native deterministic products

This section records the revised architecture and governs where the earlier proposal conflicts with it. The immediate product is a useful source-navigation and source-authored terminology capability that works with the generation provider unavailable. Semantic interpretation, generated descriptions, catalog-aware rewriting, and retrieval/index changes remain separate research or release decisions.

### 6.1 Binding design decisions

1. **Outline-first structure.** Read embedded PDF outlines and resolve their physical-page destinations before attempting heading reconstruction. Keep authored outline observations separate from host-resolved relationships.
2. **Local fallback.** Use existing numbering, parsed heading hierarchy, and qualified native observations as fallback signals per heading or region. Do not build a general visual-style hierarchy classifier for this increment.
3. **Independent native locators.** Identify native cells and regions by source version, native artifact, table, row/column, page, and geometry when present. A missing or ambiguous flattened-text offset does not invalidate an independently established native locator; never invent a character span.
4. **Source-authored dictionaries first.** Prefer explicit native header/cell relationships and source-authored glossary or abbreviation structures before any model classification. Keep ordinary specification tables separate.
5. **Evidence-based applicability.** Resolve applicability from explicit row evidence, reconciled structure, and source identity. Preserve explicit, inherited, unknown, conflicting, and ambiguous states separately.
6. **Lean provenance and product coverage.** Assertions carry value, origin, evidence references, qualification state, and material transformation. Locators carry source binding and binding state. Coverage and omitted regions live primarily at product level; a valid locator is not proof of semantic correctness.
7. **Independent deterministic products.** Navigation and authored terminology may each be available, partial, ambiguous, or unavailable. Neither waits for a complete generated semantic profile. Existing source and parse artifacts remain immutable.
8. **Live inference custody first.** Complete request-correlated private provider evidence and compact-contract qualification before authorizing any further source-bearing live model comparison. The previous G1 execution remains incomplete and retired.
9. **Baselines before enrichment claims.** Establish candidate-budget sensitivity and non-generative representation baselines before attributing retrieval improvement to semantic enrichment.
10. **Beta boundary.** PF01 navigation and PF02 native-bound authored terminology, integrated through PF-BETA, are the complete deterministic beta scope. They do not change passage IDs, passage indexes, or retrieval behavior.

### 6.2 PF00 corpus survey findings

The authorized read-only survey inspected the current revision-10 Well Logging workspace rather than relying on the historical source count. Its [aggregate report](evidence/semantic-profile-v2/PF00_CORPUS_STRUCTURE_SURVEY.md) is committed; the source-derived machine inventory is private and identified there by digest.

On 2026-12-16 the current workspace contained 20 active PDF source versions and 20 checksum-verified parsed artifacts, covering 2,939 physical pages. Twelve PDFs exposed an embedded outline with 1,356 entries. All 1,343 entries that carried destinations resolved to physical pages. Eight PDFs had at least one exact same-page heading correspondence; four had resolving page destinations but no exact parsed-heading match. Eight PDFs had no outline. Across the parsed artifacts there were 3,827 heading blocks, 2,941 distinct nonempty section paths, and 1,160 parsed table blocks. These counts are availability observations, not source-wide accuracy claims.

The active corpus manifest bound no native-structure sidecars. One separately retained, private MReX qualification sidecar is source- and parse-bound and may be used for the authorized development demonstration, but is not treated as active published coverage. Parser warning counts were zero for this inventory; this does not establish structural completeness. TOC- and dictionary-like heading keyword matches are discovery leads only, not verified classifications.

### 6.3 Appendix B.3 development observation

The retained Rev D source renders for physical pages 127–128 and the source-bound native sidecar independently confirm one logical B.3 dictionary split across two page-local tables: `#/tables/43` has 33 rows including its header (32 data rows) on page 127; `#/tables/44` has 21 rows including its header (20 data rows) on page 128. The two-page sample has 52 data rows, 52 nonempty identifier cells, 52 nonempty description cells, and 52 unique identifiers. The exact native table and page relationships are preserved; the two physical tables remain distinct until the separately tested continuation rule establishes the logical relation. This is a verified development observation, not a hard-coded acceptance count or a corpus-wide guarantee.

### 6.4 Deferred research and release boundaries

PF03A and PF03B remain prerequisites to any new live model-extraction comparison. PF04 and PF05 remain gated research. PF06A–PF06D remain planned retrieval comparisons; none are part of the deterministic beta. The original G1 run, its charged attempts, and all prior MReX experiments remain unchanged. No inference, embedding, retrieval, reindexing, source conversion, OCR, workspace publication, or Gold Lab operation is implied by this design revision.

### 6.5 PF-BETA lifecycle decisions — design revision 3

The following decisions govern deterministic source inspection and its managed
product lifecycle. They refine the revision 2 boundary without changing the
source-native architecture:

1. Numbering conventions are established per document. Integer roots, decimal
   roots, nested decimal numbers, appendices, and unnumbered headings are not
   globally normalized into one scheme.
2. Corroborated authored hierarchy takes precedence over incomplete parser
   hierarchy. Parser paths remain diagnostic observations; affirmative
   contradictions and unresolved relationships remain visible.
3. Retrieval publication and supplementary source inspection have independent
   identities. Enrollment does not revise corpus, passage, index, or retrieval
   snapshot identities.
4. Native structure is selected through an immutable inspection companion
   bound to an exact workspace, retrieval snapshot, source version, parsed
   artifact, sidecar, and capture/import provenance.
5. Ordinary ingestion may capture native structure during the same fresh PDF
   conversion that establishes the canonical parse.
6. Enabling capture does not implicitly reconvert previously parsed PDFs.
   Existing valid enrolled bindings may be reused; private unenrolled sidecars
   require explicit enrollment.
7. A verified retained sidecar may be explicitly enrolled without parsing,
   chunking, embedding, retrieval, or a new publication.
8. Native inspection reports independent available, partial, unavailable,
   invalid, and conflicting states. A parser-observed dictionary candidate is
   not a verified definition or applicability judgment.
9. Inspection enrollment is not semantic enrichment, retrieval activation,
   or evidence available to grounded answer generation.
10. The deterministic beta excludes the SP02 model-facing experiment,
    adaptive source expansion, semantic-profile materialization, and research
    retrieval representations.

The beta retains the existing Sources inspection endpoint and UI. The capture
policy is disabled by default; when enabled, the companion is selected only
after the ordinary candidate snapshot commits. The original G1 experiment
remains incomplete and retired.

# PF00 — Current corpus structure survey

**Observed:** 2026-12-16  
**Purpose:** constrain PF01 fallback work from existing structures, without conversion or retrieval execution.  
**Scope:** current active Well Logging workspace revision 10 and its exact published snapshot.

## Pinned scope and integrity

| Field | Observed value |
| --- | --- |
| Workspace | ws_464d92440ba343bf9372216e508e81b4 |
| Workspace revision | 10 |
| Snapshot | snap_caf20d03c65be55f6266c082c7278b28e58c476e5c30f5dad07139cc32d55bb8 |
| Corpus | corpus_637fb05a149778894601c05fe990a2a8274c32e60a8989eba82c8a83d88f566d |
| Current active sources | 20/20 PDF versions |
| Source bytes verified against source identity | 20/20 |
| Parsed artifacts verified against manifest checksums and identities | 20/20 |
| Total physical pages | 2,939 |
| Docling Parse / Core | 7.23.1 / 2.104.0 |
| Page decoding scheduled for outline inspection | 0 pages |

The exact per-source source/parse identities, hashes, page counts, outline entries/destinations, heading correspondence observations, existing parsed-structure counts, and inspection timing are in the private machine-readable inventory:

/home/user/.local/share/seneca/qualifications/semantic-profile-v2/pf00-source-native-20261216/source-structure-inventory-v1.json

The inventory is private (directory mode 0700, file mode 0600), 955,424 bytes, SHA-256 c6faf64aa5376c33d02c7ed7e85efb89ae202b00d8f48aa183beb78c08f172b0. It contains source-derived outline labels and is intentionally outside Git. No source text or page images were committed.

## Outline availability and usability observations

| Routing observation | Sources |
| --- | ---: |
| No embedded outline | 8 |
| Destination-bearing outline with at least one exact same-page parsed-heading match | 8 |
| Destination-bearing outline with no exact parsed-heading match | 4 |
| Unavailable source or parsed artifact | 0 |
| **Total in-scope sources** | **20** |

Twelve PDFs contain 1,356 outline entries. Of these, 1,343 entries contain destinations and all 1,343 resolve to a physical page within the PDF. Thirteen entries have no destination. There are 1,148 leaf entries; 1,136 have a resolved destination and 12 do not. Outline depth observations: three documents are flat (maximum depth 0), five have maximum depth 1, and four have maximum depth 3. A flat outline or a single bookmark can provide point navigation, but it is not a nested section hierarchy.

A conservative exact normalized-label plus exact physical-page probe found 894 unique outline-to-heading matches, zero multiple same-page exact matches, one exact label found only on another page, and 461 entries with no exact parsed heading match. This is a correspondence diagnostic, not the PF01 binding algorithm or a judgment that the unmatched authored outline entries are invalid. A valid page destination remains useful when a parser absorbed or renamed a heading.

Every destination-bearing outline entry resolved at the physical-page level. That establishes destination availability, not destination accuracy, title correctness, precise block extent, or source-wide structural recall. Heading matching deliberately did not accept fuzzy matches.

## Existing parsed and native structure

The 20 existing ParsedDocuments contain:

- 23,021 blocks.
- 3,827 heading blocks.
- 2,941 distinct nonempty section paths.
- 1,160 parsed table blocks.
- Zero recorded parser warnings.

Zero warnings are not evidence of complete structural extraction. A heading keyword scan found 29 candidate headings containing “contents” or “index” and five candidate headings containing dictionary-like terms (such as glossary, abbreviation, nomenclature, symbol, definition, curve, or mnemonic). These are discovery leads only; none was promoted to a verified source-authored TOC or dictionary based on its heading text alone.

The active corpus manifest binds **zero** native-structure sidecars. One separately retained private MReX qualification sidecar is available outside the active corpus binding. Its schema and source/parse identity validated against the existing immutable MReX ParsedDocument; it is not treated as published native-structure coverage. That sidecar records 266 native headings, 56 native tables, 1,537 exact block associations, and 1,171 unmapped associations. PF02 will preserve native evidence and parsed-span correspondence as distinct states.

## Verified Appendix B.3 development observation

The retained Rev D source renders for physical pages 127 and 128 and the source-bound native sidecar were checked together. Printed page labels are B-3 and B-4. They show one logical B.3 dictionary split across two distinct page-local native tables:

| Physical page | Native table | Rows including header | Data rows | Cells | Unique nonempty identifiers | Nonempty descriptions |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 127 (printed B-3) | #/tables/43 | 33 | 32 | 66 | 32 | 32 |
| 128 (printed B-4) | #/tables/44 | 21 | 20 | 42 | 20 | 20 |
| **Combined development sample** | Two page-local tables | 54 | **52** | **108** | **52** | **52** |

There were no duplicate nonempty identifiers within either page-local table or across the pair. The exact native table and page relationships are preserved; a logical continuation relation must be separately source-supported. The observed 52 rows are a checked development fact, not a hard-coded rule or a corpus-wide quality threshold.

## PF01 fallback scope recommended from the survey

1. Use the existing Docling Parse outline API first. It reads document annotations/page-tree metadata without scheduling page decoding. Keep authored entries, parent/child structure, destination status, and host-resolved relationships separate.
2. Bind a heading only with conservative source evidence. Begin with exact normalized title, physical page, and section-number consistency. Preserve page-only navigation if a precise block binding is unavailable.
3. For the eight sources without outlines, use existing ParsedDocument heading blocks and section paths, plus conservative numbering recognition. A region that lacks decisive structure remains partial or unavailable.
4. Use existing native structure only when its sidecar is verified against the exact source and parsed artifact. Do not treat private sidecar availability as a binding in the current workspace publication.
5. Do not add visual-style inference or PDF layout reconstruction in PF01. The locked Docling stack already provides outline metadata and the existing parsed/native representations supply the bounded fallback signals.
6. Treat PDF text extraction, parser warnings, title keyword matches, and outline presence as separate evidence; none alone establishes completeness.

One additional non-MReX source with a different, nested outline was selected for the private PF01 development demonstration. Its exact identities are in the private inventory; its source content is not reproduced here.

## Method, cost, and limitations

The current source list came from a read-only API request and was reconciled with the workspace record and corpus manifest. Each source object and processed artifact was checksum-verified before inspection. PDF outline metadata was read using the installed Docling Parse 7.23.1 API with an empty page schedule. No Docling conversion, page-text decoding, OCR, rendering, new dependency, model call, embedding, retrieval, indexing, workspace mutation, or source publication occurred. The 20 metadata reads took 11.3 seconds total in this workstation run; this is a local survey timing, not a product latency guarantee.

The inventory proves availability for the observed snapshot only. It does not establish accuracy for all authored headings, printed-page labels, structural rows, or source versions. No fresh source conversion was performed. No source was unavailable in this survey; lack of an active-manifest native sidecar remains a distinct prerequisite limitation for native-table terminology.

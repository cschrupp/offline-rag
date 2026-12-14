# Exported schemas

The canonical SP01 discovery-profile and deterministic-seed schemas are
generated from their strict Pydantic v2 contracts in
`offline_rag.ingestion.semantic_profile_discovery`. The SP02 task schemas are
generated from `offline_rag.ingestion.semantic_profile_tasks`. Regenerate both
sets with:

```sh
PYTHONPATH=src python scripts/export_semantic_profile_schemas.py
```

SP01 exports only the final discovery profile and deterministic seed. The
superseded single-response extraction and aggregation contracts are not part of
the current task path. SP02 distinguishes a complete-document discovery
response from structural topic
partition observations, topic rollup, final discovery synthesis, selective
navigation, terminology, and deterministic source-row inventories. If the
complete source does not fit, partition observations are consolidated and
synthesized into the same document-level discovery fields. None of these
contracts relabels or replaces the historical
`semantic-source-profile-v2` or `semantic-source-profile-enriched-v2`
artifacts. Each exported schema has a distinct `urn:seneca:<contract>` `$id`.

SP02 prompts are versioned separately under `prompts/`. Terminology inputs
retain every deterministic occurrence behind compact host-issued IDs. Model
discovery of additional terms must provide a literal source quote that the host
resolves. Navigation keeps source-authored printed references distinct from
host-resolved physical destinations. Structural table extraction is row-level
only and never claims cell boundaries absent from the parsed source.

Both model arms must receive the same source scopes, ordered task boundaries,
prompt bytes, response schemas, deterministic normalization, and output
reservations. Source partitions and navigation batches are accepted only when
the exact rendered inputs fit every arm. Provider-specific token accounting is
a preflight requirement; raw byte counts do not substitute for it.

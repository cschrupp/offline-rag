# Exported schemas

The semantic profile discovery schemas are generated from their strict
Pydantic v2 contracts in `offline_rag.ingestion.semantic_profile_discovery`.
Regenerate them with:

```sh
PYTHONPATH=src python scripts/export_semantic_profile_schemas.py
```

The discovery profile, model extraction response, document aggregation
response, and deterministic seed use separate schema identities. None of them
relabels or replaces the historical `semantic-source-profile-v2` or
`semantic-source-profile-enriched-v2` artifacts. Each exported schema also
has a distinct `urn:seneca:<contract>` `$id`.

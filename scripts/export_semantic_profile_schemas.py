"""Export frozen SP01 and separate SP02 task JSON Schemas."""

from __future__ import annotations

import json
from pathlib import Path

from offline_rag.ingestion.semantic_profile_discovery import export_json_schemas
from offline_rag.ingestion.semantic_profile_tasks import export_task_json_schemas


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    output_dir = root / "schemas"
    output_dir.mkdir(parents=True, exist_ok=True)
    schemas = export_json_schemas() | export_task_json_schemas()
    for contract, schema in schemas.items():
        payload = json.dumps(
            schema,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        (output_dir / f"{contract}.json").write_text(payload + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

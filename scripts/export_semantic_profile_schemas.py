"""Export canonical SP01 JSON Schemas from the Pydantic contract models."""

from __future__ import annotations

import json
from pathlib import Path

from offline_rag.ingestion.semantic_profile_discovery import export_json_schemas


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    output_dir = root / "schemas"
    output_dir.mkdir(parents=True, exist_ok=True)
    for contract, schema in export_json_schemas().items():
        payload = json.dumps(
            schema,
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
        (output_dir / f"{contract}.json").write_text(payload + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

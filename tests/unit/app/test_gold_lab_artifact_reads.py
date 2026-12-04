from pathlib import Path

import pytest

from offline_rag.app.gold_lab.artifact_reads import read_confined_artifact


def test_confinement_rejects_nested_links_and_accepts_real_artifacts(
    tmp_path: Path,
) -> None:
    root = tmp_path / "root"
    root.mkdir()
    nested = root / "indexes"
    nested.mkdir()
    (nested / "manifest.json").write_bytes(b"manifest")
    assert read_confined_artifact(root, "indexes/manifest.json") == b"manifest"

    (root / "redirect").symlink_to(nested, target_is_directory=True)
    with pytest.raises(OSError):
        read_confined_artifact(root, "redirect/manifest.json")

    for path in (
        "../escape",
        "/etc/passwd",
        "indexes/../manifest.json",
        "./indexes/manifest.json",
    ):
        with pytest.raises(ValueError):
            read_confined_artifact(root, path)

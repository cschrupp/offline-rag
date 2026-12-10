#!/usr/bin/env bash
set -euo pipefail

readonly UV_VERSION="0.11.18"
readonly REPO_ROOT="$(git rev-parse --show-toplevel)"
cd "$REPO_ROOT"

[[ -z "$(git status --porcelain)" ]] || {
  printf 'Build Offline Review packages only from a clean committed checkout.\n' >&2
  exit 1
}
[[ "$(uv --version | awk '{print $2}')" == "$UV_VERSION" ]] || {
  printf 'uv %s is required to build the Offline Review package.\n' "$UV_VERSION" >&2
  exit 1
}
[[ "$(node -p 'process.versions.node.split(".")[0]')" == "22" ]] || {
  printf 'Node.js 22 is required to build the Offline Review UI.\n' >&2
  exit 1
}
for command in npm tar sha256sum; do
  command -v "$command" >/dev/null || {
    printf 'Missing package builder command: %s\n' "$command" >&2
    exit 1
  }
done

readonly SOURCE_SHA="$(git rev-parse HEAD)"
readonly VERSION="$(python3 -c 'import tomllib; print(tomllib.load(open("pyproject.toml", "rb"))["project"]["version"])')"
readonly SHORT_SHA="${SOURCE_SHA:0:12}"
readonly NAME="seneca-offline-review-${VERSION}-linux-x86_64-${SHORT_SHA}"
readonly OUTPUT="$REPO_ROOT/dist/offline-review"
readonly BUILD="$(mktemp -d)"
trap 'rm -rf -- "$BUILD"' EXIT

readonly SOURCE="$BUILD/source"
readonly ROOT="$BUILD/$NAME"
mkdir -p "$SOURCE" "$ROOT/payload/runtime/python" \
  "$ROOT/payload/runtime/site-packages" "$OUTPUT"
git archive "$SOURCE_SHA" | tar -x -C "$SOURCE"

(cd "$SOURCE/ui" && npm ci && npm run build)

uv python install --install-dir "$ROOT/payload/runtime/python" 3.14.5
PYTHON_BIN="$(find "$ROOT/payload/runtime/python" -type f -name python3.14 -perm /111 -print -quit)"
[[ -n "$PYTHON_BIN" ]] || {
  printf 'Bundled Python 3.14 interpreter was not created.\n' >&2
  exit 1
}

uv export --project "$SOURCE/packaging/offline-review" --locked --no-dev \
  --no-emit-project --format requirements-txt \
  --output-file "$ROOT/payload/runtime/requirements.txt"
uv pip install --python "$PYTHON_BIN" \
  --target "$ROOT/payload/runtime/site-packages" \
  --requirements "$ROOT/payload/runtime/requirements.txt"

mkdir -p "$ROOT/payload/src" "$ROOT/payload/config" \
  "$ROOT/payload/ui" "$ROOT/payload/scripts/offline_review"
cp -a "$SOURCE/src/offline_rag" "$ROOT/payload/src/"
cp "$SOURCE/packaging/offline-review/config/base.yaml" "$ROOT/payload/config/base.yaml"
cp -a "$SOURCE/ui/dist/." "$ROOT/payload/ui/"
cp "$SOURCE/scripts/offline_review/launcher.sh" \
  "$ROOT/payload/scripts/offline_review/launcher.sh"
cp "$SOURCE/scripts/offline_review/install.sh" "$ROOT/install.sh"
chmod 0755 "$ROOT/install.sh" "$ROOT/payload/scripts/offline_review/launcher.sh"

# uv installs one version alias as an absolute link into its installation
# directory. Normalize package-internal absolute links before hashing so the
# extracted bundle remains relocatable.
while IFS= read -r -d '' link; do
  resolved="$(realpath -e -- "$link")"
  [[ "$resolved" == "$ROOT"/* ]] || {
    printf 'Bundled runtime contains a link that escapes its package.\n' >&2
    exit 1
  }
  target="$(readlink -- "$link")"
  if [[ "$target" == /* ]]; then
    relative_target="$(realpath --relative-to="$(dirname -- "$link")" "$resolved")"
    ln -sfn -- "$relative_target" "$link"
  fi
done < <(find -P "$ROOT/payload" -type l -print0)

python3 - "$ROOT/RELEASE.json" "$VERSION" "$SOURCE_SHA" <<'PYTHON'
import json
import sys
from pathlib import Path

target, version, source_sha = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
target.write_text(
    json.dumps(
        {
            "schema_version": 1,
            "product": "Seneca Offline Review",
            "source_sha": source_sha,
            "project_version": version,
            "target": "linux-x86_64",
            "python": "3.14.5",
            "ui_source_sha": source_sha,
            "inference": "disabled",
            "network_required_at_install": False,
        },
        indent=2,
        sort_keys=True,
    )
    + "\n",
    encoding="utf-8",
)
PYTHON

(cd "$ROOT" && {
  find -P install.sh RELEASE.json payload -type f -print0 \
    | sort -z | xargs -0 sha256sum
  find -P install.sh RELEASE.json payload -type l -print0 \
    | sort -z | while IFS= read -r -d '' path; do
      printf '%s\t%s\n' "$path" "$(readlink -- "$path")"
    done > SYMLINKS
  sha256sum SYMLINKS
} > SHA256SUMS)
ARCHIVE="$OUTPUT/$NAME.tar.gz"
tar -czf "$ARCHIVE" -C "$BUILD" "$NAME"
(cd "$OUTPUT" && sha256sum "$(basename "$ARCHIVE")" > "$(basename "$ARCHIVE").sha256")
printf 'Package: %s\n' "$ARCHIVE"
printf 'SHA-256: %s\n' "$(sha256sum "$ARCHIVE" | cut -d' ' -f1)"

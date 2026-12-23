#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: ./install.sh

Installs the verified model-free Seneca Offline Review application for Linux
x86-64 / Ubuntu 24.04 WSL2. Installation and review work offline.
EOF
}

if [[ "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  usage
  exit 0
fi
if (($#)); then
  usage >&2
  exit 2
fi
[[ "$(uname -s)" == "Linux" && "$(uname -m)" == "x86_64" ]] || {
  printf 'This package supports Linux x86-64 only.\n' >&2
  exit 1
}

PACKAGE_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
MANIFEST="$PACKAGE_ROOT/SHA256SUMS"
SYMLINK_MANIFEST="$PACKAGE_ROOT/SYMLINKS"
[[ -f "$MANIFEST" && ! -L "$MANIFEST" && -f "$SYMLINK_MANIFEST" \
  && ! -L "$SYMLINK_MANIFEST" ]] || {
  printf 'Package integrity manifest is missing.\n' >&2
  exit 1
}

EXPECTED_LIST="$(mktemp)"
ACTUAL_LIST="$(mktemp)"
STAGE=""
cleanup() {
  [[ -z "$STAGE" || ! -d "$STAGE" ]] || rm -rf -- "$STAGE"
  rm -f -- "$EXPECTED_LIST" "$ACTUAL_LIST"
}
trap cleanup EXIT

while read -r digest relative; do
  [[ "$digest" =~ ^[0-9a-f]{64}$ && -n "$relative" ]] || {
    printf 'Invalid package integrity manifest.\n' >&2
    exit 1
  }
  relative="${relative#\*}"
  case "$relative" in
    install.sh|RELEASE.json|SYMLINKS|payload/*) ;;
    *) printf 'Unexpected package path in integrity manifest.\n' >&2; exit 1 ;;
  esac
  [[ "$relative" != /* && "$relative" != *\\* ]] || {
    printf 'Unsafe path in package integrity manifest.\n' >&2
    exit 1
  }
  IFS='/' read -r -a components <<< "$relative"
  for component in "${components[@]}"; do
    [[ "$component" != ".." && -n "$component" ]] || {
      printf 'Unsafe path in package integrity manifest.\n' >&2
      exit 1
    }
  done
  printf '%s\n' "$relative" >> "$EXPECTED_LIST"
done < "$MANIFEST"

sort -u -o "$EXPECTED_LIST" "$EXPECTED_LIST"
(cd "$PACKAGE_ROOT" && sha256sum --check --strict --status SHA256SUMS) || {
  printf 'Package integrity verification failed; nothing was installed.\n' >&2
  exit 1
}
find -P "$PACKAGE_ROOT" -type f -printf '%P\n' \
  | sed '/^SHA256SUMS$/d' | sort -u > "$ACTUAL_LIST"
while IFS=$'\t' read -r relative target; do
  [[ -n "$relative" && -n "$target" && "$relative" != /* \
    && "$relative" != *\\* && "$target" != /* && "$target" != *\\* ]] || {
    printf 'Invalid package symlink manifest.\n' >&2
    exit 1
  }
  case "$relative" in
    payload/*) ;;
    *) printf 'Unexpected symlink path in package manifest.\n' >&2; exit 1 ;;
  esac
  IFS='/' read -r -a components <<< "$relative"
  for component in "${components[@]}"; do
    [[ "$component" != ".." && -n "$component" ]] || {
      printf 'Unsafe symlink path in package manifest.\n' >&2
      exit 1
    }
  done
  [[ -L "$PACKAGE_ROOT/$relative" \
    && "$(readlink -- "$PACKAGE_ROOT/$relative")" == "$target" ]] || {
    printf 'Package symlinks do not match their integrity manifest.\n' >&2
    exit 1
  }
  printf '%s\n' "$relative" >> "$ACTUAL_LIST"
  printf '%s\n' "$relative" >> "$EXPECTED_LIST"
done < "$SYMLINK_MANIFEST"
sort -u -o "$EXPECTED_LIST" "$EXPECTED_LIST"
sort -u -o "$ACTUAL_LIST" "$ACTUAL_LIST"
cmp -s "$EXPECTED_LIST" "$ACTUAL_LIST" || {
  printf 'Package contents do not match the integrity manifest.\n' >&2
  exit 1
}
while IFS= read -r -d '' link; do
  resolved="$(realpath -e -- "$link")"
  [[ "$resolved" == "$PACKAGE_ROOT"/* ]] || {
    printf 'Package contains a symlink that escapes its installation bundle.\n' >&2
    exit 1
  }
done < <(find -P "$PACKAGE_ROOT" -type l -print0)

python_root="$PACKAGE_ROOT/payload/runtime/python"
python_bin="$(find "$python_root" -type f -name python3.14 -perm /111 -print -quit)"
[[ -n "$python_bin" ]] || {
  printf 'Package Python runtime is missing.\n' >&2
  exit 1
}
source_sha="$(sed -nE 's/^[[:space:]]*"source_sha": "([0-9a-f]{40})",?$/\1/p' \
  "$PACKAGE_ROOT/RELEASE.json")"
[[ "$source_sha" =~ ^[0-9a-f]{40}$ ]] || {
  printf 'Package release identity is invalid.\n' >&2
  exit 1
}

DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
BIN_HOME="${XDG_BIN_HOME:-$HOME/.local/bin}"
REVIEW_ROOT="$DATA_HOME/seneca/offline-review"
RELEASES_DIR="$REVIEW_ROOT/releases"
RELEASE_DIR="$RELEASES_DIR/$source_sha"
APP_LINK="$REVIEW_ROOT/app"

if systemctl --user is-active --quiet seneca-offline-review.service 2>/dev/null; then
  printf 'Offline Review is running. Stop it before installing a different release; the service was left untouched.\n' >&2
  exit 1
fi
if [[ -e "$APP_LINK" && ! -L "$APP_LINK" ]]; then
  printf 'Refusing to replace the existing Offline Review application directory.\n' >&2
  exit 1
fi
if [[ -L "$REVIEW_ROOT" || -L "$RELEASES_DIR" \
  || -L "$REVIEW_ROOT/data" || -L "$REVIEW_ROOT/models" ]]; then
  printf 'Refusing symlinked reviewer application/data roots; verify the isolated paths first.\n' >&2
  exit 1
fi

mkdir -p "$REVIEW_ROOT/data" "$REVIEW_ROOT/models" "$RELEASES_DIR" "$BIN_HOME"
if [[ -L "$RELEASE_DIR" ]]; then
  printf 'A symlinked release path already exists at %s; it was left untouched.\n' "$RELEASE_DIR" >&2
  exit 1
fi
if [[ -e "$RELEASE_DIR" ]]; then
  installed_sha="$(sed -nE 's/^[[:space:]]*"source_sha": "([0-9a-f]{40})",?$/\1/p' \
    "$RELEASE_DIR/RELEASE.json" 2>/dev/null || true)"
  installed_python="$(find "$RELEASE_DIR/runtime/python" -type f \
    -name python3.14 -perm /111 -print -quit 2>/dev/null || true)"
  [[ "$installed_sha" == "$source_sha" && -n "$installed_python" \
    && -x "$installed_python" ]] || {
    printf 'A conflicting or incomplete release already exists at %s; it was left untouched.\n' "$RELEASE_DIR" >&2
    exit 1
  }
else
  STAGE="$RELEASES_DIR/.install-$source_sha-$$"
  [[ ! -e "$STAGE" && ! -L "$STAGE" ]] || {
    printf 'A package installation staging path already exists; it was left untouched.\n' >&2
    exit 1
  }
  mkdir "$STAGE"
  cp -a "$PACKAGE_ROOT/payload/." "$STAGE/"
  cp "$PACKAGE_ROOT/RELEASE.json" "$STAGE/RELEASE.json"
  [[ -f "$STAGE/config/base.yaml" && -x "$STAGE/scripts/offline_review/launcher.sh" ]] || {
    printf 'Package payload is incomplete; removing only the new staging directory.\n' >&2
    exit 1
  }
  mv -- "$STAGE" "$RELEASE_DIR"
  STAGE=""
fi

link_stage="$REVIEW_ROOT/.app-$source_sha-$$"
ln -s "releases/$source_sha" "$link_stage"
mv -Tf -- "$link_stage" "$APP_LINK"

COMMAND="$BIN_HOME/seneca-offline-review"
LAUNCH_NAME="seneca-offline-review"
CREATE_LAUNCHER=0
if [[ -e "$COMMAND" || -L "$COMMAND" ]]; then
  if [[ -f "$COMMAND" ]] \
    && grep -q 'SENECA_OFFLINE_REVIEW_LAUNCHER' "$COMMAND" 2>/dev/null; then
    CREATE_LAUNCHER=0
  else
    LAUNCH_NAME="seneca-offline-review-${source_sha:0:12}"
    COMMAND="$BIN_HOME/$LAUNCH_NAME"
    if [[ -e "$COMMAND" || -L "$COMMAND" ]]; then
      if [[ ! -f "$COMMAND" ]] \
        || ! grep -q 'SENECA_OFFLINE_REVIEW_LAUNCHER' "$COMMAND" 2>/dev/null; then
        printf 'A conflicting launcher already exists at %s; it was left untouched.\n' "$COMMAND" >&2
        exit 1
      fi
    else
      CREATE_LAUNCHER=1
    fi
  fi
else
  CREATE_LAUNCHER=1
fi
if [[ "$CREATE_LAUNCHER" == 1 ]]; then
  cat > "$COMMAND" <<'COMMAND_SCRIPT'
#!/usr/bin/env bash
# SENECA_OFFLINE_REVIEW_LAUNCHER
set -euo pipefail
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
exec "$DATA_HOME/seneca/offline-review/app/scripts/offline_review/launcher.sh" "$@"
COMMAND_SCRIPT
  chmod 0755 "$COMMAND"
fi

SENECA_COMMAND="$BIN_HOME/seneca"
CREATED_SENECA_COMMAND=0
if [[ ! -e "$SENECA_COMMAND" && ! -L "$SENECA_COMMAND" ]]; then
  cat > "$SENECA_COMMAND" <<'COMMAND_SCRIPT'
#!/usr/bin/env bash
# SENECA_OFFLINE_REVIEW_COMMAND
set -euo pipefail
if [[ "${1:-}" != "offline-review" ]]; then
  printf 'This installation provides only `seneca offline-review`.\n' >&2
  exit 2
fi
shift
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
exec "$DATA_HOME/seneca/offline-review/app/scripts/offline_review/launcher.sh" "$@"
COMMAND_SCRIPT
  chmod 0755 "$SENECA_COMMAND"
  CREATED_SENECA_COMMAND=1
fi

printf 'Seneca Offline Review %s is installed.\n' "$source_sha"
printf 'Persistent reviewer work is preserved at %s/data\n' "$REVIEW_ROOT"
if [[ "$CREATED_SENECA_COMMAND" == 1 ]]; then
  printf 'Launch with: %s/seneca offline-review\n' "$BIN_HOME"
else
  printf 'Launch with: %s/%s start\n' "$BIN_HOME" "$LAUNCH_NAME"
fi

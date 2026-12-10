#!/usr/bin/env bash
set -euo pipefail

readonly DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
readonly APP_DIR="$DATA_HOME/seneca/offline-review/app"
readonly REVIEW_ROOT="$DATA_HOME/seneca/offline-review"
readonly SERVICE="seneca-offline-review.service"
readonly URL="http://127.0.0.1:48670"
readonly PYTHON="$(find "$APP_DIR/runtime/python" -type f -name python3.14 -perm /111 -print -quit)"
readonly PYTHONPATH_VALUE="$APP_DIR/runtime/site-packages:$APP_DIR/src"

usage() {
  cat <<'EOF'
Usage: seneca offline-review [start|stop|status]

Starts the loopback-only, model-free Gold Lab reviewer and opens its browser.
Review assignments and saved progress remain under the review-only data root.
EOF
}

action="${1:-start}"
case "$action" in
  start|stop|status) ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    exit 2
    ;;
esac

[[ -x "$PYTHON" && -d "$APP_DIR/src/offline_rag" ]] || {
  printf 'Offline Review is not installed at %s. Reinstall the verified package.\n' "$APP_DIR" >&2
  exit 1
}

if [[ "$action" == "stop" ]]; then
  exec systemctl --user stop "$SERVICE"
fi
if [[ "$action" == "status" ]]; then
  exec systemctl --user status --no-pager "$SERVICE"
fi

if systemctl --user is-active --quiet "$SERVICE"; then
  if ! "$PYTHON" - "$URL" "$APP_DIR/RELEASE.json" <<'PYTHON'
import json
import sys
from urllib.request import urlopen

base_url, release_path = sys.argv[1:]
with open(release_path, encoding="utf-8") as handle:
    expected = json.load(handle)["source_sha"]
with urlopen(base_url + "/v1/runtime/revision", timeout=2) as response:
    actual = json.load(response).get("source_sha")
if actual != expected:
    raise SystemExit("A different Offline Review release is already running.")
PYTHON
  then
    printf 'The reviewer service is active with a different or unverifiable release; it was left untouched.\n' >&2
    exit 1
  fi
else
  if ! command -v systemd-run >/dev/null || ! systemctl --user show-environment >/dev/null 2>&1; then
    printf 'A systemd user manager is required. Enable it for this Linux user, then retry.\n' >&2
    exit 1
  fi
  mkdir -p "$REVIEW_ROOT/data" "$REVIEW_ROOT/models"
  systemd-run --user --unit="$SERVICE" --collect \
    --property="WorkingDirectory=$APP_DIR" \
    --setenv=OFFLINE_RAG_REVIEW_ONLY=1 \
    --setenv=OFFLINE_RAG_STRICT_OFFLINE=true \
    --setenv=OFFLINE_RAG_HTTP_HOST=127.0.0.1 \
    --setenv=OFFLINE_RAG_HTTP_PORT=48670 \
    --setenv="OFFLINE_RAG_CONFIG=$APP_DIR/config/base.yaml" \
    --setenv="OFFLINE_RAG_DATA_DIR=$REVIEW_ROOT/data" \
    --setenv="OFFLINE_RAG_MODELS_DIR=$REVIEW_ROOT/models" \
    --setenv="OFFLINE_RAG_UI_DIR=$APP_DIR/ui" \
    --setenv="PYTHONPATH=$PYTHONPATH_VALUE" \
    --setenv="SENECA_SOURCE_SHA=$("$PYTHON" -c 'import json,sys; print(json.load(open(sys.argv[1]))["source_sha"])' "$APP_DIR/RELEASE.json")" \
    "$PYTHON" -m offline_rag.api.server
fi

"$PYTHON" - "$URL" <<'PYTHON'
import json
import sys
import time
from urllib.request import urlopen

base_url = sys.argv[1]
for _ in range(50):
    try:
        with urlopen(base_url + "/health/ready", timeout=1) as response:
            if json.load(response).get("status") == "ready":
                break
    except (OSError, ValueError):
        pass
    time.sleep(0.2)
else:
    raise SystemExit("Offline Review did not become ready. Run `seneca offline-review status`.")

with urlopen(base_url + "/v1/gold-lab/portable-assignments", timeout=1) as response:
    if json.load(response).get("review_only") is not True:
        raise SystemExit("The running service did not confirm review-only mode.")
PYTHON

if command -v xdg-open >/dev/null && xdg-open "$URL/gold-lab"; then
  exit 0
fi
if command -v explorer.exe >/dev/null; then
  explorer.exe "$URL/gold-lab"
else
  printf 'Open %s/gold-lab in your browser.\n' "$URL"
fi

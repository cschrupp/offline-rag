# Seneca 7yk — Model-free Offline Review package

This package is for experts who receive a portable Gold Lab assignment file.
It runs the existing Seneca review-only API, interface, Games and assignment
services. It does not include a scientist installation, corpus, index, model,
inference provider configuration, or inference-capable runtime dependencies.

## Supported host and exchange

- Ubuntu 24.04 x86-64 or Ubuntu 24.04 under WSL2 x86-64.
- No Git checkout, Node.js, Ollama, inference model, Seneca source workspace,
  document index, or network is required on the review computer.
- The scientist sends the matching assignment package through the approved
  file-transfer method. The expert returns the exported response file the same
  way. This is file exchange, not network service exposure.
- Verify the detached SHA-256 file before extraction:

  ```bash
  sha256sum -c seneca-offline-review-*.tar.gz.sha256
  tar -xzf seneca-offline-review-*.tar.gz
  cd seneca-offline-review-*
  ./install.sh
  ```

The installer uses only files in the verified package. It does not download
Python, dependencies, models, or application resources. Its embedded Python
3.14 runtime and the small, locked HTTP/UI/configuration dependency set are
installed with the package. Installation verifies the package's internal
checksums and rejects unexpected paths and escaping symlinks.

## Launch and review

Add `~/.local/bin` to `PATH` if needed, then run:

```bash
seneca offline-review
```

The reviewer service binds only to `127.0.0.1:48670`. It starts in the
review-only mode and opens `http://127.0.0.1:48670/gold-lab`. If another
`seneca` command already occupies `~/.local/bin/seneca`, the installer leaves
it untouched and installs `seneca-offline-review` instead. The dedicated
command supports `start`, `status`, and `stop`.

In Gold Lab, choose **My review assignments**, import the assignment file, and
open or resume the imported run. The reviewer can complete the assigned
Question Check and evidence Games, correct judgments, and resume later. When
finished, export the response file and return it to the scientist. Only the
scientist imports that response into the originating Review Run. Assignment
and response identity checks remain enforced on both installations.

## Data and privacy

Imported assignments and progress persist under:

```text
~/.local/share/seneca/offline-review/data
```

The installer keeps prior versioned application releases and does not remove
or rewrite this data during install or upgrade. Keep the folder when resuming
review. Removing it deletes the local reviewer's assignments and saved work.

The package uses an empty review-only models path, disables generation and
authoring, does not mount scientist workspace/query/ingestion APIs, and does
not connect to an inference provider. Do not expose port 48670 outside
loopback. Return only the exported response file to the assigned scientist.

## Build and qualification

Build from a clean committed candidate using:

```bash
scripts/offline_review/build_package.sh
```

The builder requires Node.js 22 and uv 0.11.18. It records the exact source and
frontend revision in `RELEASE.json`, compiles the UI from that source, embeds
the Python runtime and locked review dependencies, and emits an archive plus a
SHA-256 sidecar under `dist/offline-review/`.

Qualification must be run against the built archive in a separate XDG data
root with network unavailable: install it; start the reviewer service; import
a valid assignment; complete representative Games; stop and restart; verify
the assignment and progress remain; export a response; and confirm that
tampered, substituted, duplicate, and cross-run packages are rejected without
partial publication. Confirm the scientist data root and frozen scientific
records remain unchanged. The application tests separately qualify canonical
assignment custody, judgment corrections, idempotency, blinded contents, and
response-import semantics.

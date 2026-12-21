#!/bin/bash
# Double-click from Finder or run from the repository. This never installs packages.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="$PWD/.venv/bin:$PATH:/opt/homebrew/bin:/usr/local/bin"
if [[ ! -f src/native/build/libpaint_adapter.dylib && ! -f src/native/build/libpaint_adapter.so ]]; then
    bash scripts/build_adapter.sh
fi
exec python3 -m examples.pond.studio "$@"

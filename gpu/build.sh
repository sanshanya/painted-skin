#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Let Cargo create its own target directory and cache marker before writing
# the recorder beside the worker. A pre-existing unmarked target is protected
# from cargo clean.
cargo build --locked --manifest-path gpu/Cargo.toml --target-dir gpu/target "$@"
prefix="${LIBMYPAINT_PREFIX:-}"
if [[ "$(uname)" == Darwin ]]; then
    prefix="${prefix:-$(brew --prefix libmypaint)}"
    mode=-dynamiclib
else
    mode=-shared
fi
if [[ -n "$prefix" ]]; then
    flags=("-I$prefix/include/libmypaint")
else
    read -r -a flags <<< "$(pkg-config --cflags libmypaint)"
fi
"${CC:-cc}" -O2 -fPIC "$mode" gpu/tap.c "${flags[@]}" -o gpu/target/tap.so

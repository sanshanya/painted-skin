#!/usr/bin/env bash
# Build the thin ctypes bridge to Homebrew libmypaint (macOS arm64).
set -euo pipefail
cd "$(dirname "$0")/.."
PREFIX="${LIBMYPAINT_PREFIX:-/opt/homebrew/opt/libmypaint}"
OUT="src/native/build/libpaint_adapter.dylib"
mkdir -p "$(dirname "$OUT")"
clang -O2 -fPIC -dynamiclib \
  -I"$PREFIX/include/libmypaint" \
  -L"$PREFIX/lib" -lmypaint \
  -Wl,-rpath,"$PREFIX/lib" \
  -o "$OUT" src/native/paint_adapter.c
echo "built $OUT"
shasum -a 256 "$OUT" "$PREFIX/lib/libmypaint.0.dylib"

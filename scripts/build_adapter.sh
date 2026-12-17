#!/usr/bin/env bash
# Build against libmypaint 1.6.x. Do not check native binaries into Git.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p src/native/build
prefix="${LIBMYPAINT_PREFIX:-}"
if [[ -z "$prefix" && "$(uname)" == Darwin ]]; then
    prefix="$(brew --prefix libmypaint)"
fi
if [[ -n "$prefix" ]]; then
    flags=("-I$prefix/include/libmypaint" "-L$prefix/lib" -lmypaint "-Wl,-rpath,$prefix/lib")
else
    pkg-config --exists libmypaint
    read -r -a flags <<< "$(pkg-config --cflags --libs libmypaint)"
fi
case "$(uname)" in
    Darwin) mode=-dynamiclib; extension=dylib ;;
    Linux) mode=-shared; extension=so ;;
    *) echo 'Use macOS or Linux to build the native adapter.' >&2; exit 1 ;;
esac
out="src/native/build/libpaint_adapter.$extension"
"${CC:-cc}" -O2 -fPIC "$mode" src/native/paint_adapter.c "${flags[@]}" -lm -o "$out"
echo "built $out"
# The portrait renderer composites only pixels touched by the current stroke.
"${CC:-cc}" -O3 -fPIC "$mode" src/native/film_region.c "${flags[@]}" -lm -o "src/native/build/film_region.$extension"

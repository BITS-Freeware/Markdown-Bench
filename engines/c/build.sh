#!/bin/sh
# Builds the three C harnesses from the sources tools/fetch_sources.py puts
# under SOURCES_DIR (default: dl/), each at its project's release.
#
# -O3 -DNDEBUG is what each project's CMake Release build uses; -flto is
# added because the Rust harness is built with link-time optimization too
# (it is worth about 10% to cmark and cmark-gfm).
#
# cmark and cmark-gfm write a few headers at configure time (version, export
# macros, and for cmark-gfm config.h). generated/ holds them as CMake writes
# them on x86-64 Linux for these releases, so the build needs no CMake; the
# checks below stop the build when a release and its headers do not match.
#
# Usage: build.sh [SOURCES_DIR]
set -eu
CMARK_VERSION=0.31.2
CMARK_GFM_VERSION=0.29.0.gfm.13
cd "$(dirname "$0")"
DL=${1:-../../dl}
CM=$DL/cmark/src
G=$DL/cmark-gfm
M=$DL/md4c/src
F="-O3 -DNDEBUG -g -flto"
grep -q "\"$CMARK_VERSION\"" generated/cmark/cmark_version.h
grep -q "VERSION $CMARK_VERSION)" "$DL/cmark/CMakeLists.txt"
grep -q "\"$CMARK_GFM_VERSION\"" generated/cmark-gfm/cmark-gfm_version.h
grep -q "PROJECT_VERSION_GFM ${CMARK_GFM_VERSION##*.})" "$G/CMakeLists.txt"
sources() { # every .c file of a directory but the command-line program
  for file in "$1"/*.c; do
    [ "${file##*/}" = main.c ] || printf '%s\n' "$file"
  done
}
# shellcheck disable=SC2046,SC2086  # the flag and file lists are meant to split
gcc $F -DENGINE_CMARK -DCMARK_STATIC_DEFINE -Igenerated/cmark -I"$CM" harness.c $(sources "$CM") -o cmark-bench
# shellcheck disable=SC2046,SC2086
gcc $F -DENGINE_CMARK_GFM -DCMARK_GFM_STATIC_DEFINE -DCMARK_GFM_EXTENSIONS_STATIC_DEFINE \
  -Igenerated/cmark-gfm -I"$G/src" -I"$G/extensions" harness.c $(sources "$G/src") "$G"/extensions/*.c -o cmark-gfm-bench
# shellcheck disable=SC2086
gcc $F -DENGINE_MD4C -I"$M" harness.c "$M/md4c.c" "$M/md4c-html.c" "$M/entity.c" -o md4c-bench

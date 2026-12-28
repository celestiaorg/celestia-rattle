#!/usr/bin/env bash
# Copy the sources to a folder as plain Rust, for rustc. Usage: rust-source.sh OUT
# The sources use the Rust dialect of Rattle, so only the dialect attribute,
# the target, the contracts and the file suffix must change. Each clause of a
# contract and each invariant of a type is on a line of its own.
set -euo pipefail
cp -r "$(dirname "$0")/src/." "$1"
for file in "$1"/*.rt; do
    sed -E '/^#!\[(dialect|targets)\(/d; /^ghost \{.*\};$/d; /^ *ghost [a-z_]+: \{.*\},$/d; /^ *(requires|ensures) .*\}$/d; /^ *#\[total\]$/d' \
        "$file" >"${file%.rt}.rs"
    rm "$file"
done

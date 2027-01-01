#!/usr/bin/env bash
# Copy the sources to a folder as plain Rust, for rustc. Usage: rust-source.sh OUT
# The sources use the Rust dialect of Rattle, so only the dialect attribute,
# the target, the contracts and the file suffix must change. Each clause of a
# contract, each invariant of a type and each law of an impl is on a line of
# its own. A `//test:` comment holds a line for the tests only, because Rattle
# allows `cfg(test)` on whole items only. The file os.rustc takes the place of os.rt.
set -euo pipefail
cp -r "$(dirname "$0")/src/." "$1"
for file in "$1"/*.rt; do
    sed -E '/^#!\[(dialect|targets)\(/d; /^#!\[never_panics\]$/d; /^ghost \{.*\};$/d; /^ *ghost [a-z_]+: \{.*\},$/d; /^ *ghost [a-z_]+ = \{.*\};$/d; /^ *(requires|ensures|total_if|panics_only_if) .*\}$/d; /^ *#\[(total|never_panics)\]$/d; s|^( *)//test: |\1#[cfg(test)] |' \
        "$file" >"${file%.rt}.rs"
    rm "$file"
done
mv "$1/os.rustc" "$1/os.rs"

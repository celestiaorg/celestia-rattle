#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
# Keep the previous binary available to concurrent test readers.
mkdir -p target
output=$(mktemp -d target/build.XXXXXXXX)
trap 'rm -f "$output/celestia"; rmdir "$output"' EXIT
if [[ -n ${RATTLE_HOME:-} ]]; then
    deps=()
    for c in core os access heap global alloc std; do
        deps+=("$c=$RATTLE_HOME/bazel-bin/library/$c/$c.rti")
    done
    "$RATTLE_HOME/build/rattle" build --unproved --crate-name celestia --output "$output/celestia" \
        --library-crates core,os,access,heap,global,alloc,std "${deps[@]}" celestia=src/main.rt,core,std
else
    rattlec src/main.rt -o "$output/celestia"
fi
mv -f "$output/celestia" ./celestia

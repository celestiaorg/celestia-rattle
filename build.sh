#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
if [[ -n ${RATTLE_HOME:-} ]]; then
    deps=()
    for c in core os access heap global alloc std; do
        deps+=("$c=$RATTLE_HOME/bazel-bin/library/$c/$c.rti")
    done
    exec "$RATTLE_HOME/build/rattle" build --unproved --crate-name celestia --output celestia \
        --library-crates core,os,access,heap,global,alloc,std "${deps[@]}" celestia=src/main.rt,core,std
fi
exec rattlec src/main.rt -o ./celestia

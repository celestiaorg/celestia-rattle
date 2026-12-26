#!/usr/bin/env bash
# Build the erasure coding of celestia-rs for tests/recovery.py.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
rustc --edition=2024 -O --crate-name leopard --crate-type lib \
    "${CELESTIA_RS:-../celestia-rs}/crates/tier-1-protocol-types/leopard/src/lib.rs" \
    -o target/libleopard.rlib
rustc --edition=2024 -O --extern leopard=target/libleopard.rlib tests/leopard.rs -o target/leopard_oracle

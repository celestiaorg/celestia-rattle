#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
mkdir -p target
rustc --edition=2024 -O --crate-name leopard --crate-type lib \
    "${CELESTIA_RS:-../celestia-rs}/crates/tier-1-protocol-types/leopard/src/lib.rs" \
    -o target/libleopard.rlib
rustc --edition=2024 -O --extern leopard=target/libleopard.rlib tests/leopard.rs -o target/reference
python3 - <<'PY'
import random
import subprocess
rng = random.Random(42)
for n in [1, 2, 4, 8, 16, 32, 64, 128]:
    ods = rng.randbytes(n*n*512)
    expected = subprocess.check_output(["target/reference"], input=ods)
    actual = subprocess.check_output(["./celestia", "extend"], input=ods)
    if actual != expected:
        raise SystemExit(f"Mismatch at width {n}")
    print(f"Matched {n}x{n} square ({len(actual)} extended bytes)")
PY
python3 tests/recovery.py

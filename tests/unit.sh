#!/usr/bin/env bash
# Run the #[test] functions of the P2P modules. The sources are renamed copies
# compiled by rustc, so this checks behaviour, not the Rattle build itself.
set -euo pipefail
cd "$(dirname "$0")/.."
out=target/unit
mkdir -p "$out/src"
[ -f target/verify/release/libcelestia_verifier.a ] || cargo build --locked --release \
    --manifest-path verifier/Cargo.toml --target-dir target/verify
rm -rf "$out/src" && mkdir "$out/src"
./rust-source.sh "$out/src"
read -ra extra <<<"${EXTRA_FLAGS-}"
rustc --test --edition 2024 -Awarnings "${extra[@]}" -C codegen-units=16 -C link-arg=-Wl,--allow-multiple-definition \
    "$out/src/signed.rs" -L target/verify/release -l static=celestia_verifier -o "$out/tests"
# A failed assertion aborts, as it does under Rattle, so print as it happens.
"$out/tests" --nocapture "$@"

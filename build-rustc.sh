#!/usr/bin/env bash
# Build both executables with rustc, from the copy that rust-source.sh makes.
# Use this for fast checks. Releases use build.sh and build-signed.sh.
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
cargo build --locked --release --manifest-path verifier/Cargo.toml --target-dir target/verify
mkdir -p target
work=$(mktemp -d target/rustc.XXXXXXXX)
trap 'rm -rf "$root/$work"' EXIT
./rust-source.sh "$work"
read -ra extra <<<"${EXTRA_FLAGS-}"
flags=(--edition 2024 -A warnings "${extra[@]}" -C opt-level="${OPT_LEVEL:-2}" -C codegen-units=16)
# Both Rust standard libraries define the same runtime symbols.
rustc "${flags[@]}" -C link-arg=-Wl,--allow-multiple-definition "$work/signed.rs" \
    -L target/verify/release -l static=celestia_verifier -o "$work/signed" &
signed=$!
rustc "${flags[@]}" "$work/main.rs" -o "$work/main"
wait "$signed"
mv -f "$work/main" celestia
mv -f "$work/signed" target/celestia-signed

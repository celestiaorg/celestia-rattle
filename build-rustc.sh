#!/usr/bin/env bash
# Build both executables with rustc. The sources use the Rust dialect of
# Rattle, so only the dialect attribute and the file suffix must change.
# Use this for fast checks. Releases use build.sh and build-signed.sh.
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
cargo build --locked --release --manifest-path verifier/Cargo.toml --target-dir target/verify
mkdir -p target
work=$(mktemp -d target/rustc.XXXXXXXX)
trap 'rm -rf "$root/$work"' EXIT
cp -r src/. "$work"
for file in "$work"/*.rt; do
    grep -v '^#!\[dialect' "$file" >"${file%.rt}.rs"
done
flags=(--edition 2024 -A warnings -C opt-level="${OPT_LEVEL:-2}" -C codegen-units=16)
# Both Rust standard libraries define the same runtime symbols.
rustc "${flags[@]}" -C link-arg=-Wl,--allow-multiple-definition "$work/signed.rs" \
    -L target/verify/release -l static=celestia_verifier -o "$work/signed" &
signed=$!
rustc "${flags[@]}" "$work/main.rs" -o "$work/main"
wait "$signed"
mv -f "$work/main" celestia
mv -f "$work/signed" target/celestia-signed

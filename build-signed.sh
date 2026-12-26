#!/usr/bin/env bash
# Link the optional RustCrypto verifier using Rattle's C ABI image adapter.
set -euo pipefail
cd "$(dirname "$0")"
lib=${RATTLE_LIB:-$(dirname "$(realpath "$(command -v rattlec)")")/../rattle/lib}
build=target/signed
mkdir -p "$build"
cargo build --locked --release --manifest-path verifier/Cargo.toml --target-dir target/verify
common=(--crate-name app --library-crates core,os,access,heap,global,alloc,std)
# RATTLE_LEVEL= gives a development build, which compiles faster.
read -ra level <<<"${RATTLE_LEVEL--O3 --threads $(nproc)}"
deps=()
objects=()
exports=()
for c in core os access heap global alloc std; do
    deps+=(--interface "$lib/$c.rti" --codegen-interface "$lib/$c.rtc")
    rattle object "${level[@]}" --crate-name "$c" --output "$build/$c.rto" "$lib/$c.rtb" "${exports[@]}"
    objects+=("$build/$c.rto")
    exports+=("$lib/$c.rtg")
done
rattle bodies "${common[@]}" "${deps[@]}" --output "$build/app.rtb" src/signed.rt
rattle object "${level[@]}" "${common[@]}" --output "$build/app.rto" "$build/app.rtb" "${exports[@]}"
objects+=("$build/app.rto")
rattle imports --crate-name app --output "$build/imports.o" "${objects[@]}"
cc "$build/imports.o" target/verify/release/libcelestia_verifier.a -ldl -lpthread -lm -o "$build/image"
rattle link --unproved --crate-name app --output "$build/celestia-signed" --image "$build/image" "${objects[@]}"
mv -f "$build/celestia-signed" target/celestia-signed

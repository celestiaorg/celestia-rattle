#!/usr/bin/env bash
# Measure which lines the tests run. Usage: tests/coverage.sh [JOBS]
# Needs what run_all.py needs, and the llvm-tools component of rustup. It
# replaces both executables: run build-rustc.sh when you are done.
# A counted executable is slower, so a test that depends on time can fail.
set -euo pipefail
cd "$(dirname "$0")/.."
out=$PWD/target/coverage
rm -rf "$out" && mkdir -p "$out"
llvm=$(rustc --print sysroot)/lib/rustlib/$(rustc -vV | sed -n 's/^host: //p')/bin
# Counters in a mapped file survive when a test kills the node.
export EXTRA_FLAGS="-C instrument-coverage -C llvm-args=-runtime-counter-relocation"
export LLVM_PROFILE_FILE="$out/%c%8m.profraw"
./build-rustc.sh
failed=0
bash tests/unit.sh --test-threads=1 || failed=1
python3 tests/run_all.py "$@" || failed=1
"$llvm/llvm-profdata" merge -sparse "$out"/*.profraw -o "$out/all.profdata"
for program in celestia target/celestia-signed target/unit/tests; do
    "$llvm/llvm-cov" export "$program" -instr-profile="$out/all.profdata" \
        -format=lcov >"$out/$(basename "$program").lcov"
done
python3 tests/coverage_report.py "$out"/*.lcov
exit "$failed"

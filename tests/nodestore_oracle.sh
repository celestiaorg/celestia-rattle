#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")
(cd "$ref" && CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked -p nodestore -p blocksync -p consensus --message-format=json) >target/nodestore.jsonl
python3 - <<'PY'
import json, subprocess
libs = {}
for line in open('target/nodestore.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            if f.endswith('.rlib'):
                libs[artifact['target']['name']] = f
args = ['rustc','--edition=2024','tests/nodestore_oracle.rs','-o','target/nodestore_oracle']
for name in ['ctypes','nodestore','blocksync','consensus','prost','kvdb']:
    args.extend(['--extern', name+'='+libs[name], '-L', 'dependency='+libs[name].rsplit('/',1)[0]])
subprocess.run(args,check=True)
PY

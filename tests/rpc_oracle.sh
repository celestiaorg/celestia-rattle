#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")
(cd "$ref" && CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked -p rpc --message-format=json) >target/rpc.jsonl
python3 - <<'PY'
import json, subprocess
libs = {}
folders = {}
for line in open('target/rpc.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            if f.endswith('.rlib'):
                libs[artifact['target']['name']] = f
            if f.endswith(('.rlib', '.rmeta', '.so')):
                folders[f.rsplit('/',1)[0]] = None
args = ['rustc','--edition=2024','tests/rpc_oracle.rs','-o','target/rpc_oracle']
# Recent Cargo releases give every crate its own output directory.
for folder in folders:
    args.extend(['-L', 'dependency='+folder])
for name in ['ctypes','rpc','prost','kvdb','nodestore']:
    args.extend(['--extern', name+'='+libs[name]])
subprocess.run(args,check=True)
PY

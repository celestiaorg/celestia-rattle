#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")
(cd "$ref" && CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked -p nodestore -p blocksync -p consensus --message-format=json) >target/nodestore.jsonl
(cd "$ref" && cargo metadata --locked --format-version=1) >target/nodestore_metadata.json
python3 - <<'PY'
import json, subprocess
# The graph holds two prost releases. Link the one that ctypes implements.
nodes = json.load(open('target/nodestore_metadata.json'))['resolve']['nodes']
prost = next(d['pkg'] for n in nodes for d in n['deps']
             if d['name'] == 'prost' and '/ctypes#' in n['id'])
libs = {}
folders = {}
for line in open('target/nodestore.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            other = artifact['target']['name'] == 'prost' and artifact['package_id'] != prost
            if f.endswith('.rlib') and not other:
                libs[artifact['target']['name']] = f
            if f.endswith(('.rlib', '.rmeta', '.so')):
                folders[f.rsplit('/',1)[0]] = None
args = ['rustc','--edition=2024','tests/nodestore_oracle.rs','-o','target/nodestore_oracle']
# Recent Cargo releases give every crate its own output directory.
for folder in folders:
    args.extend(['-L', 'dependency='+folder])
for name in ['ctypes','nodestore','blocksync','consensus','prost','kvdb']:
    args.extend(['--extern', name+'='+libs[name]])
subprocess.run(args,check=True)
PY

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")
(cd "$ref" && CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked -p privval --message-format=json) >target/privval.jsonl
python3 - <<'PY'
import json, subprocess
libs = {}
for line in open('target/privval.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            if f.endswith('.rlib'):
                libs[artifact['target']['name']] = f
args = ['rustc','--edition=2024','tests/privval_oracle.rs','-o','target/privval_oracle']
for name in ['ctypes','privval','prost','celestia_core_proto']:
    args.extend(['--extern', name+'='+libs[name], '-L', 'dependency='+libs[name].rsplit('/',1)[0]])
subprocess.run(args,check=True)
PY

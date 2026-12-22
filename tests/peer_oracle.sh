#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")
(cd "$ref" && CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked -p blocksync -p mempool --message-format=json) >target/peer.jsonl
python3 - <<'PY'
import json, subprocess
libs = {}
for line in open('target/peer.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            if f.endswith('.rlib'):
                libs[artifact['target']['name']] = f
args = ['rustc','--edition=2024','tests/peer_oracle.rs','-o','target/peer_oracle']
for name in ["mempool","blocksync","nodestore","kvdb","p2p","tokio","prost","celestia_core_proto"]:
    args.extend(['--extern', name+'='+libs[name], '-L', 'dependency='+libs[name].rsplit('/',1)[0]])
subprocess.run(args,check=True)
PY

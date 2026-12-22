#!/usr/bin/env bash
# Link the reference REST modules to the same in-memory app as tests/oracle.sh.
set -euo pipefail
cd "$(dirname "$0")/.."
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")/crates/tier-4-runtime/api-server/src
mkdir -p target
{
    printf '#[path="%s/rest.rs"] mod rest;\n#[path="%s/jsonpb.rs"] mod jsonpb;\n' "$ref" "$ref"
    sed -n '/^pub const BLOCK_HEIGHT_HEADER/p; /^pub fn parse_height/,/^struct Unary {/ { /^struct Unary {/!p; }; /^pub fn body_bytes/,/^}/p' "$ref/lib.rs"
} >target/rest_reference.rs
python3 - <<'PY'
import json, subprocess
libs = {}
for line in open('target/artifacts.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            if f.endswith('.rlib'):
                libs[artifact['target']['name']] = f
args = ['rustc','--edition=2024','tests/rest_oracle.rs','-o','target/rest_oracle']
for name in ['app','abci_server','celestia_core_proto','prost','celestia_proto','grpc_query','sdk','serde_json','gostr','math']:
    args.extend(['--extern',name+'='+libs[name],'-L','dependency='+libs[name].rsplit('/',1)[0]])
subprocess.run(args,check=True)
PY

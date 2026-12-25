#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p target
ref=$(realpath "${CELESTIA_RS:-../celestia-rs}")
(cd "$ref" && CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked --no-default-features -p app --message-format=json) >target/artifacts.jsonl
python3 - <<'PY'
import json, subprocess
libs = {}
folders = {}
for line in open('target/artifacts.jsonl'):
    artifact = json.loads(line)
    if artifact['reason'] == 'compiler-artifact':
        for f in artifact['filenames']:
            if f.endswith('.rlib'):
                libs[artifact['target']['name']] = f
            if f.endswith(('.rlib', '.rmeta', '.so')):
                folders[f.rsplit('/',1)[0]] = None
args = ['rustc','--edition=2024','tests/oracle.rs','-o','target/oracle']
# Recent Cargo releases give every crate its own output directory.
for folder in folders:
    args.extend(['-L', 'dependency='+folder])
for name in ['app','abci_server','celestia_core_proto','prost','celestia_proto','x_auth','grpc_query']:
    args.extend(['--extern', name+'='+libs[name]])
subprocess.run(args,check=True)
args[2] = "tests/bank_oracle.rs"
args[4] = "target/bank_oracle"
for name in ["sdk","kvstore","x_fibre","x_blob","x_minfee","x_ante","x_staking","x_distribution","x_slashing","x_bank","x_mint","multistore","serde_json"]:
    args.extend(["--extern",name+"="+libs[name]])
subprocess.run(args,check=True)
args[2]="tests/text_oracle.rs"
args[4]="target/text_oracle"
subprocess.run(args,check=True)
args[2]="tests/pfb_oracle.rs"
args[4]="target/pfb_oracle"
for name in ["txdecode"]:
    args.extend(["--extern",name+"="+libs[name]])
subprocess.run(args,check=True)
args[2]="tests/decoder_oracle.rs"
args[4]="target/decoder_oracle"
subprocess.run(args,check=True)
args[2]="tests/fee_oracle.rs"
args[4]="target/fee_oracle"
for name in ["math"]:
    args.extend(["--extern",name+"="+libs[name]])
subprocess.run(args,check=True)
args[2]="tests/sign_oracle.rs"
args[4]="target/sign_oracle"
subprocess.run(args,check=True)
args[2]="tests/corpus_oracle.rs"
args[4]="target/corpus_oracle"
args.extend(["--extern","hex="+libs["hex"]])
subprocess.run(args,check=True)
args[2]="tests/snapshot_oracle.rs"
args[4]="target/snapshot_oracle"
args.extend(["--extern","snapshots="+libs["snapshots"]])
subprocess.run(args,check=True)
PY
python3 tests/math_reference.py --build

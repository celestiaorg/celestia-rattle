"""ABCI kind and validation checks from the upstream conformance directory."""
import json
import os
from pathlib import Path
import subprocess

root=Path(os.environ.get("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/abci-types"
total=0
for suite in ("requests","responses","events","vote-extensions","malformed"):
    for case in json.loads((root/(suite+".json")).read_text())["cases"]:
        kind=case.get("kind",suite[:-1])
        raw=bytes.fromhex(case["proto_hex"])
        result=subprocess.run(["./celestia","abci-check",kind],input=raw,capture_output=True)
        if "expected_error" in case:
            assert result.returncode!=0 and result.stderr.decode().strip().removeprefix("celestia: ")==case["expected_error"],(case["label"],result)
        else:
            assert result.returncode==0 and result.stdout.decode()==case.get("variant",kind),(case["label"],result)
        total+=1
print(total,"ABCI cases matched")

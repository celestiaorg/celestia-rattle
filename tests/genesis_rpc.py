"""Compare SDK and CometBFT genesis RPC documents with Rust GenesisData."""

from base64 import b64decode, b64encode
import json
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from rpc import exe, fixture, frame, frames, root

LIMIT = 16 * 1024 * 1024


def main(tmp):
    paths = [tmp / n for n in ("blocks", "state", "journal")]
    db = check_output([exe, "import-blocks"], input=b"".join(fixture("staking")))
    for path, raw in zip(paths, frames(db), strict=True):
        path.write_bytes(raw)
    doc = json.loads((root.parent / "rpccorpus/staking/genesis.json").read_bytes())
    file = tmp / "genesis.json"
    cmd = [exe, "rpc", paths[2], *paths[:2], file]

    def compare():
        raw = json.dumps(doc, ensure_ascii=False, indent=2).encode()
        file.write_bytes(raw)
        want = check_output(["target/rpc_oracle", "--genesis"], input=raw)
        count = (len(want) + LIMIT - 1) // LIMIT
        req = [b"/genesis"] + [
            f"/genesis_chunked?chunk={i}".encode() for i in range(count + 1)
        ]
        results = list(frames(check_output(cmd, input=b"".join(map(frame, req)))))
        assert len(results) == len(req)
        if count == 1:
            assert results[0].endswith(b'{"genesis":' + want + b"}}")
        else:
            assert b"genesis response is large" in results[0]
        for i, r in enumerate(results[1:-1]):
            block = json.loads(r)["result"]
            assert (block["chunk"], block["total"]) == (str(i), str(count))
            assert b64decode(block["data"]) == want[i * LIMIT : (i + 1) * LIMIT]
        assert json.loads(results[-1])["error"]["code"] == -32603
        return len(want)

    compare()
    c = doc.pop("consensus")
    doc["consensus_params"] = c["params"]
    doc["validators"] = [
        {
            "pub_key": {
                "type": "tendermint/PubKeyEd25519",
                "value": b64encode(bytes([i]) * 32).decode(),
            },
            "power": str(i),
            "name": "A&B",
        }
        for i in (1, 2)
    ]
    doc["app_state"] = {"z": " <a> & \u2028\u2029", "a": ['x" y', "\\"], "large": ""}
    doc["app_state"]["large"] = "a" * (LIMIT - compare())
    assert compare() == LIMIT
    doc["app_state"]["large"] += "b"
    assert compare() == LIMIT + 1
    doc["chain_id"] = "wrong"
    doc["app_state"] = {}
    file.write_text(json.dumps(doc))
    assert run(cmd, capture_output=True).returncode == 2
    print(
        "Both layouts, validators, 16 MiB boundary, two chunks and mismatched chain passed"
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        main(Path(tmp))

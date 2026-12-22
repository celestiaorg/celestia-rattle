"""Compare both Celestia genesis layouts through the node and application."""

import json
from base64 import b64encode
from subprocess import check_output, run

from commit_vectors import exe
from protocol import fields, frames, oracle
from standalone import NETWORKS, ROOT


def compare(raw, valid=True, init=False):
    rust, rattle = [
        run(cmd, input=raw, capture_output=True, check=False)
        for cmd in (
            ["target/nodestore_oracle", "--genesis"],
            [exe, "genesis-request", "1700000000"],
        )
    ]
    if not valid:
        assert rust.returncode and rattle.returncode == 2 and not rattle.stdout, (
            rust.stderr,
            rattle.stderr,
        )
        return
    assert not rust.returncode and not rattle.returncode, (rust.stderr, rattle.stderr)
    assert rattle.stdout == rust.stdout
    if init:
        expected = oracle(rust.stdout)[0][1]
        assert next(fields(expected))[0] == 6, expected[:160]
        actual = next(frames(check_output([exe, "abci-signed"], input=rattle.stdout)))
        assert actual == expected
    return rattle.stdout


def main():
    count = 0
    for net in NETWORKS:
        path = ROOT / net / "genesis.json"
        if not path.is_file():
            assert net in ("ibc-edge", "ibc-upgrades")
            continue
        raw = path.read_bytes()
        converted = compare(raw, init=True)
        doc = json.loads(raw)
        if "consensus" in doc:
            c = doc.pop("consensus")
            doc.update(consensus_params=c.get("params"), validators=c.get("validators"))
        else:
            doc["consensus"] = {
                "params": doc.pop("consensus_params", None),
                "validators": doc.pop("validators", None),
            }
        assert compare(json.dumps(doc).encode()) == converted
        count += 1
    print(count, "devnet app initializations and both genesis layouts matched")
    base = {"chain_id": "test", "app_state": {"z": [{"memo": "π & 🌗"}], "a": True}}

    def validator(n, kind="Ed25519"):
        key = bytes([n]) * 32
        if kind == "Secp256k1":
            key = b"\x02" + key
        return {
            "pub_key": {
                "type": "tendermint/PubKey" + kind,
                "value": b64encode(key).decode(),
            },
            "power": str(n),
        }

    for extra in [
        {},
        {"initial_height": "7"},
        {"genesis_time": "2026-12-31t12:00:01.456-07:30"},
        {"genesis_time": "0001-01-01T00:00:00Z"},
        {"genesis_time": "1970-01-01T01:00:00+01:00"},
        {"validators": [validator(2), validator(4), validator(4, "Secp256k1")]},
        {"consensus_params": {"version": {"app": "9"}}},
    ]:
        compare(json.dumps(base | extra).encode())
    for extra in [
        {"chain_id": ""},
        {"chain_id": "a" * 51},
        {"initial_height": "-1"},
        {"genesis_time": "invalid"},
        {"genesis_time": "2025-01-01T00:00:00.1234567890Z"},
        {"app_hash": "1"},
        {"consensus_params": {"block": {}}},
        {"validators": [validator(2)] * 2},
        {"validators": [validator(0)]},
        {"validators": [validator(3) | {"address": "22"}]},
        {"validators": [validator(3, "bad")]},
    ]:
        compare(json.dumps(base | extra).encode(), False)
    print("genesis defaults, timestamps, key sorting and rejection checks matched")


if __name__ == "__main__":
    main()

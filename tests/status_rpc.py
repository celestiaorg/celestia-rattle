"""Status uses the consensus app version and validator set for the sync phase."""

from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output
import json
import gzip

from block_api import request
from protocol import msg, num, frame, frames, fields
from rpc import fixture, exe, root


def public_config(name):
    doc = json.loads(
        gzip.decompress(
            (root.parent / "rpccorpus" / name / "corpus.json.gz").read_bytes()
        )
    )
    config = next(
        dict(fields(request(r)))[3]
        for r in doc["entries"]
        if r.get("grpc", "").endswith("/Status")
    )
    return config + msg(4, b"Listener(@)")


def members(raw):
    return {dict(fields(v))[2]: dict(fields(v))[3] for k, v in fields(raw) if k == 1}


def compare(path):
    init, data = fixture("staking")
    it = frames(data)
    raw = init + b"".join(frame(next(it)) for _ in range(12))
    blocks, state, journal = frames(check_output([exe, "import-blocks"], input=raw))
    paths = [path / k for k in ("journal", "blocks", "state")]
    for p, v in zip(paths, (journal, blocks, state), strict=True):
        p.write_bytes(v)
    it = frames(state)
    entries = dict(zip(it, it))
    # Rebuild the state independently using celestia-rs.
    first = next(frames(check_output([exe, "abci-signed"], input=init)))
    history = frame(next(fields(next(frames(init))))[1]) + frame(next(fields(first))[1])
    it = frames(data)
    for h in range(1, 7):
        block, commit = next(it), next(it)
        history += (
            frame(dict(fields(commit))[3])
            + frame(dict(fields(block))[1])
            + frame(entries[f"abciResponsesKey:{h}".encode()])
        )
    last = dict(
        fields(
            list(
                frames(
                    check_output(["target/nodestore_oracle", "--state"], input=history)
                )
            )[-1]
        )
    )
    latest, next_set = members(last[8]), members(last[7])
    assert latest != next_set
    genesis = root.parent / "rpccorpus/staking/genesis.json"
    config = path / "public"
    node = dict(fields(public_config("staking")))[1]
    node = node.replace(num(3, 10), num(3, 99), 1)
    keys = latest.keys() | next_set.keys()
    for key in keys:
        for catch, vals in [(0, next_set), (1, latest)]:
            config.write_bytes(msg(1, node) + msg(2, key) + num(3, catch))
            result = check_output(
                [exe, "rpc", *paths, genesis, config], input=frame(b"/status")
            )
            status = json.loads(next(frames(result)))["result"]
            assert status["node_info"]["protocol_version"]["app"] == "10"
            assert status["sync_info"]["catching_up"] == bool(catch)
            assert int(status["validator_info"]["voting_power"]) == vals.get(key, 0)
    print(len(keys) * 2, "validator statuses matched Rust across a validator change")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        compare(Path(tmp))

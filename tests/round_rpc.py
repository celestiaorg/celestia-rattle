"""Restart archived round state at a fixed logical clock in both engines."""

import json
from base64 import b64encode
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from protocol import fields, frame, frames, msg
from rpc import exe, fixture


def validators(raw):
    def validator(item):
        v = dict(fields(item))
        key = dict(fields(v[2]))
        priority = v.get(4, 0)
        return {
            "address": v[1].hex().upper(),
            "pub_key": {
                "type": "tendermint/PubKeyEd25519",
                "value": b64encode(key[1]).decode(),
            },
            "voting_power": str(v[3]),
            "proposer_priority": str(
                priority if priority < 2**63 else priority - 2**64
            ),
        }

    return {
        "validators": [validator(v) for k, v in fields(raw) if k == 1],
        "proposer": validator(dict(fields(raw))[2]),
    }


def run(name, heights):
    init, data = fixture(name)
    pairs = list(frames(data))
    for h in heights:
        raw = init + b"".join(map(frame, pairs[: h * 2]))
        blocks, state, journal = frames(check_output([exe, "import-blocks"], input=raw))
        it = frames(state)
        latest = dict(zip(it, it))[b"stateKey"]
        s = dict(fields(latest))
        it = frames(blocks)
        seen = dict(zip(it, it))[f"SC:{h}".encode()]
        lines = (
            check_output(
                ["target/nodestore_oracle", "--round"],
                input=frame(latest) + frame(seen),
            )
            .decode()
            .splitlines()
        )
        step, start, commit, pre, post, bits, *votes = lines
        vals = validators(s[7])
        vacant = ["nil-Vote"] * len(vals["validators"])
        vote_set = [
            {
                "round": 0,
                "prevotes": vacant,
                "prevotes_bit_array": pre,
                "precommits": vacant,
                "precommits_bit_array": post,
            }
        ]
        proposer = vals["proposer"]
        simple = {
            "height/round/step": step,
            "start_time": start,
            "proposal_block_hash": "",
            "locked_block_hash": "",
            "valid_block_hash": "",
            "height_vote_set": vote_set,
            "proposer": {
                "address": proposer["address"],
                "index": vals["validators"].index(proposer),
            },
        }
        full = {
            "height": str(h + 1),
            "round": 0,
            "step": 1,
            "start_time": start,
            "commit_time": commit,
            "validators": vals,
            "proposal": None,
            "proposal_block": None,
            "proposal_block_parts": None,
            "locked_round": -1,
            "locked_block": None,
            "locked_block_parts": None,
            "valid_round": -1,
            "valid_block": None,
            "valid_block_parts": None,
            "votes": vote_set,
            "commit_round": -1,
            "last_commit": {
                "votes": votes,
                "votes_bit_array": bits,
                "peer_maj_23s": {},
            },
            "last_validators": validators(s[8]),
            "triggered_timeout_precommit": False,
        }
        with TemporaryDirectory() as tmp:
            files = [Path(tmp) / n for n in ("journal", "blocks", "state")]
            for p, v in zip(files, (journal, blocks, state), strict=True):
                p.write_bytes(v)
            args = [exe, "rpc", *files]
            methods = ["consensus_state", "dump_consensus_state"]
            qs = [("/" + m).encode() for m in methods] + [
                json.dumps(
                    {"jsonrpc": "2.0", "method": m, "id": 5, "params": []}
                ).encode()
                for m in methods
            ]
            replies = frames(check_output(args, input=b"".join(map(frame, qs))))
            for r, e in zip(
                replies,
                [{"round_state": simple}, {"round_state": full, "peers": []}] * 2,
                strict=True,
            ):
                obj = json.loads(r)
                assert obj.get("result") == e, (name, h, obj, e)
        print(name, h, len(votes), "validator slots matched")


def extension(blocks, state, stream, chain, last, sign):
    """A restarted round needs the authenticated extension of the tip commit."""
    commit = dict(fields(last))
    h = commit[1]
    payload = b"extension"
    doc = msg(1, payload) + b"\x11" + h.to_bytes(8, "little") + msg(4, chain)
    sig = sign(frame(doc))
    ext = last[: -len(frame(commit[4]))] + frame(
        commit[4] + msg(5, payload) + msg(6, sig)
    )
    with TemporaryDirectory() as tmp:
        journal, db, st = [Path(tmp) / name for name in ("journal", "blocks", "state")]
        check_output([exe, "abci-signed", journal], input=stream)
        st.write_bytes(state)
        for data in [None, ext, ext[:-1] + bytes([ext[-1] ^ 1])]:
            db.write_bytes(
                blocks + (frame(f"EC:{h}".encode()) + frame(data) if data else b"")
            )
            response = next(
                frames(
                    check_output(
                        [exe, "rpc", journal, db, st],
                        input=frame(b"/dump_consensus_state"),
                    )
                )
            )
            obj = json.loads(response)
            if data == ext:
                row = obj["result"]["round_state"]["last_commit"]["votes"][0]
                assert payload[:6].hex().upper() + " @" in row
            else:
                assert obj["error"]["code"] == -32603


if __name__ == "__main__":
    for name in ["staking", "ibc", "blob"]:
        run(name, [1, 6, 12])

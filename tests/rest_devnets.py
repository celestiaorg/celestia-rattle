"""Resolve gateway paths using validators and accounts from each recorded chain."""

from base64 import b64encode, b64decode
from hashlib import sha256
import json
from pathlib import Path
import re
from subprocess import check_output
from tempfile import TemporaryDirectory
from protocol import fields, frame, frames, msg
from signed_redelegation import history
from signed_check import bech32
from signed_rewards import operator
from standalone import NETWORKS
from rest import request, exe


def cases(g):
    txs = g["genutil"]["gen_txs"]
    if txs:
        tx = txs[0]["body"]["messages"][0]
        key = b64decode(tx["pubkey"]["key"])
        v = tx["validator_address"]
    else:
        val = g["staking"]["validators"][0]
        key = b64decode(val["consensus_pubkey"]["key"])
        v = val["operator_address"]
    a = operator(v.encode(), b"celestia").decode()
    cons = operator(bech32(sha256(key).digest()[:20]), b"celestiavalcons").decode()
    values = {
        k: a
        for k in (
            "address",
            "address_string",
            "delegator_address",
            "delegator_addr",
            "depositor",
            "grantee",
            "granter",
            "owner",
            "recipient",
            "signer",
            "voter",
        )
    }
    values.update(
        validator_addr=v,
        validator_address=v,
        validator_consensus_address=cons,
        cons_address=cons,
        address_bytes=b64encode(sha256(key).digest()[:20]).decode(),
        client_id="07-tendermint-0",
        connection_id="connection-0",
        connection="connection-0",
        port_id="transfer",
        channel_id="channel-0",
        params_type="voting",
        denom="utia",
        trace="transfer/channel-0/utia",
        packet_ack_sequences="1,2",
        packet_commitment_sequences="1,2",
        hash="00" * 32,
        tx_id="00" * 32,
    )
    for uri in re.findall(
        r'^\("GET","(.*?)",', Path("src/rest_schema.rt").read_text(), re.M
    ):
        target = re.sub(
            r"\{([^}=]+)(?:=\*\*)?\}", lambda match: values.get(match[1], "1"), uri
        )
        yield target, request(target)


def run(net, path):
    rows = history(net)
    if next(fields(rows[-1]))[0] == 20:
        rows.pop()
    genesis = json.loads(dict(fields(next(fields(rows[0]))[1]))[5])
    names, qs = zip(*cases(genesis))
    wire = b"".join(map(frame, qs))
    history_bytes = b"".join(frame(msg(5, r)) for r in rows)
    check_output([exe, "abci-signed", path], input=b"".join(map(frame, rows)))
    expected = frames(check_output(["target/rest_oracle"], input=history_bytes + wire))
    actual = frames(check_output([exe, "rest", path], input=wire))
    count = 0
    for name, a, w in zip(names, actual, expected, strict=True):
        a, w = dict(fields(a)), dict(fields(w))
        if a[1] != w[1] or a[2] != w[2]:
            i = next(
                (i for i, (x, y) in enumerate(zip(a[2], w[2])) if x != y),
                min(len(a[2]), len(w[2])),
            )
            print(
                net,
                name,
                a[1],
                w[1],
                a[2][max(0, i - 10) : i + 62],
                w[2][max(0, i - 10) : i + 62],
            )
            count += 1
    print("RESULT", net, len(names), count)
    return count


if __name__ == "__main__":
    import sys

    with TemporaryDirectory() as d:
        assert sum(run(net, Path(d) / net) for net in sys.argv[1:] or NETWORKS) == 0

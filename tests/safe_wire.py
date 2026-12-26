"""Deliver malformed and repeated module queries through the ICA host router."""

import os
import re
from pathlib import Path

from protocol import msg, num
from safe_queries import request
from signed_scenario import compare


def scenario(a, b, keys, tx, legacy):
    host = Path(
        os.getenv("CELESTIA_RS", "../celestia-rs")
        + "/crates/tier-3-app-modules/x/icahost/src/host.rs"
    ).read_text()
    routes = host.split("pub const MODULE_QUERY_SAFE:")[1].split("];", 1)[0]
    paths = [p.encode() for p in re.findall(r'"(/[^"]+)"', routes)]
    assert len(paths) == 39
    bank = b"/cosmos.bank.v1beta1.Query/"
    valid = (bank + b"Params", b"")
    queries = [((p, b"\x00"), 1) for p in paths]
    queries.extend(
        [
            ((bank + b"Balance", num(1, 1)), 1),
            ((bank + b"TotalSupply", msg(1, num(1, 1))), 1),
            ((bank + b"TotalSupply", msg(1, msg(1, b"k")) + msg(1, num(2, 1))), 1),
            ((bank + b"TotalSupply", msg(1, num(2, 1)) + msg(1, num(3, 1))), 0),
            ((bank + b"Params", b"\x0b\x0c"), 0),
            ((bank + b"Params", b"\x23" * 101), 1),
            ((bank + b"Params", b"\x80"), 1),
            ((bank + b"Params", b"\x1f"), 1),
            ((bank + b"Params", b"\x0c"), 1),
            ((bank + b"NotAllowed", b"\x00"), 8),
            ((b"/cosmos.gov.v1.Query/Params", b"\x00"), 8),
        ]
    )
    txs = [tx(0, i, request(a, valid, q)) for i, (q, _) in enumerate(queries)]
    return (
        [[], *[txs[i : i + 5] for i in range(0, len(txs), 5)]],
        [code for _, code in queries],
        lambda h: [],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        # celestia-rs differs from Go in the text of a decode error.
        compare(net, scenario, recorded="safe-wire")

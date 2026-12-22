"""Commit the initial header directly and replay the journal across that boundary."""

from pathlib import Path
from tempfile import TemporaryDirectory

from node_queries import probe
from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def check(net):
    init, first, commit, second = history(net)[:4]
    info = msg(3)
    queries = [info, probe(b"Status")]
    for module, key in [
        (b"staking", b"\x61"),
        (b"staking", b"\x12"),
        (b"mint", b"Minter"),
        (b"mint", b"GenesisTime"),
    ]:
        queries.append(msg(6, msg(1, key) + msg(2, b"/store/" + module + b"/key")))
    reqs = [
        init,
        commit,
        commit,
        *queries,
        first,
        commit,
        *queries,
        second,
        commit,
        *queries,
    ]
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, reqs)))]
    with TemporaryDirectory() as tmp:
        journal = Path(tmp) / "log"
        actual = execute(reqs, journal)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, i, x[0], y[0], x[1][:120], y[1][:120])
        assert [x[0] for x in actual[:3]] == [6, 12, 1]
        assert execute([info], journal) == [expected[-len(queries)]]
        # Restart immediately after the genesis commit, then continue processing.
        journal = Path(tmp) / "early"
        assert execute(reqs[:2], journal) == expected[:2]
        start = 3 + len(queries)
        assert execute([info, *reqs[start:]], journal) == [
            expected[3],
            *expected[start:],
        ]
    print(net, len(reqs), "genesis commit replies, two journal restarts")


if __name__ == "__main__":
    for net in (
        "empty",
        "v9-empty",
        "staking",
        "v9-staking",
        "ibc-edge",
        "hyperlane",
        "fibre",
    ):
        check(net)

"""Signed block timestamps, queue deadlines and journal restart across 1970."""

from pathlib import Path
from tempfile import TemporaryDirectory
from mint_time import at
from delegate_gas import delegate
from undelegate_gas import unbond
from signed_scenario import compare
import import_fibre
from snapshots import serve
from signed_gov import proposal
from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history


def compare_times(net, base, times):
    requests = [base[0]]
    for i, t in enumerate(times):
        requests.extend([at(base[2 * i + 1], t % 2**64, 123456789), msg(11), msg(3)])
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "epoch"
        actual = execute(requests, path)
        for j, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, times, j, x[0], y[0], x[1][:68], y[1][:68])
        assert execute([msg(3)], path) == expected[-1:]
    assert all(x[0] == 21 for x in expected[1::3])
    for _, block in expected[1::3]:
        for tag, tx in fields(block):
            if tag == 2:
                assert not dict(fields(tx)).get(1), (net, times, tx[:125])
    if len(times) > 3:
        chain = dict(fields(next(fields(base[0]))[1]))[2]
        # Restore after the transaction, before the next queue sweep.
        read = [msg(12), msg(14, num(1, 3) + num(2, 3))]
        exported = serve(chain, requests[:10] + read)
        meta, chunk = [dict(fields(next(fields(r))[1]))[1] for r in exported[-2:]]
        commitment = dict(fields(expected[9][1]))[5]
        load = [msg(13, msg(1, meta) + msg(2, commitment)), msg(15, msg(2, chunk))]
        restored = serve(chain, load + requests[10:])
        assert [next(fields(r)) for r in restored[2:]] == expected[10:], (
            net,
            times,
            "restore",
        )


def schedules(net):
    op = None

    def configure(g, a, b):
        nonlocal op
        op = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        g["staking"]["params"]["unbonding_time"] = "3s"
        g["gov"]["params"]["min_deposit"][0]["amount"] = "100000"
        g["gov"]["params"]["voting_period"] = "3s"

    def scenario(a, b, keys, tx, legacy):
        return (
            [
                [tx(0, 0, delegate(a, op, 500000))],
                [tx(0, 1, unbond(a, op, 100000))],
                [tx(0, 2, unbond(a, op, 100000)), tx(1, 0, proposal(b, 100000))],
                [],
                [],
                [],
            ],
            [0, 0, 0, 0],
            lambda h: [],
        )

    rows = compare(net, scenario, configure)
    compare_times(net, [q for q, _, _ in rows], [-7, -6, -2, -1, 0, 1])
    if net == "empty":
        rows = compare(net, import_fibre.scenario, import_fibre.configure)
        compare_times(
            net,
            [q for q, _, _ in rows if next(fields(q))[0] in (5, 20, 11)],
            [-5, -3, -1, 86400],
        )


def run(net):
    base = history(net)
    for t in [-1, -2000000000, -62135596800, -3, 0, 1, 253402300795]:
        compare_times(net, base, [t, t + 1, t + 3])
        print(net, t)


if __name__ == "__main__":
    for n in ("empty", "v9-empty"):
        schedules(n)
        run(n)

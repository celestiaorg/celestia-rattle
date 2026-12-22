"""Compare live ABCI sessions across committed journal and SDK database reopens."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import check_output
from protocol import fields, msg, num, frame, frames
from node_queries import probe
from signed_check import sign, send, TARGET
from signed_scenario import compare, exe
from simulate_devnets import queries
from signed_redelegation import history
from signed_transfer_errors import configure as channels, send as transfer


def test(net, snapshot):
    chain = dict(fields(next(fields(history(net)[0]))[1]))[2]

    def configure(g, a, b):
        nonlocal address
        address = a
        channels(g, a, b)
        base = g["auth"]["accounts"][-2]
        del base["@type"]
        start = 1791955755 if net == "empty" else 1792048738
        g["auth"]["accounts"][-2] = {
            "@type": "/cosmos.vesting.v1beta1.ContinuousVestingAccount",
            "base_vesting_account": {
                "base_account": base,
                "original_vesting": [{"denom": "utia", "amount": "500000"}],
                "end_time": str(start + 100),
            },
            "start_time": str(start - 100),
        }

    def setup(a, b, keys, tx, legacy):
        nonlocal early, ordinary, packet

        def payment(account):
            return sign(
                keys[0],
                a,
                seq=0,
                account=account,
                chain=chain,
                timeout=1,
                messages=[send(a, b, 117)],
                gas=200000,
                fee_amount=10000,
            )

        early = payment(0)
        ordinary = payment(2)
        packet = tx(0, 0, transfer(a))
        return [[], [], [], []], [], lambda h: []

    address = early = ordinary = packet = None
    items = [q for q, _, _ in compare(net, setup, configure)]

    def probes():
        return [
            msg(3),
            probe(b"Status"),
            msg(
                6,
                msg(1, msg(1, address))
                + msg(2, b"/cosmos.bank.v1beta1.Query/SpendableBalances"),
            ),
            *([probe(b"Config")] if snapshot else []),
            *queries(ordinary),
            *queries(packet),
            msg(8, msg(1, ordinary)),
            msg(8, msg(1, early)),
            msg(8, msg(1, early) + num(2, 1)),
        ]

    with TemporaryDirectory() as tmp:
        journal = Path(tmp) / "journal"
        command = (
            ["abci-signed-snapshots", chain.decode()] if snapshot else ["abci-signed"]
        )
        for i, batch in enumerate(
            [
                items[:5],
                probes() + items[5:6] + probes() + items[6:7] + probes(),
                probes() + items[7:] + probes(),
            ]
        ):
            data = b"".join(map(frame, batch))
            rust = frames(
                check_output(
                    [TARGET / "oracle", "--sync-chain=" + chain.decode()],
                    input=data,
                    env=dict(os.environ, ORACLE_SNAPSHOT_HOME=tmp),
                )
            )
            expected = [r for q, r, _ in zip(rust, rust, rust, strict=True)]
            actual = list(frames(check_output([exe, *command, journal], input=data)))
            for j, (r, g) in enumerate(zip(expected, actual, strict=True)):
                if r != g:
                    print(i, j, next(fields(batch[j]))[0], r[:94], g[:94])
            assert actual == expected
    print(net, "matched SDK restart, pending and committed CheckTx")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        test(net, True)
        test(net, False)

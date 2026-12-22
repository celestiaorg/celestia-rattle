"""Calculate provisions from staking supply and issue the configured mint coin."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mint_time import at
from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history
from wide_mint import run as wide


def run(net):
    init, first, commit, second, _, third = history(net)[:6]
    base = list(fields(next(fields(init))[1]))
    app = json.loads(dict(base)[5])
    stamp = dict(fields(dict(fields(next(fields(first))[1]))[6]))
    sec = stamp[1]
    for denom, valid in [
        ("utia", True),
        ("atom", True),
        ("ibc/ABC", True),
        ("A" * 128, True),
        ("A" * 129, False),
        ("a?", False),
        ("123", False),
        ("", False),
        (None, False),
    ]:
        app["mint"] = {"bond_denom": denom} if denom is not None else {}
        data = json.dumps(app).encode()
        req = msg(
            5,
            b"".join(
                num(k, v) if isinstance(v, int) else msg(k, data if k == 5 else v)
                for k, v in base
            ),
        )
        requests = [
            req,
            first,
            commit,
            at(second, sec, stamp.get(2, 0)),
            commit,
            at(third, sec + 500000, 0),
        ]
        if valid:
            requests.extend(
                [
                    commit,
                    msg(6, msg(1, b"Minter") + msg(2, b"/store/mint/key")),
                    msg(
                        6,
                        msg(1, msg(1, denom.encode()))
                        + msg(2, b"/cosmos.bank.v1beta1.Query/SupplyOf"),
                    ),
                    msg(3),
                ]
            )
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "mint"
            actual = execute(requests, path)
            for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
                assert x == y, (net, denom, i, x[0], y[0], x[1][:130], y[1][:130])
            assert expected[3][0] == 21
            assert expected[5][0] == (21 if valid else 1)
            if valid:
                assert denom.encode() in expected[8][1]
                assert execute(requests[-3:], path) == expected[-3:]
    print(net, "mint denominations and invalid coin errors matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)
        # The fee collector also has utia fees from the preceding signed send.
        for name in ("atom", "zcoin"):
            wide(net, 2**150, name)

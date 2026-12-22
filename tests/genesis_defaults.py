"""Compare omitted module parameters, including the first state root."""

import json
from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def run(net):
    init, first, commit = history(net)[:3]
    base = next(fields(init))[1]
    data = dict(fields(base))[5]
    g = json.loads(data)
    count = 0
    for name in ("auth", "bank", "distribution", "staking", "slashing"):
        for k in ["empty", "params", "absent", *g[name]["params"]]:
            app = json.loads(data)
            if k == "empty":
                app[name] = {}
            elif k == "absent":
                del app[name]["params"]
            elif k == "params":
                app[name]["params"] = {}
            else:
                del app[name]["params"][k]
            req = msg(5, base.replace(msg(5, data), msg(5, json.dumps(app).encode())))
            error = (
                (
                    name == "auth"
                    and k
                    in (
                        "empty",
                        "params",
                        "absent",
                        "tx_sig_limit",
                        "max_memo_characters",
                    )
                )
                or (name == "bank" and k == "empty")
                or (name == "distribution" and k != "withdraw_addr_enabled")
                or (
                    name == "staking"
                    and k in ("empty", "params", "absent", "min_commission_rate")
                )
            )
            requests = [req] if error else [req, first, commit, msg(3)]
            expected = [
                next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
            ]
            actual = execute(requests)
            for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
                assert x == y, (net, name, k, i, x[1][:140], y[1][:140])
            assert [tag for tag, _ in expected] == ([1] if error else [6, 21, 12, 4]), (
                net,
                name,
                k,
                [tag for tag, _ in expected],
            )
            count += 1
    print(net, count, "genesis defaults matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

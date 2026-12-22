"""Skipped module initialization should leave the module's store mounted."""

import json

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history


def compare(net):
    init, first, commit, second = history(net)[:4]
    base = list(fields(next(fields(init))[1]))
    genesis = json.loads(dict(base)[5])
    for name in (
        "circuit",
        "forwarding",
        "hyperlane",
        "warp",
        "zkism",
        "gov",
        "blob",
        "minfee",
        "mint",
    ):
        for omit in (False, True):
            app = genesis | {name: None}
            if omit:
                del app[name]
            data = json.dumps(app).encode()
            body = b"".join(
                num(k, v) if isinstance(v, int) else msg(k, data if k == 5 else v)
                for k, v in base
            )
            requests = [msg(5, body)]
            if name != "minfee":
                if name == "mint":
                    requests.extend([commit, msg(3)])
                requests.append(first)
                if name != "mint":
                    requests.extend([commit, second, commit])
                    for path in (
                        b"/cosmos.gov.v1.Query/Params",
                        b"/cosmos.gov.v1.Query/Constitution",
                        b"/celestia.blob.v1.Query/Params",
                    ):
                        requests.append(msg(6, msg(2, path)))
            expected = [
                next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
            ]
            actual = execute(requests)
            for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
                assert x == y, (net, name, omit, i, x[1][:100], y[1][:100])
            assert (expected[-1][0] == 1) == (name in ("mint", "minfee"))
    print(net, "18 skipped genesis sections matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net)

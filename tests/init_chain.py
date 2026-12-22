"""Check signed InitChain defaults, store mounts and post-commit recovery."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history


def variant(init, case):
    def field(tag, value):
        if tag == 6 or (tag, case) in [(1, "no-time"), (3, "no-params"), (5, "no-app")]:
            return b""
        if tag == 3 and case in ("no-version", "empty-version"):
            value = b"".join(msg(k, v) for k, v in fields(value) if k != 4)
            if case == "empty-version":
                value += msg(4)
        if tag == 5 and case in ("extensions", "null", "missing"):
            obj = json.loads(value)
            if case == "extensions":
                obj["extra"] = {}
                for name in (
                    "upgrade",
                    "consensus",
                    "params",
                    "vesting",
                    "06-solomachine",
                    "07-tendermint",
                ):
                    obj.pop(name, None)
            else:
                for name in ("fibre", "valaddr"):
                    if case == "null":
                        obj[name] = None
                    else:
                        obj.pop(name, None)
            value = json.dumps(obj).encode()
        return msg(tag, value)

    body = b"".join(field(k, v) for k, v in fields(next(fields(init))[1]))
    if isinstance(case, int):
        body += num(6, case % 2**64)
    return msg(5, body)


def run(net):
    init, first, commit, second = history(net)[:4]
    info = msg(3)
    total = 0
    for case in (
        -1,
        -(2**63),
        0,
        1,
        2,
        2**63 - 1,
        "no-version",
        "empty-version",
        "no-params",
        "no-time",
        "extensions",
        "null",
        "missing",
        "no-app",
    ):
        requests = [variant(init, case)]
        ok = case != "no-app" and not (isinstance(case, int) and case > 1)
        if ok:
            requests.extend([info, first, commit, second, commit])
            for path in [
                b"/cosmos.consensus.v1.Query/Params",
                b"/celestia.fibre.v1.Query/Params",
            ]:
                requests.append(msg(6, msg(2, path)))
            requests.append(info)
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "journal"
            actual = execute(requests, path)
            for i, (a, b) in enumerate(zip(expected, actual, strict=True)):
                assert a == b, (net, case, i, str(a)[:220], str(b)[:220])
            assert expected[0][0] == (6 if ok else 1)
            if ok:
                assert expected[4][0] == 21
                assert execute([info], path) == expected[-1:], (net, case, "restart")
        total += len(requests)
    print(net, total, "InitChain sequence replies")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

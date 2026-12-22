"""Exercise SDK transaction wire queries on the reference decoder corpus."""

import json
import os
from pathlib import Path
from protocol import msg, num, fields, frame, frames, oracle
from signed_redelegation import history
from commit_vectors import exe, check_output

PREFIX = b"/cosmos.tx.v1beta1.Service/Tx"


def run(net):
    root = Path(os.environ.get("CELESTIA_RS", "../celestia-rs"))
    vectors = json.loads(
        (root / "conformance/fixtures/txdecode/vectors.json").read_bytes()
    )["vectors"]
    samples = [bytes.fromhex(v["tx"]) for v in vectors]
    samples.extend(
        [
            msg(1) + msg(2),
            msg(3, b"sig"),
            msg(1, msg(1, msg(1, b"/bad" + chr(0x10FF88).encode() + b"\x89"))),
            msg(1, msg(2, b"memo") + num(3, 25)),
            msg(1, msg(2, b"first") + msg(2, b"second")),
        ]
    )

    def query(path, values):
        reqs = history(net)[:3] + [
            msg(6, msg(1, value) + msg(2, PREFIX + path)) for value in values
        ]
        raw = b"".join(map(frame, reqs))
        expected = oracle(raw)
        actual = check_output([exe, "abci-signed"], input=raw)
        failures = []
        for i, ((q, r, _), reply) in enumerate(
            zip(expected, frames(actual), strict=True)
        ):
            if r != reply:
                failures.append((i - 3, r[:128], reply[:128]))
        print(net, path, len(values), len(failures))
        assert not failures, failures[:3]
        return [dict(fields(next(fields(r))[1])) for _, r, _ in expected[3:]]

    results = query(b"Decode", [msg(1, tx) for tx in samples])
    valid = [r[7] for r in results if 7 in r]
    assert len(valid) > 100
    query(
        b"Encode",
        valid
        + [
            b"",
            msg(1),
            msg(1, b"foo"),
            msg(1, msg(1) + msg(2)),
            msg(1, msg(3) + msg(1, msg(2, b"memo"))),
        ],
    )


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

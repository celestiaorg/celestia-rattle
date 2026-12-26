"""Exercise SDK transaction wire queries on the reference decoder corpus."""

import json
import os
from hashlib import sha256
from pathlib import Path
import go_vectors
from protocol import msg, num, fields, frame, frames, oracle
from signed_redelegation import history
from commit_vectors import exe, check_output

GO = (
    "f66a87215685adb22a7a9b01a27e36644ef8530d9c44d48680a3c586fea73aae",
    "c4f3f9b3b0e24e72fa6cd0d949979b917d5360ffde4cbca7aeff5a8bfce0039b",
)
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
        if path == b"Decode":
            # celestia-rs does not open blob transactions here, but Go does. The
            # texts for malformed transactions also differ.
            go_vectors.check("tx-decode", 9 if net.startswith("v9") else 10, reqs, logs=False)
            return [dict(fields(next(fields(r))[1])) for r in frames(actual)][3:]
        failures = []
        digest = sha256()
        for i, ((q, r, _), reply) in enumerate(
            zip(expected, frames(actual), strict=True)
        ):
            if r != reply:
                digest.update(reply)
                failures.append((i - 3, r[:128], reply[:128]))
        print(net, path, len(values), len(failures))
        # Go keeps some fields that celestia-rs drops. These are the digests of
        # its replies on v10 and v9.
        known = path == b"Decode" and digest.hexdigest() in GO
        assert known or not failures, (digest.hexdigest(), failures[:3])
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

"""Compare a verified state-sync checkpoint and both Celestia node stores."""

import sys
from pathlib import Path
from subprocess import check_output, run
from tempfile import TemporaryDirectory

from peer_exchange import seed
from protocol import fields, frame, frames, msg, num
from rpc_chain import exe, fixture
from snapshots import serve

ORACLE = "target/nodestore_oracle"


def field(raw, k):
    return dict(fields(raw))[k]


def check(net):
    init, blocks = fixture(net)
    initial = next(frames(init))
    chain = field(field(initial, 5), 2).decode()
    pairs_iter = frames(blocks)
    pairs = list(zip(pairs_iter, pairs_iter))[:9]
    raw = init + b"".join(frame(b) + frame(c) for b, c in pairs)
    results = list(frames(check_output([exe, "apply-blocks"], input=raw)))
    state_input = frame(field(initial, 5)) + frame(field(results[0], 6))
    for (block, commit), reply in zip(pairs, results[2::3], strict=True):
        state_input += (
            frame(field(commit, 3)) + frame(field(block, 1)) + frame(field(reply, 21))
        )
    states = list(frames(check_output([ORACLE, "--state"], input=state_input)))
    records = []
    lights = []
    for (b, c), s in zip(pairs, states[:-1], strict=True):
        vals = field(s, 7)
        records.append(msg(1, b) + msg(2, vals) + msg(3, c))
        lights.append(msg(1, msg(1, field(b, 1)) + msg(2, c)) + msg(2, vals))
    requests = frames(check_output([ORACLE], input=b"".join(map(frame, records))))
    calls = [initial]
    for p, f in zip(requests, requests):
        calls.extend([p, f, msg(11)])
    for h in (1, 3, 6):
        cp = field(states[h], 10)
        ref = b"".join(map(frame, records[h - 1 : h + 2])) + frame(cp)
        expected = check_output([ORACLE, "--snapshot-state"], input=ref)
        now = field(field(pairs[h + 1][0], 1), 4)
        pinned = field(field(pairs[h - 1][1], 3), 1).hex()

        def request(
            period=3600_000_000_000, params=cp, window=lights[h - 1 : h + 2], stamp=now
        ):
            return frame(
                b"".join(msg(i, b) for i, b in enumerate(window, 1))
                + msg(4, params)
                + num(5, period)
                + msg(6, stamp)
                + num(7, 30_000_000_000)
            )

        cmd = [exe, "snapshot-state", chain, pinned]
        got = check_output(cmd, input=request())
        assert got == expected, [
            (k, len(v), len(field(next(frames(expected)), k)))
            for k, v in fields(next(frames(got)))
            if v != field(next(frames(expected)), k)
        ]
        for args, data in [
            (cmd, request(1)),
            (cmd, request(params=b"")),
            (cmd, request(window=lights[h - 1 : h + 1] + [lights[h]])),
            (cmd[:-1] + ["00" * 32], request()),
        ]:
            bad = run(args, input=data, capture_output=True, check=False)
            assert bad.returncode == 2 and not bad.stdout
        if h == 3 and "--offline" not in sys.argv:
            with TemporaryDirectory() as tmp:
                src = Path(tmp) / "source"
                dest = Path(tmp) / "destination"
                start = 3 * h + 1
                assert serve(chain, calls[:start], src) == results[:start]
                with seed([exe, "snapshot-listen", chain, src, "0"], b"") as addr:
                    remote = [exe, "snapshot-bootstrap", chain, pinned, addr, dest]
                    # The consensus hash only covers block limits. Check
                    # vote extension settings against the restored keeper.
                    mismatch = b"".join(
                        msg(k, v) for k, v in fields(cp) if k != 5
                    ) + msg(5, num(1, 999999))
                    bad = run(
                        remote,
                        input=request(params=mismatch),
                        capture_output=True,
                        check=False,
                        timeout=30,
                    )
                    assert bad.returncode == 2 and not dest.exists(), bad.stderr
                    assert b"restored consensus parameters differ" in bad.stderr, (
                        bad.stderr
                    )
                    assert check_output(remote, input=request(), timeout=30) == expected
                source = Path(tmp) / "blocks"
                source.write_bytes(
                    next(frames(check_output([exe, "import-blocks"], input=raw)))
                )
                target = 8
                checkpoint = dest.read_bytes()
                with seed([exe, "sync-listen", source, "0"], b"") as addr:
                    cmd = [
                        exe,
                        "snapshot-catchup",
                        chain,
                        pinned,
                        addr,
                        dest,
                        str(target),
                    ]
                    updated = check_output(cmd, input=request(), timeout=30)
                assert dest.read_bytes() == checkpoint
                continued = ref
                for i in range(h, target):
                    block = pairs[i][0]
                    commit = field(pairs[i + 1][0], 4)
                    result = field(results[3 * i + 2], 21)
                    continued += frame(
                        msg(1, block)
                        + msg(2, field(states[i], 7))
                        + msg(3, commit)
                        + msg(8, result)
                    )
                expected_after = check_output(
                    [ORACLE, "--snapshot-state"], input=continued
                )
                *stores, journal = frames(updated)
                assert b"".join(map(frame, stores)) == expected_after, [
                    (len(a), len(b)) for a, b in zip(stores, frames(expected_after))
                ]
                new = Path(tmp) / "continued"
                new.write_bytes(journal)
                cursor = 3 * target + 1
                assert serve(chain, calls[cursor:], new) == results[cursor:]
                assert serve(chain, calls[start:], dest) == results[start:]
    print(
        net, "trusted heights 1, 3, 6 matched state, validator indexes and seen commit"
    )


if __name__ == "__main__":
    for net in ("staking", "blob", "ibc"):
        check(net)

"""Walk each successive SDK gas charge by resubmitting at the prior failure's gasUsed."""

from subprocess import check_output

from protocol import frame, frames, msg, fields, oracle
from signed_check import sign, send, bech32
from signed_gas import blobs
from signed_scenario import compare, exe, without_logs
from test_multisend import multi
from test_bank import B


def isolated(net, configure=None):
    def funded(a, b, keys, tx, legacy):
        nonlocal signer, other, key
        signer, other, key = a, b, keys[0]
        return [[]], [], lambda h: []

    signer = other = key = None
    records = compare(net, funded, configure)
    init = records[0][0]
    chain = dict(fields(next(fields(init))[1]))[2]
    block = next(fields(records[1][0]))[1]

    def check(title, items, limit=300000, go=None):
        tx = sign(
            key,
            signer,
            seq=0,
            chain=chain,
            account=2,
            messages=items,
            gas=limit,
            fee_amount=10000,
        )
        raw = frame(init) + frame(msg(20, msg(1, tx) + block)) + frame(msg(11))
        expected = [r for _, r, _ in oracle(raw)]
        got = list(frames(check_output([exe, "abci-signed"], input=raw)))

        def result(replies):
            value = dict(fields(next(fields(replies[1]))[1]))[2]
            return dict(fields(value))

        exp = result(expected)
        if go:
            # Go and celestia-rs differ here, and go holds the fields from Go.
            actual = result(got)
            assert go == {k: actual.get(k) for k in go}, actual
            return actual
        # celestia-rs does not copy every error text of Go.
        if [*map(without_logs, got)] != [*map(without_logs, expected)]:
            actual = result(got)
            print(
                title,
                limit,
                [
                    (k, str(exp.get(k))[:130], str(actual.get(k))[:130])
                    for k in exp.keys() | actual.keys()
                    if exp.get(k) != actual.get(k)
                ],
            )
            raise AssertionError("ABCI reply mismatch")
        return exp

    return signer, other, check


def run(net):
    signer, other, check = isolated(net)
    dest = bech32(bytes([37]) * 20)
    count = 0
    seen = set()
    for title, items in [
        ("transfer", [send(signer, other, 10)]),
        ("create", [send(signer, dest, 990000)]),
        ("repeated", [multi(signer).replace(B, dest)]),
        ("self", [send(signer, signer, 1), send(signer, other, 87)]),
        ("blob", [blobs(signer, 478)]),
        ("insufficient", [send(signer, other, 990001)]),
    ]:
        limit = 60000
        while True:
            exp = check(title, items, limit)
            count += 1
            if exp.get(1) != 11:
                assert exp.get(1, 0) == (5 if title == "insufficient" else 0), (
                    title,
                    exp.get(1),
                    exp.get(3),
                )
                break
            seen.add(exp[3].split(b"location: ")[1].split(b";")[0])
            assert limit < exp[6] < 300000
            limit = exp[6]
        print(net, title, count, limit)
    assert seen.issuperset(
        {
            b"Has",
            b"ReadFlat",
            b"ReadPerByte",
            b"WriteFlat",
            b"WritePerByte",
            b"Delete",
            b"pay for blob",
        }
    )


def second_block(net, kind, records, make, limit=60000):
    """Sweep the gas budget of a signed transaction following a committed setup block."""
    start = b"".join(frame(q) for q, _, _ in records[:3])
    block = next(fields(records[3][0]))[1]
    assert 1 not in dict(fields(block)), "expected an empty second block"
    for i in range(250):
        data = start + frame(msg(20, msg(1, make(limit)) + block)) + frame(msg(11))
        expected = [r for _, r, _ in oracle(data)]
        got = list(frames(check_output([exe, "abci-signed"], input=data)))

        def result(replies):
            return dict(fields(dict(fields(next(fields(replies[3]))[1]))[2]))

        r = result(expected)
        if expected != got:
            actual = result(got)
            raise AssertionError(
                (
                    net,
                    kind,
                    i,
                    limit,
                    [
                        (k, str(r.get(k))[:104], str(actual.get(k))[:104])
                        for k in r.keys() | actual.keys()
                        if r.get(k) != actual.get(k)
                    ],
                )
            )
        if r.get(1) != 11:
            assert r.get(1, 0) == 0, r.get(3)
            print(net, kind, i + 1, "boundaries", r[6])
            return
        assert limit < r[6] < 300000
        limit = r[6]
    raise AssertionError("no successful transaction")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)


def walk(net, title, check, *items):
    limit = 55000
    for i in range(320):
        r = check(title, items, limit)
        if r.get(1) != 11:
            assert not r.get(1), r.get(3)
            print(net, title, i + 1, limit)
            return
        assert limit < r[6]
        limit = r[6]
    raise AssertionError("no success")

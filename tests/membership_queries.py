"""Use recorded relayer proofs for read-only IBC membership verification."""

from historical import compare_history
from protocol import fields, msg, num
from signed_redelegation import history, values
from client_queries import CLIENT, TM


def proof(records):
    for r in records:
        tag, block = next(fields(r))
        if tag != 20:
            continue
        for tx in values(block, 1):
            if b"MsgRecvPacket" not in tx:
                continue
            for item in values(dict(fields(tx))[1], 1):
                a = dict(fields(item))
                if b"MsgRecvPacket" not in a[1]:
                    continue
                m = dict(fields(a[2]))
                leaves = [dict(fields(dict(fields(v))[1])) for v in values(m[2], 1)]
                assert leaves[1][1] == b"ibc"
                path = msg(1, b"ibc") + msg(1, leaves[0][1])
                return msg(2, m[2]), msg(3, m[3]), msg(4, path), msg(5, leaves[0][2])
    raise AssertionError("missing relayer proof")


def check(net):
    records = history(net)
    p, h, k, v = proof(records)
    key = msg(1, TM)
    valid = key + p + h + k + v
    rows = [
        valid,
        valid + num(6, 1),
        valid + num(7, 2),
        valid + num(7, 100000),
        valid + num(6, 10**17),
        key + p + h + k + msg(5, b"changed"),
        key + msg(2, b"bad") + h + k + v,
        key,
        key + p,
        key + p + h,
        key + p + h + k,
    ]
    # membership_clients.py compares identifiers with a wrong number with Go.
    for name in (
        b"bad",
        b"09-localhost",
        b"06-solomachine-0",
        b"07-tendermint-999",
        b"abcdefghij",
    ):
        rows.append(msg(1, name) + p + h + k + v)
    methods = [(CLIENT + b"VerifyMembership", r) for r in rows]
    methods.extend(
        [
            (CLIENT + b"UpgradedClientState", b""),
            (CLIENT + b"UpgradedConsensusState", b""),
        ]
    )
    replies = compare_history(records, lambda _: methods)
    hits = [
        i % len(methods)
        for i, r in enumerate(replies)
        if dict(fields(next(fields(r))[1])).get(7) == num(1, 1)
    ]
    print(
        net, len(replies), "membership and upgrade replies", len(hits), "valid proofs"
    )
    assert set(hits) == {0, 1, 2}


def upgrades():
    probes = [
        (CLIENT + b"UpgradedClientState", b""),
        (CLIENT + b"UpgradedConsensusState", b""),
    ]
    rows = compare_history(history("ibc-upgrades"), lambda h: probes, ibc_fixture=True)
    present = [
        i // 2 + 1 for i, r in enumerate(rows) if 7 in dict(fields(next(fields(r))[1]))
    ]
    assert present
    print(len(rows), "upgrade replies, populated at", present)


def frozen():
    records = history("ibc-edge")
    data = msg(2, b"bad") + msg(3, num(2, 1)) + msg(4, msg(1, b"ibc")) + msg(5, b"bad")
    methods = [
        (CLIENT + b"VerifyMembership", msg(1, f"07-tendermint-{i}".encode()) + data)
        for i in range(4)
    ]
    replies = compare_history(records, lambda h: methods, ibc_fixture=True)
    count = sum(b"Frozen" in r for r in replies)
    print(len(replies), "edge replies,", count, "frozen")
    assert count


if __name__ == "__main__":
    for name in ("ibc", "v9-ibc"):
        check(name)
    upgrades()
    frozen()

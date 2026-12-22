"""Compare map cursors, typed lookups and Merkle roots across Hyperlane histories."""

import sys

from commit_vectors import check_output, exe
from protocol import fields, frame, frames, msg, num, oracle
from signed_redelegation import history, values

CORE = "hyperlane.core"
POST = CORE + ".post_dispatch"
ISM = CORE + ".interchain_security"
WARP = "hyperlane.warp"
ZK = "celestia.zkism"
LISTS = [
    (CORE, "Mailboxes"),
    (POST, "Igps"),
    (POST, "NoopHooks"),
    (POST, "MerkleTreeHooks"),
    (ISM, "Isms"),
    (WARP, "Tokens"),
    (ZK, "Isms"),
]


def probe(service, method, data, h):
    path = f"/{service}.v1.Query/{method}".encode()
    return msg(6, msg(1, data) + msg(2, path) + num(3, h))


def lookups(records):
    for name in ("RegisteredApps", "RegisteredHooks", "RegisteredISMs"):
        yield CORE, name, b""
    h = len(records) // 2
    queries = [probe(s, m, b"", h) for s, m in LISTS]
    results = oracle(b"".join(map(frame, records + queries)))[-len(queries) :]
    for (service, method), (_, a, _) in zip(LISTS, results, strict=True):
        body = dict(fields(next(fields(a))[1]))[7]
        for raw in values(body, 1):
            if service == ISM:
                raw = dict(fields(raw))[2]
            addr = dict(fields(raw))[1]
            assert addr.startswith(b"0x"), (method, addr[:65])
            key = msg(1, addr)
            yield service, "Mailbox" if method == "Mailboxes" else method[:-1], key
            if service in (ISM, ZK):
                for limit in (b"", b"1", b"10000", b"30000", b"bad", b"0"):
                    for raw in (b"0x03" + b"00" * 76, b"0x00"):
                        yield CORE, "VerifyDryRun", key + msg(2, raw) + msg(4, limit)
            if service == WARP:
                yield CORE, "RecipientIsm", key
                yield service, "QuoteRemoteTransfer", key + msg(2, b"1")
                yield (
                    "celestia.forwarding",
                    "QuoteForwardingFee",
                    num(1, 1) + msg(2, addr),
                )
                for hook, meta in [
                    (b"", b""),
                    (b"00" * 32, b""),
                    (b"0x" + b"22" * 32, b"ff00"),
                    (b"", b"1234"),
                ]:
                    yield (
                        "celestia.forwarding",
                        "DeriveForwardingAddress",
                        num(1, 1)
                        + msg(2, b"11" * 32)
                        + msg(3, addr)
                        + msg(4, hook)
                        + msg(5, meta),
                    )
                yield service, "RemoteRouters", key
                yield service, "BridgedSupply", key
            if service == CORE:
                yield service, "Delivered", key + msg(2, b"00" * 32)
            if method == "Igps":
                yield service, "DestinationGasConfigs", key
                for limit in (b"0", b"200000", b"987654321"):
                    yield service, "QuoteGasPayment", key + msg(2, b"1") + msg(3, limit)
            if service == ZK:
                yield service, "Messages", key
                yield service, "Messages", key + msg(2, num(3, 1) + num(5, 1))


def check(net):
    records = history(net)
    height = len(records) // 2
    methods = list(lookups(records))
    assert methods
    probes = [probe(s, m, data, height) for s, m, data in methods]
    for r in (b"", num(3, 1), num(3, 1) + num(5, 1), num(3, 1001), num(2, 2)):
        probes.extend(probe(s, m, msg(1, r), height) for s, m in LISTS)
    for h in (1, 10, height // 2):
        probes.extend(probe(s, m, b"", h) for s, m in LISTS)
    deliveries = []
    if "zkism" in net:
        auth = None
        for req in records[1::2]:
            body = next(fields(req))[1]
            for tx in values(body, 1):
                for raw in values(dict(fields(tx))[1], 1):
                    any_msg = dict(fields(raw))
                    if any_msg[1].endswith(b"MsgSubmitMessages"):
                        auth = dict(fields(any_msg[2]))[1]
                    if any_msg[1].endswith(b"MsgProcessMessage"):
                        h = dict(fields(body))[5]
                        packet = dict(fields(any_msg[2]))[4]
                        assert auth
                        deliveries.append(packet)
                        for height_to_check in (h - 1, h - 1, h):
                            probes.append(
                                probe(
                                    CORE,
                                    "VerifyDryRun",
                                    msg(1, auth) + msg(2, packet),
                                    height_to_check,
                                )
                            )
    stream = []
    for i, req in enumerate(records):
        stream.append(req)
        if i and i % 2 == 0:
            stream.extend(
                q for q in probes if dict(fields(next(fields(q))[1]))[3] == i // 2
            )
    expected = oracle(b"".join(map(frame, stream)))
    for packet in deliveries:
        matches = [
            dict(fields(next(fields(reply))[1])).get(7, b"")
            for q, reply, _ in expected
            if packet in q and b"/VerifyDryRun" in q
        ]
        assert matches == [b"", b"", b""], matches
    expected.sort(key=lambda row: next(fields(row[0]))[0] == 6)
    raw = b"".join(frame(q) for q, _, _ in expected)
    actual = check_output([exe, "abci-signed"], input=raw)
    errors = {}
    for (q, a, _), r in zip(expected, frames(actual), strict=True):
        if a != r:
            path = dict(fields(next(fields(q))[1])).get(2)
            errors.setdefault(path, (len(a), len(r), a[:160], r[:160]))
    assert not errors, errors
    print(net, len(probes), "Hyperlane queries matched")


if __name__ == "__main__":
    for name in sys.argv[1:] or (
        "hyperlane",
        "v9-hyperlane",
        "zkism-forwarding",
        "v9-zkism-forwarding",
    ):
        check(name)

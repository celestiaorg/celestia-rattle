"""Exercise signed Warp synthetic issuance, redemption and token administration."""

import hashlib
import json

from commit_vectors import check_output, exe
from cryptography.hazmat.primitives.asymmetric import ec
from protocol import fields, frame, frames, msg, num, oracle
from signed_check import address, public, sign
from signed_redelegation import history, values


def check(net, scenario):
    records = history(net)
    init = dict(fields(next(fields(records[0]))[1]))
    g = json.loads(init[5])
    keys = [ec.generate_private_key(ec.SECP256K1()) for _ in range(2)]
    a, b = map(address, keys)
    for i, addr in enumerate((a, b), 2):
        g["auth"]["accounts"].append(
            dict(
                g["auth"]["accounts"][0],
                address=addr.decode(),
                pub_key=None,
                account_number=str(i),
                sequence="0",
            )
        )
        g["bank"]["balances"].append(
            {
                "address": addr.decode(),
                "coins": [{"denom": "utia", "amount": "1000000"}],
            }
        )
    g["bank"]["supply"][0]["amount"] = str(
        int(g["bank"]["supply"][0]["amount"]) + 2000000
    )
    other = {"denom": "atom", "amount": "1000"}
    g["bank"]["balances"][-2]["coins"].insert(0, other)
    g["bank"]["supply"].insert(0, other)
    reqs = [
        msg(
            5,
            msg(1, init[1])
            + msg(2, init[2])
            + msg(3, init[3])
            + msg(5, json.dumps(g).encode())
            + num(6, init[6]),
        )
    ]

    def tx(who, seq, *items):
        return sign(
            keys[who],
            (a, b)[who],
            seq=seq,
            account=2 + who,
            chain=init[2],
            messages=items,
            gas=300000,
            fee_amount=10000,
        )

    def identifier(prefix, kind=0, index=0):
        raw = prefix.ljust(20, b"\0") + kind.to_bytes(4) + index.to_bytes(8)
        return b"0x" + raw.hex().encode()

    def call(name, data, who=a):
        return msg(1, b"/hyperlane." + name + b".v1.Msg" + data[0]) + msg(
            2, msg(1, who) + data[1]
        )

    cases, want, queries = scenario(
        a, b, keys, tx, identifier, call, net.startswith("v9-")
    )
    for h, txs in enumerate(cases, 1):
        body = next(fields(records[2 * h - 1]))[1]
        reqs.extend([msg(20, b"".join(msg(1, t) for t in txs) + body), msg(11)])
        reqs.extend(queries(h))
    raw = b"".join(map(frame, reqs))
    expected = oracle(raw)
    actual = check_output([exe, "abci-signed"], input=raw)
    failures = []
    codes = []
    for i, ((q, r, _), got) in enumerate(zip(expected, frames(actual), strict=True)):
        if next(fields(q))[0] == 20:

            def results(reply):
                return [dict(fields(x)) for x in values(next(fields(reply))[1], 2)]

            codes.extend(x.get(1, 0) for x in results(r))
            if r != got:
                for x, y in zip(results(r), results(got), strict=True):
                    if x != y:
                        failures.append(
                            (
                                i,
                                [
                                    (k, str(x.get(k))[:135], str(y.get(k))[:135])
                                    for k in set(x) | set(y)
                                    if x.get(k) != y.get(k)
                                ],
                            )
                        )
        if got != r:
            failures.append((i, "reply", r[:95], got[:95]))
    print(net, codes)
    assert not failures, failures[:9]
    assert codes == want


def setup_warp(a, keys, identifier, call):
    ism = identifier(b"router_ism")
    mailbox = identifier(b"hyperlane")
    hook = identifier(b"router_post_dispatch")
    merkle = identifier(b"router_post_dispatch", 3, 1)
    token = identifier(b"router_app", 2)
    router = b"0x" + b"ab" * 32

    def core(name, data):
        return call(b"core", (name, data))

    def warp(name, data, who=a):
        return call(b"warp", (name, msg(2, token) + data), who)

    setup = [
        call(b"core.interchain_security", (b"CreateNoopIsm", b"")),
        call(b"core.post_dispatch", (b"CreateNoopHook", b"")),
        core(b"CreateMailbox", num(2, 5) + msg(3, ism) + msg(4, hook)),
        call(b"core.post_dispatch", (b"CreateMerkleTreeHook", msg(2, mailbox))),
        core(b"SetMailbox", msg(2, mailbox) + msg(5, merkle)),
    ]
    create = call(b"warp", (b"CreateSyntheticToken", msg(2, mailbox)))
    enroll = warp(
        b"EnrollRemoteRouter", msg(3, num(1, 6) + msg(2, router) + msg(3, b"1000"))
    )
    user = hashlib.new("ripemd160", hashlib.sha256(public(keys[0])).digest()).digest()
    packet = (
        bytes([3])
        + bytes(4)
        + (6).to_bytes(4)
        + bytes.fromhex(router[2:].decode())
        + (5).to_bytes(4)
        + bytes.fromhex(token[2:].decode())
        + user.rjust(32, b"\0")
        + (100).to_bytes(32)
    )
    return setup, create, enroll, packet, mailbox, warp


def deliver(a, mailbox, packet, metadata=b""):
    return msg(1, b"/hyperlane.core.v1.MsgProcessMessage") + msg(
        2,
        msg(1, mailbox)
        + msg(2, a)
        + msg(3, b"0x" + metadata.hex().encode())
        + msg(4, b"0x" + packet.hex().encode()),
    )


def synthetic(a, b, keys, tx, identifier, call, legacy):
    setup, create, enroll, packet, mailbox, warp = setup_warp(a, keys, identifier, call)
    receive = deliver(a, mailbox, packet)
    router = b"0x" + packet[9:41].hex().encode()
    hook = identifier(b"router_post_dispatch")
    ism = identifier(b"router_ism")
    token = identifier(b"router_app", 2)

    def burn(n):
        return warp(
            b"RemoteTransfer",
            num(3, 6)
            + msg(4, router)
            + msg(5, str(n).encode())
            + msg(6, hook)
            + msg(7, b"1000")
            + msg(8, msg(1, b"utia") + msg(2, b"1")),
        )

    low = identifier(b"router_ism", 1, 1)
    high = identifier(b"router_ism", 1, 2)

    def route(target, d):
        return msg(2, msg(1, target) + num(2, d))

    def register(target, d):
        return call(
            b"core.interchain_security", (b"CreateRoutingIsm", route(target, d))
        )

    assign = warp(b"SetToken", msg(3, b) + msg(4, high))
    enable = msg(
        1, b"/hyperlane.core.interchain_security.v1.MsgSetRoutingIsmDomain"
    ) + msg(2, msg(1, low) + route(ism, 6) + msg(3, a))
    unroll = warp(b"UnrollRemoteRouter", num(3, 6), b)
    cases = [
        [tx(0, 0, *setup)],
        [tx(0, 1, create, enroll, register(ism, 5), register(low, 6), assign)],
        [tx(0, 2, receive)],
        [tx(0, 3, enable, receive)],
        [tx(0, 4, burn(40))],
        [tx(0, 5, burn(60))],
        [tx(0, 6, assign)],
        [tx(1, 0, unroll, unroll)],
        [tx(1, 1, unroll)],
        [tx(1, 2, unroll)],
        [tx(1, 3, warp(b"SetToken", num(7, 1), b))],
    ]

    def queries(h):
        if h >= 2:
            for method in (b"Token", b"BridgedSupply", b"RemoteRouters"):
                yield msg(
                    6,
                    msg(1, msg(1, token))
                    + msg(2, b"/hyperlane.warp.v1.Query/" + method),
                )

    return cases, [0, 0, 8, 0, 0, 0] + [1, 1, 0, 1, 0], queries


def payments(a, b, keys, tx, identifier, call, legacy):
    igp = identifier(b"router_post_dispatch", 4)

    def post(name, data=b"", who=a):
        return call(b"core.post_dispatch", (name, msg(2, igp) + data), who)

    create = call(b"core.post_dispatch", (b"CreateIgp", msg(2, b"utia")))
    cfg = num(1, 6) + msg(2, msg(1, b"10000000000") + msg(2, b"2")) + msg(3, b"10")
    configure = post(b"SetDestinationGasConfig", msg(3, cfg))

    def pay(cap, dest=6, denom=b"utia"):
        coin = msg(1, denom) + msg(2, str(cap).encode())
        return post(
            b"PayForGas",
            msg(3, b"0x" + b"cc" * 32) + num(4, dest) + msg(5, b"100") + msg(6, coin),
        )

    move = post(b"SetIgpOwner", msg(3, b))
    claim = post(b"Claim", who=b)
    renounce = post(b"SetIgpOwner", num(4, 1), b)
    cases = [
        [tx(0, 0, create, configure)],
        [tx(0, 1, pay(400))],
        [tx(0, 2, pay(220)), tx(1, 0, post(b"Claim", who=b))],
        [tx(0, 3, pay(219))],
        [tx(0, 4, pay(0))],
        [tx(0, 5, pay(20, 7))],
        [tx(0, 6, post(b"SetIgpOwner"))],
        [tx(0, 7, move)],
        [tx(0, 8, move)],
        [tx(0, 9, post(b"Claim"))],
        [tx(0, 10, pay(400, 6, b"atom"))],
        [tx(1, 1, claim)],
        [tx(1, 2, claim)],
        [tx(1, 3, renounce)],
    ]
    codes = [
        0,
        0,
        0,
        1,
        0 if legacy else 1,
        1,
        0 if legacy else 1,
        5,
        0,
        1,
        1,
        0 if legacy else 1,
        0,
        1,
        0,
    ]
    query = msg(
        6, msg(1, msg(1, igp)) + msg(2, b"/hyperlane.core.post_dispatch.v1.Query/Igp")
    )
    return cases, codes, lambda h: [query]


def routing(a, b, keys, tx, identifier, call, legacy):
    package = b"core.interchain_security"
    default = identifier(b"router_ism")
    alternate = identifier(b"router_ism", 0, 1)
    router = identifier(b"router_ism", 1, 2)
    missing = identifier(b"router_ism", 0, 7)
    create = call(package, (b"CreateNoopIsm", b""))

    def route(d, target=default):
        return msg(2, msg(1, target) + num(2, d))

    def register(*items):
        return call(package, (b"CreateRoutingIsm", b"".join(items)))

    def update(name, data):
        return msg(1, b"/hyperlane." + package + b".v1.Msg" + name) + msg(
            2, msg(1, router) + data
        )

    def change(r, owner=a):
        return update(b"SetRoutingIsmDomain", r + msg(3, owner))

    remove = update(b"RemoveRoutingIsmDomain", num(2, 6) + msg(3, a))
    move = update(b"UpdateRoutingIsmOwner", msg(2, a) + msg(3, b))
    renounce = update(b"UpdateRoutingIsmOwner", msg(2, b) + num(4, 1))
    cases = [
        [tx(0, 0, create, create)],
        [tx(0, 1, register(route(6), route(6)))],
        [tx(0, 2, register(route(6), route(5)))],
        [tx(0, 3, change(route(6, alternate)))],
        [tx(0, 4, change(route(7, missing)))],
        [tx(0, 5, remove, remove)],
        [tx(0, 6, change(route(7)))],
        [tx(0, 7, move)],
        [tx(0, 8, remove)],
        [tx(1, 0, renounce)],
    ]
    query = msg(6, msg(2, b"/hyperlane.core.interchain_security.v1.Query/Isms"))
    return cases, [0, 11, 0, 0, 7, 0, 0, 0, 9, 0], lambda h: [query]


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        check(name, routing)
        check(name, synthetic)
        check(name, payments)

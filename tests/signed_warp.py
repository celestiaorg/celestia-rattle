"""Exercise signed Warp synthetic issuance, redemption and token administration."""

import hashlib

from protocol import msg, num
from signed_check import public
from signed_scenario import compare


def identifier(prefix, kind=0, index=0):
    raw = prefix.ljust(20, b"\0") + kind.to_bytes(4) + index.to_bytes(8)
    return b"0x" + raw.hex().encode()


def check(net, scenario, **options):
    def run(a, b, keys, tx, legacy):
        def call(name, data, who=a):
            return msg(1, b"/hyperlane." + name + b".v1.Msg" + data[0]) + msg(
                2, msg(1, who) + data[1]
            )

        return scenario(a, b, keys, tx, identifier, call, legacy)

    compare(net, run, **options)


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


def synthetic(a, b, keys, tx, identifier, call, legacy, amount=100):
    setup, create, enroll, packet, mailbox, warp = setup_warp(a, keys, identifier, call)
    receive = deliver(a, mailbox, packet[:-32] + amount.to_bytes(32))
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
    first = 40 if amount == 100 else 2**241 + 171
    cases = [
        [tx(0, 0, *setup)],
        [tx(0, 1, create, enroll, register(ism, 5), register(low, 6), assign)],
        [tx(0, 2, receive)],
        [tx(0, 3, enable, receive)],
        [tx(0, 4, burn(first))],
        [tx(0, 5, burn(amount - first))],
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
        check(name, lambda *args: synthetic(*args, amount=2**256 - 1))
        check(name, payments)

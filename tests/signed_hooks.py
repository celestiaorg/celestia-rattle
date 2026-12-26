"""Differential signed Hyperlane dispatch through required and optional hooks."""

import hashlib
from functools import partial

from protocol import msg, num
from signed_check import bech32
from signed_warp import check, deliver, setup_warp


def hooks(
    a,
    b,
    keys,
    tx,
    identifier,
    call,
    legacy,
    *,
    alternate=False,
    amount=100,
    edge=False,
    locked=(),
):
    setup, create, enroll, packet, mailbox, warp = setup_warp(a, keys, identifier, call)
    noop = identifier(b"router_post_dispatch")
    tree = identifier(b"router_post_dispatch", 3, 1)
    igp = identifier(b"router_post_dispatch", 4, 2)
    recipient = b"0x" + packet[9:41].hex().encode()
    token = identifier(b"router_app", 2)
    unit = b"atom" if alternate else b"utia"
    cfg = (
        num(1, 6)
        + msg(2, msg(1, b"10000000000") + msg(2, b"2" if not alternate else b"1"))
        + msg(3, b"10")
    )
    register = call(b"core.post_dispatch", (b"CreateIgp", msg(2, unit)))
    config = call(
        b"core.post_dispatch", (b"SetDestinationGasConfig", msg(2, igp) + msg(3, cfg))
    )

    def transfer(hook, md, cap=b"5000"):
        fee = msg(1, b"utia") + msg(2, cap)
        return warp(
            b"RemoteTransfer",
            num(3, 6)
            + msg(4, recipient)
            + msg(5, b"5")
            + (msg(6, hook) if hook else b"")
            + msg(7, b"1000")
            + msg(8, fee)
            + msg(9, md),
        )

    def forward(
        addr,
        md,
        denom=b"utia",
        cap=b"5000",
        recipient=recipient,
        token=token,
        hook=noop,
    ):
        fee = msg(1, denom) + msg(2, cap)
        return msg(1, b"/celestia.forwarding.v1.MsgForward") + msg(
            2,
            msg(1, a)
            + msg(2, addr)
            + num(3, 6)
            + msg(4, recipient)
            + msg(5, token)
            + msg(6, fee)
            + msg(7, hook)
            + msg(8, md),
        )

    def sha(data):
        return hashlib.sha256(data).digest()

    bound = (
        (6).to_bytes(32, "big")
        + packet[9:41]
        + packet[45:77]
        + bytes.fromhex(noop[2:].decode())
        + bytes.fromhex("cafE")
    )
    addr = sha(sha(b"module") + b"forwarding\0" + sha(b"\1" + sha(bound)))[:20]
    deposit = (
        packet[:1]
        + (1).to_bytes(4, "big")
        + packet[5:77]
        + addr.rjust(32, b"\0")
        + amount.to_bytes(32)
    )
    items = [setup, [create, enroll, register, config], [deliver(a, mailbox, packet)]]
    items.extend(
        [
            [transfer(hook, md)]
            for hook, md in [
                (noop, b"0xdeadbeef"),
                (b"", b"CAFE"),
                (tree, b"12"),
                (igp, b"0xab"),
                (noop, b"zz"),
            ]
        ]
    )
    both = call(b"core", (b"SetMailbox", msg(2, mailbox) + msg(4, igp) + msg(5, igp)))
    items.extend(
        [
            [both],
            [transfer(igp, b"aa")],
            [transfer(igp, b"aa", b"4039")],
            [transfer(igp, b"aa", b"1")],
            [transfer(igp, b"aa", b"2020")],
        ]
    )
    want = [0] * 7 + [1, 0, 0, 1, 1, 1]
    if alternate:
        # SDK Int treats a leading zero as octal and persists decimal digits.
        low = cfg.replace(b"10000000000", b"01000000000")
        cheaper = call(
            b"core.post_dispatch",
            (b"SetDestinationGasConfig", msg(2, igp) + msg(3, low)),
        )
        items = items[:3] + [
            [both, cheaper],
            [deliver(a, mailbox, deposit)],
            [forward(bech32(addr), b"cafe", unit)],
        ]
        want = [0] * 6
    elif not legacy:
        want.extend([1, 1, 1, 0, 1, 1, 0])
        items.extend(
            [
                [forward(b, b"f")],
                [forward(b, b"0xzz")],
                [forward(b, b"CAFE")],
                [deliver(a, mailbox, deposit)],
                [forward(bech32(addr), b"0xcafe", b"atom")],
                [forward(bech32(addr), b"0xcafe", cap=b"2019")],
                [forward(bech32(addr), b"0xcafe")],
            ]
        )
    if edge:

        def bare():
            return forward(
                bech32(addr),
                b"cafe",
                recipient=recipient[2:].upper(),
                token=token[2:].upper(),
                hook=noop[2:].upper(),
            )

        items = [
            setup,
            [forward(bech32(addr), b"cafe")],
            [bare()],
            [create, enroll, register, config],
            [bare()],
            [forward(bech32(addr), b"ff", hook=b"xyz")],
            [forward(bech32(addr), b"ff", hook=b"z" * 64)],
            [deliver(a, mailbox, packet)],
            [deliver(a, mailbox, deposit)],
            [bare()],
        ]
        want = [0, 1, 1, 0, 3, 1, 1, 0, 0, 0]
    if locked:
        # The forwarding address holds an account with locked coins of its own.
        end, delayed = locked
        locked = msg(1, b"hyperlane/" + token) + msg(2, b"70")
        lock = msg(1, b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount") + msg(
            2,
            msg(1, a)
            + msg(2, bech32(addr))
            + msg(3, locked)
            + num(4, end)
            + num(5, delayed)
            + num(6, 1791955000),
        )
        items = [
            setup,
            [create, enroll, register, config],
            [deliver(a, mailbox, packet)],
            [lock],
            [forward(bech32(addr), b"cafe")],
            [deliver(a, mailbox, deposit)],
            [both],
            [forward(bech32(addr), b"cafe")],
            [forward(bech32(addr), b"cafe")],
        ]
        want = None
    return (
        [[tx(0, i, *messages)] for i, messages in enumerate(items)],
        want,
        lambda h: [],
    )


if __name__ == "__main__":
    # celestia-rs differs from Go in the texts of three failures.
    for net in ("empty", "v9-empty"):
        check(net, hooks, recorded="hooks")
    check("empty", partial(hooks, edge=True), recorded="hooks-edge")
    check("empty", partial(hooks, alternate=True), recorded="hooks-alternate")
    check("empty", partial(hooks, amount=2**253 + 175), recorded="hooks-amount")
    # Nothing, one part or all of the locked coins is free at the first forward.
    for i, locked in enumerate([(4000000000, 1), (1791956000, 0), (1791955001, 1)]):
        check("empty", partial(hooks, locked=locked), recorded=f"hooks-locked-{i}")

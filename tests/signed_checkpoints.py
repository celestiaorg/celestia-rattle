"""Generate fresh signed EIP-191 checkpoints for both Hyperlane multisig formats."""

from coincurve import PrivateKey
from Crypto.Hash import keccak
from protocol import msg, num
from signed_warp import check, deliver, setup_warp


def digest(*parts):
    return keccak.new(data=b"".join(parts), digest_bits=256).digest()


def eth_key():
    key = PrivateKey()
    return b"0x" + digest(key.public_key.format(compressed=False)[1:])[
        -20:
    ].hex().encode(), key


def metadata(packet, validators, merkle):
    message = digest(packet)
    hook = digest(b"hook")
    index = (17).to_bytes(4)
    root = digest(b"root")
    prefix = hook + root + index
    if merkle:
        leaf = 9
        proof = [digest(bytes([i])) for i in range(32)]
        root = message
        for level, sibling in enumerate(proof):
            root = digest(sibling, root) if leaf >> level & 1 else digest(root, sibling)
        message = digest(b"signed leaf")
        prefix = hook + leaf.to_bytes(4) + message + b"".join(proof) + index
    domain = digest(packet[5:9], hook, b"HYPERLANE")
    h = digest(
        b"\x19Ethereum Signed Message:\n32", digest(domain, root, index, message)
    )
    signatures = []
    for _, key in validators:
        sig = key.sign_recoverable(h, hasher=None)
        signatures.append(sig[:64] + bytes([27 + sig[64]]))
    return prefix, signatures


def scenario(merkle):
    def run(a, b, keys, tx, identifier, call, legacy):
        setup, create, enroll, packet, mailbox, warp = setup_warp(
            a, keys, identifier, call
        )
        validators = sorted(eth_key() for _ in range(3))
        ism = identifier(b"router_ism", 4 if merkle else 5, 1)
        name = (
            b"CreateMerkleRootMultisigIsm" if merkle else b"CreateMessageIdMultisigIsm"
        )

        def register(v, t=2):
            return call(
                b"core.interchain_security",
                (name, b"".join(msg(2, x) for x, _ in v) + num(3, t)),
            )

        assign = warp(b"SetToken", msg(4, ism))
        prefix, sigs = metadata(packet, validators, merkle)

        def receive(data):
            return deliver(a, mailbox, packet, data)

        cases = [
            [tx(0, 0, *setup)],
            [tx(0, 1, register(validators, 4))],
            [tx(0, 2, register(validators[::-1]))],
            [tx(0, 3, register(validators[:1] * 2))],
            [tx(0, 4, register(validators), create, enroll, assign)],
        ]
        for data in (
            b"",
            prefix + b"x",
            prefix + sigs[0],
            prefix + sigs[2] + sigs[0],
            prefix + sigs[0] + sigs[2],
        ):
            cases.append([tx(0, len(cases), receive(data))])
        query = msg(6, msg(2, b"/hyperlane.core.interchain_security.v1.Query/Isms"))

        def queries(h):
            yield query
            if h == 5:
                for data in [
                    prefix + sigs[0] + sigs[2],
                    prefix + sigs[2] + sigs[0],
                    prefix,
                ]:
                    for limit in (b"", b"12000", b"15000"):
                        request = (
                            msg(1, ism)
                            + msg(2, b"0x" + packet.hex().encode())
                            + msg(3, b"0x" + data.hex().encode())
                            + msg(4, limit)
                        )
                        yield msg(
                            6,
                            msg(1, request)
                            + msg(2, b"/hyperlane.core.v1.Query/VerifyDryRun"),
                        )

        return cases, [0, 2, 2, 2, 0, 1, 1, 1, 1, 0], queries

    return run


def announcements(a, b, keys, tx, identifier, call, legacy):
    setup, _, _, _, mailbox, _ = setup_warp(a, keys, identifier, call)
    validators = sorted(eth_key() for _ in range(2))

    def announce(i, uri, signer=None):
        tag = digest(
            (5).to_bytes(4),
            bytes.fromhex(mailbox[2:].decode()),
            b"HYPERLANE_ANNOUNCEMENT",
        )
        h = digest(b"\x19Ethereum Signed Message:\n32", digest(tag, uri))
        key = validators[i if signer is None else signer][1]
        sig = key.sign_recoverable(h, hasher=None)
        sig = sig[:64] + bytes([27 + sig[64]])
        return msg(
            1, b"/hyperlane.core.interchain_security.v1.MsgAnnounceValidator"
        ) + msg(
            2,
            msg(1, validators[i][0])
            + msg(2, uri)
            + msg(3, b"0x" + sig.hex().encode())
            + msg(4, mailbox)
            + msg(5, a),
        )

    first = announce(0, b"s3://bucket/first")
    second = announce(0, b"s3://bucket/second?x=1&y=2")
    cases = [
        [tx(0, 0, *setup)],
        [tx(0, 1, first)],
        [tx(0, 2, first)],
        [tx(0, 3, second)],
        [tx(0, 4, announce(0, b"file://missing", 1))],
        [tx(0, 5, announce(1, b"s3://bucket/other"))],
        [tx(0, 6, announce(0, b"s3://bucket/third"), first)],
        [tx(0, 7, announce(0, b"s3://bucket/third"))],
    ]

    def queries(h):
        for addr, _ in validators:
            for method in (
                b"AnnouncedStorageLocations",
                b"LatestAnnouncedStorageLocation",
            ):
                yield msg(
                    6,
                    msg(1, msg(1, mailbox) + msg(2, addr))
                    + msg(2, b"/hyperlane.core.interchain_security.v1.Query/" + method),
                )

    return cases, [0, 0, 3, 0, 5, 0, 3, 0], queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        check(net, announcements)
        for merkle in (False, True):
            check(net, scenario(merkle))

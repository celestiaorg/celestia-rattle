"""Check pre-ante errors on bridge messages on both app versions."""

from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries
from test_bank import send


def scenario(a, b, keys, tx, legacy):
    addr = b"0x" + b"01" * 32
    invalid = []

    def forward(
        signer=a, receiver=b, dest=addr, token=addr, denom=b"utia", amount=b"5"
    ):
        body = (
            msg(1, signer)
            + msg(2, receiver)
            + msg(4, dest)
            + msg(5, token)
            + msg(6, msg(1, denom) + msg(2, amount))
        )
        invalid.append((1, any_msg(b"/celestia.forwarding.v1.MsgForward", body)))

    forward(signer=b"bad")
    forward(receiver=b"bad")
    for value in [b"", b"bad", b"x" * 64]:
        forward(dest=value)
        forward(token=value)
    forward(denom=b"u")
    forward(amount=b"")
    forward(amount=b"-1")
    invalid.append((1, any_msg(b"/cosmos.gov.v1.MsgExecLegacyContent", msg(2, b"bad"))))

    def zk(code, name, data):
        invalid.append((code, any_msg(b"/celestia.zkism.v1.Msg" + name, data)))

    def create(code, key=b"", state=bytes(32), tree=bytes(32)):
        zk(
            code,
            b"CreateInterchainSecurityModule",
            msg(1, a) + msg(2, state) + msg(3, tree) + msg(4, key),
        )

    create(7, state=bytes(31))
    create(7, state=bytes(2049))
    create(9, tree=b"")
    create(3)
    count = 3 if legacy else 6
    size = 300 + 32 * count
    key = bytearray(size)
    create(3, key)
    for i in [0, 32, 64, 128, 192, 224]:
        key[i] = 128
        create(3, key)
    key[291] = count
    key[-8] = 1
    create(3, key)
    key[-8] = 0
    key[-4] = 1
    create(3, key)
    key[-4] = 0
    create(3, key)
    for name in (b"UpdateInterchainSecurityModule", b"SubmitMessages"):
        for code, identifier in [
            (18, b""),
            (18, msg(1, b"0x" + b"0" * 64)),
            (5, msg(1, addr)),
        ]:
            zk(code, name, identifier + msg(4, a))
    zk(
        11,
        b"UpdateInterchainSecurityModule",
        msg(1, addr)
        + msg(2, bytes(260 if legacy else 356))
        + msg(3, bytes(4113))
        + msg(4, a),
    )
    raw = [tx(0, 0, item) for _, item in invalid]

    def probes(h):
        return (
            [q for t in raw for q in [msg(8, msg(1, t)), *queries(t)]] if h == 1 else []
        )

    return [[], raw + [tx(0, 0, send(a, b, 1))]], [c for c, _ in invalid] + [0], probes


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        # celestia-rs differs from Go in the text for invalid hex.
        compare(net, scenario, recorded="bridge-basic")

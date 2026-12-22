"""Compare connection preconditions, client status and sequence exhaustion."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from protocol import msg
from connection_handshake import handshake, NOW
from signed_forwarding import setup
from signed_scenario import compare


def run(net, case):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        ibc = g["ibc"]
        if case == "frozen":
            ibc["client_genesis"]["clients"][0]["client_state"]["is_frozen"] = True
        if case == "wrap":
            ibc["connection_genesis"]["next_connection_sequence"] = str(2**64 - 1)

    def scenario(a, b, keys, tx, legacy):
        init, ack = handshake(key, a, False)
        attempt, confirm = handshake(key, a, True)
        if case == "wrap":
            items = [init, init]
            codes = [0, 0]
        elif case == "missing":
            items = [
                it.replace(b"06-solomachine-0", b"06-solomachine-9")
                for it in (init, attempt)
            ]
            codes = [4, 4]
        elif case == "wrong":
            items = [
                init,
                confirm,
                attempt,
                ack.replace(b"connection-1", b"connection-2"),
            ]
            codes = [0, 6, 0, 6]
        else:
            items = [init, attempt]
            codes = [29, 29]
        return (
            [[tx(0, i, item)] for i, item in enumerate(items)],
            codes,
            lambda h: [msg(6, msg(2, b"/ibc.core.connection.v1.Query/Connections"))],
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for case in ("missing", "frozen", "wrong", "wrap"):
            run(net, case)

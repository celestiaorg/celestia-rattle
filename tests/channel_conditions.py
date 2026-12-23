"""Check transfer handshake preconditions and the connection feature allowlist."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from channel_handshake import NOW, handshake
from signed_forwarding import setup
from signed_scenario import compare
from protocol import msg


def run(net, kind):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        ibc = g["ibc"]
        conn = ibc["connection_genesis"]["connections"][0]
        if kind == "init":
            conn["state"] = "STATE_INIT"
        if kind == "versions":
            conn["versions"] *= 2
        if kind == "features":
            conn["versions"][0]["features"] = ["ORDER_ORDERED"]
        if kind == "frozen":
            ibc["client_genesis"]["clients"][0]["client_state"]["is_frozen"] = True
        if kind == "limit":
            ibc["channel_genesis"]["next_channel_sequence"] = str(2**32)

    def scenario(a, b, keys, tx, legacy):
        hop = b"connection-8" if kind == "missing" else b"connection-0"
        peer = b"other-port" if kind.startswith("peer") else b"transfer"
        upgrade = 35 if kind.startswith("upgrade") else 0
        init, ack = handshake(
            key, a, False, hop=hop, peer_port=peer, upgrade_sequence=upgrade
        )
        attempt, confirm = handshake(
            key, a, True, hop=hop, peer_port=peer, upgrade_sequence=upgrade
        )
        if kind == "missing":
            items = [init, attempt]
            codes = [3, 3]
        elif kind == "init":
            items = [attempt, init, ack]
            codes = [6, 0, 6]
        elif kind == "frozen":
            items = [init]
            codes = [29]
        elif kind.startswith(("peer", "upgrade")):
            items = [init, ack] if not kind.endswith("-try") else [attempt, confirm]
            codes = [0, 0]
        else:
            items = [init, attempt]
            codes = [9, 9]
        return (
            [[], *[[tx(0, i, item)] for i, item in enumerate(items)]],
            codes,
            lambda h: [msg(6, msg(2, b"/ibc.core.channel.v1.Query/Channels"))],
        )

    print(net, kind)
    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind in (
            "missing",
            "init",
            "versions",
            "features",
            "frozen",
            "limit",
            "peer",
            "peer-try",
            "upgrade",
            "upgrade-try",
        ):
            run(net, kind)

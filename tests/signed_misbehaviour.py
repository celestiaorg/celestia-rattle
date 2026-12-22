"""Compare both IBC client message routes using signed solo-machine evidence."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from protocol import msg, num
from signed_forwarding import setup
from signed_spend import any_msg
from signed_scenario import compare

NOW = 1750000000000000000


def evidence_for(key, a, action):
    def signed(value, time=NOW, path=msg(1, b"ibc") + msg(1, b"key"), corrupt=False):
        doc = (
            num(1, 1) + num(2, time) + msg(3, b"tester") + msg(4, path) + msg(5, value)
        )
        signature = msg(
            1, num(1, 1) + msg(2, key.sign(doc + (b"." if corrupt else b"")))
        )
        return msg(1, signature) + msg(2, path) + msg(3, value) + num(4, time)

    client = b"06-solomachine-0"
    one = signed(b"one")
    two = signed(b"two")

    def evidence(left=one, right=two, seq=1, ident=client):
        raw = num(1, seq) + msg(2, left) + msg(3, right)
        item = any_msg(b"/ibc.lightclients.solomachine.v3.Misbehaviour", raw)
        return any_msg(
            b"/ibc.core.client.v1.Msg" + action,
            msg(1, ident) + msg(2, item) + msg(3, a),
        )

    return signed, evidence


def run(net, action):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(
            g, a, b, key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw), NOW
        )

    def scenario(a, b, keys, tx, legacy):
        signed, evidence = evidence_for(key, a, action)
        one = signed(b"one")
        client = b"06-solomachine-0"
        invalid = [
            evidence(seq=0),
            evidence(left=msg(2, b"x")),
            evidence(right=signed(b"")),
            evidence(left=signed(b"1", path=b"")),
            evidence(right=signed(b"two", 0)),
            evidence(right=one),
            evidence(right=signed(b"one", NOW + 1)),
        ]
        rejected = [
            evidence(ident=b"06-solomachine-99"),
            evidence(left=signed(b"one", corrupt=True)),
            evidence(right=signed(b"two", corrupt=True)),
            evidence(),
            evidence(),
        ]
        cases = [[tx(0, 0, item)] for item in invalid] + [
            [tx(0, i, item)] for i, item in enumerate(rejected)
        ]

        def queries(h):
            return [
                msg(
                    6,
                    msg(1, msg(1, client))
                    + msg(2, b"/ibc.core.client.v1.Query/" + method),
                )
                for method in (b"ClientStatus", b"ClientState")
            ]

        return cases, [13, 4, 4, 4, 4, 13, 13, 4, 5, 5, 0, 29], queries

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for action in (b"SubmitMisbehaviour", b"UpdateClient"):
            run(net, action)

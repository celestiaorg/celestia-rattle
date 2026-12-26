"""Relay any counterparty state through a Tendermint client.

Each claim gets its own consensus height. The trees have one leaf, so the
proofs need no paths, and no claim depends on the outcome of another one.
"""

from hashlib import sha256

from import_channels import configure as channels, encoded
from import_grants import when
from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg
from test_state import uint

START = 1791955755
CLIENT = "07-tendermint-0"
CHANNEL = b"/ibc.core.channel.v1.Msg"
LEAF = num(1, 1) + num(3, 1) + num(4, 1) + msg(5, b"\0")
SPEC = dict(
    leaf_spec=dict(
        hash="SHA256",
        prehash_key="NO_HASH",
        prehash_value="SHA256",
        length="VAR_PROTO",
        prefix="AA==",
    ),
    inner_spec=dict(
        child_order=[0, 1],
        child_size=32,
        min_prefix_length=1,
        max_prefix_length=1,
        hash="SHA256",
    ),
)


def leaf(key, value):
    digest = sha256(value).digest()
    return (
        msg(1, key) + msg(2, value) + msg(3, LEAF),
        sha256(b"\0" + uint(len(key)) + key + b"\x20" + digest).digest(),
    )


class Claims:
    def __init__(self):
        self.roots = []

    def __call__(self, path, value=None):
        """Return the proof fields, and claim absence without a value."""
        if value is None:
            # The one leaf sorts before the path, so nothing holds the path.
            low, root = leaf(b"\x01", b"x")
            first = msg(2, msg(1, path) + msg(2, low))
        else:
            low, root = leaf(path, value)
            first = msg(1, low)
        store, root = leaf(b"ibc", root)
        self.roots.append(root)
        height = num(1, 1) + num(2, len(self.roots))
        return msg(1, first) + msg(1, msg(1, store)), height


def commitment(data, timeout, height=(0, 0)):
    raw = timeout.to_bytes(8, "big") + b"".join(n.to_bytes(8, "big") for n in height)
    return sha256(raw + sha256(data).digest()).digest()


def genesis(g, a, b, roots, adjust=None):
    """Replace the IBC state with one client, connection and open channel."""
    channels(g, a, b)
    ibc = g["ibc"]
    tm = "/ibc.lightclients.tendermint.v1."
    height = lambda n: dict(revision_number="1", revision_height=str(n))
    state = {
        "@type": tm + "ClientState",
        "chain_id": "example-1",
        "trust_level": dict(numerator="1", denominator="3"),
        "trusting_period": "9000000s",
        "unbonding_period": "9900000s",
        "max_clock_drift": "30s",
        "frozen_height": dict(revision_height="0", revision_number="0"),
        "latest_height": height(len(roots) + 1),
        "proof_specs": [SPEC, SPEC],
        "upgrade_path": ["upgrade", "upgradedIBCState"],
    }
    states = [
        dict(
            height=height(n),
            consensus_state={
                "@type": tm + "ConsensusState",
                "timestamp": when(START - 10),
                "root": dict(hash=encoded(root)),
                "next_validators_hash": bytes(32).hex(),
            },
        )
        for n, root in enumerate([*roots, bytes(32)], 1)
    ]
    ibc["client_genesis"].update(
        next_client_sequence="1",
        clients=[dict(client_id=CLIENT, client_state=state)],
        clients_consensus=[dict(client_id=CLIENT, consensus_states=states)],
        clients_metadata=[],
    )
    ibc["connection_genesis"]["connections"][0]["delay_period"] = "0"
    ch = ibc["channel_genesis"]
    ch["channels"] = ch["channels"][:1]
    ch["next_channel_sequence"] = "1"
    ch.update(commitments=[], receipts=[], acknowledgements=[])
    for name in ("send", "recv", "ack"):
        ch[name + "_sequences"] = [
            dict(port_id="transfer", channel_id="channel-0", sequence="1")
        ]
    path = "capabilities/ports/transfer/channels/channel-0"
    both = lambda name: [dict(module=m, name=name) for m in ("ibc", "transfer")]
    g["capability"].update(
        index="2", owners=[dict(index="1", index_owners=dict(owners=both(path)))]
    )
    if adjust:
        adjust(g, a, b)


def receive(claim, signer, seq, data, timeout=(START + 10**7) * 10**9):
    """Build MsgRecvPacket for channel-0 from channel-8."""
    path = b"commitments/ports/transfer/channels/channel-8/sequences/%d" % seq
    proof, height = claim(path, commitment(data, timeout))
    packet = num(1, seq) + msg(2, b"transfer") + msg(3, b"channel-8")
    packet += msg(4, b"transfer") + msg(5, b"channel-0") + msg(6, data)
    packet += msg(7) + num(8, timeout)
    body = msg(1, packet) + msg(2, proof) + msg(3, height) + msg(4, signer)
    return any_msg(CHANNEL + b"RecvPacket", body)


def run(name, build, adjust=None, queries=(), logs=True, gas=400000, versions=(9, 10, 11)):
    """Compare one block of messages, one message per transaction, with Go."""

    def configure(g, a, b):
        claims = Claims()
        build(a, b, claims)
        genesis(g, a, b, claims.roots, adjust)

    def scenario(a, b, keys, tx, legacy):
        items = build(a, b, Claims())
        txs = [tx(0, i, item, gas=gas) for i, item in enumerate(items)]
        return [txs], None, lambda h: list(queries)

    return [
        compare(
            "v9-empty" if version == 9 else "empty",
            scenario,
            configure,
            recorded=name,
            version=version,
            logs=logs,
        )
        for version in versions
    ]

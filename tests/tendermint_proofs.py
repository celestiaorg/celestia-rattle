"""Relay packets over Tendermint clients that have unusual proof specs.

The clients use sparse, Jellyfish and chained specs. The failing messages
cover each check that ibc-go makes before and during proof verification.
"""

import hashlib

from ics23_specs import KNOWN, Maker, spec_bytes
from import_channels import encoded
from import_clients import configure as clients
from import_grants import when
from protocol import fields, msg, num
from signed_scenario import compare
from signed_spend import any_msg

START = 1791955755
TIMEOUT = (START - 5) * 10**9
SMT, JMT, WIDE = KNOWN[2:]
IAVL, SIMPLE = KNOWN[:2]
CHAN = b"/ibc.core.channel.v1.Msg"
# Order [1, 2] has no branch zero, so Go panics on an absence proof.
BROKEN = (SMT[0], ([1, 2], 32, 1, 1, b"", 1), 0, 0, 0)
LINKS = [
    ([IAVL, SIMPLE], 0, b"ibc"),
    ([SMT, SIMPLE], 0, b"ibc"),
    ([JMT, SIMPLE], 1000, b"store"),
    ([WIDE, IAVL], 0, b"\xffraw"),
    ([IAVL, SIMPLE], 2**64 - 1000, b"ibc"),
    ([IAVL, SIMPLE], 10**15, b"ibc"),
    ([IAVL, SIMPLE], 45 * 10**9, b"ibc"),
    ([IAVL], 0, b"ibc"),
    ([IAVL, SIMPLE, SIMPLE], 0, b"ibc"),
    ([BROKEN, SIMPLE], 0, b"ibc"),
]


def packet(i, recv):
    data = (
        b'{"amount":"7","denom":"stake","memo":"","receiver":"%s","sender":"s"}'
        if recv
        else b'{"amount":"7","denom":"atom","receiver":"r","sender":"%s"}'
    )
    ends = [b"channel-%d" % (i + 40), b"channel-%d" % i]
    if not recv:
        ends.reverse()
    return data, lambda data: (
        num(1, 1)
        + msg(2, b"transfer")
        + msg(3, ends[0])
        + msg(4, b"transfer")
        + msg(5, ends[1])
        + msg(6, data)
        + msg(7)
        + num(8, TIMEOUT + (10**15 if recv else 0))
    )


def committed(data, timeout):
    digest = hashlib.sha256(data).digest()
    return hashlib.sha256(timeout.to_bytes(8, "big") + bytes(16) + digest).digest()


class Chain:
    """The counterparty state for one client: one key present, one absent."""

    def __init__(self, i, receiver):
        self.maker = m = Maker(f"link {i}")
        m.odd = lambda chance: False
        specs, _, prefix = LINKS[i]
        self.specs = specs
        data = packet(i, True)[0] % receiver
        paths = [
            b"commitments/ports/transfer/channels/channel-%d/sequences/1" % (i + 40),
            b"receipts/ports/transfer/channels/channel-%d/sequences/1" % (i + 40),
        ]
        value = committed(data, TIMEOUT + 10**15)
        branch = specs[0][1][0][0]
        self.roots, self.proofs = [], []
        present, root = m.exist(specs[0], paths[0], value, [(branch, None)] * 2)
        links = [(msg(1, m.encode(present)), root)]
        # Pick a neighbour that sorts before the key, on the right-most path.
        order = specs[0][1][0]
        low = next(
            k
            for k in (b"a%d" % n for n in range(99))
            if self.sorted(k) < self.sorted(paths[1])
        )
        lower, root = m.exist(specs[0], low, b"v", [(max(order), None)] * 2)
        links.append((msg(2, msg(1, paths[1]) + msg(2, m.encode(lower))), root))
        for proof, root in links:
            chain = [proof]
            for spec in specs[1:]:
                outer, up = m.exist(spec, prefix, root, [(0, None)])
                chain.append(msg(1, m.encode(outer)))
                root = up
            self.proofs.append(b"".join(msg(1, p) for p in chain))
            self.roots.append(root)

    def sorted(self, key):
        return hashlib.sha256(key).digest() if self.specs[0][4] else key


def json_spec(spec):
    raw = dict(fields(spec_bytes(spec)))
    leaf, inner = dict(fields(raw[1])), dict(fields(raw[2]))
    names = {0: "NO_HASH", 1: "SHA256"}
    return dict(
        leaf_spec=dict(
            hash=names[leaf[1]],
            prehash_key=names[leaf[2]],
            prehash_value=names[leaf[3]],
            length="VAR_PROTO" if leaf[4] else "NO_PREFIX",
            prefix=encoded(leaf.get(5, b"")),
        ),
        inner_spec=dict(
            child_order=list(inner[1]),
            child_size=inner[2],
            min_prefix_length=inner[3],
            max_prefix_length=inner[4],
            empty_child=encoded(inner.get(5, b"")),
            hash="SHA256",
        ),
        max_depth=spec[2],
        min_depth=spec[3],
        prehash_key_before_comparison=bool(spec[4]),
    )


def configure(g, a, b):
    clients(g, a, b)
    ibc = g["ibc"]
    data = ibc["client_genesis"]
    state = data["clients"][0]["client_state"]
    state.update(trusting_period="9000000s", unbonding_period="9900000s")
    record = data["clients_consensus"][0]["consensus_states"][0]
    conn = ibc["connection_genesis"]["connections"][0]
    chan = ibc["channel_genesis"]["channels"][0]
    metadata = []
    data.update(clients=[], clients_consensus=[], next_client_sequence="50")
    conns, chans, owners = [], [], []
    seqs = {"send": [], "recv": [], "ack": []}
    owners.append(("ports/transfer", 1))
    for i, (specs, delay, prefix) in enumerate(LINKS):
        chain = Chain(i, a)
        ident = f"07-tendermint-{i}"
        client = dict(state, proof_specs=[json_spec(s) for s in specs])
        client["latest_height"] = dict(revision_number="1", revision_height="9")
        heights = [(3, chain.roots[0]), (4, chain.roots[1]), (5, b""), (9, bytes(32))]
        states = []
        for n, root in heights:
            value = dict(
                record["consensus_state"],
                timestamp=when(START - 100 if n == 9 else START - 4),
                root=dict(hash=encoded(root)),
                next_validators_hash=bytes(32).hex(),
            )
            states.append(dict(height=dict(revision_number="1", revision_height=str(n)), consensus_state=value))
        data["clients"].append(dict(client_id=ident, client_state=client))
        data["clients_consensus"].append(dict(client_id=ident, consensus_states=states))
        # Height nine has no metadata and height four has no processed height.
        notes = []
        for n in (3, 4):
            key = b"consensusStates/1-%d/processed" % n
            notes.append((key + b"Time", (START * 10**9 - 10**10).to_bytes(8, "big")))
            if n == 3:
                notes.append((key + b"Height", b"1-0"))
        metadata.append(
            dict(client_id=ident, client_metadata=[dict(key=encoded(k), value=encoded(v)) for k, v in notes])
        )
        peer = dict(conn["counterparty"], prefix=dict(key_prefix=encoded(prefix)))
        conns.append(dict(conn, id=f"connection-{i}", client_id=ident, counterparty=peer, delay_period=str(delay)))
        end = dict(port_id="transfer", channel_id=f"channel-{i}")
        peer = dict(end, channel_id=f"channel-{i + 40}")
        chans.append(dict(chan, **end, counterparty=peer, connection_hops=[f"connection-{i}"], upgrade_sequence="0"))
        for name in seqs:
            seqs[name].append(dict(end, sequence="1"))
        owners.append((f"capabilities/ports/transfer/channels/channel-{i}", 2))
    data["clients_metadata"] = metadata
    ibc["connection_genesis"].update(
        connections=conns,
        client_connection_paths=[],
        next_connection_sequence="50",
    )
    ibc["channel_genesis"].update(
        channels=chans, commitments=[], receipts=[], acknowledgements=[], next_channel_sequence="50"
    )
    ibc["channel_genesis"].update({f"{name}_sequences": rows for name, rows in seqs.items()})
    held = []
    for n, (name, kind) in enumerate(owners, 1):
        both = [dict(module="ibc", name=name), dict(module="transfer", name=name)]
        held.append(dict(index=str(n), index_owners=dict(owners=both)))
    g["capability"].update(owners=held, index=str(len(held) + 1))


def scenario(a, b, keys, tx, legacy):
    chains = [Chain(i, a) for i in range(len(LINKS))]

    def recv(i, height=3, proof=None, rev=1):
        data, build = packet(i, True)
        proof = chains[i].proofs[0] if proof is None else proof
        at = num(1, rev) + num(2, height)
        body = msg(1, build(data % a)) + msg(2, proof) + msg(3, at) + msg(4, a)
        return any_msg(CHAN + b"RecvPacket", body)

    def timeout(i, height=4, proof=None):
        data, build = packet(i, False)
        proof = chains[i].proofs[1] if proof is None else proof
        at = num(1, 1) + num(2, height)
        body = msg(1, build(data % a)) + msg(2, proof) + msg(3, at) + num(4, 1) + msg(5, a)
        return any_msg(CHAN + b"Timeout", body)

    def send(i):
        coin = msg(1, b"atom") + msg(2, b"7")
        body = msg(1, b"transfer") + msg(2, b"channel-%d" % i) + msg(3, coin) + msg(4, a)
        body += msg(5, b"r") + msg(6) + num(7, TIMEOUT)
        return any_msg(b"/ibc.applications.transfer.v1.MsgTransfer", body)

    good, gone = chains[0].proofs
    wrong = [
        recv(0, height=8),
        recv(0, height=10),
        recv(0, height=1, rev=2),
        recv(0, height=2, rev=0),
        recv(0, height=5),
        recv(0, height=9),
        recv(0, proof=b"\x0a\x7f"),
        recv(0, proof=b"\xff"),
        recv(0, proof=msg(3, b"x")),
        recv(0, proof=gone),
        recv(0, proof=msg(1, msg(3, b""))),
        recv(0, proof=msg(1, msg(3, b"")) * 2),
        recv(0, proof=chains[1].proofs[0]),
        recv(2, height=9),
        recv(2, height=4),
        timeout(0, proof=good),
        timeout(0, height=3),
        timeout(1, proof=gone),
    ]
    cases = [[tx(0, i, send(i)) for i in range(len(LINKS))]]
    n = len(LINKS)
    cases.append([tx(0, n + i, m) for i, m in enumerate(wrong)])
    n += len(wrong)
    final = [f(i) for i in range(len(LINKS)) for f in (timeout, recv)]
    cases.append([tx(0, n + i, m) for i, m in enumerate(final)])
    return cases, None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, configure, recorded="tendermint-proofs", version=version)

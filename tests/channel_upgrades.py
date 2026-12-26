"""Upgrade interchain account channels to another encoding, step by step.

Each case has a channel of its own, and starts with a valid Try, so one block
holds all the ways in which the later steps can go on or fail. A transfer
channel has no upgrades in this app.
"""

import json
from copy import deepcopy
from hashlib import sha256

from import_grants import when
from proven_state import CHANNEL, START, leaf, run
from protocol import fields, msg, num
from signed_spend import any_msg

OPEN, FLUSHING, COMPLETE = 3, 5, 6
LATE = START + 10**6
PORT, FAR_PORT = b"icahost", b"icacontroller-owner"
HERE, NEXT, FAR = (b"connection-%d" % n for n in (0, 1, 4))


def terms(order=2, hop=FAR, encoding="proto3json", text=None, **changes):
    """Return the proposed fields. The connection of the far end is FAR."""
    metadata = dict(
        version="ics27-1",
        controller_connection_id=FAR.decode(),
        host_connection_id=HERE.decode(),
        address="owner",
        encoding=encoding,
        tx_type="sdk_multi_msg",
    )
    raw = json.dumps(metadata | changes, separators=(",", ":")).encode()
    return num(1, order) + msg(2, hop) + msg(3, text or raw)


def ends(n):
    return msg(1, PORT) + msg(2, b"channel-%d" % n)


def path(kind, n):
    return kind + b"/ports/%s/channels/channel-%d" % (FAR_PORT, n)


def upgrade(new, time=0, height=(0, 0), sent=0):
    some = lambda tag, n: num(tag, n) if n else b""
    limit = msg(1, some(1, height[0]) + some(2, height[1])) + some(2, time)
    return msg(1, new) + msg(2, limit) + some(3, sent)


class Case:
    def __init__(self, n, claims, signer):
        self.n, self.claims, self.signer = n, claims, signer

    def prove(self, *items):
        """Prove one or two items at a height of their own."""
        leaves = [leaf(k, v) for k, v in items]
        proofs, root = [msg(1, x) for x, _ in leaves], leaves[0][1]
        if len(leaves) == 2:
            left, right = (r for _, r in leaves)
            steps = (
                num(1, 1) + msg(2, b"\1") + msg(3, right),
                num(1, 1) + msg(2, b"\1" + left),
            )
            proofs = [msg(1, x + msg(4, s)) for (x, _), s in zip(leaves, steps)]
            root = sha256(b"\1" + left + right).digest()
        store, root = leaf(b"ibc", root)
        self.claims.roots.append(root)
        height = num(1, 1) + num(2, len(self.claims.roots))
        return [msg(1, p) + msg(1, msg(1, store)) for p in proofs] + [height]

    def end(self, state, sequence=1, hop=FAR, order=2, encoding="proto3"):
        body = num(1, state) + num(2, order) + msg(3, ends(self.n)) + msg(4, hop)
        return (
            body + msg(5, dict(fields(terms(encoding=encoding)))[3]) + num(6, sequence)
        )

    def send(self, name, *parts):
        body = ends(self.n) + b"".join(parts) + msg(parts_end(name), self.signer)
        return any_msg(CHANNEL + b"ChannelUpgrade" + name, body)

    def both(self, end, up):
        far = self.n + 100
        return self.prove(
            (path(b"channelEnds", far), end),
            (path(b"channelUpgrades/upgrades", far), up),
        )

    def offer(self, sequence=1, hop=HERE, new=None, state=OPEN, claimed=None):
        new = new or terms()
        a, b, height = self.both(self.end(state, claimed or sequence), upgrade(new))
        parts = msg(3, hop), msg(4, new), num(5, sequence), msg(6, a), msg(7, b)
        return self.send(b"Try", *parts, msg(8, height))

    def ack(self, up, state=FLUSHING, sequence=1):
        a, b, height = self.both(self.end(state, sequence), up)
        return self.send(b"Ack", msg(3, up), msg(4, a), msg(5, b), msg(6, height))

    def confirm(self, up, state=FLUSHING, sequence=1):
        a, b, height = self.both(self.end(state, sequence), up)
        parts = num(3, state), msg(4, up), msg(5, a), msg(6, b), msg(7, height)
        return self.send(b"Confirm", *parts)

    def finish(self, state=COMPLETE, sequence=1, **end):
        raw = self.end(state, sequence, **end)
        a, height = self.prove((path(b"channelEnds", self.n + 100), raw))
        return self.send(
            b"Open", num(3, state), num(4, sequence), msg(5, a), msg(6, height)
        )

    def timeout(self, state=OPEN, sequence=1, proven=None, early=False, **end):
        raw = self.end(state, sequence, **end)
        a, height = self.prove((path(b"channelEnds", self.n + 100), proven or raw))
        if early:
            self.claims.early.add(len(self.claims.roots))
        return self.send(b"Timeout", msg(3, raw), msg(4, a), msg(5, height))

    def cancel(self, sequence=1, proven=None, proof=True):
        receipt = num(1, sequence) + msg(2, b"refused")
        a, height = self.prove(
            (path(b"channelUpgrades/upgradeError", self.n + 100), proven or receipt)
        )
        return self.send(
            b"Cancel", msg(3, receipt), msg(4, a if proof else b""), msg(5, height)
        )


def parts_end(name):
    """Return the field of the signer."""
    return {
        b"Try": 9,
        b"Ack": 7,
        b"Confirm": 8,
        b"Open": 7,
        b"Timeout": 6,
        b"Cancel": 6,
    }[name]


def ways():
    """Return the steps of each case as functions of it."""
    good = upgrade(terms(), LATE * 10**9)
    yield lambda c: [c.offer()]
    # The offer itself.
    for change in (
        dict(sequence=5),
        dict(claimed=2),
        dict(state=FLUSHING),
        dict(hop=NEXT),
        dict(hop=b"connection-7"),
        dict(new=terms(encoding="proto3")),
        dict(new=terms(order=1)),
        dict(new=terms(hop=b"connection-5")),
        dict(new=terms(text=b"ics27-1")),
        dict(new=terms(encoding="xml")),
        dict(new=terms(version="ics27-2")),
        dict(new=terms(tx_type="one")),
        dict(new=terms(address="another")),
        dict(new=terms(address="")),
        dict(new=terms(controller_connection_id="connection-5")),
        dict(new=terms(host_connection_id="connection-1")),
    ):
        yield lambda c, change=change: [c.offer(**change)]
    # A second offer against an upgrade that is under way.
    for change in (dict(), dict(sequence=2), dict(new=terms(encoding="xml"))):
        yield lambda c, change=change: [c.offer(), c.offer(**change)]
    yield lambda c: [c.offer(3), c.offer(2)]
    others = (
        upgrade(terms(), 1),
        upgrade(terms(), 0, (1, 1)),
        upgrade(terms(), 0, (0, 1)),
        upgrade(terms(), 0, (1, 10**6)),
        upgrade(terms(), LATE * 10**9, sent=5),
        upgrade(terms(encoding="xml"), LATE * 10**9),
        upgrade(terms(hop=b"connection-5"), LATE * 10**9),
        upgrade(terms(order=1), LATE * 10**9),
    )
    for step in (Case.ack, Case.confirm):
        for up in (good, *others):
            yield lambda c, step=step, up=up: [c.offer(), step(c, up)]
        for change in (dict(state=COMPLETE), dict(sequence=2)):
            yield lambda c, step=step, change=change: [
                c.offer(),
                step(c, good, **change),
            ]
        yield lambda c, step=step: [step(c, good)]
    both = lambda c: [c.offer(), c.confirm(good)]
    yield lambda c: both(c) + [c.finish()]
    for change in (
        dict(state=OPEN, encoding="proto3json"),
        dict(state=OPEN),
        dict(state=OPEN, encoding="proto3json", sequence=2),
        dict(sequence=2),
    ):
        yield lambda c, change=change: both(c) + [c.finish(**change)]
        yield lambda c, change=change: [c.offer(), c.finish(**change)]
    for start in (lambda c: [c.offer()], both):
        for change in (
            dict(),
            dict(early=True),
            dict(state=FLUSHING),
            dict(encoding="proto3json"),
            dict(encoding="proto3json", hop=HERE),
            dict(encoding="proto3json", order=1),
            dict(sequence=2),
            dict(sequence=0),
            dict(proven=b"another"),
        ):
            yield lambda c, start=start, change=change: start(c) + [c.timeout(**change)]
        for change in (
            dict(),
            dict(sequence=2),
            dict(proven=b"another"),
        ):
            yield lambda c, start=start, change=change: start(c) + [c.cancel(**change)]
    # Without an upgrade there is nothing to end, but the channel can start again.
    yield lambda c: [c.timeout()]
    yield lambda c: [c.cancel()]
    yield lambda c: [c.finish()]
    yield lambda c: [
        c.offer(),
        c.cancel(),
        c.offer(),
        c.offer(2),
        c.confirm(good, sequence=2),
    ]


CASES = list(ways())


def build(a, b, claims):
    claims.early = set()
    build.claims = claims
    return [m for n, way in enumerate(CASES) for m in way(Case(n, claims, a))]


def adjust(g, a, b):
    # The fees of all cases.
    for coins in (g["bank"]["balances"][-2]["coins"], g["bank"]["supply"]):
        coin = next(c for c in coins if c["denom"] == "utia")
        coin["amount"] = str(int(coin["amount"]) + 10**7)
    ibc = g["ibc"]
    records = ibc["client_genesis"]["clients_consensus"][0]["consensus_states"]
    for n, record in enumerate(records, 1):
        if n not in build.claims.early:
            record["consensus_state"]["timestamp"] = when(LATE)
    connections = ibc["connection_genesis"]
    second = deepcopy(connections["connections"][0])
    second["id"] = NEXT.decode()
    second["counterparty"]["connection_id"] = "connection-5"
    connections["connections"].append(second)
    connections["next_connection_sequence"] = "2"
    connections["client_connection_paths"][0]["paths"].append(NEXT.decode())
    ch = ibc["channel_genesis"]
    ch["next_channel_sequence"] = str(len(CASES))
    first = ch["channels"][0]
    first["version"] = dict(fields(terms(encoding="proto3")))[3].decode()
    ch["channels"] = []
    owners = []
    for name in ("send", "recv", "ack"):
        ch[name + "_sequences"] = []
    for n in range(len(CASES)):
        ids = dict(port_id=PORT.decode(), channel_id=f"channel-{n}")
        far = dict(port_id=FAR_PORT.decode(), channel_id=f"channel-{n + 100}")
        end = (
            first
            | ids
            | dict(counterparty=far, ordering="ORDER_ORDERED", upgrade_sequence="0")
        )
        ch["channels"].append(end)
        for name in ("send", "recv", "ack"):
            ch[name + "_sequences"].append(dict(ids, sequence="1"))
        name = f"capabilities/ports/icahost/channels/channel-{n}"
        both = [dict(module=m, name=name) for m in ("ibc", "icahost")]
        owners.append(dict(index=str(n + 1), index_owners=dict(owners=both)))
    g["capability"].update(index=str(len(CASES) + 1), owners=owners)


def queries():
    for n in range(len(CASES)):
        for name in (b"Channel", b"Upgrade", b"UpgradeError"):
            yield msg(
                6, msg(1, ends(n)) + msg(2, b"/ibc.core.channel.v1.Query/" + name)
            )


if __name__ == "__main__":
    run("channel-upgrades", build, adjust, list(queries()))

"""Prove upgraded IBC client and consensus records against a committed root."""

from protocol import msg, num, fields
from signed_scenario import compare
from signed_spend import any_msg
from import_clients import configure as clients, encoded, when, CLIENT
from state_history import query, mount, batch

TM = b"/ibc.lightclients.tendermint.v1."
ID = b"07-tendermint-0"


def spec(size, low, high):
    leaf = num(1, 1) + num(3, 1) + num(4, 1) + msg(5, b"\0")
    inner = msg(1, b"\0\1") + num(2, size) + num(3, low) + num(4, high) + num(6, 1)
    return msg(1, leaf) + msg(2, inner)


def fixture(net, case="normal"):
    start = 1791955755 if net == "empty" else 1792048738
    height = num(1, 2) + num(2, 1)
    specs = msg(8, spec(33, 4, 12)) + msg(8, spec(32, 1, 1))
    paths = msg(9, b"upgrade") + msg(9, b"upgradedIBCState")

    if case == "specs":
        specs = b""
    if case == "blank path":
        paths += msg(9, b" ")
    if case == "height":
        height = num(1, 2)

    def state(h=height, trust=b"", period=b"", drift=b""):
        return any_msg(
            TM + b"ClientState",
            msg(1, b"example-3" if case == "chain" else b"example-2")
            + msg(2, trust)
            + msg(3, period)
            + msg(4, num(1, 100 if case == "period" else 720))
            + msg(5, drift)
            + msg(6)
            + msg(7, h)
            + specs
            + paths,
        )

    def consensus(root):
        return any_msg(
            TM + b"ConsensusState",
            msg(1, num(1, start)) + msg(2, msg(1, root)) + msg(3, bytes(range(32))),
        )

    cs = state()
    cons = consensus(bytes([17]) * 32)
    keys = [
        b"upgradedIBCState/2/upgradedClient",
        b"upgradedIBCState/2/upgradedConsState",
    ]
    history = mount(["dummy", "upgrade"]) + batch(
        1, [(0, b"k", b"v"), (1, keys[0], cs), (1, keys[1], cons)]
    )
    rows = query(history, [num(1, 1) + msg(2, b"upgrade") + msg(6, k) for k in keys])
    root = dict(fields(rows[0]))[1]

    def proof(row):
        return b"".join(
            msg(1, dict(fields(op))[3]) for _, op in fields(dict(fields(row))[4])
        )

    pc, ps = map(proof, rows)
    other = mount(["dummy", "upgrade"]) + batch(
        1, [(0, b"k", b"other"), (1, keys[0], cs), (1, keys[1], cons)]
    )
    alt = query(other, [num(1, 1) + msg(2, b"upgrade") + msg(6, k) for k in keys])
    assert dict(fields(alt[0]))[1] != root
    other_pc, other_ps = map(proof, alt)
    absent = proof(
        query(history, [num(1, 1) + msg(2, b"upgrade") + msg(6, b"missing")])[0]
    )
    one = msg(1, next(fields(pc))[1])

    def configure(g, a, b):
        clients(g, a, b)
        data = g["ibc"]["client_genesis"]
        client = data["clients"][0]["client_state"]
        first = client["proof_specs"][0]
        simple = dict(
            first,
            inner_spec=dict(
                first["inner_spec"],
                child_size=32,
                min_prefix_length=1,
                max_prefix_length=1,
            ),
        )
        client["proof_specs"].append(simple)
        latest = data["clients_consensus"][0]["consensus_states"][1]["consensus_state"]
        latest.update(timestamp=when(start - 10), root=dict(hash=encoded(root)))
        if case == "expired":
            latest["timestamp"] = when(start - 500)
        if case == "frozen":
            client["frozen_height"]["revision_height"] = "1"
        if case == "disabled":
            client["upgrade_path"] = []
        if case == "single":
            client["upgrade_path"] = ["upgradedIBCState"]
            client["proof_specs"].pop()
            latest["root"]["hash"] = encoded(dict(fields(rows[0]))[2])

    def messages(a):
        def upgrade(client=cs, consensus=cons, cp=pc, sp=ps, ident=ID):
            return any_msg(
                b"/ibc.core.client.v1.MsgUpgradeClient",
                msg(1, ident)
                + msg(2, client)
                + msg(3, consensus)
                + msg(4, cp)
                + msg(5, sp)
                + msg(6, a),
            )

        return upgrade, state, consensus

    return configure, messages, (pc, ps, other_pc, other_ps, absent, one, cs, cons)


def run(net, case="normal"):
    configure, messages, (pc, ps, other_pc, other_ps, absent, one, cs, cons) = fixture(
        net, case
    )

    def scenario(a, b, keys, tx, legacy):
        upgrade, state, consensus = messages(a)
        invalid = [upgrade(cp=b""), upgrade(sp=b"")]
        cases = [
            upgrade(ident=b"07-tendermint-99"),
            upgrade(ident=b"06-solomachine-1"),
            upgrade(state(num(1, 1) + num(2, 2))),
            upgrade(cp=other_pc, sp=other_ps),
            upgrade(sp=other_ps),
            upgrade(cp=absent),
            upgrade(cp=one),
            upgrade(cp=b"\x0a"),
            upgrade(sp=b"\x0a"),
            upgrade(cp=ps),
            upgrade(consensus=consensus(bytes(32))),
            upgrade(
                state(trust=num(1, 2) + num(2, 3), period=num(1, 600), drift=num(1, 10))
            ),
            upgrade(),
        ]

        def queries(h):
            prefix = b"" if case == "single" else msg(1, b"upgrade")
            path = prefix + msg(1, b"upgradedIBCState/2/upgradedClient")
            proof = one if case == "single" else pc

            def membership(p, k, value):
                payload = (
                    msg(1, ID)
                    + msg(2, p)
                    + msg(3, num(1, 1) + num(2, 2))
                    + msg(4, k)
                    + msg(5, value)
                )
                return msg(6, msg(1, payload) + msg(2, CLIENT + b"VerifyMembership"))

            return [
                membership(proof, path, cs),
                membership(proof, path, cons),
                membership(other_pc, path, cs),
                membership(proof, path + msg(1, b"extra"), cs),
            ] + [
                msg(6, msg(1, msg(1, ID)) + msg(2, CLIENT + method))
                for method in [
                    b"ClientStatus",
                    b"ClientState",
                    b"ConsensusStates",
                    b"ConsensusStateHeights",
                ]
            ]

        if case == "malformed":
            bad = [
                b"\0",
                b"\x08\x01",
                msg(1, b"\x0a"),
                msg(1, b""),
                msg(1, b"") + msg(1, b""),
                msg(1, msg(3)) + msg(1, msg(3)),
                b"\xff" * 11,
                msg(1, msg(1)) + msg(1, msg(1)),
            ]
            items = [upgrade(cp=raw) for raw in bad] + [upgrade(ident=b"09-localhost")]
            return (
                [[tx(0, i, item)] for i, item in enumerate(items)],
                [2, 2, 2, 4, 2, 2, 2, 2, 29],
                queries,
            )
        if case == "single":
            return (
                [[], [tx(0, 0, upgrade(cp=one, sp=msg(1, next(fields(ps))[1])))]],
                [0],
                queries,
            )
        if case != "normal":
            code = {
                "expired": 29,
                "frozen": 29,
                "disabled": 25,
                "specs": 13,
                "height": 5,
                "blank path": 3,
                "chain": 5,
                "period": 3,
            }[case]
            return [[tx(0, 0, upgrade())]], [code], queries
        return (
            [[tx(0, 0, item)] for item in invalid]
            + [[tx(0, i, item)] for i, item in enumerate(cases)],
            [25, 25, 4, 25, 9, 2, 2, 2, 4, 2, 2, 2, 2, 0, 9],
            queries,
        )

    records = compare(net, scenario, configure)
    if case in ("normal", "single"):
        replies = [
            dict(fields(next(fields(reply))[1])).get(7, b"")
            for q, reply, _ in records
            if b"VerifyMembership" in q
        ]
        positive = [num(1, 1), b"", b"", b""]
        # The upgraded client uses two specs, so a historical proof with only
        # one level is no longer accepted under its current rules.
        assert replies == (positive + [b""] * 4 if case == "single" else positive * 15)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for case in (
            "malformed",
            "normal",
            "single",
            "expired",
            "frozen",
            "disabled",
            "specs",
            "period",
            "height",
            "chain",
            "blank path",
        ):
            run(net, case)

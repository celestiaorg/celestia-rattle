"""Exercise trusted Tendermint states through signed CheckTx and DeliverTx."""

from client_headers import replace
from commit_vectors import corpus
from import_clients import configure as clients
from import_clients import encoded, when
from protocol import fields, msg, num
from signed_client_upgrade import ID, TM
from signed_scenario import compare
from signed_spend import any_msg


def header(raw):
    return dict(fields(dict(fields(dict(fields(raw))[1]))[1]))


def run(net, case):
    def select(c):
        if c["err"] or not c["label"].endswith("/valid"):
            return False
        h, u = [header(bytes.fromhex(c[k])) for k in ["trusted", "untrusted"]]
        if case == "rotation":
            return u[3] > h[3] + 1 and h[9] != u[8]
        return c["label"] == "static4/valid" and h[3] == 19

    c = next(c for c in corpus("light/verifier")["cases"] if select(c))
    h = header(bytes.fromhex(c["trusted"]))
    raw = bytes.fromhex(c["untrusted"])
    u = header(raw)
    trusted = bytes.fromhex(c["trusted_vals"])
    height = h[3] - (case in ("skip", "before"))

    def configure(g, a, b):
        clients(g, a, b)
        data = g["ibc"]["client_genesis"]
        client = data["clients"][0]["client_state"]
        latest = {"revision_number": "0", "revision_height": str(height)}
        client.update(
            chain_id="foreign" if case == "chain" else h[2].decode(),
            trusting_period="40000000s",
            unbonding_period="80000000s",
            latest_height=latest,
        )
        records = data["clients_consensus"][0]["consensus_states"]
        rec = records[1]
        rec.update(height=latest)
        stamp = dict(fields(u[4]))[1] + 1 if case == "time" else dict(fields(h[4]))[1]
        rec["consensus_state"].update(
            timestamp=when(stamp),
            next_validators_hash=encoded(bytes(32) if case == "hash" else h[9]),
        )
        records[:] = [rec]
        if case in ("conflict", "expired"):
            latest = dict(latest, revision_height=str(u[3]))
            client["latest_height"] = latest
            records.append(
                {"height": latest, "consensus_state": dict(rec["consensus_state"])}
            )
            if case == "expired":
                rec["consensus_state"]["timestamp"] = when(1700000000)

        if case in ("indexed", "prune", "before", "after", "stale", "orphan"):
            metadata = data["clients_metadata"][0]["client_metadata"]

            def index(n):
                key = b"iterateConsensusStates" + n.to_bytes(16, "big")
                metadata.append(
                    {
                        "key": encoded(key),
                        "value": encoded(f"consensusStates/0-{n}".encode()),
                    }
                )

            index(height)
            if case != "indexed":
                n = {"prune": 17, "before": 19, "after": 21, "stale": 20, "orphan": 17}[
                    case
                ]
                index(n)
                if case in ("prune", "before", "after"):
                    t = {"prune": 1700000000, "before": stamp + 10, "after": stamp}[
                        case
                    ]
                    records.append(
                        {
                            "height": dict(latest, revision_height=str(n)),
                            "consensus_state": dict(
                                rec["consensus_state"], timestamp=when(t)
                            ),
                        }
                    )

    def scenario(a, b, keys, tx, legacy):
        def update(payload, second=None):
            item = (
                any_msg(TM + b"Header", payload)
                if second is None
                else any_msg(
                    TM + b"Misbehaviour", msg(1, ID) + msg(2, payload) + msg(3, second)
                )
            )
            return any_msg(
                b"/ibc.core.client.v1.MsgUpdateClient",
                msg(1, ID) + msg(2, item) + msg(3, a),
            )

        tail = msg(3, num(2, height))
        valid = raw + tail + msg(4, trusted)
        missing = raw + msg(3, num(2, height - 1)) + msg(4, trusted)
        empty = raw + tail + msg(4)
        items = [update(valid, valid), update(valid), update(valid)]
        codes = {
            "conflict": [0, 0, 29],
            "before": [0, 0, 29],
            "after": [0, 0, 29],
            "orphan": [0, 111222, 111222],
            "expired": [11, 1, 1],
            "chain": [13, 1, 1],
            "time": [0, 1, 1],
            "hash": [14, 14, 14],
        }.get(case, [0, 0, 0])
        if case == "active":
            sh = dict(fields(raw))[1]
            votes = dict(fields(sh))[2]
            sigs = [x for k, x in fields(votes) if k == 4]

            def altered(s):
                commit = replace(votes, 4, b"".join(msg(4, v) for v in s))
                return update(
                    msg(1, replace(sh, 2, msg(2, commit)))
                    + msg(2, dict(fields(raw))[2])
                    + tail
                    + msg(4, trusted)
                )

            items[:0] = [
                update(missing),
                update(raw + tail),
                update(empty),
                update(missing, valid),
                update(empty, missing),
                update(empty, valid),
                update(valid, empty),
                altered(sigs[:1]),
                altered([replace(sigs[0], 4, msg(4, bytes(64))), *sigs[1:]]),
                altered(sigs[::-1]),
                altered([num(1, 1)] * len(sigs)),
            ]
            codes[:0] = [7, 1, 1, 7, 7, 1, 1, 1, 1, 1, 1]
            # The first three signatures already cross the two-thirds threshold.
            items.append(altered([*sigs[:-1], replace(sigs[-1], 4, msg(4, bytes(64)))]))
            codes.append(0)

        def probes(n):
            q = [
                msg(
                    6,
                    msg(1, msg(1, ID))
                    + msg(2, b"/ibc.core.client.v1.Query/ClientStatus"),
                )
            ]
            if n <= len(items):
                q.append(msg(8, msg(1, tx(0, n - 1, items[n - 1], gas=700000))))
            return q

        return (
            [[], *[[tx(0, i, item, gas=700000)] for i, item in enumerate(items)]],
            codes,
            probes,
        )

    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for case in (
            "active",
            "hash",
            "time",
            "chain",
            "skip",
            "rotation",
            "conflict",
            "expired",
            "indexed",
            "prune",
            "before",
            "after",
            "stale",
            "orphan",
        ):
            run(net, case)

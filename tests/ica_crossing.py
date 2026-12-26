"""Match ICA upgrade crossing hellos and local connection checks."""

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from ica_upgrade import HOST, LOCAL, NOW, actions, host, version
from protocol import fields, msg
from signed_forwarding import setup
from signed_scenario import compare, values
from signed_upgrade_ack import CONTROLLER, channel, upgrade
from sync_scenario import reference, seed, serve


def run(net):
    key = Ed25519PrivateKey.generate()

    def configure(g, a, b):
        setup(g, a, b, key.public_key().public_bytes_raw(), NOW)
        host(g, b)

    signed = {}

    def scenario(a, b, keys, tx, legacy):
        nonlocal addr
        addr = b
        for case, kw in [
            ("match", {}),
            ("advance", dict(sequence=39)),
            ("stale", dict(sequence=33)),
            ("same", dict(offered=version(b, "proto3"))),
            ("peer", dict(remote=b"connection-5")),
        ]:
            signed[case] = tx(0, 0, actions(key, a, b, "open", **kw)[0])
        return [[], []], [], lambda h: []

    addr = None
    reqs = [req for req, _, _ in compare(net, scenario, configure)]
    chain = dict(fields(next(fields(reqs[0]))[1]))[2]
    for case, code in [
        ("match", 0),
        ("advance", 0),
        ("stale", 0),
        ("peer", 31),
        ("version", 31),
        ("order", 31),
        ("same", 28),
    ]:
        records = {
            b"channelEnds/" + LOCAL: channel(
                3,
                CONTROLLER,
                b"connection-0",
                version=version(addr, "proto3"),
                seq=34 if case == "same" else 35,
            )
        }
        if case != "same":
            records[b"channelUpgrades/upgrades/" + LOCAL] = upgrade(
                b"connection-0",
                version=b"other" if case == "version" else version(addr, "proto3json"),
                order=1 if case == "order" else 2,
            )
        requests = seed(chain, reqs[:3], records, 9 if net.startswith("v9") else 10)
        requests.extend(
            [
                msg(
                    20,
                    msg(1, signed.get(case, signed["match"]))
                    + next(fields(reqs[3]))[1],
                ),
                msg(11),
            ]
        )
        for name in [b"Channel", b"Upgrade", b"UpgradeError"]:
            requests.append(
                msg(6, msg(1, HOST) + msg(2, b"/ibc.core.channel.v1.Query/" + name))
            )
        expected = reference(chain, requests)
        actual = serve(chain, requests)

        def result(replies):
            return dict(fields(values(next(fields(replies[2]))[1], 2)[0]))

        x, y = map(result, (expected, actual))
        assert x.get(1, 0) == code, (case, x.get(3))
        if case == "same":
            # Go prints the struct here, and celestia-rs its protobuf text.
            # The log is not part of the results hash.
            assert b"got {ORDER_ORDERED [connection-0] {" in y.pop(3)
            x.pop(3)
            assert x == y
            continue
        assert x == y, (
            case,
            [(k, x.get(k), y.get(k)) for k in set(x) | set(y) if x.get(k) != y.get(k)],
        )
        assert expected == actual, case
    print(net, "7 ICA crossing cases matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

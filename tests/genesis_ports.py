"""Compare optional port bindings, capability indexes and validator-free genesis."""

import json

from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def run(net):
    init, first, commit, second = history(net)[:4]
    body = next(fields(init))[1]
    raw = dict(fields(body))[5]
    base = json.loads(raw)

    def check(name, app, invalid=False):
        req = msg(5, body.replace(msg(5, raw), msg(5, json.dumps(app).encode())))
        requests = [req]
        if not invalid:
            requests.extend([first, commit, msg(3)])
            if name != "genutil":
                requests.extend([second, commit, msg(3)])
            for key in [
                b"index",
                *(b"capability_index" + i.to_bytes(8, "big") for i in range(3)),
            ]:
                requests.append(msg(6, msg(1, key) + msg(2, b"/store/capability/key")))
        expected = [
            next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))
        ]
        actual = execute(requests)
        for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
            assert x == y, (net, name, i, x[0], y[0], x[1][:96], y[1][:96])
        assert expected[0][0] == (1 if invalid else 6)

    for name in (
        "capability",
        "transfer",
        "interchainaccounts",
        "ibc",
        "genutil",
        "feegrant",
        "authz",
        "evidence",
    ):
        print(net, name)
        check(name, base | {name: None})
        check(name, {k: v for k, v in base.items() if k != name})
    check(
        "all",
        base
        | {
            "capability": None,
            "ibc": None,
            "transfer": None,
            "interchainaccounts": None,
        },
    )
    for name in ("capability", "transfer", "interchainaccounts"):
        check(name, base | {name: {}}, True)
    check("ibc-empty", base | {"ibc": {}}, True)
    for section in ("client_genesis", "channel_genesis", "connection_genesis"):
        config = base["ibc"].copy()
        del config[section]
        check(section, base | {"ibc": config}, section == "channel_genesis")
    check("transfer-default", base | {"transfer": {"port_id": "transfer"}})
    host = base["interchainaccounts"]["host_genesis_state"]
    for params in ({}, {"allow_messages": ["/ok", " "]}):
        check(
            "host",
            base
            | {"interchainaccounts": {"host_genesis_state": host | {"params": params}}},
            bool(params),
        )
    for port in ("a", "bad/port", "bad%port"):
        check(port, base | {"transfer": base["transfer"] | {"port_id": port}}, True)
        ica = base["interchainaccounts"].copy()
        ica["host_genesis_state"] = ica["host_genesis_state"] | {"port": port}
        check(port, base | {"interchainaccounts": ica}, True)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

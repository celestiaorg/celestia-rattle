"""IBC upgrade proposals imported at genesis and executed in EndBlock."""

from hashlib import sha256
from delegate_gas import delegate
from gov_escrow import proposals
from import_clients import configure as clients
from protocol import fields, msg
from signed_check import bech32
from signed_scenario import compare


def run(net, mode):
    start = 1791955755 if net == "empty" else 1792048738
    gov = bech32(sha256(b"gov").digest()[:20]).decode()
    validator = None

    def configure(g, a, b):
        nonlocal validator
        validator = g["genutil"]["gen_txs"][0]["body"]["messages"][0][
            "validator_address"
        ].encode()
        clients(g, a, b)
        if mode != "disabled":
            g["circuit"]["disabled_type_urls"] = []
        ibc = g["ibc"]
        tm, solo = [c["client_state"] for c in ibc["client_genesis"]["clients"]]
        local = {
            "@type": "/ibc.lightclients.localhost.v2.ClientState",
            "latest_height": {"revision_height": "1"},
        }

        def software(state, at=400):
            return {
                "@type": "/ibc.core.client.v1.MsgIBCSoftwareUpgrade",
                "signer": gov,
                "plan": {"name": "v12", "height": str(at)},
                "upgraded_client_state": state,
            }

        def channel(port="icahost", idx=1, hop="connection-0", version="new"):
            return {
                "@type": "/ibc.core.channel.v1.MsgChannelUpgradeInit",
                "signer": gov,
                "port_id": port,
                "channel_id": f"channel-{idx}",
                "fields": dict(
                    ordering="ORDER_ORDERED", connection_hops=[hop], version=version
                ),
            }

        if mode == "controller":
            base = "/ibc.applications.interchain_accounts.controller.v1.Msg"
            register = {
                "@type": base + "RegisterInterchainAccount",
                "owner": gov,
                "connection_id": "connection-0",
            }
            warp = {"@type": "/hyperlane.warp.v1.MsgSetTokenResponse"}

            def execute(action):
                return {
                    "@type": "/cosmos.authz.v1beta1.MsgExec",
                    "grantee": gov,
                    "msgs": [action],
                }

            actions = [
                [register],
                [dict(register, connection_id="bad")],
                [warp],
                [execute(register)],
                [execute(warp)],
                [software(tm), register],
            ]
        elif mode == "channel":
            ch = ibc["channel_genesis"]["channels"][1]
            ch["port_id"] = "icahost"
            cap = g["capability"]
            cap["index"] = "5"
            for i, port in enumerate(["transfer", "icahost"]):
                path = f"capabilities/ports/{port}/channels/channel-{i}"
                cap["owners"].append(
                    dict(
                        index=str(i + 3),
                        index_owners=dict(
                            owners=[dict(module=m, name=path) for m in ("ibc", port)]
                        ),
                    )
                )
            actions = [
                [channel(idx=9)],
                [channel("transfer", 0)],
                [channel(version="ics20-1")],
                [channel(hop="connection-9")],
                [channel()],
                [channel(version="")],
            ]
        else:
            actions = [
                [software(local)],
                [software(solo)],
                [software(tm, 1)],
                [software(tm, 0)],
                [software(tm), channel(idx=9)],
                [software(tm)],
            ]
        proposals(g, a, gov.encode(), start, actions, "upgrades")

    def scenario(a, b, keys, tx, legacy):
        probes = [
            msg(6, msg(2, p))
            for p in (
                b"/cosmos.gov.v1.Query/Proposals",
                b"/cosmos.upgrade.v1beta1.Query/CurrentPlan",
                b"/ibc.core.client.v1.Query/UpgradedClientState",
            )
        ]
        return (
            [[tx(0, 0, delegate(a, validator, 200000))]] + [[] for _ in range(10)],
            [0],
            lambda h: probes,
        )

    records = compare(net, scenario, configure)
    passed = [
        b"proposal_passed" in e
        for q, r, _ in records
        if next(fields(q))[0] == 20
        for tag, e in fields(next(fields(r))[1])
        if tag == 1 and b"active_proposal" in e
    ]
    assert passed == [False] * 5 + [mode == "software"], passed


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("software", "channel", "disabled", "controller"):
            run(net, mode)

"""Import ICS20 traces, totals and ICA host mappings with partial port ownership."""

from protocol import fields, msg
from signed_scenario import compare
from transfer_queries import queries, DIGEST


def run(net, ports):
    def configure(g, a, b):
        def owners(index, path, module):
            return dict(
                index=str(index),
                index_owners=dict(
                    owners=[dict(module=m, name=path) for m in ["ibc", module]]
                ),
            )

        active = dict(connection_id="connection-1", port_id="icacontroller-test")
        g["interchainaccounts"]["host_genesis_state"].update(
            active_channels=[
                dict(active, channel_id="channel-7", is_middleware_enabled=False)
            ],
            interchain_accounts=[dict(active, account_address=a.decode())],
        )
        g["capability"].update(
            index="10",
            owners=[
                owners(1, "capabilities/ports/icahost/channels/channel-7", "icahost")
            ]
            + [owners(i + 2, "ports/" + name, name) for i, name in enumerate(ports)],
        )
        g["transfer"].update(
            denom_traces=[
                dict(path="transfer/channel-0", base_denom="utia"),
                dict(
                    path="transfer/channel-4/transfer/channel-2",
                    base_denom="factory/example/asset",
                ),
                dict(path="", base_denom="uabc"),
            ],
            total_escrowed=[
                dict(denom="utia", amount="345678"),
                dict(denom="atom", amount="0"),
            ],
        )

    def scenario(a, b, keys, tx, legacy):
        requests = [
            msg(
                6,
                msg(1, data) + msg(2, b"/ibc.applications.transfer.v1.Query/" + method),
            )
            for method, data in queries()
        ]
        for d in [b"ibc/" + DIGEST.upper(), b"uabc"]:
            requests.append(
                msg(
                    6,
                    msg(1, msg(1, d))
                    + msg(2, b"/cosmos.bank.v1beta1.Query/DenomMetadata"),
                )
            )
        return [[], []], [], lambda h: requests

    records = compare(net, scenario, configure)
    replies = [
        dict(fields(next(fields(r))[1])).get(7, b"")
        for q, r, _ in records
        if next(fields(q))[0] == 6
    ]
    assert b"345678" in replies[5]
    assert b"IBC token from transfer/channel-0/utia" in replies[-2]
    assert b"IBC token from uabc" in replies[-1]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for names in [[], ["icahost"], ["transfer"], ["icahost", "transfer"]]:
            run(net, names)

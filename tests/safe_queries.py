"""Exercise the SDK module query router from signed transactions."""

from protocol import msg, num
from signed_check import bech32
from signed_scenario import compare
from signed_spend import any_msg
from test_bank import send


def request(signer, *queries):
    body = msg(1, signer)
    for route, data in queries:
        body += msg(2, msg(1, route) + msg(2, data))
    return any_msg(
        b"/ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe", body
    )


def run(net, mode):
    def configure(g, a, b):
        if mode == "circuit":
            g["circuit"]["account_permissions"] = [
                {"address": a.decode(), "permissions": {"level": "LEVEL_SUPER_ADMIN"}}
            ]

    def scenario(a, b, keys, tx, legacy):
        addr = msg(1, a)
        denom = msg(1, b"utia")
        missing = msg(1, bech32(bytes([1]) * 20))

        def auth(name, body=b""):
            return b"/cosmos.auth.v1beta1.Query/" + name, body

        def bank(name, body=b""):
            return b"/cosmos.bank.v1beta1.Query/" + name, body

        if mode == "errors":
            both = msg(1, b"atom") + num(2, 1)
            queries = [
                auth(b"Accounts", msg(1, both)),
                bank(b"TotalSupply", msg(1, both)),
                bank(b"DenomsMetadata", msg(1, both)),
                bank(b"DenomOwners", denom + msg(2, both)),
                bank(b"SendEnabled", msg(99, both)),
                bank(b"SpendableBalances", addr + msg(2, both)),
                auth(b"Account", b"\xff"),
                bank(b"SupplyOf", b"\xff"),
            ]
            return (
                [[], *[[tx(0, i, request(a, q))] for i, q in enumerate(queries)]],
                [1] * len(queries),
                lambda h: [],
            )
        if mode == "circuit":

            def circuit(name, body=b""):
                return b"/cosmos.circuit.v1.Query/" + name, body

            who = circuit(b"Account", msg(1, b))
            accounts = circuit(b"Accounts")
            disabled = circuit(b"DisabledList")
            target = b"/cosmos.bank.v1beta1.MsgSend"
            grant = any_msg(
                b"/cosmos.circuit.v1.MsgAuthorizeCircuitBreaker",
                msg(1, a) + msg(2, b) + msg(3, num(1, 1) + msg(2, target)),
            )
            trip = any_msg(
                b"/cosmos.circuit.v1.MsgTripCircuitBreaker", msg(1, a) + msg(2, target)
            )
            reset = any_msg(
                b"/cosmos.circuit.v1.MsgResetCircuitBreaker", msg(1, a) + msg(3, target)
            )
            return (
                [
                    [],
                    [tx(0, 0, request(a, who))],
                    [tx(0, 1, grant, request(a, who, accounts))],
                    [tx(0, 2, trip, request(a, disabled))],
                    [
                        tx(
                            0,
                            3,
                            reset,
                            request(a, disabled, circuit(b"Account", missing)),
                        )
                    ],
                    [tx(0, 4, request(a, disabled, accounts))],
                    [tx(0, 5, reset, request(a, disabled))],
                ],
                [1, 0, 0, 1, 0, 0],
                lambda h: [],
            )
        if mode == "page":
            pages = [
                num(3, 1),
                num(3, 1) + num(5, 1),
                num(2, 1) + num(3, 1) + num(4, 1),
                msg(1, b"utia"),
                msg(1, b"atom") + num(5, 1),
            ]
            queries = [
                bank(name, addr + msg(2, page))
                for name in (b"AllBalances", b"SpendableBalances")
                for page in pages
            ]
            queries += [auth(b"Accounts", msg(1, page)) for page in pages[:3]]
            queries += [
                bank(b"AllBalances", addr + num(3, 1)),
                bank(b"AllBalances", addr + msg(2, msg(1, b"atom") + num(2, 1))),
            ]
            return (
                [[], *[[tx(0, i, request(a, q))] for i, q in enumerate(queries)]],
                [0] * 14 + [1],
                lambda h: [],
            )
        if mode == "staged":
            target = bech32(bytes([1]) * 20)
            checks = [
                auth(b"AccountInfo", missing),
                bank(b"SpendableBalances", missing),
                bank(b"DenomOwners", denom),
                auth(b"Accounts"),
                bank(b"Balance", addr + msg(2, b"utia")),
            ]
            return (
                [
                    [],
                    [tx(0, 0, send(a, target, 500), request(a, *checks))],
                    [
                        tx(
                            0,
                            1,
                            send(a, target, 200),
                            request(a, *checks, auth(b"AccountInfo")),
                        )
                    ],
                    [tx(0, 2, request(a, *checks))],
                ],
                [0, 1, 0],
                lambda h: [],
            )
        if mode == "auth":
            queries = [
                auth(b"Params"),
                auth(b"Account", addr),
                auth(b"AccountInfo", addr),
                auth(b"AccountInfo", missing),
                auth(b"AccountInfo"),
                auth(b"Account", msg(1, b"bad")),
                auth(b"AccountAddressByID", num(2, 2)),
                auth(b"AccountAddressByID", num(2, 5000)),
                auth(b"AccountAddressByID", num(1, 2)),
                auth(b"ModuleAccountByName", msg(1, b"gov")),
                auth(b"ModuleAccountByName", msg(1, b"bad")),
                auth(b"ModuleAccountByName"),
                auth(b"Accounts"),
                auth(b"ModuleAccounts"),
                auth(b"Bech32Prefix", b"\xff"),
            ]
        else:
            queries = [
                bank(b"Params"),
                bank(b"Balance", addr + msg(2, b"utia")),
                bank(b"Balance", addr),
                bank(b"Balance", msg(1, b"bad") + msg(2, b"utia")),
                bank(b"SupplyOf", denom),
                bank(b"DenomMetadata", denom),
                bank(b"DenomMetadataByQueryString", msg(1, b"fake")),
                bank(b"AllBalances", addr),
                bank(b"SpendableBalances", addr),
                bank(b"SpendableBalanceByDenom", addr + msg(2, b"utia")),
                bank(b"SpendableBalanceByDenom", missing + msg(2, b"utia")),
                bank(b"TotalSupply"),
                bank(b"DenomsMetadata"),
                bank(b"SendEnabled"),
                bank(b"SendEnabled", denom),
                bank(b"DenomOwners", denom),
                bank(b"DenomOwnersByQuery", denom),
            ]
        return (
            [[], *[[tx(0, i, request(a, query))] for i, query in enumerate(queries)]],
            (
                [0, 0, 0, 1, 1, 1, 0, 1, 1, 0, 1, 1, 0, 0, 8]
                if mode == "auth"
                else [0, 0, 1, 1, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
            ),
            lambda h: [],
        )

    # celestia-rs charges a different read for the denominations that
    # have no entry of their own.
    recorded = "safe-queries-bank" if mode == "bank" else None
    compare(net, scenario, configure, recorded=recorded)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for mode in ("auth", "bank", "page", "staged", "errors", "circuit"):
            run(net, mode)

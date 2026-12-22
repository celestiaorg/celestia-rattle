"""Query staged account, bank, staking and circuit state from signed gentxs."""

from base64 import b64encode
from genesis_transfers import run
from signed_spend import any_msg
from protocol import msg, num
from signed_client_upgrade import CLIENT, ID, fixture


def query(sender, *items):
    url = "/ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe"
    wire = msg(1, sender) + b"".join(
        msg(2, msg(1, p) + (msg(2, d) if d else b"")) for p, d in items
    )
    return {
        "@type": url,
        "signer": sender.decode(),
        "requests": [
            dict(path=path.decode(), data=b64encode(data).decode())
            for path, data in items
        ],
    }, any_msg(url.encode(), wire)


def cases(sender, recipient, create):
    from functools import partial

    ask = partial(query, sender)

    def route(module, method, data=b""):
        return f"/cosmos.{module}.v1beta1.Query/{method}".encode(), data

    addr = msg(1, sender)
    operator = msg(1, create[0]["validator_address"].encode())
    auth = route("auth", "Account", addr)
    balance = route("bank", "Balance", addr + msg(2, b"utia"))
    module = route("auth", "ModuleAccounts")
    stake = route("staking", "Validator", operator)
    pool = route("staking", "Pool")
    disabled = (b"/cosmos.circuit.v1.Query/DisabledList", b"")
    upgrade = (b"/ibc.core.client.v1.Query/UpgradedConsensusState", b"")
    return [
        ("before", [[ask(auth, balance, pool), create]], True),
        ("after", [[create, ask(stake, pool)]], True),
        ("multiple", [[create], [ask(stake, auth, balance, disabled)]], True),
        ("module", [[ask(module), create]], True),
        ("later", [[create], [ask(module)]], True),
        ("missing validator", [[ask(stake), create]], False),
        (
            "missing account",
            [[ask(route("auth", "Account", msg(1, recipient)))]],
            False,
        ),
        ("bad query", [[ask((auth[0], b"\xff"))]], False),
        ("unknown", [[ask((b"/unknown", b""))]], False),
        ("missing upgrade", [[ask(upgrade)]], False),
    ]


def membership(net):
    configure, _, proofs = fixture(net)

    def checks(sender, recipient, create):
        path = msg(1, b"upgrade") + msg(1, b"upgradedIBCState/2/upgradedClient")

        def verify(ident, proof):
            data = (
                msg(1, ident)
                + msg(2, proof)
                + msg(3, num(1, 1) + num(2, 2))
                + msg(4, path)
                + msg(5, proofs[6])
            )
            return query(sender, (CLIENT + b"VerifyMembership", data))

        return [
            ("membership", [[verify(ID, proofs[0]), create]], True),
            ("bad proof", [[create, verify(ID, b"bad")]], True),
            ("missing client", [[verify(b"07-tendermint-5", proofs[0])]], False),
        ]

    run(net, checks, lambda g, a: configure(g, a, a))


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)
        membership(net)

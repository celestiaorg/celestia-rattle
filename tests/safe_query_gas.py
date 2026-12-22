"""Resubmit signed module queries at every successive failing gas limit."""

from gas_steps import isolated, walk
from protocol import msg, num
from safe_queries import request
from signed_client_upgrade import CLIENT, ID, fixture


def run(net):
    configure, _, proofs = fixture(net)
    a, _, check = isolated(net, configure)

    def query(name, raw=b""):
        return b"/cosmos." + name, raw

    addr = msg(1, a)

    def bank(name, raw=b""):
        return query(b"bank.v1beta1.Query/" + name, raw)

    path = msg(1, b"upgrade") + msg(1, b"upgradedIBCState/2/upgradedClient")
    member = (
        CLIENT + b"VerifyMembership",
        msg(1, ID)
        + msg(2, proofs[0])
        + msg(3, num(1, 1) + num(2, 2))
        + msg(4, path)
        + msg(5, proofs[6]),
    )
    for title, items in [
        (
            "accounts",
            [
                query(b"auth.v1beta1.Query/Accounts"),
                query(b"auth.v1beta1.Query/AccountInfo", addr),
            ],
        ),
        (
            "balances",
            [
                bank(b"SpendableBalances", addr),
                bank(b"SpendableBalanceByDenom", addr + msg(2, b"utia")),
                bank(b"AllBalances", addr + msg(2, num(3, 1))),
            ],
        ),
        ("owners", [bank(b"DenomOwners", msg(1, b"utia"))]),
        (
            "staking",
            [
                query(b"staking.v1beta1.Query/Validators"),
                query(b"staking.v1beta1.Query/Pool"),
            ],
        ),
        ("clients", [member]),
        ("modules", [query(b"auth.v1beta1.Query/ModuleAccounts")]),
    ]:
        walk(net, title, check, request(a, *items))


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

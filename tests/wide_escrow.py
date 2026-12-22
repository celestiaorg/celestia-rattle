"""Escrow denominated in SDK coins, wide balances, maturity and mismatched transfers."""

from import_fibre import FIBRE
from protocol import msg
from signed_scenario import compare
from signed_spend import any_msg
from wide_bank import DENOM
from wide_bank import configure as funded


def configure(g, a, b):
    funded(g, a, b)
    g["fibre"]["params"]["withdrawal_delay"] = "2s"


def scenario(a, b, keys, tx, legacy):
    def request(method, n, denom=DENOM):
        coin = msg(1, denom) + msg(2, str(n).encode())
        return any_msg(FIBRE + b"Msg" + method, msg(1, a) + msg(2, coin))

    def deposit(n, d=DENOM):
        return request(b"DepositToEscrow", n, d)

    def withdraw(n, d=DENOM):
        return request(b"RequestWithdrawal", n, d)

    n = 2**244 + 111
    cases = [
        [tx(0, 0, deposit(n)), tx(0, 1, deposit(n))],
        [tx(0, 2, withdraw(n + 50))],
        [tx(0, 3, deposit(1, b"utia"))],
        [tx(0, 4, withdraw(2, b"utia"))],
        [tx(0, 5, withdraw(2 * n))],
        [tx(0, 6, withdraw(n - 50))],
    ]
    probes = [
        msg(6, msg(1, msg(1, a)) + msg(2, FIBRE + b"Query/" + method))
        for method in (b"EscrowAccount", b"Withdrawals")
    ]
    probes.append(
        msg(6, msg(1, msg(1, a)) + msg(2, b"/cosmos.bank.v1beta1.Query/AllBalances"))
    )
    return cases + [[]] * 7, [0, 0, 0, 111222, 111222, 5, 0], lambda h: probes


if __name__ == "__main__":
    compare("empty", scenario, configure)

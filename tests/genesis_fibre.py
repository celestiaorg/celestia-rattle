"""Fibre escrow transactions run before the module imports genesis state."""

from genesis_transfers import run
from protocol import msg
from signed_spend import any_msg


def cases(sender, recipient, create):
    def escrow(n, withdraw=False, denom="utia"):
        url = "/celestia.fibre.v1.Msg" + (
            "RequestWithdrawal" if withdraw else "DepositToEscrow"
        )
        amount = {"denom": denom, "amount": str(n)}
        raw = msg(1, denom.encode()) + msg(2, str(n).encode())
        return {"@type": url, "signer": sender.decode(), "amount": amount}, any_msg(
            url.encode(), msg(1, sender) + msg(2, raw)
        )

    deposit = escrow(5000)
    request = escrow(10, True)
    return [
        ("deposit", [[create, deposit]], True),
        ("early", [[deposit], [create]], True),
        ("repeated", [[create, deposit, deposit]], True),
        ("withdraw", [[create, deposit], [request]], True),
        ("same tx", [[deposit, request, create]], True),
        ("full", [[create, deposit, escrow(5000, True)]], True),
        ("duplicate", [[create, deposit, request], [request]], False),
        ("overdraw", [[create, deposit, escrow(5001, True)]], False),
        ("empty", [[create, request]], False),
        ("zero", [[create, escrow(0)]], False),
        ("wrong denom", [[create, escrow(10, False, "atom")]], False),
        ("insufficient", [[create, escrow(10**18)]], False),
    ]


if __name__ == "__main__":
    run("empty", cases)

    def imported(app, sender):
        amount = dict(denom="utia", amount="9000")
        app["fibre"]["escrow_accounts"] = [
            dict(signer=sender.decode(), balance=amount, available_balance=amount)
        ]
        app["fibre"]["params"]["withdrawal_delay"] = "60s"

    # The imported account cannot fund an earlier gentx. Once imported it
    # replaces the balance, leaving any pending withdrawal at the original delay.
    run("empty", lambda *args: [cases(*args)[i] for i in (0, 3, 8)], imported)

"""Escrow gas ordering and rollback for failed deposits and withdrawals."""

from gas_steps import isolated
from protocol import msg
from signed_spend import any_msg, coin


def run():
    a, _, check = isolated("empty")

    def item(action, n):
        return any_msg(b"/celestia.fibre.v1.Msg" + action, msg(1, a) + msg(2, coin(n)))

    def deposit(n):
        return item(b"DepositToEscrow", n)

    def withdraw(n):
        return item(b"RequestWithdrawal", n)

    for title, items, code in [
        ("deposit", [deposit(100000)], 0),
        ("insufficient", [deposit(990001)], 5),
        ("missing", [withdraw(10)], 38),
        ("overdraw", [deposit(50), withdraw(51)], 5),
        ("withdraw", [deposit(50), withdraw(50)], 0),
        ("duplicate", [deposit(50), withdraw(20), withdraw(20)], 18),
    ]:
        assert check(title, items).get(1, 0) == code
        limit = 50000
        for i in range(200):
            result = check(title, items, limit)
            if result.get(1) != 11:
                assert result.get(1, 0) == code
                print(title, i + 1, "boundaries")
                break
            assert limit < result[6] < 300000
            limit = result[6]
        else:
            raise AssertionError(title)


if __name__ == "__main__":
    run()

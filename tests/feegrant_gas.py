"""Compare sponsored fee gas exhaustion, rollback and subsequent use."""

from protocol import msg, num
from signed_scenario import compare
from signed_allowances import pack, coins
from test_bank import send


def case(amount, limited, expired=False):
    def scenario(a, b, keys, tx, legacy):
        basic = coins(1, 0, amount)
        if expired:
            basic += msg(2, num(1, 1792048740 if legacy else 1791955757))
        grant = pack(b"BasicAllowance", basic)
        if limited:
            grant = pack(
                b"AllowedMsgAllowance",
                msg(1, grant) + msg(2, b"/cosmos.bank.v1beta1.MsgSend"),
            )
        setup = tx(
            0, 0, pack(b"MsgGrantAllowance", msg(1, a) + msg(2, b) + msg(3, grant))
        )

        def attempt(limit):
            return tx(1, 0, send(b, a, 5), granter=a, gas=limit)

        if expired:
            early = [attempt(gas) for gas in range(5000, 7000, 100)]
            late = [attempt(gas) for gas in range(7800, 11500, 100)]
            return (
                [[setup], early + late, [attempt(300000)]],
                None,
                lambda h: [],
            )
        error = 2 if amount < 10000 else 0
        limits = list(range(5000, 7000 if error == 2 else 18500, 100))
        low = [attempt(gas) for gas in limits]
        return (
            [[setup], low, [attempt(300000)]],
            [0] + [11] * len(low) + [error],
            lambda h: [],
        )

    return scenario


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        # celestia-rs reports the rejection when an expired or used allowance
        # runs out of gas while it is removed. Go reports the lack of gas.
        compare(net, case(20000, False, True), recorded="feegrant-gas-expired")
        for amount in (9000, 20000, 10000):
            for limited in (False, True):
                name = f"feegrant-gas-{amount}{'-limited' if limited else ''}"
                recorded = name if amount == 10000 else None
                compare(net, case(amount, limited), recorded=recorded)

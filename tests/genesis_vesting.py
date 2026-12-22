"""Vesting routes without SDK delivery support at genesis."""

from genesis_transfers import coins, run
from protocol import msg, num
from signed_spend import any_msg, coin


def cases(sender, recipient, create):
    def account(periodic, empty):
        url = "/cosmos.vesting.v1beta1.MsgCreate" + (
            "PeriodicVestingAccount" if periodic else "PermanentLockedAccount"
        )
        raw = msg(1, sender) + msg(2, recipient)
        item = {
            "@type": url,
            "from_address": sender.decode(),
            "to_address": recipient.decode(),
        }
        if not empty:
            if periodic:
                item.update(
                    start_time="1800000000",
                    vesting_periods=[{"length": "100", "amount": coins(42)}],
                )
                raw += num(3, 1800000000) + msg(4, num(1, 100) + msg(2, coin(42)))
            else:
                item.update(amount=coins(42))
                raw += msg(3, coin(42))
        return item, any_msg(url.encode(), raw)

    return [
        (
            f"periodic={periodic} empty={empty}",
            [[create, account(periodic, empty)]],
            False,
        )
        for periodic in (True, False)
        for empty in (True, False)
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)

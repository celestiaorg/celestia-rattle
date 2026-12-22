"""Elect genesis validators from the final delegated stake rather than initial self-bonds."""

from protocol import msg, num
from signed_spend import any_msg
from genesis_transfers import run


def cases(sender, recipient, create):
    op = create[0]["validator_address"]

    def delegate(n, denom="utia", kind="Delegate", height=0):
        url = "/cosmos.staking.v1beta1.Msg" + kind
        data = (
            msg(1, sender)
            + msg(2, op.encode())
            + msg(3, msg(1, denom.encode()) + msg(2, str(n).encode()))
        )
        obj = {
            "@type": url,
            "delegator_address": sender.decode(),
            "validator_address": op,
            "amount": {"denom": denom, "amount": str(n)},
        }
        if kind == "CancelUnbondingDelegation":
            obj["creation_height"] = str(height)
            if height:
                data += num(4, height)
        return obj, any_msg(url.encode(), data)

    def withdraw(n):
        return delegate(n, kind="Undelegate")

    def cancel(n, h=0):
        return delegate(n, kind="CancelUnbondingDelegation", height=h)

    def edit(name="new", rate=None, minimum=None):
        url = "/cosmos.staking.v1beta1.MsgEditValidator"
        data = msg(1, msg(1, name.encode()) if name else b"") + msg(2, op.encode())
        obj = {"@type": url, "description": {"moniker": name}, "validator_address": op}
        if rate is not None:
            obj["commission_rate"] = f"0.{rate:02d}"
            data += msg(3, str(rate * 10**16).encode())
        if minimum is not None:
            obj["min_self_delegation"] = str(minimum)
            data += msg(4, str(minimum).encode())
        return obj, any_msg(url.encode(), data)

    unjail_url = "/cosmos.slashing.v1beta1.MsgUnjail"
    unjail = (
        {"@type": unjail_url, "validator_addr": op},
        any_msg(unjail_url.encode(), msg(1, op.encode())),
    )
    jailed = [create, edit(minimum=4000000000), withdraw(2000000000)]
    return [
        ("jailed", [jailed], True),
        ("unjail missing", [[unjail]], False),
        ("unjail active", [[create, unjail]], False),
        ("unjail under", [[*jailed, unjail]], False),
        ("unjail exit", [[create, withdraw(5000000000), unjail]], False),
        ("unjail", [jailed, [delegate(1000000000), unjail]], True),
        ("unjail twice", [jailed, [delegate(1000000000), unjail, unjail]], False),
        ("edit", [[create, edit()]], True),
        ("minimum", [[create], [edit(minimum=42)]], True),
        ("edit missing", [[edit(), create]], False),
        ("empty description", [[create, edit("")]], False),
        ("edit commission", [[create, edit(rate=11)]], False),
        ("edit minimum", [[create, edit(minimum=0)]], False),
        ("withdraw", [[create, withdraw(1000000)]], True),
        ("full", [[create, withdraw(5000000000)]], True),
        ("unbond below power", [[create, withdraw(4999999999)]], True),
        ("repeated withdrawals", [[create], [withdraw(8), withdraw(9)]], True),
        ("mixed", [[create, withdraw(3000000), delegate(1000000)]], True),
        ("cancel", [[create, withdraw(1000000), cancel(1000000)]], False),
        ("cancel height", [[create, withdraw(1000000), cancel(1000000, 1)]], False),
        ("too many shares", [[create, withdraw(5000000001)]], False),
        ("missing stake", [[withdraw(1), create]], False),
        ("zero withdrawal", [[create, withdraw(0)]], False),
        ("power", [[create, delegate(1000000)]], True),
        ("fraction", [[create, delegate(1)]], True),
        ("repeat", [[create], [delegate(999999), delegate(1)]], True),
        ("next", [[create], [delegate(2000000)]], True),
        ("missing", [[delegate(1), create]], False),
        ("zero", [[create, delegate(0)]], False),
        ("negative", [[create, delegate(-1)]], False),
        ("overdraw", [[create, delegate(10**17)]], False),
        ("wrong denom", [[create, delegate(1, "atom")]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)

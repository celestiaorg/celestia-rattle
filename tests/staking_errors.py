"""SDK query errors for missing records and invalid staking addresses."""

from protocol import msg, num
from signed_rewards import operator
from signed_scenario import compare


def scenario(a, b, keys, tx, legacy):
    val = operator(b)
    queries = []

    def ask(method, data):
        queries.append(
            msg(
                6,
                msg(1, data)
                + msg(2, b"/cosmos.staking.v1beta1.Query/" + method.encode()),
            )
        )

    ask("HistoricalInfo", num(1, 99))
    ask("HistoricalInfo", num(1, 2**64 - 1))
    ask("Validators", msg(1, b"bad"))
    for addr in (
        b"",
        b" ",
        b"bad",
        b"abCDefghijkl",
        b"abcd efgh",
        b"abcdefgh",
        b"abcdefgh1",
        b"abc1bbbbbb",
        b"a" * 1024,
        a,
        val,
        a.upper(),
        val.upper(),
        a[:-1] + (b"q" if a[-1:] != b"q" else b"p"),
        val[:-2] + b"0i",
    ):
        for method in (
            "Validator",
            "ValidatorDelegations",
            "ValidatorUnbondingDelegations",
            "DelegatorDelegations",
            "DelegatorValidators",
            "DelegatorUnbondingDelegations",
        ):
            ask(method, msg(1, addr))
        for method in ("Delegation", "UnbondingDelegation", "DelegatorValidator"):
            ask(method, msg(1, addr) + msg(2, val))
            ask(method, msg(1, a) + msg(2, addr))
        ask("Redelegations", msg(1, addr))
        ask("Redelegations", msg(2, addr))
        ask("Redelegations", msg(1, a) + msg(2, val) + msg(3, addr))
    return [[]], [], lambda h: queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario)
        print(net, len(records) - 3, "staking replies")

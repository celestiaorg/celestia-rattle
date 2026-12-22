"""Signing, reward and pagination errors through ABCI."""

from protocol import fields, msg, num
from signed_rewards import operator
from signed_scenario import compare
from test_slashing import CONS


def scenario(a, b, keys, tx, legacy):
    queries = []

    def ask(module, method, data):
        path = f"/cosmos.{module}.v1beta1.Query/{method}".encode()
        queries.append(msg(6, msg(1, data) + msg(2, path)))

    page = msg(1, b"cursor") + num(2, 1)
    for module, methods in [
        ("auth", ["Accounts"]),
        ("slashing", ["SigningInfos"]),
        (
            "staking",
            [
                "Validators",
                "DelegatorValidators",
                "DelegatorDelegations",
                "DelegatorUnbondingDelegations",
                "ValidatorDelegations",
                "ValidatorUnbondingDelegations",
                "Redelegations",
            ],
        ),
        ("distribution", ["ValidatorSlashes"]),
    ]:
        for method in methods:
            index = (
                1
                if method in ["Accounts", "SigningInfos"]
                else 4
                if method in ["Redelegations", "ValidatorSlashes"]
                else 2
            )
            arg = (
                b""
                if method == "Validators" or index == 1
                else msg(1, operator(a) if method.startswith("Validator") else a)
            )
            ask(module, method, arg + msg(index, page))
    for addr in [
        b"",
        b" ",
        b"bad",
        a,
        a.upper(),
        operator(b),
        operator(b).upper(),
        CONS,
        CONS.upper(),
    ]:
        data = msg(1, addr)
        ask("slashing", "SigningInfo", data)
        for method in [
            "ValidatorCommission",
            "ValidatorOutstandingRewards",
            "ValidatorDistributionInfo",
            "ValidatorSlashes",
            "DelegatorValidators",
            "DelegationTotalRewards",
            "DelegatorWithdrawAddress",
        ]:
            ask("distribution", method, data)
        ask("distribution", "ValidatorSlashes", data + num(2, 5) + num(3, 2))
        ask("distribution", "DelegationRewards", data + msg(2, operator(a)))
        ask("distribution", "DelegationRewards", msg(1, a) + msg(2, addr))
    return [[]], [], lambda h: queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario)
        print(net, sum(next(fields(req))[0] == 6 for req, _, _ in records), "replies")

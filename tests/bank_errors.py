"""Check bank query validation order, metadata misses and pagination."""

from protocol import msg, num, fields
from signed_rewards import operator
from signed_scenario import compare
from signed_check import bech32


def scenario(a, b, keys, tx, legacy):
    queries = []

    def ask(method, data):
        queries.append(
            msg(
                6,
                msg(1, data) + msg(2, b"/cosmos.bank.v1beta1.Query/" + method.encode()),
            )
        )

    conflict = msg(1, b"key") + num(2, 1)
    for method, field in [
        ("AllBalances", 2),
        ("SpendableBalances", 2),
        ("DenomOwners", 2),
        ("DenomOwnersByQuery", 2),
        ("DenomsMetadata", 1),
        ("TotalSupply", 1),
        ("SendEnabled", 99),
    ]:
        ask(
            method,
            (
                msg(1, b"utia" if method.startswith("Denom") else a)
                if field == 2
                else b""
            )
            + msg(field, conflict),
        )
    for denom in [b"", b"1xx", b"ab", b"aa?", b"test-denom", b"utia", b"x" * 129]:
        for method in [
            "DenomOwners",
            "DenomOwnersByQuery",
            "DenomMetadata",
            "DenomMetadataByQueryString",
            "SupplyOf",
            "SendEnabled",
        ]:
            ask(method, msg(1, denom))
        for addr in [b"", b" ", b"abc", a, a.upper(), operator(b), bech32(bytes(255))]:
            for method in ["Balance", "SpendableBalanceByDenom"]:
                ask(method, msg(1, addr) + msg(2, denom))
    for addr in [b"", a, a.upper(), operator(b), b"bad1qwerwe"]:
        for method in ["AllBalances", "SpendableBalances"]:
            ask(method, msg(1, addr))
    return [[], []], [], lambda h: queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario)
        print(
            net, sum(next(fields(req))[0] == 6 for req, _, _ in records), "bank replies"
        )

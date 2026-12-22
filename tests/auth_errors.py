"""Compare Cosmos address codecs, ID resolution and account lookup errors."""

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
                msg(1, data) + msg(2, b"/cosmos.auth.v1beta1.Query/" + method.encode()),
            )
        )

    for n in (0, 1, 20, 32, 66, 255, 256):
        ask("AddressBytesToString", msg(1, b"x" * n))
    for value in [
        b"",
        b" ",
        b"abc",
        a,
        a.upper(),
        operator(a),
        b"bad1bech32",
        bech32(bytes(20)),
        bech32(bytes(255)),
    ]:
        for method in ["AddressStringToBytes", "Account", "AccountInfo"]:
            ask(method, msg(1, value))
    ask("ModuleAccountByName", b"")
    for n in [0, 2, 999, 2**64 - 1]:
        ask("AccountAddressByID", num(1, n))
        ask("AccountAddressByID", num(2, n))
    return [[], []], [], lambda h: queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario)
        print(
            net, sum(next(fields(req))[0] == 6 for req, _, _ in records), "auth replies"
        )

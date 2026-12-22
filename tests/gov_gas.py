"""Meter governance votes, proposal submission and activation at each store access."""

from gas_steps import isolated, second_block
from protocol import msg, num
from signed_gov import proposal, configure
from signed_scenario import compare
from signed_spend import any_msg, coin


def run(net):
    a, _, check = isolated(net, configure)
    for amount, code in [(100000, 0), (990001, 5)]:
        limit = 60000
        for i in range(180):
            result = check("submit", [proposal(a, amount)], limit)
            if result.get(1) != 11:
                assert result.get(1, 0) == code, result.get(3)
                print(net, "submit", amount, i + 1, "boundaries")
                break
            assert limit < result[6] < 300000
            limit = result[6]
        else:
            raise AssertionError("no result")

    def setup(a, b, keys, tx, legacy):
        def make(url, body):
            return lambda gas: tx(
                1, 0, any_msg(b"/cosmos.gov.v1.Msg" + url, body), gas=gas
            )

        who = msg(2, b)
        actions.update(
            {
                "deposit": make(b"Deposit", num(1, 1) + who + msg(3, coin(99000))),
                "vote": make(b"Vote", num(1, 2) + who + num(3, 1)),
                "weighted": make(
                    b"VoteWeighted",
                    num(1, 2)
                    + who
                    + msg(3, num(1, 1) + msg(2, b"0.3"))
                    + msg(3, num(1, 2) + msg(2, b"0.7")),
                ),
            }
        )
        return (
            [[tx(0, 0, proposal(a, 1000)), tx(0, 1, proposal(a, 100000))], []],
            [0, 0],
            lambda h: [],
        )

    actions = {}
    records = compare(net, setup, configure)
    for kind, make in actions.items():
        second_block(net, kind, records, make)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

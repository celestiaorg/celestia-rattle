"""Cancellation refunds, fee destinations, proposal queues and outstanding votes."""

from gas_steps import isolated, second_block
from protocol import msg, num
from signed_gov import destination, proposal
from signed_scenario import compare
from signed_spend import any_msg, coin


def action(name, who, body=b"", id=1):
    return any_msg(b"/cosmos.gov.v1.Msg" + name, num(1, id) + msg(2, who) + body)


def run(net, dest):
    def setup(a, b, keys, tx, legacy):
        nonlocal make

        def make(gas):
            return tx(0, 1, action(b"CancelProposal", a), gas=gas)

        initial = [tx(0, 0, proposal(a, 1001))]
        if dest != "account":
            initial += [
                tx(1, 0, action(b"Deposit", b, msg(3, coin(99003)))),
                tx(1, 1, action(b"Vote", b, num(3, 2))),
            ]
        return [initial, []], [0] * len(initial), lambda h: []

    make = None
    records = compare(net, setup, destination(dest))
    second_block(net, dest or "burn", records, make)


def closed(net):
    def configure(g, a, b):
        destination("")(g, a, b)
        params = g["gov"]["params"]
        params["voting_period"] = "2s"
        params["expedited_voting_period"] = "1s"

    def setup(a, b, keys, tx, legacy):
        return (
            [[tx(0, 0, proposal(a, 100000))]]
            + [[]] * 9
            + [[tx(0, 1, action(b"CancelProposal", a))]],
            [0, 21],
            lambda h: [],
        )

    compare(net, setup, configure)
    a, _, check = isolated(net)
    assert check("missing", [action(b"CancelProposal", a, id=42)])[1] == 1


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for dest in ("", "distribution", "account"):
            run(net, dest)
        closed(net)

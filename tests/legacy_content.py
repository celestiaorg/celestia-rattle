"""Reject invalid legacy proposal content with the codes of its own module."""

from protocol import msg, num
from signed_scenario import compare
from signed_spend import any_msg, coin
from voted_params import client, plan

TEXT = msg(1, b"title") + msg(2, b"text")


def build(b):
    params = b"/cosmos.params.v1beta1.ParameterChangeProposal"
    update = b"/ibc.core.client.v1.ClientUpdateProposal"
    ibc = b"/ibc.core.client.v1.UpgradeProposal"
    software = b"/cosmos.upgrade.v1beta1.SoftwareUpgradeProposal"
    cancel = b"/cosmos.upgrade.v1beta1.CancelSoftwareUpgradeProposal"
    state = b"/ibc.lightclients.tendermint.v1.ClientState"
    change = lambda *v: msg(3, b"".join(msg(i, x) for i, x in enumerate(v, 1)))
    pair = lambda x, y: (update, TEXT + msg(3, x) + msg(4, y))
    valid = b"07-tendermint-0"
    custom = [msg(2, num(1, 1)), msg(3, num(1, 1)), msg(5, num(2, 1)), msg(6, num(2, 1))]
    custom += [num(10, 1), num(11, 1), msg(2) + msg(3) + msg(5) + msg(6)]
    upgrades = [any_msg(state, msg(1, b"c") + v) for v in custom]
    upgrades.append(any_msg(b"/ibc.lightclients.solomachine.v3.ClientState", num(1, 1) + msg(3)))
    upgrades.append(any_msg(b"/ibc.lightclients.localhost.v2.ClientState", b""))
    rows = [
        (params, TEXT),
        (params, msg(1, b"title") + msg(3)),
        (params, TEXT + msg(3)),
        (params, TEXT + change(b"a")),
        (params, TEXT + change(b"a", b"b")),
        (params, TEXT + change(b"a", b"b", b"c") + msg(3)),
        (params, TEXT + change(b"a", b"b", b"c")),
        pair(b"", b""),
        pair(valid, valid),
        pair(valid, b"x"),
        pair(b"a-", valid),
        pair(b"-1", valid),
        pair(b"a--1", valid),
        pair(b"a--b_-1", valid),
        pair(b"a.b-1", valid),
        pair(b"9-1", valid),
        pair(valid, b"a-18446744073709551616"),
        pair(valid, b"a-100000000000000000000"),
        pair(b"09-localhost", valid),
        (software, TEXT),
        (software, msg(3, plan(1))),
        (software, TEXT + msg(3, plan(0))),
        (software, TEXT + msg(3, plan(2**64 - 1))),
        (software, TEXT + msg(3, plan(5) + msg(2))),
        (software, TEXT + msg(3, plan(5) + msg(5, client(2)))),
        (software, TEXT + msg(3, plan(5))),
        (cancel, TEXT),
        (cancel, msg(2, b"text")),
        (ibc, msg(3, plan(5)) + msg(4, client(2))),
        (ibc, TEXT),
        (ibc, TEXT + msg(3, plan(5))),
        (ibc, TEXT + msg(3, plan(5)) + msg(4, client(2))),
        *[(ibc, TEXT + msg(3, plan(5)) + msg(4, state)) for state in upgrades],
    ]
    return [
        any_msg(
            b"/cosmos.gov.v1beta1.MsgSubmitProposal",
            msg(1, any_msg(url, body)) + msg(2, coin(5)) + msg(3, b),
        )
        for url, body in rows
    ]


def scenario(a, b, keys, tx, legacy):
    return [[tx(1, i, m) for i, m in enumerate(build(b))]], None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, recorded="legacy-content", version=version)

"""Give every later message of a block the parameters that a proposal set."""

from gov_params import params
from protocol import msg, num
from signed_spend import any_msg, coin
from voted import GOV, run

STAKE = b"/cosmos.staking.v1beta1.Msg"


def staking(entries=7, rate=b"0"):
    p = msg(1, num(1, 337 * 3600)) + num(2, 100) + num(3, entries) + num(4, 100)
    return any_msg(
        STAKE + b"UpdateParams",
        msg(1, GOV) + msg(2, p + msg(5, b"utia") + msg(6, rate)),
    )


def govern(minimum=1000, quorum=b"0.000001"):
    p = params(1, coin(minimum)).replace(msg(4, b"0.33"), msg(4, quorum))
    p = p.replace(msg(12, coin(300)), msg(12, coin(5000)))
    body = msg(1, GOV) + msg(2, p)
    return any_msg(b"/cosmos.gov.v1.MsgUpdateParams", body)


def withdrawals(enabled):
    zero = msg(1, b"0") + msg(2, b"0") + msg(3, b"0") + (num(4, 1) if enabled else b"")
    return any_msg(
        b"/cosmos.distribution.v1beta1.MsgUpdateParams", msg(1, GOV) + msg(2, zero)
    )


def client(revision):
    height = lambda n: num(1, 1) + num(2, n)
    body = msg(1, b"example-%d" % revision) + msg(4, num(1, 1814400))
    body += msg(7, height(500 + revision))
    return any_msg(b"/ibc.lightclients.tendermint.v1.ClientState", body)


def plan(at):
    return msg(1, b"v12") + num(3, at)


def software(at):
    body = msg(1, plan(at)) + msg(2, client(2)) + msg(3, GOV)
    return any_msg(b"/ibc.core.client.v1.MsgIBCSoftwareUpgrade", body)


def schedule(at):
    body = msg(1, GOV) + msg(2, plan(at))
    return any_msg(b"/cosmos.upgrade.v1beta1.MsgSoftwareUpgrade", body)


def build(a, b, validator, version):
    pair = msg(1, GOV) + msg(2, validator)
    delegate = any_msg(STAKE + b"Delegate", pair + msg(3, coin(40)))
    undelegate = any_msg(STAKE + b"Undelegate", pair + msg(3, coin(3)))
    withdraw = any_msg(
        b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress", msg(1, GOV) + msg(2, b)
    )
    nested = msg(1, withdraw) + msg(2, coin(50)) + msg(3, GOV)
    nested = any_msg(
        b"/cosmos.gov.v1.MsgSubmitProposal", nested + msg(5, b"x") + msg(6, b"y")
    )
    cancel = any_msg(b"/cosmos.upgrade.v1beta1.MsgCancelUpgrade", msg(1, GOV))
    # From v10, no proposal can submit another one.
    submissions = [
        [nested],
        [govern(50), nested],
        [nested, govern()],
        [nested],
    ]
    return (submissions if version == 9 else []) + [
        [delegate, undelegate, undelegate],
        [staking(1), undelegate],
        [staking(3), undelegate],
        [undelegate],
        [staking(4)],
        [undelegate],
        [undelegate],
        [withdrawals(False), withdraw],
        [withdrawals(False)],
        [withdraw],
        [withdrawals(True), withdraw],
        [software(400), software(500)],
        [software(600), schedule(700)],
        [software(800)],
        [schedule(900)],
        [software(400), cancel],
        [software(1000)],
        [cancel],
        [cancel, schedule(300)],
        [govern(quorum=b"1")],
        [withdraw],
    ]


def enable(g, a, b):
    g["circuit"]["disabled_type_urls"] = []


if __name__ == "__main__":
    query = msg(6, msg(2, b"/cosmos.gov.v1.Query/Params"))
    run("voted-params", build, enable, queries=[query])

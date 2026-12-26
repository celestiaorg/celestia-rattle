"""Go reads integers with a base prefix, a sign, zeros or underscores."""

import upper_addresses
import voted
from empty_validator import create
from protocol import fields, msg, num
from signed_check import sign
from signed_redelegation import history
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg
from upper_addresses import (
    AUTHZ,
    BANK,
    DIST,
    FEE,
    FIBRE,
    GOV,
    OLD,
    STAKE,
    VEST,
    grant,
    rich,
)

E16 = 10**16


def coin(n):
    return msg(1, b"utia") + msg(2, n)


def forms(n):
    return [
        b"0x%x" % n,
        b"0%o" % n,
        b"0o%o" % n,
        bytes(bin(n), "ascii"),
        b"+%d" % n,
        b"%d_%d" % divmod(n, 10),
    ]


def messages(a, b, main, version):
    """Yield messages with one integer each, in every notation."""
    pair, both = msg(1, a) + msg(2, main), msg(1, a) + msg(2, b)
    transfer = msg(1, b"transfer") + msg(2, b"channel-0")
    route = msg(4, a) + msg(5, b"x") + num(7, 2 * 10**18)
    allowance = lambda n: msg(3, any_msg(FEE + b"BasicAllowance", msg(1, coin(n))))
    spend = lambda n: grant(
        any_msg(BANK.removesuffix(b"Msg") + b"SendAuthorization", msg(1, coin(n)))
    )
    # A later message uses the grants and the stored numbers.
    limit = lambda n: grant(
        any_msg(
            STAKE.removesuffix(b"Msg") + b"StakeAuthorization",
            msg(1, coin(n)) + msg(2, msg(1, main)) + num(4, 1),
        )
    )
    inner = lambda n: any_msg(
        STAKE + b"Delegate", msg(1, b) + msg(2, main) + msg(3, coin(n))
    )
    makers = [
        (5000, lambda n: any_msg(STAKE + b"Delegate", pair + msg(3, coin(n)))),
        (50, lambda n: any_msg(STAKE + b"Undelegate", pair + msg(3, coin(n)))),
        (
            50,
            lambda n: any_msg(
                STAKE + b"CancelUnbondingDelegation", pair + msg(3, coin(n)) + num(4, 3)
            ),
        ),
        (
            50,
            lambda n: any_msg(
                STAKE + b"BeginRedelegate", pair + msg(3, operator(b)) + msg(4, coin(n))
            ),
        ),
        (50, lambda n: any_msg(BANK + b"Send", both + msg(3, coin(n)))),
        (
            50,
            lambda n: any_msg(DIST + b"FundCommunityPool", msg(1, coin(n)) + msg(2, a)),
        ),
        (
            50,
            lambda n: any_msg(
                DIST + b"DepositValidatorRewardsPool", pair + msg(3, coin(n))
            ),
        ),
        (
            50,
            lambda n: any_msg(
                GOV + b"Deposit", num(1, 1) + msg(2, a) + msg(3, coin(n))
            ),
        ),
        (
            50,
            lambda n: any_msg(
                OLD + b"Deposit", num(1, 1) + msg(2, a) + msg(3, coin(n))
            ),
        ),
        (
            50,
            lambda n: any_msg(
                b"/ibc.applications.transfer.v1.MsgTransfer",
                transfer + msg(3, coin(n)) + route,
            ),
        ),
        (90, lambda n: any_msg(AUTHZ + b"MsgGrant", both + spend(n))),
        (90, lambda n: any_msg(AUTHZ + b"MsgGrant", both + limit(n))),
        (90, lambda n: any_msg(AUTHZ + b"MsgExec", msg(1, a) + msg(2, inner(n)))),
        (
            90,
            lambda n: any_msg(
                VEST + b"VestingAccount", both + msg(3, coin(n)) + num(4, 10)
            ),
        ),
        (90, lambda n: any_msg(FEE + b"MsgGrantAllowance", both + allowance(n))),
    ]
    if version > 9:
        makers.append(
            (
                90,
                lambda n: any_msg(
                    FIBRE + b"DepositToEscrow", msg(1, a) + msg(2, coin(n))
                ),
            )
        )
        makers.append(
            (
                9,
                lambda n: any_msg(
                    FIBRE + b"RequestWithdrawal", msg(1, a) + msg(2, coin(n))
                ),
            )
        )
    for n, make in makers:
        yield [make(text) for text in forms(n)]


def scenario(a, b, keys, tx, legacy):
    main = upper_addresses.VALIDATOR
    seqs = [0, 0]

    def send(who, item, fee="10000"):
        seqs[who] += 1
        return sign(
            keys[who],
            (a, b)[who],
            seq=seqs[who] - 1,
            account=2 + who,
            chain=CHAIN,
            messages=[item],
            gas=300000,
            fee_coins=[(b"utia", fee)],
        )

    body = msg(
        1, any_msg(BANK + b"Send", msg(1, voted.GOV) + msg(2, a) + msg(3, coin(b"0x5")))
    )
    body += msg(2, coin(b"0x1000")) + msg(3, a) + msg(5, b"t") + msg(6, b"s")
    generic = any_msg(AUTHZ + b"GenericAuthorization", msg(1, STAKE + b"Delegate"))
    first = [
        send(1, any_msg(AUTHZ + b"MsgGrant", msg(1, b) + msg(2, a) + grant(generic))),
        send(0, any_msg(GOV + b"SubmitProposal", body)),
    ]
    groups = list(messages(a, b, main, VERSION))
    # One notation for each rate, self delegation and value.
    texts = [forms(n * E16) for n in (6, 10, 1)]
    for i, value in enumerate(forms(200 * 10**6)):
        rates = [texts[k][(i + k) % 6] for k in range(3)]
        key = create(operator(b), rates, forms(18)[i], value, seed=i)
        first.append(send(1, key))
    edit = msg(1, msg(1, b"q")) + msg(2, operator(b))
    edits = [edit + msg(4, forms(20 + i)[i]) for i in range(6)]
    edits += [edit + msg(3, text) for text in forms(6 * E16)]
    fees = [send(0, groups[4][0], text.decode()) for text in forms(10001)]
    later = [send(0, m) for group in groups for m in group]
    blocks = [
        first,
        fees + [send(1, any_msg(STAKE + b"EditValidator", m)) for m in edits],
    ]
    blocks += [later[i : i + 20] for i in range(0, len(later), 20)]
    return blocks, None, lambda h: [msg(8, msg(1, t)) for t in fees] if h == 1 else []


def votes(a, b, keys, tx, legacy):
    """Vote with every notation of a weight, on a proposal that then ends."""
    body = msg(
        1, any_msg(BANK + b"Send", msg(1, voted.GOV) + msg(2, a) + msg(3, coin(b"5")))
    )
    body += msg(2, coin(b"5000")) + msg(3, a) + msg(5, b"t") + msg(6, b"s")
    texts = [
        b"+1",
        b"01",
        b"+1.0",
        b"--1",
        b"-+1",
        b"+0.5",
        b"+.5",
        b"0x1",
        b"1_0",
        b"1.+0",
        b"1" + b"0" * 60,
    ]
    texts += [b"-1", b"<", b'"', b"1.0000000000000000000", b""]
    old = [
        b"%d" % 10**18,
        b"%d" % 2**128,
        b"%d" % (2**315 - 1),
        b"-1",
        b"0",
        b"",
        *forms(10**18),
    ]
    choice = lambda text, k=1: msg(3, num(1, k) + msg(2, text))
    items = [(GOV, choice(t)) for t in texts] + [(OLD, choice(t)) for t in old]
    items += [
        (GOV, choice(b"+0.5") + choice(b"+.5", 3)),
        (OLD, choice(b"0x6f05b59d3b20000") * 2),
    ]
    half = b"0x6f05b59d3b20000"
    items.append((OLD, choice(half) + choice(half, 2)))
    items.append((GOV, choice(b"+0.5") + choice(b"+.5", 3)))
    stake = any_msg(
        STAKE + b"Delegate",
        msg(1, a) + msg(2, upper_addresses.VALIDATOR) + msg(3, coin(b"9000000")),
    )
    first = [tx(0, 0, stake), tx(0, 1, any_msg(GOV + b"SubmitProposal", body))]
    first.append(tx(0, 2, any_msg(GOV + b"SubmitProposal", body)))
    vote = lambda url, i, m: any_msg(url + b"VoteWeighted", num(1, i) + msg(2, a) + m)
    later = [tx(0, 3 + i, vote(url, 1, m)) for i, (url, m) in enumerate(items)]
    later.append(tx(0, 3 + len(items), vote(GOV, 2, choice(b"--1"))))
    listed = msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals"))
    return [first, later, [], [], []], None, lambda h: [listed]


def quick(g, a, b):
    rich(g, a, b)
    g["gov"]["params"]["voting_period"] = "2s"
    g["gov"]["params"]["expedited_voting_period"] = "1s"
    g["gov"]["params"]["quorum"] = "0.000001000000000000"


if __name__ == "__main__":
    for VERSION in (9, 10, 11):
        net = "v9-empty" if VERSION == 9 else "empty"
        CHAIN = dict(fields(next(fields(history(net)[0]))[1]))[2]
        compare(net, scenario, rich, recorded="number-text", version=VERSION)
        compare(net, votes, quick, recorded="vote-weights", version=VERSION)

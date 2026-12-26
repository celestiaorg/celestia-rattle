"""Bech32 allows text in upper case, so Go accepts such addresses everywhere."""

from go_vectors import check
from protocol import fields, frame, frames, msg, num
from commit_vectors import check_output, exe
from signed_check import bech32
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg, coin
from test_bank import A as SAMPLE
from test_payment import sample
import voted

COSMOS = b"/cosmos."
STAKE = COSMOS + b"staking.v1beta1.Msg"
BANK = COSMOS + b"bank.v1beta1.Msg"
DIST = COSMOS + b"distribution.v1beta1.Msg"
GOV = COSMOS + b"gov.v1.Msg"
OLD = COSMOS + b"gov.v1beta1.Msg"
AUTHZ = COSMOS + b"authz.v1beta1."
FEE = COSMOS + b"feegrant.v1beta1."
VEST = COSMOS + b"vesting.v1beta1.MsgCreate"
FIBRE = b"/celestia.fibre.v1.Msg"
CORE = b"/hyperlane.core."
HOOK = CORE + b"post_dispatch.v1.Msg"
WARP = b"/hyperlane.warp.v1.Msg"
ISM = b"0x726f757465725f69736d00000000000000000000000000000000000000000000"
LATER = num(1, 4000000000)
END = num(4, 2 * 10**9) + num(6, 10**9)
NEW = [bech32(bytes([n]) * 20) for n in range(90, 94)]


def upper(*parts):
    """Encode string fields in order, in upper case. None leaves one out."""
    return b"".join(msg(i, p.upper()) for i, p in enumerate(parts, 1) if p)


def grant(content):
    return msg(3, msg(1, content) + msg(2, LATER))


def generic(url):
    return any_msg(AUTHZ + b"GenericAuthorization", msg(1, url))


def basic(n):
    return msg(3, any_msg(FEE + b"BasicAllowance", msg(1, coin(n))))


def proposal(a, deposit=2000):
    send = any_msg(BANK + b"Send", msg(1, voted.GOV) + msg(2, a) + msg(3, coin(5)))
    body = msg(1, send) + msg(2, coin(deposit)) + msg(3, a.upper())
    return any_msg(GOV + b"SubmitProposal", body + msg(5, b"t") + msg(6, b"s"))


def messages(a, b, v, version):
    v = v.upper()
    pair, both = upper(a, v), upper(a, b)
    transfer = msg(1, b"transfer") + msg(2, b"channel-0") + msg(3, coin(5))
    transfer += msg(4, a.upper()) + msg(5, b"x") + num(7, 2 * 10**18)
    inner = any_msg(STAKE + b"Delegate", upper(b) + msg(2, v) + msg(3, coin(500)))
    items = [
        any_msg(STAKE + b"Delegate", pair + msg(3, coin(500000))),
        any_msg(STAKE + b"Undelegate", pair + msg(3, coin(500))),
        any_msg(STAKE + b"BeginRedelegate", pair + msg(3, v) + msg(4, coin(500))),
        any_msg(DIST + b"WithdrawDelegatorReward", pair),
        any_msg(DIST + b"SetWithdrawAddress", both),
        any_msg(DIST + b"FundCommunityPool", msg(1, coin(500)) + msg(2, a.upper())),
        any_msg(DIST + b"DepositValidatorRewardsPool", pair + msg(3, coin(500))),
        any_msg(BANK + b"Send", both + msg(3, coin(5))),
        any_msg(
            BANK + b"MultiSend",
            msg(1, upper(a) + msg(2, coin(5))) + msg(2, upper(b) + msg(2, coin(5))),
        ),
        proposal(a),
        any_msg(GOV + b"Deposit", num(1, 1) + msg(2, a.upper()) + msg(3, coin(500))),
        any_msg(OLD + b"Deposit", num(1, 1) + msg(2, a.upper()) + msg(3, coin(500))),
        any_msg(GOV + b"Vote", num(1, 1) + msg(2, a.upper()) + num(3, 1)),
        any_msg(OLD + b"Vote", num(1, 1) + msg(2, a.upper()) + num(3, 2)),
        any_msg(GOV + b"CancelProposal", num(1, 1) + msg(2, a.upper())),
        any_msg(AUTHZ + b"MsgGrant", both + grant(generic(BANK + b"Send"))),
        any_msg(AUTHZ + b"MsgRevoke", both + msg(3, BANK + b"Send")),
        any_msg(AUTHZ + b"MsgExec", upper(a) + msg(2, inner)),
        any_msg(FEE + b"MsgGrantAllowance", both + basic(500)),
        any_msg(FEE + b"MsgRevokeAllowance", both),
        any_msg(FEE + b"MsgPruneAllowances", upper(a)),
        any_msg(VEST + b"VestingAccount", upper(a, NEW[0]) + msg(3, coin(5)) + END),
        any_msg(VEST + b"PermanentLockedAccount", upper(a, NEW[1]) + msg(3, coin(5))),
        any_msg(b"/ibc.applications.transfer.v1.MsgTransfer", transfer),
        any_msg(
            b"/cosmos.circuit.v1.MsgResetCircuitBreaker",
            upper(a) + msg(3, BANK + b"Send"),
        ),
        any_msg(b"/celestia.signal.v1.MsgTryUpgrade", upper(a)),
        any_msg(CORE + b"interchain_security.v1.MsgCreateNoopIsm", upper(a)),
        any_msg(HOOK + b"CreateNoopHook", upper(a)),
        any_msg(HOOK + b"CreateIgp", upper(a) + msg(2, b"utia")),
        any_msg(CORE + b"v1.MsgCreateMailbox", upper(a) + num(2, 5) + msg(3, ISM)),
    ]
    if version > 9:
        items.append(any_msg(FIBRE + b"DepositToEscrow", upper(a) + msg(2, coin(5000))))
        items.append(
            any_msg(FIBRE + b"RequestWithdrawal", upper(a) + msg(2, coin(500)))
        )
    return items


def validator(b, version):
    """Create a validator whose operator is in upper case, then use it."""
    op = operator(b).upper()
    key = any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, bytes(range(32))))
    rates = b"".join(msg(i, b"%d" % (n * 10**16)) for i, n in ((1, 6), (2, 10), (3, 1)))
    body = msg(1, msg(1, b"n")) + msg(2, rates)
    body += msg(3, b"1") + msg(5, op) + msg(6, key) + msg(7, coin(200 * 10**6))
    pair = upper(b) + msg(2, op)
    items = [
        any_msg(STAKE + b"CreateValidator", body),
        any_msg(
            STAKE + b"EditValidator", msg(1, msg(1, b"m")) + msg(2, op) + msg(4, b"2")
        ),
        any_msg(STAKE + b"Delegate", pair + msg(3, coin(500000))),
        any_msg(DIST + b"DepositValidatorRewardsPool", pair + msg(3, coin(5000))),
        any_msg(DIST + b"WithdrawDelegatorReward", pair),
        any_msg(DIST + b"WithdrawValidatorCommission", msg(1, op)),
        any_msg(STAKE + b"Undelegate", pair + msg(3, coin(500))),
        any_msg(STAKE + b"BeginRedelegate", pair + msg(3, VALIDATOR) + msg(4, coin(5))),
        any_msg(COSMOS + b"slashing.v1beta1.MsgUnjail", msg(1, op)),
        any_msg(
            b"/celestia.signal.v1.MsgSignalVersion", msg(1, op) + num(2, version + 1)
        ),
    ]
    if version > 9:
        host = msg(1, op) + msg(2, b"example.com:9090")
        items.append(any_msg(b"/celestia.valaddr.v1.MsgSetFibreProviderInfo", host))
    return items


def rich(g, a, b):
    global VALIDATOR
    operator = g["genutil"]["gen_txs"][0]["body"]["messages"][0]
    VALIDATOR = operator["validator_address"].encode()
    for account in g["bank"]["balances"][-2:]:
        account["coins"][-1]["amount"] = "1000000000"
    g["gov"]["params"]["min_deposit"][0]["amount"] = "2000"
    supply = g["bank"]["supply"][-1]
    supply["amount"] = str(int(supply["amount"]) + 2 * (10**9 - 10**6))


def transactions(version):
    def scenario(a, b, keys, tx, legacy):
        open_ = lambda who, to, url: any_msg(
            AUTHZ + b"MsgGrant", msg(1, who) + msg(2, to) + grant(generic(url))
        )
        first = [
            tx(
                1,
                0,
                open_(b, a, STAKE + b"Delegate"),
                any_msg(
                    FEE + b"MsgGrantAllowance", msg(1, b) + msg(2, a) + basic(90000)
                ),
            )
        ]
        items = messages(a, b, VALIDATOR, version)
        txs = [tx(0, i, m) for i, m in enumerate(items)]
        txs.append(tx(0, len(items), items[0], granter=b.upper()))
        others = [tx(1, 1 + i, m) for i, m in enumerate(validator(b, version))]
        blocks = [first + others[:1], others[1:]] + [
            txs[i : i + 8] for i in range(0, len(txs), 8)
        ]
        return blocks, None, lambda h: []

    return scenario


def owners(version):
    """Give Hyperlane objects an owner in upper case."""

    def scenario(a, b, keys, tx, legacy):
        make = [
            any_msg(CORE + b"interchain_security.v1.MsgCreateNoopIsm", msg(1, a)),
            any_msg(HOOK + b"CreateIgp", msg(1, a) + msg(2, b"utia")),
        ]
        ism, igp = IDS["ism"], IDS["igp"]
        box = any_msg(
            CORE + b"v1.MsgCreateMailbox", msg(1, a) + num(2, 69420) + msg(3, ism)
        )
        mailbox, token = IDS["mailbox"], IDS["token"]
        coins = any_msg(
            WARP + b"CreateCollateralToken",
            msg(1, a) + msg(2, mailbox) + msg(3, b"utia"),
        )
        change = [
            any_msg(HOOK + b"SetIgpOwner", msg(1, a) + msg(2, igp) + msg(3, b.upper())),
            any_msg(
                CORE + b"v1.MsgSetMailbox",
                msg(1, a) + msg(2, mailbox) + msg(6, b.upper()),
            ),
            any_msg(WARP + b"SetToken", msg(1, a) + msg(2, token) + msg(3, b.upper())),
        ]
        blocks = [[tx(0, 0, *make)], [tx(0, 1, box)], [tx(0, 2, coins)]]
        blocks.append([tx(0, 3 + i, m) for i, m in enumerate(change)])
        again = [
            any_msg(HOOK + b"SetIgpOwner", msg(1, b) + msg(2, igp) + msg(3, a)),
            any_msg(
                CORE + b"v1.MsgSetMailbox", msg(1, b) + msg(2, mailbox) + msg(6, a)
            ),
            any_msg(WARP + b"SetToken", msg(1, b) + msg(2, token) + msg(3, a)),
        ]
        blocks.append([tx(1, i, m) for i, m in enumerate(again)])
        return blocks, None, lambda h: []

    return scenario


def hyper_id(module, kind, n):
    return (
        b"0x"
        + (module.ljust(20, b"\0") + kind.to_bytes(4, "big") + n.to_bytes(8, "big"))
        .hex()
        .encode()
    )


IDS = {
    "ism": hyper_id(b"router_ism", 0, 0),
    "igp": hyper_id(b"router_post_dispatch", 4, 0),
    "mailbox": hyper_id(b"hyperlane", 0, 0),
    "token": hyper_id(b"router_app", 1, 0),
}


def passed(a, b, v, version):
    who = voted.GOV
    pair = upper(who, v)
    return [
        [any_msg(STAKE + b"Delegate", pair + msg(3, coin(50)))],
        [any_msg(DIST + b"FundCommunityPool", msg(1, coin(5)) + msg(2, who.upper()))],
        [any_msg(DIST + b"WithdrawDelegatorReward", pair)],
        [any_msg(STAKE + b"Undelegate", pair + msg(3, coin(5)))],
        [any_msg(DIST + b"CommunityPoolSpend", upper(who, b) + msg(3, coin(1)))],
        [any_msg(BANK + b"Send", upper(who, b) + msg(3, coin(5)))],
        [any_msg(FEE + b"MsgGrantAllowance", upper(who, b) + basic(5))],
        [any_msg(AUTHZ + b"MsgGrant", upper(who, b) + grant(generic(BANK + b"Send")))],
        [any_msg(GOV + b"Vote", num(1, 1) + msg(2, who.upper()) + num(3, 1))],
    ]


def blobs(version):
    """Put payments with an upper-case signer through both proposal handlers."""
    ready = []

    def scenario(a, b, keys, tx, legacy):
        raw = dict(fields(sample(400, 0, 300)))
        pay = dict(fields(dict(fields(raw[1]))[1]))[1]
        pay = pay.replace(SAMPLE, a.upper())
        blob = msg(1, tx(0, 0, pay)) + msg(2, raw[2]) + msg(3, b"BLOB")
        ready.extend(
            [blob, tx(1, 0, any_msg(BANK + b"Send", upper(b, a) + msg(3, coin(5))))]
        )
        return [[]], None, lambda h: []

    reqs = []

    def grab(name, app, requests, logs=True):
        reqs.extend(requests)

    import go_vectors

    go_vectors.check, kept = grab, go_vectors.check
    try:
        net = "v9-empty" if version == 9 else "empty"
        compare(net, scenario, rich, recorded="x", version=version)
    finally:
        go_vectors.check = kept
    block = dict(fields(next(fields(reqs[1]))[1]))
    at = msg(6, block[6])
    prepare = num(1, 8000000) + b"".join(msg(2, t) for t in ready) + num(5, 2) + at
    reqs.append(msg(16, prepare))
    check("upper-prepare", version, reqs)
    out = check_output([exe, "abci-signed"], input=b"".join(map(frame, reqs)))
    made = list(fields(next(fields(list(frames(out))[-1]))[1]))
    process = b"".join(msg(1, x) for i, x in made if i == 1) + num(5, 2) + at
    process += b"".join(
        num(9, x) if i == 2 else msg(10, x) for i, x in made if i in (2, 3)
    )
    assert sum(i == 1 for i, _ in made) == 2
    check("upper-process", version, reqs[:-1] + [msg(17, process)])


if __name__ == "__main__":
    for version in (9, 10, 11):
        net = "v9-empty" if version == 9 else "empty"
        compare(
            net,
            transactions(version),
            rich,
            recorded="upper-addresses",
            version=version,
        )
        compare(net, owners(version), rich, recorded="upper-owners", version=version)
        blobs(version)
    voted.run("upper-proposals", passed)

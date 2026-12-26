"""Pass proposals whose messages fail, each for another reason.

The reason goes into the stored proposal, so it is part of the app hash.
"""

from hashlib import sha256

from delegate_gas import delegate
from import_clients import configure as clients
from protocol import msg, num
from signed_check import bech32
from signed_rewards import operator
from signed_scenario import compare
from signed_spend import any_msg, coin

GOV = bech32(sha256(b"gov").digest()[:20])
OPERATOR = operator(GOV)
CLIENT = b"/ibc.core.client.v1.Msg"
CHANNEL = b"/ibc.core.channel.v1.Msg"
SOLO, TM = b"06-solomachine-1", b"07-tendermint-0"
TEXT = b"/cosmos.gov.v1beta1.TextProposal"
OLD = b"/cosmos.gov.v1beta1."
NEW = b"/cosmos.gov.v1."


def propose(a, items):
    body = b"".join(msg(1, v) for v in items) + msg(2, coin(10000)) + msg(3, a)
    body += msg(5, b"title") + msg(6, b"summary")
    return any_msg(NEW + b"MsgSubmitProposal", body)


def actions(a, b, validator):
    """Yield messages of the governance account that a proposal can hold."""
    text = any_msg(TEXT, msg(1, b"title") + msg(2, b"text"))
    send = b"/cosmos.bank.v1beta1.MsgSend"
    yield any_msg(send, msg(1, GOV) + msg(2, a) + msg(3, coin(10**12)))
    yield any_msg(send, msg(1, GOV) + msg(2, GOV) + msg(3, coin(1)))
    # Legacy proposals, votes and deposits of the module itself.
    for content in (text, any_msg(CLIENT[:-3] + b"UpgradeProposal", msg(1, b"x"))):
        body = msg(1, content) + msg(2, coin(10**12)) + msg(3, GOV)
        yield any_msg(OLD + b"MsgSubmitProposal", body)
        yield any_msg(NEW + b"MsgExecLegacyContent", msg(1, content) + msg(2, GOV))
    for name, target, tail in (
        (b"MsgVote", 77, num(3, 1)),
        (b"MsgVote", 1, num(3, 1) + msg(4, b"x" * 256)),
        (
            b"MsgVoteWeighted",
            1,
            msg(3, num(1, 1) + msg(2, b"1.0")) + msg(4, b"x" * 256),
        ),
        (b"MsgDeposit", 77, msg(3, coin(1))),
        (b"MsgDeposit", 1, msg(3, coin(10**12))),
        (b"MsgDeposit", 1, msg(3, msg(1, b"atom") + msg(2, b"5"))),
        (b"MsgCancelProposal", 77, b""),
        (b"MsgCancelProposal", 1, b""),
    ):
        yield any_msg(NEW + name, num(1, target) + msg(2, GOV) + tail)
    # Clients and channels.
    for subject, other in (
        (SOLO, TM),
        (TM, SOLO),
        (b"09-localhost", TM),
        (TM, b"07-tendermint-9"),
    ):
        body = msg(1, subject) + msg(2, other) + msg(3, GOV)
        yield any_msg(CLIENT + b"RecoverClient", body)
    yield any_msg(CLIENT + b"UpdateParams", msg(1, GOV) + msg(2, msg(1, b"")))
    fields = num(1, 1) + msg(2, b"connection-0") + msg(3, b"ics20-1")
    for port, channel, change in (
        (b"transfer", b"channel-0", fields),
        (b"transfer", b"channel-9", fields),
        (b"icahost", b"channel-0", fields),
        (
            b"transfer",
            b"channel-0",
            num(1, 1) + msg(2, b"connection-7") + msg(3, b"ics20-1"),
        ),
        (
            b"transfer",
            b"channel-0",
            num(1, 2) + msg(2, b"connection-0") + msg(3, b"ics20-1"),
        ),
    ):
        body = msg(1, port) + msg(2, channel) + msg(3, change) + msg(4, GOV)
        yield any_msg(CHANNEL + b"ChannelUpgradeInit", body)
    # Upgrades, staking and slashing by an account that is not a validator.
    signal = b"/celestia.signal.v1.Msg"
    yield any_msg(signal + b"TryUpgrade", msg(1, GOV))
    for version in (0, 1, 12, 13, 2**64 - 1):
        yield any_msg(signal + b"SignalVersion", msg(1, OPERATOR) + num(2, version))
    yield any_msg(b"/cosmos.slashing.v1beta1.MsgUnjail", msg(1, OPERATOR))
    staking = b"/cosmos.staking.v1beta1.Msg"
    pair = msg(1, GOV) + msg(2, validator)
    yield any_msg(staking + b"Delegate", pair + msg(3, coin(10**12)))
    yield any_msg(staking + b"Delegate", pair + msg(3, msg(1, b"atom") + msg(2, b"1")))
    yield any_msg(
        staking + b"Delegate", msg(1, GOV) + msg(2, OPERATOR) + msg(3, coin(1))
    )
    yield any_msg(staking + b"Undelegate", pair + msg(3, coin(1)))
    yield any_msg(
        staking + b"CancelUnbondingDelegation", pair + msg(3, coin(1)) + num(4, 5)
    )
    move = pair + msg(3, OPERATOR) + msg(4, coin(1))
    yield any_msg(staking + b"BeginRedelegate", move)
    yield any_msg(staking + b"EditValidator", msg(1, msg(1, b"x")) + msg(2, OPERATOR))
    share = b"/cosmos.distribution.v1beta1.Msg"
    yield any_msg(share + b"WithdrawDelegatorReward", pair)
    yield any_msg(share + b"WithdrawValidatorCommission", msg(1, OPERATOR))
    yield any_msg(share + b"SetWithdrawAddress", msg(1, GOV) + msg(2, GOV))
    yield any_msg(share + b"FundCommunityPool", msg(1, coin(10**12)) + msg(2, GOV))
    yield any_msg(
        share + b"CommunityPoolSpend", msg(1, GOV) + msg(2, a) + msg(3, coin(10**15))
    )
    yield any_msg(share + b"DepositValidatorRewardsPool", pair + msg(3, coin(10**12)))
    # Authorizations and allowances.
    authz = b"/cosmos.authz.v1beta1.Msg"
    yield any_msg(authz + b"Revoke", msg(1, GOV) + msg(2, a) + msg(3, send))
    yield any_msg(
        b"/cosmos.feegrant.v1beta1.MsgRevokeAllowance", msg(1, GOV) + msg(2, a)
    )
    # Parameters that a module refuses.
    enabled = msg(1, GOV) + msg(2, msg(1, b"!") + num(2, 1))
    yield any_msg(b"/cosmos.bank.v1beta1.MsgSetSendEnabled", enabled)
    for module in (b"distribution", b"slashing", b"auth"):
        yield any_msg(
            b"/cosmos." + module + b".v1beta1.MsgUpdateParams", msg(1, GOV) + msg(2)
        )
    yield any_msg(NEW + b"MsgUpdateParams", msg(1, GOV) + msg(2))
    transfer = b"/ibc.applications.transfer.v1.Msg"
    sent = (
        msg(1, b"transfer") + msg(2, b"channel-0") + msg(3, coin(10**12)) + msg(4, GOV)
    )
    yield any_msg(transfer + b"Transfer", sent + msg(5, b"to") + num(7, 2**62))
    yield any_msg(
        transfer + b"Transfer",
        sent.replace(b"channel-0", b"channel-9") + msg(5, b"to") + num(7, 2**62),
    )


def run(version):
    validator = None

    def configure(g, a, b):
        nonlocal validator
        first = g["genutil"]["gen_txs"][0]["body"]["messages"][0]
        validator = first["validator_address"].encode()
        clients(g, a, b)
        for record in g["ibc"]["client_genesis"]["clients_consensus"][0][
            "consensus_states"
        ]:
            record["consensus_state"]["next_validators_hash"] = bytes(32).hex()
        p = g["gov"]["params"]
        p["min_deposit"][0]["amount"] = "10000"
        p.update(
            voting_period="2s",
            expedited_voting_period="1s",
            quorum="0.000001000000000000",
        )
        for coins in (g["bank"]["balances"][-2]["coins"], g["bank"]["supply"]):
            item = next(c for c in coins if c["denom"] == "utia")
            item["amount"] = str(int(item["amount"]) + 10**8)

    def scenario(a, b, keys, tx, legacy):
        items = list(actions(a, b, validator))
        # The first block stakes, the second one submits and votes.
        first = [tx(0, 0, delegate(a, validator, 200000))]
        submitted = [
            tx(0, 1 + i, propose(a, [item]), gas=2000000)
            for i, item in enumerate(items)
        ]
        seq, votes = 1 + len(items), []
        for i in range(1, len(items) + 1):
            vote = any_msg(NEW + b"MsgVote", num(1, i) + msg(2, a) + num(3, 1))
            votes.append(tx(0, seq, vote))
            seq += 1
        probe = [msg(6, msg(2, NEW + b"Query/Proposals"))]
        return [first, submitted, votes] + [[]] * 5, None, lambda h: probe

    return compare(
        "v9-empty" if version == 9 else "empty",
        scenario,
        configure,
        recorded="gov-failures",
        version=version,
    )


if __name__ == "__main__":
    for version in (9, 10, 11):
        run(version)

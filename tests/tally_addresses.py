"""Count votes for validators whose addresses were sent in uppercase.

Go compares the stored texts of the addresses, so such a delegation is not
deducted from its validator. The fixtures come from Go (see go_vectors.py).
"""

import message_fuzz
from fresh_signers import address, key, run
from protocol import msg, num
from signed_rewards import operator
from signed_spend import any_msg, coin

FUNDS = 9_000_000_000


def part(tag, n):
    return msg(tag, str(n).encode())


def create(i, change, amount):
    def build(user, _):
        rates = part(1, 10**17) + part(2, 2 * 10**17) + part(3, 10**16)
        body = msg(1, msg(1, b"name")) + msg(2, rates) + msg(3, b"1")
        consensus = any_msg(b"/cosmos.crypto.ed25519.PubKey", msg(1, bytes([i]) * 32))
        body += msg(5, change(operator(user))) + msg(6, consensus)
        url = b"/cosmos.staking.v1beta1.MsgCreateValidator"
        return any_msg(url, body + msg(7, coin(amount)))

    return build, dict(who=i)


def delegate(who, validator, change, amount):
    target = change(operator(address(key(validator))))

    def build(user, _):
        body = msg(1, user) + msg(2, target) + msg(3, coin(amount))
        return any_msg(b"/cosmos.staking.v1beta1.MsgDelegate", body)

    return build, dict(who=who)


def propose(user, _):
    # The payment is above the balance, so an accepted proposal fails.
    send = msg(1, message_fuzz.GOV) + msg(2, user) + msg(3, coin(10**13))
    body = msg(1, any_msg(b"/cosmos.bank.v1beta1.MsgSend", send)) + msg(2, coin(100))
    body += msg(3, user) + msg(5, b"title") + msg(6, b"summary")
    return any_msg(b"/cosmos.gov.v1.MsgSubmitProposal", body)


def vote(who, proposal, option):
    def build(user, _):
        body = num(1, proposal) + msg(2, user) + num(3, option)
        return any_msg(b"/cosmos.gov.v1.MsgVote", body)

    return build, dict(who=who)


def genesis(g):
    extra = 0
    for balance in g["bank"]["balances"]:
        for c in balance["coins"]:
            if c["denom"] == "utia" and c["amount"] == "1000000":
                c["amount"] = str(FUNDS)
                extra += FUNDS - 1000000
    supply = g["bank"]["supply"][0]
    supply["amount"] = str(int(supply["amount"]) + extra)
    params = g["gov"]["params"]
    params |= dict(voting_period="3s", expedited_voting_period="2s")
    params["min_deposit"] = [dict(denom="utia", amount="10")]


if __name__ == "__main__":
    upper, same = bytes.upper, bytes
    validators = [create(2, upper, 8 * 10**9), create(3, same, 7 * 10**9)]
    validators += [create(4, upper, 3 * 10**9)]
    delegations = [delegate(5, 2, upper, 6 * 10**8), delegate(6, 2, same, 5 * 10**8)]
    delegations += [delegate(7, 4, upper, 4 * 10**8)]
    votes = [(2, 1, 1), (3, 1, 3), (5, 1, 3), (4, 2, 1), (6, 2, 3)]
    votes += [(2, 3, 1), (3, 3, 1), (7, 3, 4)]
    proposals = [(propose, dict(who=8))] * 3
    blocks = [validators, delegations + proposals, [vote(*v) for v in votes]]
    run("tally-addresses", blocks, edit=genesis, empty=4)

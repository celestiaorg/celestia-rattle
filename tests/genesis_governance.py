"""Deliver deposits, votes and cancellations during InitChain."""

from genesis_transfers import coins, run
from protocol import msg, num
from signed_check import bech32
from signed_spend import any_msg, coin
from test_bank import send
from hashlib import sha256


def cases(sender, recipient, create):
    prefix = "/cosmos.gov.v1.Msg"
    owner = sender.decode()
    gov = bech32(sha256(b"gov").digest()[:20])
    minimum = 10_000_000_000

    def submit(n=minimum, authority=gov):
        url = prefix + "SubmitProposal"
        action = {
            "@type": "/cosmos.bank.v1beta1.MsgSend",
            "from_address": authority.decode(),
            "to_address": recipient.decode(),
            "amount": coins(20),
        }
        obj = {
            "@type": url,
            "proposer": owner,
            "title": "Genesis",
            "summary": "payout",
            "messages": [action],
            "initial_deposit": coins(n),
        }
        raw = (
            msg(1, send(authority, recipient, 20))
            + msg(2, coin(n))
            + msg(3, sender)
            + msg(5, b"Genesis")
            + msg(6, b"payout")
        )
        return obj, any_msg(url.encode(), raw)

    def action(name, proposal=1, amount=minimum, legacy=False):
        url = ("/cosmos.gov.v1beta1.Msg" if legacy else prefix) + name
        obj = {"@type": url, "proposal_id": str(proposal)}
        raw = num(1, proposal) + msg(2, sender)
        if name == "Deposit":
            obj.update(depositor=owner, amount=coins(amount))
            raw += msg(3, coin(amount))
        elif name == "Vote":
            obj.update(voter=owner, option="VOTE_OPTION_YES")
            raw += num(3, 1)
        elif name == "VoteWeighted":
            options = []
            for flag, label, weight in [(1, "YES", 75), (3, "NO", 25)]:
                value = str(weight * 10**16) if legacy else f"0.{weight}"
                options.append(dict(option="VOTE_OPTION_" + label, weight=value))
                raw += msg(3, num(1, flag) + msg(2, value.encode()))
            obj.update(voter=owner, options=options)
        else:
            obj.update(proposer=owner)
        return obj, any_msg(url.encode(), raw)

    vote = action("Vote")
    cancel = action("CancelProposal")
    deposit = action("Deposit")
    partial = submit(minimum // 2)
    return [
        ("submit", [[create, submit()]], True),
        ("vote", [[submit(), vote], [create]], True),
        ("weighted", [[create, submit(), action("VoteWeighted")]], True),
        ("change", [[create, submit(), vote], [action("VoteWeighted")]], True),
        (
            "legacy",
            [
                [create, partial],
                [action("Deposit", legacy=True), action("Vote", legacy=True)],
            ],
            True,
        ),
        (
            "legacy weighted",
            [[create, submit(), action("VoteWeighted", legacy=True)]],
            True,
        ),
        ("partial", [[partial, create]], True),
        ("activate", [[partial], [deposit], [vote, create]], True),
        ("cancel", [[create], [submit(), cancel]], True),
        ("cancel partial", [[partial, cancel, create]], True),
        ("second", [[create, submit(), submit(), action("Vote", 2)]], True),
        ("wrong authority", [[submit(authority=sender)]], False),
        ("no funds", [[submit(10**18)]], False),
        ("missing proposal", [[vote]], False),
        ("missing deposit", [[deposit]], False),
        ("missing cancel", [[cancel]], False),
        ("inactive", [[partial, vote]], False),
    ]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net, cases)

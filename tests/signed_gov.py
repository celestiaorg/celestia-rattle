"""Compare proposal metadata parsing and initial deposit decisions with celestia-rs."""

import hashlib
import json

from protocol import msg, num
from signed_check import bech32
from signed_scenario import compare
from test_bank import send


def configure(g, a, b):
    g["gov"]["params"]["min_deposit"][0]["amount"] = "100000"


def scenario(a, b, keys, tx, legacy):
    title = 'A "title"'
    summary = "Line one\n🌕"

    def submit(
        metadata, amount=1000, denom=b"utia", heading=title, description=summary
    ):
        body = (
            msg(3, a)
            + msg(4, metadata)
            + msg(5, heading.encode())
            + msg(6, description.encode())
        )
        if amount is not None:
            body = msg(2, msg(1, denom) + msg(2, str(amount).encode())) + body
        body = msg(1, send(bech32(hashlib.sha256(b"gov").digest()[:20]), a, 1)) + body
        return msg(1, b"/cosmos.gov.v1.MsgSubmitProposal") + msg(2, body)

    good = json.dumps(
        {"title": title, "summary": summary, "authors": ["A", None]}
    ).encode()
    proposals = [
        submit(good),
        submit(good, heading="other"),
        submit(good, description="other"),
        submit(b"{}"),
        submit(b"null"),
        submit(b""),
        submit(b"ipfs://example"),
        submit(b'{"title": "different","authors":[3]}'),
        submit(b'{"title":0}'),
        submit(b" " + good + b" ", description="wrong"),
        submit(good.replace(b"title", b"ti\\u0074le", 1), heading="wrong"),
        submit(good, None),
        submit(good, 10),
        submit(good, 1000, b"atom"),
        submit(good, heading=""),
        submit(good, description=""),
    ]
    cases = [[tx(0, i, p)] for i, p in enumerate(proposals)]
    query = msg(6, msg(2, b"/cosmos.gov.v1.Query/Proposals"))
    return (
        cases,
        [0, 5, 5, 5, 5, 0, 0, 0, 0, 5, 5, 16, 16, 23, 18, 18],
        lambda h: [query],
    )


def proposal(a, n):
    content = send(bech32(hashlib.sha256(b"gov").digest()[:20]), a, 1)
    coin = msg(2, msg(1, b"utia") + msg(2, str(n).encode())) if n else b""
    body = msg(1, content) + coin + msg(3, a) + msg(5, b"title") + msg(6, b"summary")
    return msg(1, b"/cosmos.gov.v1.MsgSubmitProposal") + msg(2, body)


def minimums(a, b, keys, tx, legacy):
    cases = [[tx(0, i, proposal(a, n))] for i, n in enumerate((0, 99, 100, 101))]
    return cases, [16, 16, 0, 0], lambda h: []


def initial(g, a, b):
    configure(g, a, b)
    g["gov"]["params"]["min_initial_deposit_ratio"] = "0.001000000000000000"
    g["gov"]["params"]["min_deposit_ratio"] = "0.000000000000000000"


def free(g, a, b):
    configure(g, a, b)
    g["gov"]["params"]["min_deposit_ratio"] = "0.000000000000000000"


def empty(a, b, keys, tx, legacy):
    return [[tx(0, 0, proposal(a, 0))]], [0], lambda h: []


def cancel_scenario(a, b, keys, tx, legacy):
    def cancel(who, id):
        return msg(1, b"/cosmos.gov.v1.MsgCancelProposal") + msg(
            2, num(1, id) + msg(2, who)
        )

    def deposit(id):
        coin = msg(1, b"utia") + msg(2, b"3003")
        return msg(1, b"/cosmos.gov.v1.MsgDeposit") + msg(
            2, num(1, id) + msg(2, b) + msg(3, coin)
        )

    cases = [
        [tx(0, 0, proposal(a, 1001))],
        [tx(1, 0, deposit(1))],
        [tx(1, 1, cancel(b, 1))],
        [tx(0, 1, cancel(a, 1))],
        [tx(0, 2, proposal(a, 100000))],
        [tx(0, 3, cancel(a, 2))],
    ]
    queries = [
        msg(6, msg(2, url))
        for url in (
            b"/cosmos.gov.v1.Query/Proposals",
            b"/cosmos.distribution.v1beta1.Query/CommunityPool",
        )
    ]
    return cases, [0, 0, 18, 0, 0, 0], lambda h: queries


def destination(dest):
    def setup(g, a, b):
        configure(g, a, b)
        if dest:
            account = (
                b
                if dest == "account"
                else bech32(hashlib.sha256(dest.encode()).digest()[:20])
            )
            g["gov"]["params"]["proposal_cancel_dest"] = account.decode()

    return setup


def ballots(a, b, keys, tx, legacy):
    def beta(name, raw, id=1):
        return msg(1, b"/cosmos.gov.v1beta1.Msg" + name) + msg(
            2, num(1, id) + msg(2, b) + raw
        )

    def deposit(n, id=1):
        return beta(
            b"Deposit",
            msg(3, msg(1, b"utia") + msg(2, str(n).encode())) if n else b"",
            id,
        )

    def vote(n):
        return beta(b"Vote", num(3, n))

    def weighted(*items):
        return beta(
            b"VoteWeighted",
            b"".join(msg(3, num(1, x) + msg(2, str(w).encode())) for x, w in items),
        )

    half = 5 * 10**17
    entries = [
        vote(1),
        deposit(99000),
        vote(1),
        vote(0),
        vote(7),
        weighted((1, half), (3, half)),
        weighted((1, half), (1, half)),
        weighted(),
        weighted((1, 0)),
        weighted((1, half)),
        weighted((2, 2 * half)),
        weighted((3, 3 * half)),
        deposit(0),
        deposit(1000, 99),
    ]
    cases = [[tx(0, 0, proposal(a, 1000))]] + [
        [tx(1, i, m)] for i, m in enumerate(entries)
    ]

    def queries(h):
        for name in (b"Votes", b"Deposits"):
            yield msg(6, msg(1, num(1, 1)) + msg(2, b"/cosmos.gov.v1.Query/" + name))

    return cases, [0, 3, 0, 0, 7, 7, 0, 7, 18, 7, 7, 0, 7, 10, 1], queries


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        compare(net, ballots, configure)
        compare(net, scenario, configure)
        compare(net, minimums, initial)
        compare(net, empty, free)
        for dest in ("", "account", "unfunded", "distribution"):
            compare(net, cancel_scenario, destination(dest))

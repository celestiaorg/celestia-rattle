"""Compare historical v1 governance records and filtered pages."""
from test_params import compare
from protocol import fields, msg, num, oracle
from signed_replay import ROOT, values


def voter(net):
    for req, _, _ in oracle((ROOT / net / "abci.rec").read_bytes(), True):
        k, body = next(fields(req))
        if k == 20 and dict(fields(body))[5] == 9:
            tx = dict(fields(values(body, 1)[0]))
            vote = dict(fields(values(tx[1], 1)[0]))
            assert vote[1] == b"/cosmos.gov.v1.MsgVote"
            return dict(fields(vote[2]))[2]
    raise AssertionError("missing vote")


if __name__ == "__main__":
    prefix = b"/cosmos.gov.v1.Query/"
    for net in ("gov", "v9-gov"):
        signer = voter(net)
        routes = [(prefix + b"Params", msg(1, kind)) for kind in [b"", b"voting", b"deposit", b"tallying"]]
        routes += [(prefix + name, data) for name, data in [
            (b"Constitution", b""),
            (b"Proposal", num(1, 1)),
            (b"Vote", num(1, 1) + msg(2, signer)),
            (b"Votes", num(1, 1)),
            (b"Deposits", num(1, 1)),
            (b"Proposals", msg(2, signer)),
            (b"Proposals", num(1, 2) + msg(4, num(3, 1) + num(4, 1))),
        ]]
        compare(routes, net, (9, 10))
        print(net, "matched", 2 * len(routes), "governance queries")

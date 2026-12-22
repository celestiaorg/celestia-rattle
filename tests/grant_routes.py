"""Check every known protobuf type as a generic authorization target."""

from pathlib import Path
from protocol import fields, msg
from signed_scenario import compare
from signed_spend import any_msg
from simulate_devnets import queries

types = [
    b"/" + line.split(b'"')[1]
    for line in (Path(__file__).resolve().parents[1] / "src/registry.rt")
    .read_bytes()
    .splitlines()
    if line.startswith(b'("')
]


def scenario(a, b, keys, tx, legacy):
    def grant(url):
        auth = any_msg(b"/cosmos.authz.v1beta1.GenericAuthorization", msg(1, url))
        return any_msg(
            b"/cosmos.authz.v1beta1.MsgGrant",
            msg(1, a) + msg(2, b) + msg(3, msg(1, auth)),
        )

    def probe(h):
        return (
            [q for url in types for q in queries(tx(0, 0, grant(url)))]
            if h == 1
            else []
        )

    return [[], []], [], probe


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        records = compare(net, scenario)
        answers = [
            dict(fields(next(fields(r))[1]))
            for q, r, _ in records
            if next(fields(q))[0] == 6
        ]
        assert len(answers) == len(types) * 2
        print(
            net,
            len(types),
            "grant targets",
            sum(not x.get(1) for x in answers[::2]),
            "accepted",
        )

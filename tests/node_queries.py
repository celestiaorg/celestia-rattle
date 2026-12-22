"""Compare node services through FinalizeBlock, Commit and historical reads."""

from commit_vectors import check_output, exe
from protocol import fields, frame, frames, msg, num, oracle
from signed_redelegation import history

NODE = b"/cosmos.base.node.v1beta1.Service/"


def probe(name, height=0, prove=False):
    return msg(6, msg(2, NODE + name) + num(3, height) + num(4, int(prove)))


def run(net):
    requests = []
    replay = []
    historical = []
    height = 0
    for raw in history(net):
        kind = next(fields(raw))[0]
        requests.append(raw)
        replay.append(raw)
        if kind == 11:
            height += 1
        for method in [b"Config", b"Status"]:
            for n, (h, proof) in enumerate(
                [
                    (0, False),
                    (height, False),
                    (height + 1, False),
                    (1, False),
                    (0, True),
                    (2**64 - 1, False),
                ]
            ):
                if kind == 11 and n == 1:
                    historical.append((len(requests), probe(method, h)))
                requests.append(probe(method, h, proof))
    data = b"".join(map(frame, requests))
    expected = oracle(data)
    replies = frames(check_output([exe, "abci-signed-latest"], input=data))
    for i, ((q, a, _), got) in enumerate(zip(expected, replies, strict=True)):
        assert a == got, (i, q[:90], a[:180], got[:180])
    retained = frames(
        check_output(
            [exe, "abci-signed"],
            input=b"".join(map(frame, replay + [q for _, q in historical])),
        )
    )
    for (i, q), got in zip(historical, list(retained)[len(replay) :], strict=True):
        assert expected[i][1] == got, (q, expected[i][1], got)
    print(net, len(requests) - len(replay), len(historical))


def restore(net):
    from sync_scenario import seed, reference, serve

    records = history(net)
    chain = dict(fields(next(fields(records[0]))[1]))[2]
    probes = [probe(b"Config"), probe(b"Status")]
    raw = (
        seed(chain, records[:3], {}, 9 if net.startswith("v9") else 10)
        + probes
        + records[3:5]
        + probes
    )
    assert reference(chain, raw) == serve(chain, raw)


if __name__ == "__main__":
    for net in ["empty", "v9-empty", "staking-lifecycle", "v9-upgrade"]:
        run(net)
    for net in ("empty", "v9-empty"):
        restore(net)

"""Check routing and height errors across every registered SDK query path."""

from subprocess import check_output

from protocol import fields, frame, msg, num, oracle
from signed_check import execute
from signed_redelegation import history
from store_queries import cases


def run(net):
    paths = check_output(["target/oracle", "--query-paths"]).splitlines()
    assert len(paths) == 175
    initial = list(cases(net))[2:183]
    assert all(next(fields(q))[0] == 6 for q in initial)

    def probes():
        for height, prove in (
            (0, False),
            (1, True),
            (2, False),
            (11, True),
            (2**64 - 1, True),
        ):
            for path in paths:
                yield msg(6, msg(2, path) + num(3, height) + num(4, int(prove)))

    requests = initial + list(probes())
    for req in history(net)[:5]:
        requests.append(req)
        requests.extend(probes())
    expected = oracle(b"".join(map(frame, requests)))
    got = execute(requests, latest_proofs=True)
    failures = []
    for (q, reply, _), result in zip(expected, got, strict=True):
        want = next(fields(reply))
        if want != result:
            failures.append((q[:67], want[1][:90], result[1][:90]))
    assert not failures, (len(failures), failures[:4])
    print(net, len(got), "query routing and lifecycle replies matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

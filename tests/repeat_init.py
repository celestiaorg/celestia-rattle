"""Compare rejected InitChain writes before and after the first commit."""

from pathlib import Path
from tempfile import TemporaryDirectory

from init_chain import variant
from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def check(net, case, committed, finalized=False):
    init, first, commit, second = history(net)[:4]
    if case == "switch":
        again = history("empty" if net != "empty" else "v9-empty")[0]
    else:
        again = variant(init, case)
    info = msg(3)
    params = msg(6, msg(2, b"/cosmos.consensus.v1.Query/Params"))
    before = [init, first, commit] if committed else [init]
    block = second if committed else first
    if finalized:
        before.append(block)
    requests = before + [again, info]
    if not finalized:
        requests.append(block)
    requests.extend([commit, info, params])
    expected = [next(fields(r)) for _, r, _ in oracle(b"".join(map(frame, requests)))]
    assert expected[len(before)][0] == 1
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "journal"
        actual = execute(requests, path)
        for i, (a, b) in enumerate(zip(expected, actual, strict=True)):
            assert a == b, (
                net,
                case,
                committed,
                finalized,
                i,
                str(a)[:150],
                str(b)[:150],
            )
        assert execute([info, params], path) == expected[-2:]
        assert execute([again, info], path)[1] == expected[-2]
        assert execute([info, params], path) == expected[-2:]
    print(net, case, committed, finalized)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for case in (
            "no-app",
            "no-version",
            "extensions",
            "no-time",
            2,
            "no-params",
            "switch",
        ):
            for committed in (False, True):
                for finalized in (False, True):
                    check(net, case, committed, finalized)

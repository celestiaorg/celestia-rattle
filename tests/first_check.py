"""CheckTx reads the root store during the first block, including v9 startup."""

from before_init import requests
from protocol import fields, frame, oracle
from signed_check import execute
from signed_redelegation import history


def run(net):
    init, finalize, commit = history(net)[:3]
    checks = [q for q in requests() if next(fields(q))[0] == 8]
    qs = [init, *checks, finalize, *checks, commit, *checks]
    responses = oracle(b"".join(map(frame, qs)))
    got = execute(qs)
    for i, ((q, r, _), g) in enumerate(zip(responses, got, strict=True)):
        assert next(fields(r)) == g, (net, i, q[:20], r[:150], g[1][:150])
    print(net, len(qs), "first-block replies matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

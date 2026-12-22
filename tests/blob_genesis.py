"""Blob keeper initialization and square bounds, including absent defaults."""

import json

from protocol import fields, frame, msg, oracle
from signed_check import execute
from signed_redelegation import history


def run(net):
    init = next(fields(history(net)[0]))[1]
    data = dict(fields(init))[5]
    g = json.loads(data)
    for gas, size in [
        (0, 1),
        (0, 0),
        (8, 0),
        (8, 3),
        (8, 1024),
        (8, 1025),
        (1, 1),
        (2**32 - 1, 512),
        (None, None),
        (8, None),
        (None, 256),
    ]:
        params = {}
        if gas is not None:
            params["gas_per_blob_byte"] = gas
        if size is not None:
            params["gov_max_square_size"] = str(size)
        g["blob"] = {"params": params}
        req = msg(5, init.replace(msg(5, data), msg(5, json.dumps(g).encode())))
        expected = next(fields(oracle(frame(req))[0][1]))
        got = execute([req])[0]
        assert got == expected, (gas, size, str(expected)[:150], str(got)[:150])
    print(net, "11 blob genesis responses matched")


if __name__ == "__main__":
    for name in ("empty", "v9-empty"):
        run(name)

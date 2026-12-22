"""Compare SDK query routing and committed IAVL data before and after Commit."""

from protocol import frame, frames, msg, num, oracle
from commit_vectors import exe, check_output
from signed_redelegation import history


def cases(net):
    records = history(net)[:7]
    for i, raw in enumerate(records):
        yield raw
        if i == 0:
            continue
        for path in [
            "",
            "/",
            "/app",
            "/app/version",
            "app/version",
            "/app/missing",
            "/custom",
            "/custom/",
            "/custom/other",
            "/p2p",
            "p2p/filter/addr/a",
            "/p2p/filter/id/00",
            "p2p/other/id/x",
            "/cosmos.tx.v1beta1.Service/BroadcastTx",
            "/unknown/path",
            "store",
            "/store/bank",
            "/store/none/key",
            "/store/transient_params/key",
            "/store/memory:capability/key",
            "/store/acc/missing",
        ]:
            yield msg(6, msg(1, b"k") + msg(2, path.encode()))
        for store, prefix in [
            (b"bank", b"\x02"),
            (b"acc", b"\x01"),
            (b"staking", b"\x50"),
            (b"ibc", b"clients/"),
            (b"ibc", b"clientParams"),
            (b"feegrant", b"\xff"),
            (b"mint", b"Minter"),
            (b"bank", b""),
        ]:
            for height in [0, 1, 2, 11, 2**64 - 1]:
                for method in [b"key", b"subspace"]:
                    for prove in [0, 1]:
                        yield msg(
                            6,
                            msg(1, prefix)
                            + msg(2, b"/store/" + store + b"/" + method)
                            + num(3, height)
                            + num(4, prove),
                        )


def run(net):
    data = b"".join(map(frame, cases(net)))
    rows = oracle(data)
    actual = frames(check_output([exe, "abci-signed-latest"], input=data))
    failures = []
    for i, ((q, r, _), a) in enumerate(zip(rows, actual, strict=True)):
        if r != a:
            failures.append((i, q[:85], r[:105], a[:105]))
    print(net, len(rows) - 7, len(failures))
    assert not failures, failures[:3]


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

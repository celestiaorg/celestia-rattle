"""Local operator settings in CheckTx, node queries, FinalizeBlock and Commit."""

from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory

from node_queries import probe
from protocol import fields, frame, frames, msg
from signed_check import TARGET, execute, sign, send
from signed_scenario import compare
from signed_redelegation import history


def reference(items, *args):
    raw = b"".join(map(frame, items))
    results = iter(frames(check_output([TARGET / "oracle", *args], input=raw)))
    return [next(fields(r)) for _, r, _ in zip(results, results, results)]


def check(items, *args):
    expected = reference(items, *args)
    actual = execute(items, *args)
    for i, (x, y) in enumerate(zip(expected, actual, strict=True)):
        assert x == y, (args, i, str(x)[:210], str(y)[:210])
    return expected


def run(net):
    init, first, commit, second, _, third, _, fourth, _ = history(net)[:9]
    t = dict(fields(dict(fields(next(fields(third))[1]))[6]))[1]
    info = msg(3)
    items = [init, first, commit, second, commit, third, commit, fourth, commit, info]
    for h, time in [(3, 0), (0, t), (4, t), (2, t + 100), (0, 0)]:
        out = check(
            items, f"--halt-height={h}", f"--halt-time={time}", "--min-retain-blocks=1"
        )
        if h or time:
            assert out[-2][0] == 1
        else:
            assert dict(fields(out[-2][1]))[3] == 3
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "app"
        execute(items[:5], path)
        assert (
            execute([info], path, "--halt-height=1") == execute(items[:5] + [info])[-1:]
        )

    def funded(a, b, keys, tx, legacy):
        nonlocal signer
        signer = (a, b, keys[0])
        return [[]], [], lambda h: []

    signer = None
    init = compare(net, funded)[0][0]
    chain = dict(fields(next(fields(init))[1]))[2]
    a, b, key = signer
    tx = sign(
        key, a, seq=0, account=2, chain=chain, messages=[send(a, b, 3)], fee_amount=1000
    )
    deliver = msg(20, msg(1, tx) + next(fields(second))[1])
    items = [
        init,
        first,
        commit,
        probe(b"Config"),
        msg(8, msg(1, tx)),
        deliver,
        commit,
        info,
    ]
    for price in ["0", "0.001", "0.005", "0.005000000000000001", "1.5"]:
        results = check(items, "--minimum-gas-price=" + price)
        assert results[5][0] == 21
    print(net, "node settings matched")


def upgrade():
    items = history("upgrade")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        expected = reference(items, "--home=" + str(root / "rust"))
        actual = execute(items, "--home=" + str(root / "rattle"))
        assert expected == actual
        assert actual[-1][0] == 1 and b'UPGRADE "v11"' in actual[-1][1]
        plan = Path("data/upgrade-info.json")
        assert (root / "rust" / plan).read_bytes() == (
            root / "rattle" / plan
        ).read_bytes()
        blocked = root / "file"
        blocked.write_text("unchanged")
        check(items, "--home=" + str(blocked))
        assert blocked.read_text() == "unchanged"
        print("Upgrade plan and filesystem failure matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

    upgrade()

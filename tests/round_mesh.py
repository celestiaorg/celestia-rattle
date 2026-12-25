"""Direct multi-validator block exchange, rotation and catch-up."""

from pathlib import Path
from contextlib import ExitStack
from subprocess import check_output
from follow_peer import node
from mesh_roster import roster
from protocol import fields, frames
from commit_vectors import exe
from live_votes import verify_history
from tempfile import TemporaryDirectory
from round_net import check
from round_membership import run as membership
from round_recovery import run as recover
from round_power import run


def catch_up(path, enable, line=False):
    nodes, init, committee, active = run(path, 7, True, enable, mesh=True)
    chain = dict(fields(next(fields(init))[1]))[2]
    home = path / "observer"
    check_output([exe, "validator-init", home, chain])
    before = (home / "state").read_bytes()
    # Keep one up-to-date validator. The opposite, nonvoting observer
    # reaches it only through two new signers starting from genesis.
    left, right = [nodes[k] for k in nodes if k not in active]
    members = [nodes[active[0]], left, (home, path / "read-only-log"), right]
    if line:
        members[2], members[3] = members[3], members[2]
    options = roster(path / "neighbors", members, ring=not line, line=line)
    with ExitStack() as stack:
        peers = []
        for signer, log in members:
            proc, _ = stack.enter_context(
                node(
                    log,
                    init,
                    f"--validator={signer}",
                    *options[signer],
                    "--block-ms=150",
                    "--stop-height=8",
                )
            )
            peers.append(proc)
        codes = [p.wait(timeout=20) for p in peers]
        assert codes == [0] * 4, [(c, p.stderr.read()) for c, p in zip(codes, peers)]
    logs = [log.read_bytes() for _, log in members]
    assert logs.count(logs[0]) == 4
    assert (home / "state").read_bytes() == before
    rows = list(frames(logs[0]))[1:]
    assert len(rows) == 8
    verify_history(init, rows, [committee] * 8, enable)
    print(
        "Line" if line else "Ring",
        "sync and eight commits matched Rust, extensions",
        enable,
    )


if __name__ == "__main__":
    for enable in (0, 2):
        with TemporaryDirectory() as tmp:
            catch_up(Path(tmp), enable, line=True)
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable, mesh=True, line=True)
        for adding in (True, False):
            with TemporaryDirectory() as tmp:
                membership(Path(tmp), enable, adding, mesh=True)
        for transition in ("valid-peer", "lock-minority", "lock-majority", "gap"):
            with TemporaryDirectory() as tmp:
                recover(
                    Path(tmp),
                    False,
                    True,
                    int(bool(enable)),
                    transition=transition,
                    ring=True,
                )
        with TemporaryDirectory() as tmp:
            catch_up(Path(tmp), enable)
        for missing in (True, False):
            with TemporaryDirectory() as tmp:
                check(Path(tmp), enable, missing, mesh=True, ring=True)
        for missing in (False, True):
            with TemporaryDirectory() as tmp:
                check(Path(tmp), enable, missing, mesh=True)

        for power, include_large in [(7, True), (6, True), (7, False)]:
            with TemporaryDirectory() as tmp:
                run(Path(tmp), power, include_large, enable, mesh=True)

"""Replay supported signed and empty blocks without any reference mutations."""
import os
from pathlib import Path
import subprocess
import sys
from protocol import fields, frame, frames, oracle, HERE

ROOT = Path(os.getenv("CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures/devnet"
METERED = {
    b"/cosmos.bank.v1beta1.MsgSend",
    b"/cosmos.bank.v1beta1.MsgMultiSend",
    b"/celestia.blob.v1.MsgPayForBlobs",
    b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
    b"/celestia.fibre.v1.MsgDepositToEscrow",
    b"/celestia.fibre.v1.MsgRequestWithdrawal",
    b"/cosmos.slashing.v1beta1.MsgUnjail",
    b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress",
    b"/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission",
}
PARTIAL = {
    b"/cosmos.staking.v1beta1.MsgDelegate",
    b"/cosmos.staking.v1beta1.MsgUndelegate",
    b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",
}
STORES = {b"acc", b"bank", b"distribution", b"staking", b"slashing", b"mint", b"fibre", b"valaddr"}


def values(raw, tag):
    return [v for k, v in fields(raw) if k == tag]


def eligible(body):
    """Return one gas-check flag per transaction, or None for reference blocks."""
    if dict(fields(body))[5] <= 1 or values(body, 3):
        return None
    flags = []
    try:
        for raw in values(body, 1):
            tx = dict(fields(raw))
            urls = {dict(fields(m))[1] for m in values(tx[1], 1)}
            if not urls or not urls <= METERED | PARTIAL:
                return None
            signers = values(tx[2], 1)
            if len(signers) != 1 or dict(fields(signers[0])).get(2) != b"\x0a\x02\x08\x01":
                return None
            fee = dict(fields(tx[2]))[2]
            if dict(fields(fee)).get(4) or any(dict(fields(c))[1] != b"utia" for c in values(fee, 1)):
                return None
            flags.append(urls <= METERED)
    except (ValueError, KeyError, StopIteration, RuntimeError):
        return None
    return flags


def unrelated_writes(delta):
    it = frames(delta)
    return any(writes and store not in STORES for store, writes in zip(it, it))


def without_gas(result):
    return [(k, v) for k, v in fields(result) if k != 6]


def run(net):
    path = ROOT / net / "abci.rec"
    requests = []
    expected = []
    for req, answer, delta in oracle(path.read_bytes(), True):
        k, body = next(fields(req))
        if k == 5:
            requests.append((req, b""))
        elif k == 20:
            pending = (req, answer, eligible(body))
        elif k == 11:
            raw, response, flags = pending
            if unrelated_writes(delta):
                flags = None
            expected.append((len(requests), response, flags))
            requests.extend([(raw, b"\0" if flags is not None else delta), (req, b"")])
    stream = b"".join(frame(req) + frame(d) for req, d in requests)
    cmd = [HERE.parent / "target/celestia-signed", "abci-signed-replay"]
    results = list(frames(subprocess.check_output(cmd, input=stream)))
    assert len(results) == len(requests)
    empty = blocks = transactions = metered = 0
    for h, (index, answer, flags) in enumerate(expected, 1):
        k, actual = next(fields(results[index]))
        assert k == 21, (net, h, actual[:100])
        want = dict(fields(answer))[21]
        if flags is not None:
            empty += int(not flags)
            blocks += int(bool(flags))
            ours, theirs = values(actual, 2), values(want, 2)
            assert len(ours) == len(theirs) == len(flags), (net, h)
            for i, (a, b, exact) in enumerate(zip(ours, theirs, flags)):
                transactions += 1
                metered += int(exact)
                if exact:
                    assert a == b, (net, h, i, values(a, 6), values(b, 6))
                else:
                    assert without_gas(a) == without_gas(b), (net, h, i, values(a, 3), values(b, 3))
        for tag in (3, 4, 5, 6):
            assert values(actual, tag) == values(want, tag), (net, h, flags, tag)
    print(net, len(expected), "commits,", transactions, "signed transactions in", blocks, "blocks and", empty, "empty")
    return transactions, blocks, empty, metered, len(expected)


if __name__ == "__main__":
    networks = sys.argv[1:] or ["blob", "v9-blob", "vesting", "v9-exec", "authz-feegrant"]
    all_nets = networks == ["--all"]
    if all_nets:
        networks = sorted(path.parent.name for path in ROOT.glob("*/abci.rec"))
        assert len(networks) >= 32
    counts = tuple(map(sum, zip(*(run(n) for n in networks))))
    print("Transactions, signed blocks, empty blocks, byte-exact results, commits:", counts)
    if all_nets:
        assert all(n >= minimum for n, minimum in zip(counts, (168, 135, 1410, 121, 2295))), counts

"""Replay supported signed and empty blocks without any reference mutations."""
import os
from pathlib import Path
from struct import unpack_from
import subprocess
import sys
from protocol import fields, frame, frames, oracle, read_bytes, HERE

ROOT = Path(os.getenv("CELESTIA_RS", "../celestia-rs")) / "conformance/fixtures/devnet"

HALT = b'UPGRADE "v11" NEEDED at height: 100: '


def before_halt(raw):
    """Drop the requests that the v10 binary refused at the upgrade height."""
    records, at, commit = [], 0, 0
    while at < len(raw):
        conn, direction, size = unpack_from("<IBI", raw, at)
        records.append((conn, direction, raw[at:at + 9 + size]))
        at += 9 + size
        # A Commit response is field 12 of the ABCI Response envelope.
        if direction == 1 and records[-1][2][9:10] == b"\x62":
            commit = len(records)
    assert any(HALT in data for _, _, data in records[commit:])
    kept = records[:commit]
    # Another connection can have a request in flight at the last commit.
    for conn in {c for c, _, _ in kept}:
        while sum(1 - 2 * d for c, d, _ in kept if c == conn) > 0:
            last = max(i for i, (c, d, _) in enumerate(kept) if (c, d) == (conn, 0))
            del kept[last]
    return b"".join(data for _, _, data in kept)


def recorded(net):
    """Read a devnet. This node continues where the v10 binary halted for v11."""
    raw = (ROOT / net / "abci.rec").read_bytes()
    return before_halt(raw) if net == "upgrade" else raw


# These handlers only support ante rejections. Any successful execution
# must fail the differential test until a keeper has been ported.
ANTE_ONLY = {
    b"/ibc.core.client.v1.MsgIBCSoftwareUpgrade",
}
SUPPORTED = ANTE_ONLY | {
    b"/ibc.core.channel.v1.MsgChannelUpgradeTimeout",
    b"/ibc.core.channel.v1.MsgChannelUpgradeCancel",
    b"/ibc.core.channel.v1.MsgChannelUpgradeOpen",
    b"/ibc.core.channel.v1.MsgChannelUpgradeConfirm",
    b"/ibc.core.channel.v1.MsgChannelUpgradeTry",
    b"/ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe",
    b"/ibc.core.channel.v1.MsgTimeoutOnClose",
    b"/ibc.core.channel.v1.MsgChannelCloseConfirm",
    b"/ibc.core.channel.v1.MsgChannelCloseInit",
    b"/ibc.core.channel.v1.MsgChannelOpenConfirm",
    b"/ibc.core.channel.v1.MsgChannelOpenTry",
    b"/ibc.core.connection.v1.MsgConnectionOpenConfirm",
    b"/ibc.core.connection.v1.MsgConnectionOpenTry",
    b"/ibc.core.channel.v1.MsgRecvPacket",
    b"/ibc.core.channel.v1.MsgAcknowledgement",
    b"/ibc.core.channel.v1.MsgTimeout",
    b"/ibc.applications.transfer.v1.MsgTransfer",
    b"/ibc.core.channel.v1.MsgChannelOpenInit",
    b"/ibc.core.channel.v1.MsgChannelOpenAck",
    b"/ibc.core.client.v1.MsgUpdateClient",
    b"/ibc.core.connection.v1.MsgConnectionOpenInit",
    b"/ibc.core.connection.v1.MsgConnectionOpenAck",
    b"/ibc.core.client.v1.MsgCreateClient",
    b"/celestia.zkism.v1.MsgCreateInterchainSecurityModule",
    b"/celestia.zkism.v1.MsgUpdateInterchainSecurityModule",
    b"/celestia.zkism.v1.MsgSubmitMessages",
    b"/celestia.forwarding.v1.MsgForward",
    b"/hyperlane.warp.v1.MsgRemoteTransfer",
    b"/hyperlane.core.v1.MsgProcessMessage",
    b"/hyperlane.core.post_dispatch.v1.MsgClaim",
    b"/hyperlane.core.interchain_security.v1.MsgCreateNoopIsm",
    b"/hyperlane.core.post_dispatch.v1.MsgCreateNoopHook",
    b"/hyperlane.core.post_dispatch.v1.MsgCreateMerkleTreeHook",
    b"/hyperlane.core.post_dispatch.v1.MsgCreateIgp",
    b"/hyperlane.core.post_dispatch.v1.MsgSetDestinationGasConfig",
    b"/hyperlane.core.v1.MsgCreateMailbox",
    b"/hyperlane.core.v1.MsgSetMailbox",
    b"/hyperlane.warp.v1.MsgCreateCollateralToken",
    b"/hyperlane.warp.v1.MsgEnrollRemoteRouter",

    b"/cosmos.feegrant.v1beta1.MsgGrantAllowance",
    b"/cosmos.feegrant.v1beta1.MsgRevokeAllowance",
    b"/cosmos.feegrant.v1beta1.MsgPruneAllowances",
    b"/cosmos.authz.v1beta1.MsgPruneExpiredGrants",
    b"/cosmos.authz.v1beta1.MsgExec",
    b"/cosmos.authz.v1beta1.MsgGrant",
    b"/cosmos.authz.v1beta1.MsgRevoke",
    b"/cosmos.gov.v1beta1.MsgSubmitProposal",
    b"/cosmos.gov.v1.MsgCancelProposal",
    b"/cosmos.gov.v1.MsgSubmitProposal",
    b"/celestia.signal.v1.MsgSignalVersion",
    b"/celestia.signal.v1.MsgTryUpgrade",
    b"/cosmos.gov.v1.MsgDeposit",
    b"/cosmos.staking.v1beta1.MsgBeginRedelegate",
    b"/cosmos.staking.v1beta1.MsgCancelUnbondingDelegation",
    b"/cosmos.staking.v1beta1.MsgCreateValidator",
    b"/cosmos.staking.v1beta1.MsgEditValidator",
    b"/cosmos.distribution.v1beta1.MsgFundCommunityPool",
    b"/cosmos.vesting.v1beta1.MsgCreateVestingAccount",
    b"/cosmos.vesting.v1beta1.MsgCreatePeriodicVestingAccount",
    b"/cosmos.vesting.v1beta1.MsgCreatePermanentLockedAccount",
    b"/cosmos.gov.v1.MsgVote",
    b"/cosmos.gov.v1.MsgVoteWeighted",
    b"/cosmos.bank.v1beta1.MsgSend",
    b"/cosmos.bank.v1beta1.MsgMultiSend",
    b"/celestia.blob.v1.MsgPayForBlobs",
    b"/celestia.valaddr.v1.MsgSetFibreProviderInfo",
    b"/celestia.fibre.v1.MsgPayForFibre",
    b"/celestia.fibre.v1.MsgPaymentPromiseTimeout",
    b"/celestia.fibre.v1.MsgDepositToEscrow",
    b"/celestia.fibre.v1.MsgRequestWithdrawal",
    b"/cosmos.slashing.v1beta1.MsgUnjail",
    b"/cosmos.staking.v1beta1.MsgDelegate",
    b"/cosmos.staking.v1beta1.MsgUndelegate",
    b"/cosmos.distribution.v1beta1.MsgSetWithdrawAddress",
    b"/cosmos.distribution.v1beta1.MsgWithdrawValidatorCommission",
    b"/cosmos.distribution.v1beta1.MsgWithdrawDelegatorReward",

}
STORES = {b"packetfowardmiddleware", b"transfer", b"capability", b"ibc",b"zkism",b"hyperlane", b"warp", b"signal", b"feegrant", b"authz", b"evidence", b"acc", b"bank", b"distribution", b"staking", b"slashing", b"mint", b"fibre", b"valaddr"}


def values(raw, tag):
    return [v for k, v in fields(raw) if k == tag]


def eligible(body):
    """Return the number of supported transactions, or None for reference blocks."""
    if dict(fields(body))[5] <= 1:
        return None
    count = 0
    try:
        for raw in values(body, 1):
            tx = dict(fields(raw))
            urls = {dict(fields(m))[1] for m in values(tx[1], 1)}
            if not urls or not urls <= SUPPORTED:
                return None
            signers = values(tx[2], 1)
            if len(signers) != 1 or dict(fields(signers[0])).get(2) not in (b"\x0a\x02\x08\x01", b"\x0a\x02\x08\x7f"):
                return None
            count += 1
    except (ValueError, KeyError, StopIteration, RuntimeError):
        return None
    return count


def unrelated_writes(delta, request):
    it = frames(delta)
    for store, writes in zip(it, it):
        if not writes or store in STORES:
            continue
        if store != b"gov":
            return True
        if any(url in request for url in (b"/cosmos.gov.v1.MsgDeposit", b"/cosmos.gov.v1.MsgSubmitProposal", b"/cosmos.gov.v1.MsgCancelProposal")):
            continue
        # Proposal deadlines can coincide with votes. Only accept vote sets.
        data = iter(writes)
        while True:
            try:
                key = read_bytes(data)
            except StopIteration:
                break
            if not key.startswith(b"\x20") or next(data) != 1:
                return True
            read_bytes(data)
    return False


def run(net):
    requests = []
    expected = []
    for req, answer, delta in oracle(recorded(net), True):
        k, body = next(fields(req))
        if k == 5:
            requests.append((req, b""))
        elif k == 20:
            pending = (req, answer, eligible(body))
        elif k == 11:
            raw, response, count = pending
            if unrelated_writes(delta, raw) and net not in ("gov","v9-gov","consensus","utf8","v9-utf8","v9-upgrade","v9-upgrade-boundary","upgrade"):
                count = None
            expected.append((len(requests), response, count))
            requests.extend([(raw, b"\0" if count is not None else delta), (req, b"")])
    stream = b"".join(frame(req) + frame(d) for req, d in requests)
    cmd = [HERE.parent / "target/celestia-signed", "abci-signed-replay"]
    results = list(frames(subprocess.check_output(cmd, input=stream)))
    assert len(results) == len(requests)
    empty = blocks = transactions = 0
    for h, (index, answer, count) in enumerate(expected, 1):
        k, actual = next(fields(results[index]))
        assert k == 21, (net, h, actual[:100])
        want = dict(fields(answer))[21]
        if count is not None:
            empty += int(not count)
            blocks += int(bool(count))
            ours, theirs = values(actual, 2), values(want, 2)
            assert len(ours) == len(theirs) == count, (net, h)
            for i, (a, b) in enumerate(zip(ours, theirs)):
                transactions += 1
                assert a == b, (net, h, i, values(a, 6), values(b, 6))
        for tag in (3, 4, 5, 6):
            assert values(actual, tag) == values(want, tag), (net, h, count, tag)
    print(net, len(expected), "commits,", transactions, "signed transactions in", blocks, "blocks and", empty, "empty")
    return transactions, blocks, empty, len(expected)


if __name__ == "__main__":
    networks = sys.argv[1:] or ["blob", "v9-blob", "vesting", "v9-exec", "authz-feegrant"]
    all_nets = networks == ["--all"]
    if all_nets:
        networks = sorted(path.parent.name for path in ROOT.glob("*/abci.rec"))
        assert len(networks) >= 32
    counts = tuple(map(sum, zip(*(run(n) for n in networks))))
    print("Transactions, signed blocks, empty blocks, commits:", counts)
    if all_nets:
        assert all(n >= minimum for n, minimum in zip(counts, (515, 482, 1454, 2295))), counts

"""Unknown service methods must return nonfatal SDK query responses."""

from subprocess import check_output

from commit_vectors import exe
from protocol import frame, frames, msg, oracle
from signed_redelegation import history

SERVICES = [
    "celestia.blob.v1",
    "celestia.fibre.v1",
    "celestia.forwarding.v1",
    "celestia.minfee.v1",
    "celestia.mint.v1",
    "celestia.signal.v1",
    "celestia.valaddr.v1",
    "celestia.zkism.v1",
    "cosmos.auth.v1beta1",
    "cosmos.authz.v1beta1",
    "cosmos.bank.v1beta1",
    "cosmos.circuit.v1",
    "cosmos.consensus.v1",
    "cosmos.distribution.v1beta1",
    "cosmos.evidence.v1beta1",
    "cosmos.feegrant.v1beta1",
    "cosmos.gov.v1",
    "cosmos.gov.v1beta1",
    "cosmos.params.v1beta1",
    "cosmos.slashing.v1beta1",
    "cosmos.staking.v1beta1",
    "cosmos.upgrade.v1beta1",
    "hyperlane.core.interchain_security.v1",
    "hyperlane.core.post_dispatch.v1",
    "hyperlane.core.v1",
    "hyperlane.warp.v1",
    "ibc.applications.transfer.v1",
    "ibc.core.channel.v1",
    "ibc.core.connection.v1",
    "ibc.core.client.v1",
]


def check(net):
    init, final, *_ = history(net)
    requests = [init, final, msg(11)]
    for service in SERVICES:
        requests.append(msg(6, msg(2, f"/{service}.Query/UnknownMethod".encode())))
    raw = b"".join(map(frame, requests))
    expected = oracle(raw)
    actual = frames(check_output([exe, "abci-signed-latest"], input=raw))
    failures = []
    for i, ((req, want, _), got) in enumerate(zip(expected, actual, strict=True)):
        if want != got:
            failures.append((i, req[:65], want[:80], got[:80]))
    assert not failures, (len(failures), failures[:4])
    print(net, len(SERVICES), "unknown method replies matched")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        check(net)

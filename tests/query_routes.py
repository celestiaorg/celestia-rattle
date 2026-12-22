"""Compare route registration, reflection and parameter handling with celestia-rs."""

from subprocess import check_output
from commit_vectors import exe
from protocol import msg, frame, frames, oracle, fields
from signed_check import bech32
from signed_redelegation import history

paths = check_output(["target/oracle", "--query-paths"]).splitlines()


def query(path, body=b""):
    return msg(6, msg(2, path) + msg(1, body))


def run(net):
    init = history(net)[:3]
    listing = next(p for p in paths if p.endswith(b"/ListAllInterfaces"))
    response = oracle(b"".join(map(frame, init + [query(listing)])))[-1][1]
    interfaces = [v for _, v in fields(dict(fields(dict(fields(response))[7]))[7])]
    cases = [(p, b"") for p in paths]
    for p in paths:
        method = p.split(b"/")[-1].decode()
        if method == "ListImplementations":
            cases.extend((p, msg(1, name)) for name in interfaces + [b"missing"])
        if (
            method
            in "FibreProviderInfo EscrowAccount Withdrawals GranteeGrants GranterGrants Grants Allowance Allowances AllowancesByGranter".split()
            or p.endswith(b"circuit.v1.Query/Account")
        ):
            cases.extend(
                (p, msg(1, v)) for v in [b"abc", bech32(b"1" * 20), b"0x" + b"1" * 64]
            )
        if (
            method
            in "AnnouncedStorageLocations LatestAnnouncedStorageLocation DestinationGasConfigs Igp MerkleTreeHook NoopHook Delivered Mailbox RecipientIsm QuoteGasPayment Ism Messages BridgedSupply QuoteRemoteTransfer RemoteRouters Token DeriveForwardingAddress QuoteForwardingFee".split()
        ):
            for v in [b"abc", b"g" * 64, b"0x" + b"1" * 64, b"A" * 64]:
                if b"forwarding" in p:
                    cases.append((p, msg(2, v) + msg(3, v)))
                else:
                    cases.append((p, msg(1, v)))
            if method == "QuoteGasPayment":
                cases.append((p, msg(1, b"A" * 64) + msg(2, b"1") + msg(3, b"1")))
    raw = b"".join(map(frame, init + [query(*case) for case in cases]))
    expected = oracle(raw)
    actual = frames(check_output([exe, "abci-signed-latest"], input=raw))
    errors = 0
    for i, (a, (_, e, _)) in enumerate(zip(actual, expected, strict=True)):
        if a != e:
            print(net, cases[i - 3], len(a), a[:110], len(e), e[:110])
            errors += 1
    print(net, len(cases), "queries", errors, "differences")
    return errors


if __name__ == "__main__":
    assert sum(run(net) for net in ["empty", "v9-empty"]) == 0

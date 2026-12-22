"""Compare historical mint parameters and voting-power signals."""

from signed_redelegation import history
from protocol import num
from historical import compare_history


def methods():
    for name in ("GenesisTime", "InflationRate", "AnnualProvisions"):
        yield "mint.v1.Query/" + name, b""
    yield "signal.v1.Query/GetUpgrade", b""
    for n in (10, 11):
        yield "signal.v1.Query/GetMissingValidators", num(1, n)
        yield "signal.v1.Query/VersionTally", num(1, n)


def check(net):
    queries = [(b"/celestia." + name.encode(), data) for name, data in methods()]
    replies = compare_history(history(net), lambda h: queries)
    print(net, len(replies), "signal and mint queries matched")


if __name__ == "__main__":
    for name in ("staking-lifecycle", "v9-upgrade", "v9-upgrade-boundary"):
        check(name)

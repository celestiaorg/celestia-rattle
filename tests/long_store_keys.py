"""Names in transactions that are too long for a key of the store."""

from fresh_signers import run
from protocol import msg
from signed_spend import any_msg


def revoke(n):
    def build(user, other):
        body = msg(1, user) + msg(2, other) + msg(3, b"/" + b"a" * n)
        return any_msg(b"/cosmos.authz.v1beta1.MsgRevoke", body)

    return build, {}


def query(path, n):
    def build(user, other):
        request = msg(1, b"/cosmos." + path) + msg(2, msg(1, b"a" * n))
        url = b"/ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe"
        return any_msg(url, msg(1, user) + msg(2, request))

    return build, {}


if __name__ == "__main__":
    # The longest key has 131071 bytes.
    blocks = [
        [revoke(n) for n in (130900, 131026, 131027, 131028, 140000)],
        [query(b"bank.v1beta1.Query/SendEnabled", n) for n in range(131069, 131073)],
        [query(b"bank.v1beta1.Query/DenomMetadata", 131073)],
        [query(b"circuit.v1.Query/Account", 131073)],
    ]
    run("long-store-keys", blocks)

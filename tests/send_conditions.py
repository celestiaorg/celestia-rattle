"""Check packet construction after escrow, including failed sends and sequence wrap."""

from protocol import msg
from signed_scenario import compare
from signed_transfer_errors import send, configure as channels


def run(net, kind, code):
    def configure(g, a, b):
        channels(g, a, b)
        ibc = g["ibc"]
        ch = ibc["channel_genesis"]
        first = ch["channels"][0]
        if kind.startswith("STATE_"):
            first["state"] = kind
        if kind == "no-seq":
            ch["send_sequences"].pop(0)
        if kind == "wrap":
            ch["send_sequences"][0]["sequence"] = str(2**64 - 1)
        if kind == "zero":
            ch["send_sequences"][0]["sequence"] = "0"
        if kind == "ordered":
            first["ordering"] = "ORDER_ORDERED"
        if kind == "peer":
            first["counterparty"]["channel_id"] = "short"
        if kind == "unknown":
            first["connection_hops"] = ["connection-50"]
        if kind == "init":
            ibc["connection_genesis"]["connections"][0]["state"] = "STATE_INIT"
        if kind == "client":
            ibc["client_genesis"]["clients"] = []
        if kind == "frozen":
            ibc["client_genesis"]["clients"][0]["client_state"]["is_frozen"] = True
        if kind == "unauthorized":
            first["connection_hops"] = ["connection-localhost"]

    def scenario(a, b, keys, tx, legacy):
        checks = [
            msg(
                6, msg(1, msg(1, a)) + msg(2, b"/cosmos.bank.v1beta1.Query/AllBalances")
            ),
            msg(
                6,
                msg(1, msg(1, b"utia"))
                + msg(2, b"/ibc.applications.transfer.v1.Query/TotalEscrowForDenom"),
            ),
        ]
        return (
            [[], [tx(0, 0, send(a))], [tx(0, 1, send(a))]],
            [code, 13 if kind == "wrap" else code],
            lambda h: checks,
        )

    print(net, kind)
    compare(net, scenario, configure)


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        for kind, code in [
            ("STATE_" + state, 5)
            for state in ("INIT", "TRYOPEN", "CLOSED", "FLUSHING", "FLUSHCOMPLETE")
        ] + [
            ("ordered", 0),
            ("no-seq", 10),
            ("wrap", 0),
            ("zero", 13),
            ("peer", 2),
            ("unknown", 3),
            ("init", 0),
            ("client", 4),
            ("frozen", 29),
            ("unauthorized", 29),
        ]:
            run(net, kind, code)

"""Compare the mempool and proposal policy of v10 and v11 with Go.

CheckTx, PrepareProposal and simulation refuse some transactions that remain
valid in a block. The same transactions therefore also run in FinalizeBlock.
"""

import json

from message_fuzz import GOV
from fresh_signers import requests, spend
import go_vectors
from protocol import fields, frame, msg, num
from signed_spend import any_msg, coin

EXEC = b"/cosmos.authz.v1beta1.MsgExec"
FORWARD = {"receiver": "r", "port": "transfer", "channel": "channel-0"}


def query(n):
    body = msg(1, b"/cosmos.bank.v1beta1.Query/Params")
    return lambda a, b: any_msg(
        b"/ibc.applications.interchain_accounts.host.v1.MsgModuleQuerySafe",
        msg(1, a) + msg(2, body) * n,
    )


def params(period):
    body = msg(1, GOV) + msg(2, msg(2, period))
    return any_msg(b"/cosmos.gov.v1.MsgUpdateParams", body)


def execute(*items):
    return lambda a, b: any_msg(
        EXEC, msg(1, a) + b"".join(msg(2, i(a, b) if callable(i) else i) for i in items)
    )


def propose(*items):
    return lambda a, b: any_msg(
        b"/cosmos.gov.v1.MsgSubmitProposal",
        b"".join(msg(1, i(a, b) if callable(i) else i) for i in items)
        + msg(2, coin(1))
        + msg(3, a)
        + msg(5, b"t")
        + msg(6, b"s"),
    )


def packet(data, port=b"transfer", source=b"transfer"):
    inner = num(1, 7) + msg(2, source) + msg(3, b"channel-3") + msg(4, port)
    inner += msg(5, b"channel-0") + msg(6, data) + msg(7, num(1, 1) + num(2, 9))
    body = msg(1, inner) + msg(2, b"p") + msg(3, num(1, 1) + num(2, 1))
    return lambda a, b: any_msg(b"/ibc.core.channel.v1.MsgRecvPacket", body + msg(4, a))


def transfer(memo):
    data = dict(amount="1", denom="utia", memo=memo, receiver="r", sender="s")
    return packet(json.dumps(data).encode())


def forward(extra="", **fields):
    text = json.dumps(FORWARD | fields)
    return transfer('{"forward":' + text[:-1] + extra + "}}")


def deposit(edit=lambda a: a, denom=b"utia"):
    return lambda a, b: any_msg(
        b"/celestia.fibre.v1.MsgDepositToEscrow",
        msg(1, edit(a)) + msg(2, msg(1, denom) + msg(2, b"1")),
    )


def propose_block(*txs):
    return msg(16, num(1, 8000000) + b"".join(msg(2, t) for t in txs) + num(5, 3))


def cases():
    yield spend, {"timeout": 1}
    yield spend, {"timeout": 2}
    for n, gas in ((2, 4999), (2, 100000), (3, 9999), (600, 2994999), (600, 2995000)):
        yield (lambda a, b, n=n: [spend(a, b)] * n), {"gas": gas}
    yield execute(spend, spend), {"gas": 9999}
    for n in (0, 1, 2):
        yield query(n), {}
        yield execute(query(n)), {}
        yield propose(query(n)), {}
    yield execute(execute(query(2))), {}
    for period in (b"", num(1, 1), num(2, (1 << 64) - 1), num(1, (1 << 64) - 1)):
        yield propose(params(period)), {}
        yield execute(params(period)), {}
    for item in (
        transfer(""),
        transfer("x"),
        transfer('{"forward":null}'),
        transfer('{"forward":1}'),
        transfer('{"forward":{},"Forward":1}'),
        transfer('{"forward":{},"forward":1}'),
        transfer('{"forward":{}'),
        transfer('{"forward":{},"a":' + "[" * 16 + "]" * 16 + "}"),
        transfer('{"forward":{"receiver":"\\ud800"}}'),
        forward(),
        forward(',"Next":{}'),
        forward(',"ne_xt":{}'),
        forward(',"port":"x"'),
        forward(',"a":{"b":1,"b":2}'),
        forward(',"\\u0131":1,"I":1'),
        forward(',"\\u212b":1,"\\u00e5":1'),
        forward(receiver=1),
        forward(receiver=""),
        forward(port="/"),
        forward(timeout="5"),
        forward(timeout="5s"),
        forward(timeout=1.5),
        forward(timeout=1e19),
        forward(timeout=None),
        forward(',"timeout":1e999'),
        forward(retries=255),
        forward(retries=256),
        forward(retries=-1),
        forward(next=None),
        forward(next=1),
        forward(next=[]),
        forward(next="x"),
        forward(next="1"),
        forward(next='{"a":1,"a":2}'),
        forward(next='{"forward":{}}'),
        forward(receiver="r" * 33000),
        packet(b'{"amount":"1","amount":"1"}'),
        packet(b'{"x":"1"}'),
        packet(b"{}" + b" " * 370000),
        packet(b'{"x":"1"}', b"icahost"),
        packet(b'{"x":"1"}', source=b'"\x00\x7f\xff\xc3\xa9\xe2\x80\xa8' * 9),
        execute(packet(b'{"x":"1"}')),
        propose(packet(b'{"x":"1"}')),
    ):
        yield item, {}
    yield deposit(), {}
    yield deposit(lambda a: a.upper()), {}
    yield deposit(denom=b"abc"), {}


def history(version):
    """Move the transactions of one block in front of it as separate checks."""
    out = requests(version, [[], [*cases(), (spend, {"granter": b"bad"})]])
    block = [*fields(next(fields(out[5]))[1])]
    *txs, panics = [v for k, v in block if k == 1]
    simulate = msg(2, b"/app/simulate")
    made = []
    for tx in txs:
        made += [msg(8, msg(1, tx) + num(2, kind)) for kind in (0, 1)]
        made.append(propose_block(tx))
        made.append(msg(6, msg(1, tx) + simulate))
    # From v11 a transaction that panics no longer spoils the proposal. These
    # panic in the ante handler, without a fee, and in the decoder.
    client = any_msg(b"/ibc.lightclients.solomachine.v3.ClientState", b"")
    create = any_msg(b"/ibc.core.client.v1.MsgCreateClient", msg(1, client))
    for bad in (panics, msg(1, dict(fields(txs[1]))[1]), msg(1, msg(1, create))):
        made.append(propose_block(bad, txs[1]))
    made.append(propose_block(*txs))
    if version == 11:
        made.append(msg(6, msg(1, bytes(8388609)) + simulate))
    out[5] = msg(20, go_vectors.join(i for i in block if i != (1, panics)))
    return out[:5] + made + out[5:]


if __name__ == "__main__":
    for version in (10, 11):
        go_vectors.check("admission-policy", version, history(version))

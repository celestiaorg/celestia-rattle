"""Accept proposals with messages that only BaseApp would reject.

ProcessProposal of Go runs the ante handler, which does not call ValidateBasic
of a message or look for its handler. Such a transaction fails in the block.
"""

import fresh_signers
import go_vectors
from proposal_limits import process
from protocol import fields, msg, num
from signed_spend import any_msg


def signed(url, field, rest=b""):
    return lambda a, b: any_msg(url, msg(field, a) + rest)


ICA = b"/ibc.applications.interchain_accounts."
CASES = [
    signed(ICA + b"host.v1.MsgModuleQuerySafe", 1),
    signed(ICA + b"controller.v1.MsgRegisterInterchainAccount", 1),
    signed(b"/ibc.core.connection.v1.MsgConnectionOpenConfirm", 4),
    signed(b"/ibc.core.channel.v1.MsgChannelOpenInit", 3),
    signed(b"/ibc.applications.transfer.v1.MsgUpdateParams", 1),
    signed(b"/cosmos.gov.v1beta1.MsgSubmitProposal", 3),
    signed(b"/cosmos.gov.v1.MsgExecLegacyContent", 2),
    signed(b"/celestia.zkism.v1.MsgCreateInterchainSecurityModule", 1, msg(2, b"x")),
    signed(b"/celestia.zkism.v1.MsgUpdateInterchainSecurityModule", 4),
    signed(b"/celestia.signal.v1.MsgTryUpgrade", 1),
    fresh_signers.spend,
    # The ante handler itself finds no signer here.
    lambda a, b: any_msg(b"/cosmos.gov.v1.MsgExecLegacyContent", msg(2, b"x")),
]


def history(version):
    """Propose each transaction alone before the block that runs them all."""
    out = fresh_signers.requests(version, [[], [(c, {}) for c in CASES]])
    block = [*fields(next(fields(out[5]))[1])]
    header = num(5, 3) + msg(6, dict(block)[6])
    made = []
    for tx in (v for k, v in block if k == 1):
        made.append(msg(16, num(1, 8000000) + msg(2, tx) + header))
        made.append(process([tx], header))
    return out[:5] + made + out[5:]


if __name__ == "__main__":
    for v in (9, 10, 11):
        go_vectors.check("proposal-invalid-messages", v, history(v))

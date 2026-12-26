"""The messages that only cosmos-sdk v0.46 has, for the schema generators."""
import re

ANY = ".google.protobuf.Any"
TIME = ".google.protobuf.Timestamp"
SOLO = "ibc.lightclients.solomachine.v2"
DATA = [(0, "DATA_TYPE_UNINITIALIZED_UNSPECIFIED"), (1, "DATA_TYPE_CLIENT_STATE"),
        (2, "DATA_TYPE_CONSENSUS_STATE"), (3, "DATA_TYPE_CONNECTION_STATE"),
        (4, "DATA_TYPE_CHANNEL_STATE"), (5, "DATA_TYPE_PACKET_COMMITMENT"),
        (6, "DATA_TYPE_PACKET_ACKNOWLEDGEMENT"), (7, "DATA_TYPE_PACKET_RECEIPT_ABSENCE"),
        (8, "DATA_TYPE_NEXT_SEQUENCE_RECV"), (9, "DATA_TYPE_HEADER")]
KINDS = {"int64": 3, "uint64": 4, "bool": 8, "string": 9, "bytes": 12, "enum": 14}
# The fields of each message in the order of their numbers. A field with a
# mark has no pointer in Go (!) or is repeated (*).
MESSAGES = {
    "celestia.qgb.v1.BridgeValidator": "power uint64, evm_address string",
    "celestia.qgb.v1.DataCommitment":
        f"nonce uint64, begin_block uint64, end_block uint64, time {TIME}!",
    "celestia.qgb.v1.MsgRegisterEVMAddress": "validator_address string, evm_address string",
    "celestia.qgb.v1.MsgRegisterEVMAddressResponse": "",
    "celestia.qgb.v1.Valset":
        f"nonce uint64, members .celestia.qgb.v1.BridgeValidator*!, height uint64, time {TIME}!",
    "cosmos.crisis.v1beta1.MsgVerifyInvariant":
        "sender string, invariant_module_name string, invariant_route string",
    "cosmos.crisis.v1beta1.MsgVerifyInvariantResponse": "",
    "ibc.lightclients.localhost.v1.ClientState":
        "chain_id string, height .ibc.core.client.v1.Height!",
    f"{SOLO}.ClientState": f"sequence uint64, is_frozen bool, consensus_state .{SOLO}.ConsensusState, "
        "allow_update_after_proposal bool",
    f"{SOLO}.ConsensusState": f"public_key {ANY}, diversifier string, timestamp uint64",
    f"{SOLO}.Header": f"sequence uint64, timestamp uint64, signature bytes, new_public_key {ANY}, "
        "new_diversifier string",
    f"{SOLO}.Misbehaviour": f"client_id string, sequence uint64, "
        f"signature_one .{SOLO}.SignatureAndData, signature_two .{SOLO}.SignatureAndData",
    f"{SOLO}.SignatureAndData":
        "signature bytes, data_type enum, data bytes, timestamp uint64",
}
# The bits of the interfaces in the registry: a message, a client state and a
# consensus state.
MASKS = {"celestia.qgb.v1.MsgRegisterEVMAddress": 1, "cosmos.crisis.v1beta1.MsgVerifyInvariant": 1,
         "ibc.lightclients.localhost.v1.ClientState": 64, f"{SOLO}.ClientState": 64,
         f"{SOLO}.ConsensusState": 128}


def rows():
    """The messages in the form of the registry of celestia-rs."""
    out = []
    for name, text in MESSAGES.items():
        fields = []
        for number, part in enumerate(filter(None, text.split(", ")), 1):
            key, kind = part.split()
            nullable = not kind.endswith("!")
            kind = kind.removesuffix("!")
            many = kind.endswith("*")
            kind = kind.removesuffix("*")
            fields.append({"number": number, "type": KINDS.get(kind, 11), "name": key,
                           "type_name": kind if kind[0] == "." else "", "repeated": many,
                           "nullable": nullable, "oneof": -1})
        out.append({"name": name, "fields": fields})
    return out


def registered(root):
    """The names that the registry of app versions 1 to 3 resolves."""
    table = root / "crates/tier-3-app-modules/txdecode/src/registry_table_v1.rs"
    return re.findall(r'^    \("/[^"]+", "([^"]+)"', table.read_text(), re.M)

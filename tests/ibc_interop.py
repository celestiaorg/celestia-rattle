"""Exercise successful IBC handshakes with the Rust fixture part limit."""
import subprocess

from standalone import ROOT, TARGET, fields, frame, frames, oracle, values


def verify(network, through):
    records = oracle((ROOT / network / "abci.rec").read_bytes(), True, ibc_fixture=True)
    wanted = []
    requests = bytearray()
    height = 0
    for request, answer, _ in records:
        tag, body = next(fields(request))
        requests.extend(frame(request))
        wanted.append(answer)
        if tag == 20:
            height = dict(fields(body))[5]
    assert height == through
    assert sum(next(fields(req))[0] == 11 for req, _, _ in records) == through
    result = subprocess.check_output(
        [TARGET / "celestia-signed", "abci-signed-ibc-fixture"], input=requests)
    events = set()
    for index, (actual, expected) in enumerate(zip(frames(result), wanted, strict=True)):
        assert actual == expected, (network, index, next(fields(records[index][0]))[0])
        tag, body = next(fields(actual))
        if tag == 21:
            for tx in values(body, 2):
                events.update(dict(fields(event))[1] for event in values(tx, 7))
    assert {b"connection_open_try", b"connection_open_confirm"} <= events
    if network == "ibc-edge":
        assert {b"channel_open_try", b"channel_open_confirm", b"client_misbehaviour",
                b"channel_close_confirm", b"timeout_packet"} <= events
    else:
        assert {b"channel_upgrade_open", b"channel_upgrade_cancelled",
                b"channel_upgrade_timeout", b"ics27_packet"} <= events
    print(f"{network} matched through height {height} with {len(wanted)} replies")


if __name__ == "__main__":
    verify("ibc-edge", 171)
    verify("ibc-upgrades", 237)

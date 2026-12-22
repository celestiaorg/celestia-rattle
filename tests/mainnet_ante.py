"""Compare historical signed transactions under the current SDK ante rules."""
import json
import subprocess
from collections import Counter
from ante_vectors import ROOT, TARGET, event, fields, frame, frames, msg, num, values


def encode(sample, chain_id, initial):
    state = bytearray()
    for store, key, value in initial:
        row = msg(1, store.encode()) + msg(2, bytes.fromhex(key))
        if value is not None:
            row += msg(3, bytes.fromhex(value))
        state += msg(1, row)
    return frame(msg(1, bytes.fromhex(sample["tx_raw_hex"])) + num(3, sample["height"])
                 + msg(4, chain_id.encode()) + msg(5, state))


def compare(sample, reference, reply):
    f = dict(fields(reply))
    outcome = [f.get(1, 0), f.get(3, b"").decode(), f.get(5, 0), f.get(6, 0), f.get(16, 0)]
    if outcome != reference["outcome"]:
        return "outcome", outcome, reference["outcome"]
    if [event(e) for e in values(reply, 7)] != [event(bytes.fromhex(e)) for e in reference["events"]]:
        return "events", len(values(reply, 7)), len(reference["events"])
    state = {(s, k): v for s, k, v in reference["before"]}
    for change in values(reply, 10):
        row = dict(fields(change))
        state[row[1].decode(), row[2].hex()] = row[3].hex() if 3 in row else None
    for store, key, expected in reference["after"]:
        if state[store, key] != expected:
            return "state", store, key
    for seq in sample["expected"]["signer_sequences"]:
        account = bytes.fromhex(state["acc", "01" + seq["address_hex"]])
        base = dict(fields(account))[2]
        assert dict(fields(base)).get(4, 0) == seq["sequence"]
    for balance in sample["expected"]["balances"]:
        address = bytes.fromhex(balance["address_hex"])
        key = bytes([2, len(address)]) + address + balance["denom"].encode()
        assert bytes.fromhex(state["bank", key.hex()] or "30").decode() == balance["amount"]


def main():
    path = ROOT.parent / "ante/mainnet-tx-corpus.json.zst"
    source = subprocess.check_output(["zstd", "-dc", path])
    corpus = json.loads(source)
    samples = corpus["cases"]
    output = subprocess.check_output([TARGET / "corpus_oracle"], input=source)
    rows = [json.loads(line) for line in output.splitlines()]
    stream = frame(b"") + b"".join(encode(c, corpus["chain_id"], r["before"])
                                  for c, r in zip(samples, rows, strict=True))
    replies = frames(subprocess.check_output([TARGET / "celestia-signed", "ante-vectors"], input=stream))
    errors = Counter()
    for case, row, reply in zip(samples, rows, replies, strict=True):
        assert row["outcome"][0] == 0, case["label"]
        diff = compare(case, row, reply)
        if diff:
            if errors[diff[0]] < 3:
                print(case["label"], diff)
            errors[diff[0]] += 1
    assert not errors, errors
    print(f"Matched {len(samples)} historical signatures, SDK gas, priority, events, accounts and balances")


if __name__ == "__main__":
    main()

"""Import the key and the last signature of a Go validator.

The last signature keeps the validator from signing twice after a move.
Usage: CELESTIA_APPD=... python3 tests/validator_import.py
"""

from base64 import b64decode
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import json

from go_node import CHAIN, go_node
from protocol import fields, frame, frames, msg, num

BIN = "target/celestia-signed"
STEPS = {1: 32, 2: 1, 3: 2}


def sign(home, *requests):
    data = b"".join(frame(r) for r in requests)
    out = run([BIN, "validator-sign", home, CHAIN], input=data, capture_output=True)
    assert out.returncode == 0, out.stderr
    return frames(out.stdout)


def load(*args):
    return run([BIN, "validator-import", *map(str, args)], capture_output=True, text=True)


def main():
    with TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with go_node(tmp / "go", height=4):
            pass
        config, data = tmp / "go/config", tmp / "go/data"
        key, state = config / "priv_validator_key.json", data / "priv_validator_state.json"
        public = b64decode(json.loads(key.read_text())["pub_key"]["value"])
        last = json.loads(state.read_text())
        height, step = int(last["height"]), last["step"]
        assert height >= 4

        done = load(tmp / "a", CHAIN, key, state)
        assert done.returncode == 0, done.stderr
        assert public.hex() in done.stdout.lower() and f"height {height}" in done.stdout
        assert (tmp / "a").stat().st_mode & 0o77 == 0

        reply, old, new = sign(
            tmp / "a", msg(1, msg(1, CHAIN.encode())),
            msg(3, msg(1, num(1, 1) + num(2, height - 1)) + msg(2, CHAIN.encode())),
            msg(3, msg(1, num(1, 1) + num(2, height + 1)) + msg(2, CHAIN.encode())))
        assert public in reply
        assert b"height regression" in old and b"error" not in new
        # The same step must not get another signature.
        kind = STEPS[step]
        body = num(1, kind) + num(2, height) + num(3, last["round"])
        tag = 5 if step == 1 else 3
        assert load(tmp / "b", CHAIN, key, state).returncode == 0
        if step == 1:
            body += num(4, 2**64 - 1)
        again, = sign(tmp / "b", msg(tag, msg(1, body) + msg(2, CHAIN.encode())))
        assert b"conflicting data" in again

        # Never lose the last signature silently.
        assert "must be new" in load(tmp / "a", CHAIN, key, state).stderr
        bad = tmp / "bad.json"
        last["signature"] = last["signature"][::-1]
        bad.write_text(json.dumps(last))
        assert load(tmp / "c", CHAIN, key, bad).returncode != 0
        assert not (tmp / "c").exists()
        assert load(tmp / "c", "other", key, state).returncode != 0
        assert load(tmp / "c", CHAIN, key, tmp / "none").returncode != 0
        # A new validator has a state without a signature.
        bad.write_text('{"height": "0", "round": 0, "step": 0}')
        assert load(tmp / "c", CHAIN, key, bad).returncode == 0
        print(f"Imported a validator at height {height}, step {step}")


if __name__ == "__main__":
    main()

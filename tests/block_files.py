"""Store, prune and recover blocks after interrupted writes."""
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import shutil

from signed_check import TARGET


def blocks(path, *steps, span=4, error=None):
    result = run([TARGET / "celestia-signed", "block-files", path, str(span), *steps],
                 capture_output=True, text=True, check=False)
    if error:
        assert result.returncode and error in result.stderr, result
        return None
    assert not result.returncode, result.stderr
    return result.stdout.split("\n")[:-1]


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        home, copy = Path(tmp) / "a", Path(tmp) / "b"
        assert blocks(home) == ["0 0"]
        # A node that used state sync starts far above height one.
        assert blocks(home, "add:101:110:50") == ["101 110"]
        assert blocks(home, "get:101", "get:107", "get:110", "get:100", "get:111") == [
            "151 true", "157 true", "160 true", "none", "none", "101 110"]
        blocks(home, "add:112:112:1", error="unexpected block height")
        blocks(home, "add:110:110:1", error="unexpected block height")
        assert blocks(home, "prune:104", "get:101") == ["151 true", "101 110"]
        assert blocks(home, "prune:105", "get:104", "get:105") == ["none", "155 true", "105 110"]
        assert blocks(home, "add:111:114:50") == ["105 114"]
        assert blocks(home, "prune:999") == ["113 114"]
        assert blocks(home, "add:115:118:50") == ["113 118"]

        last = max(home.iterdir())
        whole = last.read_bytes()
        size = 16 + 168 + 32
        start = len(whole) - size
        for cut in range(start, len(whole)):
            shutil.copytree(home, copy)
            (copy / last.name).write_bytes(whole[:cut])
            assert blocks(copy, "get:117") == ["167 true", "113 117"], cut
            assert blocks(copy, "add:118:119:50", "get:118") == ["168 true", "113 119"], cut
            shutil.rmtree(copy)
        # The file can grow before its data arrives.
        shutil.copytree(home, copy)
        (copy / last.name).write_bytes(whole[:start] + bytes(size))
        assert blocks(copy) == ["113 117"]
        damaged = bytearray(whole)
        damaged[20] ^= 1
        (copy / last.name).write_bytes(damaged)
        blocks(copy, "get:117", error="checksum")
        min(copy.iterdir()).unlink()
        assert blocks(copy) == ["117 118"]
    print("Block files kept every complete block across", size, "interruptions")

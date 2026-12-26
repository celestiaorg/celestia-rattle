"""The parts of the embedded Mainnet list are the list of the Go release."""

from hashlib import sha256
from pathlib import Path

PARTS = sorted((Path(__file__).parent.parent / "src/frozen/celestia").iterdir())

if __name__ == "__main__":
    text = b"".join(part.read_bytes() for part in PARTS)
    digest = "96faa31190aec74db35efec56f3f6aaeb16137c3fb988163b7a95a8a00d8f6a3"
    assert sha256(text).hexdigest() == digest
    print(len(PARTS), "parts,", text.count(b"\n"), "lines")

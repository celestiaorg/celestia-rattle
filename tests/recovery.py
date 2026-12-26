"""Compare the extension and recovery of squares with celestia-rs.

Build its code with tests/leopard_oracle.sh first.
"""
from random import Random
from subprocess import check_output, run
from protocol import frame

rng = Random(391)


def reject(raw, digest, reason):
    p = run(["./celestia", "recover", digest], input=raw, capture_output=True)
    assert p.returncode != 0 and not p.stdout and reason in p.stderr, p


for n in (1, 2, 4, 8, 16, 32, 64, 128):
    w = 2 * n
    ods = b"".join(i.to_bytes(29, "big") + rng.randbytes(483) for i in range(n*n))
    digest = check_output(["./celestia", "hash"], input=ods).hex()
    eds = check_output(["target/leopard_oracle"], input=ods)
    assert check_output(["./celestia", "extend"], input=ods) == eds, n
    cells = [frame(eds[i:i+512]) for i in range(0, len(eds), 512)]
    # Recover using parity alone, then arbitrary sets of exactly n points.
    sets = [{i*w+j for i in range(n, w) for j in range(n, w)},
            {i*w+j for i in rng.sample(range(w), n) for j in rng.sample(range(w), n)}]
    if n >= 2:
        # Only one row can start, completing a column that unlocks more rows.
        sets.append({i*w+j for i in range(n) for j in range(n-1)}
                    | {n-1} | {i*w+n-1 for i in range(n, w-1)})
    for known in sets:
        data = b"".join(c if i in known else b"\0" for i,c in enumerate(cells))
        reference = check_output(["target/leopard_oracle", str(w)], input=data)
        result = check_output(["./celestia", "recover", digest], input=data)
        assert result == reference == eds, n
    if n == 4:
        reject(bytes(w*w), digest, b"insufficient")
        reject(data, "00"*32, b"hash mismatch")
        reject(data + b"\0", digest, b"dimensions")
        reject(frame(b"short"), digest, b"512")
        cells[0] = cells[0][:-1] + bytes([cells[0][-1] ^ 1])
        reject(b"".join(cells), digest, b"inconsistent")
    print("Recovered", w, "x", w, "EDS")

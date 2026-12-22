"""Interactive height execution, query isolation and restart of the observer."""

from pathlib import Path
from select import select
from subprocess import PIPE, Popen, check_output, run
from tempfile import TemporaryDirectory

from commit_vectors import exe
from protocol import fields, frame, frames, msg, num, oracle, read_uint


def exchange(process, raw, count=1):
    data = memoryview(frame(raw))
    while data:
        n = process.stdin.write(data)
        assert n
        data = data[n:]
    process.stdin.flush()
    return receive(process, count)


def receive(process, count=1):
    replies = []
    for _ in range(count):
        assert select([process.stdout], [], [], 10)[0], (
            "observer did not flush response"
        )
        size = read_uint(ord(process.stdout.read(1)) for _ in range(10))
        payload = bytearray()
        while len(payload) < size:
            part = process.stdout.read(size - len(payload))
            assert part
            payload.extend(part)
        replies.append(bytes(payload))
    return replies


def compare(wire, records):
    init, *heights = frames(wire)
    pairs = frames(check_output(["target/nodestore_oracle"], input=records))
    info = msg(3)
    query = msg(6, msg(2, b"/cosmos.bank.v1beta1.Query/Params"))
    stream = frame(init)
    replies = []
    for p, f in zip(pairs, pairs):
        stream += frame(p) + frame(f) + frame(msg(11)) + frame(info) + frame(query)
    rows = oracle(stream)
    genesis = rows[0][1]
    replies = [result for _, result, _ in rows[1:]]
    assert len(replies) == len(heights) * 5
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "observed"
        cmd = [exe, "observe-stream", path]
        for index, trace in enumerate(heights):
            with Popen(cmd, stdin=PIPE, stdout=PIPE, bufsize=0) as proc:
                try:
                    assert exchange(proc, init) == [genesis]
                    if index:
                        assert exchange(proc, msg(1, info)) == [replies[5 * index - 2]]
                    busy = run(cmd, input=frame(init), capture_output=True, check=False)
                    assert (
                        busy.returncode == 2
                        and b"locked" in busy.stderr
                        and not busy.stdout
                    )
                    assert (
                        exchange(proc, trace, 3) == replies[5 * index : 5 * index + 3]
                    )
                    assert exchange(proc, msg(1, info)) == [replies[5 * index + 3]]
                    assert exchange(proc, msg(1, query)) == [replies[5 * index + 4]]
                finally:
                    proc.kill()
        assert path.read_bytes() == wire
        for invalid in (
            frame(init) + frame(heights[0]),
            frame(init) + frame(msg(1, msg(11))),
            frame(init + msg(5)),
        ):
            result = run(cmd, input=invalid, capture_output=True, check=False)
            assert result.returncode == 2
            assert path.read_bytes() == wire
        changed = msg(5, next(fields(init))[1] + num(6, 1))
        result = run(cmd, input=frame(changed), capture_output=True, check=False)
        assert (
            result.returncode == 2
            and b"genesis mismatch" in result.stderr
            and not result.stdout
        )
        path.write_bytes(wire[:-1])
        result = run(cmd, input=frame(init), capture_output=True, check=False)
        assert (
            result.returncode == 2
            and not result.stdout
            and path.read_bytes() == wire[:-1]
        )
    print(len(heights), "observer stream commits, reads and restart boundaries matched")

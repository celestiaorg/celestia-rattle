"""Compare Rattle ABCI transitions with an in-process celestia-rs App."""
from pathlib import Path
import sys, json
from protocol import fields, frame, frames, oracle, msg
from test import cli


def run(path):
    records = oracle(path.read_bytes(),True)
    omitted=0
    pending = None
    inputs = []
    expected = []
    for req, answer, delta in records:
        kind, body = next(fields(req))
        result, output = next(fields(answer))
        if kind not in (2,3,5,11,16,17,20):
            continue
        if kind==20 and result==1 and b"UPGRADE " in output:
            print(f"{path.parent.name}: reference halted for upgrade")
            break
        if result != kind+1:
            raise AssertionError((kind,output[:150]))
        if kind == 20:
            pending = len(inputs)
        if kind == 11:
            assert pending is not None and delta
            parts=frames(delta)
            effects=dict(zip(parts,parts))
            omitted+=effects.get(b"bank")==b""
            inputs[pending] = (inputs[pending][0], delta)
            pending = None
        inputs.append((req,b""))
        expected.append((kind,answer))
    if pending is not None:
        inputs=inputs[:pending]
        expected=expected[:pending]
    stream=b"".join(frame(req)+frame(delta) for req,delta in inputs)
    actual=list(frames(cli("abci-replay",data=stream)))
    assert len(actual)==len(expected)
    height=0
    for (kind,answer),output in zip(expected,actual):
        if kind in (5,20):
            # Module events and tx results are outside this comparison.
            tags=(2,3,4) if kind==5 else (3,4,5,6)
            def select(raw):
                return [(k,v) for k,v in fields(next(fields(raw))[1]) if k in tags]
            assert select(answer)==select(output), (height,kind,select(answer),select(output))
        else:
            assert answer==output, (height,kind,answer[:80],output[:80])
        if kind==11:
            height+=1
    assert height==json.loads(path.with_name("meta.json").read_text())["committed_heights"],height
    print(f"{path.parent.name}: matched {height} commits ({omitted} without bank writes)")


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        run(Path(arg))

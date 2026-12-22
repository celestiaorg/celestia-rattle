"""Compare registration hooks, self-delegation and recovered nil commission fields."""

from cryptography.hazmat.primitives.asymmetric import ed25519
from gas_steps import isolated
from signed_registration import register
from signed_spend import any_msg
from protocol import fields, msg


def run(net):
    a, b, check = isolated(net)
    pub = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes_raw()
    first = register(a, pub)
    url, body = [v for k, v in fields(first)]
    rates = dict(fields(body))[2]
    invalid = [register(a, pub, minimum=b"")]
    for skip in [1, 2, 3]:
        partial = b"".join(msg(k, v) for k, v in fields(rates) if k != skip)
        invalid.append(
            any_msg(
                url, b"".join(msg(k, partial if k == 2 else v) for k, v in fields(body))
            )
        )
    for item in invalid:
        r = check("nil", [item])
        assert r.get(1) == 111222, r.get(3)
    for title, item, code in [
        ("create", first, 0),
        ("overdraw", register(a, pub, amount=b"990001"), 5),
    ]:
        limit = 55000
        for i in range(190):
            r = check(title, [item], limit)
            if r.get(1) != 11:
                assert r.get(1, 0) == code, r.get(3)
                print(net, title, i + 1, "boundaries", r[6])
                break
            assert limit < r[6] < 300000
            limit = r[6]
        else:
            raise AssertionError("no completion")


if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        run(net)

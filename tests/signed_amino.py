"""Sign celestia-rs Amino documents and verify them through ABCI CheckTx."""
import subprocess
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils
from protocol import fields, frame, frames, msg, num
from signed_check import TARGET, address, execute, sign, start
from test_bank import B, send


def signed(key, sender, memo):
    tx = sign(key, sender, mode=127, timeout=10, memo=memo,
              messages=[send(sender, B, 37), send(sender, B, 1)])
    raw = subprocess.check_output([TARGET / "sign_oracle", "--amino"],
                                  input=frame(msg(1, tx)))
    document = dict(fields(next(frames(raw))))[1]
    der = key.sign(document, ec.ECDSA(hashes.SHA256()))
    r, s = utils.decode_dss_signature(der)
    s = min(s, key.curve.group_order - s)
    return tx[:-64] + r.to_bytes(32, "big") + s.to_bytes(32, "big")


if __name__ == "__main__":
    key = ec.generate_private_key(ec.SECP256K1())
    sender = address(key)
    for memo in (b"normal", b'\xff\xe2\x82\x00<>&\r\n\t\b\f"\\',
                 "🍵\u2028\u2029\ufffd\U0010ffff".encode()):
        good = signed(key, sender, memo)
        tx = dict(fields(good))
        bad = [good.replace(msg(2, b"37"), msg(2, b"38"), 1),
               good.replace(num(3, 10), num(3, 11), 1),
               good.replace(msg(2, memo), msg(2, b"x"*len(memo)), 1),
               good.replace(msg(2, b"800"), msg(2, b"801"), 1)]
        bad.append(msg(1, tx[1]+num(7, 1))+msg(2, tx[2])+msg(3, tx[3]))
        # The document holds decoded values, so a repeated field changes nothing.
        good = msg(1, tx[1]+num(3, 10))+msg(2, tx[2])+msg(3, tx[3])
        responses = execute([start(sender)] + [msg(8, msg(1, t)) for t in bad+[good]])
        codes = [dict(fields(v)).get(1, 0) for k, v in responses if k == 9]
        # Unknown critical fields fail decoding before the ante handler.
        exceptions = [dict(fields(v))[1] for k, v in responses if k == 1]
        assert exceptions == [b'errUnknownField "*tx.TxBody": {TagNum: 7, WireType:"varint"}: tx parse error']
        assert len(codes) == len(bad) and all(codes[:-1]) and codes[-1] == 0, codes
    print("3 Amino signatures accepted and 15 modified transactions rejected")

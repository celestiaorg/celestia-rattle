"""Historical account lookups across SDK account variants."""
import json
import os
from pathlib import Path
import unittest
from protocol import fields, msg, num
from test_auth import initial, payment
from test_bank import run, A, B, block
from test_params import compare

PREFIX=b"/cosmos.auth.v1beta1.Query/"


class Accounts(unittest.TestCase):
    def test_account_info(self):
        items=[initial(),block(1,payment(A,B,1,7)),msg(11),block(2,payment(A,B,1,8)),msg(11)]
        for h in (1,2):
            items.append(msg(6,msg(1,msg(1,A))+msg(2,PREFIX+b"AccountInfo")+num(3,h)))
        replies=run(items)
        infos=[dict(fields(dict(fields(v))[7]))[1] for k,v in replies if k==7]
        self.assertEqual([dict(fields(b))[4] for b in infos],[8,9])


if __name__=="__main__":
    path=Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet/vesting/genesis.json"
    accounts=json.loads(path.read_text())["app_state"]["auth"]["accounts"]
    routes=[(b"Bech32Prefix",b""),(b"Params",b""),
            (b"AddressBytesToString",msg(1,bytes(range(20))))]
    for account in accounts:
        base=account.get("base_vesting_account",{}).get("base_account",account)
        for key in (b"Account",b"AccountInfo",b"AddressStringToBytes"):
            routes.append((key,msg(1,base["address"].encode())))
        routes.append((b"AccountAddressByID",num(2,int(base["account_number"]))))
    for module in (b"mint",b"distribution",b"gov",b"fee_collector",b"bonded_tokens_pool",b"not_bonded_tokens_pool"):
        routes.append((b"ModuleAccountByName",msg(1,module)))
    compare([(PREFIX+k,v) for k,v in routes],"vesting",(1,20,56))
    print(f"Matched {len(routes)*3} historical auth queries")

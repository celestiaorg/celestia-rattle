"""Historical bank pagination, display units and spendable vesting coins."""
import unittest
from protocol import msg, num, fields
from test_bank import A, block, run, balance
from test_denoms import PATH,start
from test_params import compare
from test_vesting import genesis,TYPES


def lookup(page,height=1):
    return msg(6,msg(1,msg(1,A)+msg(2,page))+msg(2,PATH+b"AllBalances")+num(3,height))


class Pages(unittest.TestCase):
    def test_cursor(self):
        one=num(3,1)+num(4,1)
        items=[start(),block(1),msg(11),lookup(one),lookup(one+num(5,1)),
               lookup(msg(1,b"utia")+one),lookup(num(2,1)+one)]
        results=[dict(fields(dict(fields(v))[7])) for k,v in run(items) if k==7]
        self.assertEqual([dict(fields(r[1]))[1] for r in results],
                         [b"uatom",b"utia",b"utia",b"utia"])
        self.assertEqual([dict(fields(r[2])) for r in results],
                         [{1:b"utia",2:2},{1:b"uatom",2:2},{},{2:2}])

    def test_historical_unlock(self):
        items=[genesis(TYPES[1])]
        for h in range(1,7):
            items.extend([block(h),msg(11)])
        for h in (1,5,6):
            items.append(msg(6,msg(1,msg(1,A)+msg(2,b"utia"))+
                             msg(2,PATH+b"SpendableBalanceByDenom")+num(3,h)))
        self.assertEqual([balance(v) for k,v in run(items) if k==7],[0,0,1001])


if __name__=="__main__":
    routes=[(PATH+b"DenomsMetadata",b""),
            (PATH+b"DenomMetadataByQueryString",msg(1,b"utia")),
            (PATH+b"AllBalances",msg(1,A)+num(3,1)),
            (PATH+b"SpendableBalances",msg(1,A)),
            (PATH+b"SpendableBalanceByDenom",msg(1,A)+msg(2,b"utia"))]
    for page in [b"",num(3,1),num(3,1)+num(4,1)+num(5,1),num(2,1)+num(3,2)+num(4,1)]:
        for method in (b"DenomOwners",b"DenomOwnersByQuery"):
            routes.append((PATH+method,msg(1,b"utia")+msg(2,page)))
        routes.append((PATH+b"TotalSupply",msg(1,page)))
    compare(routes)
    addr=b"celestia1d4h8y3lynckm3qqyq6zz22trs7wq4kshfx02e4"
    routes=[]
    for page in [num(3,1),msg(1,b"utia")+num(3,1),num(3,1)+num(5,1),msg(1,b"uatom")+num(5,1)]:
        routes.append((PATH+b"AllBalances",msg(1,addr)+msg(2,page)))
        routes.append((PATH+b"TotalSupply",msg(1,page)))
    compare(routes,"v9-exec",(1,11,12,20))
    print("Matched 100 bank queries including reverse pages and relative cursors")

    from test_bonded import OPERATOR
    staking=b"/cosmos.staking.v1beta1.Query/"
    routes=[]
    for page in [b"",num(3,1)+num(4,1),num(3,2)+num(5,1),num(2,1)+num(3,1)]:
        routes.extend([(b"/cosmos.auth.v1beta1.Query/Accounts",msg(1,page)),
                       (b"/cosmos.slashing.v1beta1.Query/SigningInfos",msg(1,page))])
        for status in (b"",b"BOND_STATUS_BONDED",b"BOND_STATUS_UNBONDING"):
            routes.append((staking+b"Validators",msg(1,status)+msg(2,page)))
        for method in (b"ValidatorDelegations",b"ValidatorUnbondingDelegations",
                       b"DelegatorDelegations",b"DelegatorUnbondingDelegations",
                       b"DelegatorValidators"):
            addr=OPERATOR.encode() if method.startswith(b"Validator") else A
            routes.append((staking+method,msg(1,addr)+msg(2,page)))
    compare(routes)
    compare(routes,"staking-lifecycle",(1,9,12,20))
    print("Matched 320 paginated auth, staking and slashing responses")

    import json
    import os
    from pathlib import Path
    from protocol import oracle
    path=Path(os.getenv("CELESTIA_RS","../celestia-rs"))/"conformance/fixtures/devnet/vesting/abci.rec"
    init=next(r for r,_,_ in oracle(path.read_bytes(),True) if next(fields(r))[0]==5)
    app=json.loads(dict(fields(dict(fields(init))[5]))[5])
    addresses=[a["base_vesting_account"]["base_account"]["address"].encode()
               for a in app["auth"]["accounts"] if "base_vesting_account" in a]
    assert len(addresses)==4
    compare([(PATH+b"SpendableBalances",msg(1,a)) for a in addresses],"vesting",(1,11,40,56))
    print("Matched 16 historical spendable balance responses for vesting accounts")

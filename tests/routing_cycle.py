"""Follow routing ISM cycles until the gas limit, as the Go keeper does."""

from protocol import msg, num
from signed_scenario import compare
from signed_warp import deliver, identifier, setup_warp

ISM = b"core.interchain_security"


def scenario(a, b, keys, tx, legacy):
    def call(name, data, who=a):
        return msg(1, b"/hyperlane." + name + b".v1.Msg" + data[0]) + msg(
            2, msg(1, who) + data[1]
        )

    setup, create, enroll, packet, mailbox, warp = setup_warp(a, keys, identifier, call)
    noop = identifier(b"router_ism")
    routers = [identifier(b"router_ism", 1, i) for i in range(1, 5)]

    def route(target, d=6):
        return msg(2, msg(1, target) + num(2, d))

    def register(target):
        return call(ISM, (b"CreateRoutingIsm", route(target)))

    def change(router, target, d=7):
        return msg(1, b"/hyperlane." + ISM + b".v1.MsgSetRoutingIsmDomain") + msg(
            2, msg(1, router) + route(target, d) + msg(3, a)
        )

    # Router one routes domain 6 to itself once its route is set. Router four
    # enters the two router loop between two and three from outside.
    empty = call(ISM, (b"CreateRoutingIsm", b""))
    links = [
        change(routers[0], routers[0], 6),
        change(routers[1], routers[2], 6),
        change(routers[2], routers[1], 6),
        change(routers[3], routers[1], 6),
    ]
    receive = deliver(a, mailbox, packet)
    token = lambda ism: warp(b"SetToken", msg(4, ism) + msg(3, a))
    cases = [
        [tx(0, 0, *setup, gas=900000)],
        [tx(0, 1, create, enroll, *[empty] * 4, *links, gas=900000)],
    ]
    seq = 2
    for router in (routers[0], routers[1], routers[3]):
        cases.append([tx(0, seq, token(router))])
        seq += 1
        for gas in (300000, 300001, 317123, 1000000):
            cases.append([tx(0, seq, receive, gas=gas)])
            seq += 1
    cases.append([tx(0, seq, token(noop), receive)])
    return cases, None, lambda h: []


if __name__ == "__main__":
    for net, version in (("v9-empty", 9), ("empty", 10), ("empty", 11)):
        compare(net, scenario, recorded="routing-cycle", version=version)

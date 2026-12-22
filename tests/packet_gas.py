"""Check every successive gas failure during duplicate packet handling."""

from gas_steps import isolated, walk
from packet_noop import packet, configure

if __name__ == "__main__":
    for net in ("empty", "v9-empty"):
        a, _, check = isolated(net, configure)
        for kind in (b"Acknowledgement", b"Timeout", b"TimeoutOnClose"):
            walk(net, kind, check, packet(a, kind, 11))

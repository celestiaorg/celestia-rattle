"""Export signed branches with imported records absent from devnets."""

import import_channels
import import_clients
import import_distribution
import import_fibre
import import_forwarding
import import_hyper
from export import check
from signed_scenario import compare

if __name__ == "__main__":
    for module in [
        import_channels,
        import_clients,
        import_distribution,
        import_fibre,
        import_forwarding,
        import_hyper,
    ]:
        records = compare("empty", module.scenario, module.configure)
        check(module.__name__, [q for q, _, _ in records])

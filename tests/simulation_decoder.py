"""Compare gas and logs for both simulation endpoints on every wire fixture."""

from finalize_decoder import KIND_TEXT, KINDS, vectors
from simulation_ante import run

if __name__ == "__main__":
    rows = vectors()
    for net in ("empty", "v9-empty"):
        run(net, rows, KINDS, KIND_TEXT)

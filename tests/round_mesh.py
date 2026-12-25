"""Direct multi-validator block exchange, rotation and catch-up."""

from pathlib import Path
from tempfile import TemporaryDirectory
from round_net import check
from round_power import run

if __name__ == "__main__":
    for enable in (0, 2):
        with TemporaryDirectory() as tmp:
            check(Path(tmp), enable, mesh=True, ring=True)
        for missing in (False, True):
            with TemporaryDirectory() as tmp:
                check(Path(tmp), enable, missing, mesh=True)

        for power, include_large in [(7, True), (6, True), (7, False)]:
            with TemporaryDirectory() as tmp:
                run(Path(tmp), power, include_large, enable, mesh=True)

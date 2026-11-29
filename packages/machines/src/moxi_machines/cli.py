"""`moxi machines`: the record of your machines."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi machines") -> int:
    parser = argparse.ArgumentParser(
        prog=prog, description="Your machines: how Moxi reaches each from here, its system "
                               "and what it is for.")
    parser.parse_args(argv)
    parser.print_help()
    return 0


__all__ = ["main"]

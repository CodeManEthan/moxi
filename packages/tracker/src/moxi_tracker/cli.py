"""The moxi tracker command."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from .module import SUMMARY


def main(argv: Sequence[str] | None = None, *, prog: str = "moxi tracker") -> int:
    parser = argparse.ArgumentParser(prog=prog, description=SUMMARY)
    parser.parse_args(argv)
    parser.print_help()
    return 0

"""The `moxi-turns-ping` script's entry: a check of one call goes straight to
`guards_ping`, every other ping to `codex_hooks.main`.

A harness starts one check for each call and waits for it, and `codex_hooks` imports what
only a host's ping uses."""

from __future__ import annotations

import sys


def main() -> int:
    words = sys.argv[1:]
    if "--guards-only" in words or "--harness" in words:
        from .guards_ping import main as check

        return check(words)
    from .codex_hooks import main as ping

    return ping(words)


__all__ = ["main"]

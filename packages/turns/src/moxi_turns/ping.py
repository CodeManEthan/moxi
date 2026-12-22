"""The `moxi-turns-ping` script's entry: the cloud check goes straight to `guards_ping`,
every other ping to `codex_hooks.main`.

Claude Code starts one cloud check for each call and waits for it, and `codex_hooks`
imports what only a Codex or OpenCode host's ping uses."""

from __future__ import annotations

import sys


def main() -> int:
    words = sys.argv[1:]
    if words[:3] == ["--guards-only", "--harness", "claude"]:
        from .guards_ping import main as check

        return check(words)
    from .codex_hooks import main as ping

    return ping(words)


__all__ = ["main"]

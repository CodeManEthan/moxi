"""Capabilities declared by turns' harness adapters."""

from __future__ import annotations

import importlib

#: ``"package.module:Class"`` of each harness's canonical adapter. The classes own
#: their capabilities; this table only gives callers a way to find that declaration.
ADAPTER_CLASSES: dict[str, str] = {
    "claude": "moxi_turns.claude_endpoint:ClaudeHarness",
    "codex": "moxi_turns.codex:CodexHarness",
    "opencode": "moxi_turns.opencode:OpenCodeHarness",
    "pi": "moxi_turns.pi_endpoint:PiHarness",
}


def adapter_capabilities(harness: str) -> frozenset[str]:
    """The capabilities declared by ``harness``'s adapter; empty when there is none."""
    target = ADAPTER_CLASSES.get(harness)
    if target is None:
        return frozenset()
    module_name, _, attr = target.partition(":")
    adapter = getattr(importlib.import_module(module_name), attr)
    return frozenset(adapter.can)


__all__ = ["ADAPTER_CLASSES", "adapter_capabilities"]

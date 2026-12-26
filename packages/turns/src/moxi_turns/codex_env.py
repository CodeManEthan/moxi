"""The variables a Codex host sets on its app-server, which every hook Codex runs for its
session inherits. Importing this module loads nothing else, so a check with neither set
imports none of `codex_hooks`."""

from __future__ import annotations

#: The host's hook address (its socket, or its pipe on Windows). The user-level guards
#: hook asks the host there whether it answers for a call (`codex_hooks.HOLDS`).
HOST_ENV = "MOXI_TURNS_CODEX_HOST"
#: The shared ACP host's `moxi.ipc` hook-server name.
IPC_HOST_ENV = "MOXI_TURNS_CODEX_ACP_HOST"

__all__ = ["HOST_ENV", "IPC_HOST_ENV"]

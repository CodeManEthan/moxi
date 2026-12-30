"""Environment names for the Codex host and its hooks. Importing this module loads
nothing else."""

from __future__ import annotations

#: The launch's seat instructions for the start of a thread opened by window clear.
CODEX_WINDOW_CLEAR_FILE_ENV = "MOXI_TURNS_CODEX_WINDOW_CLEAR_FILE"
#: The host's hook address (its socket, or its pipe on Windows). The user-level guards
#: hook asks the host there whether it answers for a call (`codex_hooks.HOLDS`).
HOST_ENV = "MOXI_TURNS_CODEX_HOST"
#: The shared ACP host's `moxi.ipc` hook-server name.
IPC_HOST_ENV = "MOXI_TURNS_CODEX_ACP_HOST"

__all__ = [
    "CODEX_WINDOW_CLEAR_FILE_ENV",
    "HOST_ENV",
    "IPC_HOST_ENV",
]

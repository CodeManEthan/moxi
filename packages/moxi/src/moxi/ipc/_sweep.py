"""Clearing a socket a dead server left behind, decided by its lock and never by a probe.

A server holds its address's lock file for as long as it serves, and the lock dies with
its process. On Linux and macOS the lock is `<address>.lock`, beside the socket; on
Windows it is `<name>.lock` in the module's runtime directory, since a pipe has no
directory of its own. So a free lock means no server: a socket is left over and may go.
A connect probe can't say that (a full backlog or a slow start looks dead), so it never
decides here. On Windows the pipe goes with its server, and a sweep removes the free lock
file itself.

Kept apart from the server so that a caller that only sweeps doesn't load asyncio.
"""

from __future__ import annotations

import os
import sys

from .. import files

_WINDOWS = sys.platform == "win32"

LIVE, REMOVED, ABSENT = "live", "removed", "absent"


def lock_path(address: str) -> str:
    """The lock file a server at `address` holds while it serves: `<address>.lock` for a
    Unix socket, and for a Windows pipe `address(module, name)` the file `<name>.lock`
    in the module's runtime directory. Raises `ValueError` for a pipe address
    `moxi.ipc.address` didn't make or made for another runtime directory."""
    if not _WINDOWS:
        return address + ".lock"
    from .. import paths
    from . import _local_pipe_parts

    module, name = _local_pipe_parts(address)
    return str(paths._layout(module).runtime_dir() / f"{name}.lock")


def sweep(address: str) -> str:
    """Remove the socket at `address` if no server holds it: "removed"; "live" when a
    server holds its lock; "absent" when there is no socket.

    The lock is tried once, without waiting, and held only while the endpoint is judged.
    On Unix a server that starts at that moment waits out the socket's unlink. On Windows
    the free lock is released before its file is removed; a server that opens it in that
    moment makes the removal fail and the sweep report "live".
    """
    if _WINDOWS:
        from .. import paths
        from . import _pipe_parts_any, _runtime_hash

        module, name, address_runtime = _pipe_parts_any(address)
        if (address_runtime is not None
                and address_runtime != _runtime_hash(module)):
            return LIVE
        lock = str(paths._layout(module).runtime_dir() / f"{name}.lock")
        if not os.path.exists(lock):
            return ABSENT
        try:
            with files.lock(lock, timeout_s=0):
                pass
        except files.LockTimeout:
            return LIVE
        except RuntimeError:
            return LIVE  # this process serves at `address`
        try:
            os.unlink(lock)
        except FileNotFoundError:
            pass
        except PermissionError:
            return LIVE
        return ABSENT
    lock = lock_path(address)
    if not os.path.lexists(address):
        return ABSENT
    try:
        with files.lock(lock, timeout_s=0):
            try:
                os.unlink(address)
            except FileNotFoundError:
                return ABSENT
            return REMOVED
    except files.LockTimeout:
        return LIVE
    except RuntimeError:
        # This process holds the lock itself: it serves at `address`.
        return LIVE

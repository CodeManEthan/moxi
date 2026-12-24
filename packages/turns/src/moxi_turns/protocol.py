"""The names under turns' wire, and the readers of what lies in turns' runtime directory.

The wire itself is `moxi.ipc`'s (JSON-RPC 2.0, one message per line); turns' methods,
values and errors are its contract, written in `contracts/socket-protocol.md`. This module
holds what a finder and an endpoint share around it:

- the endpoint's name, its caller address and its directory under version 2's own root,
  `RUNTIME/turns/v2/<harness>-<nonce>/`, which no version 1 library ever looks into;
- the reader of a directory's `hello.json`, and the sweep of a version 2 directory, which
  removes it only on the word of its life lock or of `moxi.ipc.sweep`, never because a
  connect failed;
- the reader of a version 1 directory: version 1's own hello line and its answer, so a
  finder can tell a live version 1 endpoint from a dead one without changing anything of
  version 1's;
- the line framing (`LineConn`) that version 1's socket and the hosts' internal legs still
  speak. A caller never uses it on a version 2 endpoint.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import socket
import stat
import sys
import threading
from pathlib import Path
from typing import Any

#: The protocol version this package speaks, and the range it offers in `rpc.hello`.
VERSION = 2
VERSIONS = (2, 2)

#: The name of version 2's root under turns' runtime directory. A version 1 library
#: reads `<runtime>/v2/hello.json`, which never exists, so it never looks inside.
V2_ROOT = "v2"
#: The directory, in the local application data folder, of Windows' short `mod.sock`
#: paths (`endpoint_socket`).
SHORT_DIR = "moxi-s"

#: The endpoint directory's files. The caller's socket is not among them: it lives at
#: the endpoint's address, beside the directory's root.
HELLO = "hello.json"
#: A Claude endpoint's internal socket, its runner's leg; no caller uses it.
MOD_SOCK = "mod.sock"
#: What a refusal of `mod.sock`'s path calls it.
CLAUDE_SOCKET = "the Claude session socket"
#: A Codex endpoint's internal sockets: its app-server's, and its hooks' (on Linux and
#: macOS; on Windows its hooks are answered at a pipe, `codex_hooks.answers_over_ipc`).
CODEX_APP_SOCK = "codex-app.sock"
CODEX_HOOKS_SOCK = "codex-hooks.sock"
#: The internal sockets an endpoint may move to a short path (`endpoint_socket`).
INTERNAL_SOCKS = (MOD_SOCK, CODEX_APP_SOCK, CODEX_HOOKS_SOCK)
#: The temporary name `hello.json` is written under before it replaces the old one.
HELLO_TMP = ".hello.json.tmp"
#: The OpenCode host's `instructions` file.
INSTRUCTIONS = "instructions.md"
#: The Claude host's settings file for its runs.
CLAUDE_SETTINGS = "claude-settings.json"
#: An ACP host's child agent pid, for doctor reads after a host is gone.
ACP_AGENT = "agent.json"
#: Every file an endpoint directory may hold that the endpoint removes at its end.
#: `agent.json` is not among them: it stays so the doctor can report an agent whose
#: host is gone, and a sweep removes it only once that agent is gone.
ENDPOINT_FILES = (HELLO, MOD_SOCK, HELLO_TMP, INSTRUCTIONS, CLAUDE_SETTINGS)

#: turns' methods. `rpc.hello` comes first on every connection and `moxi.ipc` answers it.
METHODS = ("session", "facts", "agents", "deliver", "steer", "wait", "command", "watch",
           "stops.handle", "stops.answer", "interactions", "interaction.answer")
#: The one notification a stop handler's connection carries.
STOP_ASKED = "stop.asked"

#: A version 1 endpoint's socket, inside its directory.
SOCK = "sock"
#: Version 1's hello line, the one thing a version 2 finder sends a version 1 endpoint.
V1_HELLO = {"v": 1, "op": "hello", "id": 1}

#: The longest line `LineConn` reads; a longer one ends the connection.
MAX_LINE = 4 * 1024 * 1024
#: A blocking connect onto a full backlog waits forever; every connect is bounded.
CONNECT_TIMEOUT = 2.0

#: `probe`'s verdicts. Only `STALE` says nothing listens.
LIVE, STALE, UNKNOWN = "live", "stale", "unknown"
_STALE_ERRNOS = (errno.ECONNREFUSED, errno.ENOENT)

#: `sweep`'s verdicts, as `moxi.ipc.sweep` gives them.
SWEPT_LIVE, SWEPT_REMOVED, SWEPT_ABSENT = "live", "removed", "absent"
#: The reparse tag of a Unix socket's file on Windows, where `stat.S_ISSOCK` reads it as
#: a regular file.
_AF_UNIX_TAG = 0x80000023
#: On Windows, how old a life lock file with no directory beside it must be before a
#: finder removes it, so its short hold never meets an endpoint that is taking it.
LONE_LOCK_AGE_S = 60.0
#: On Windows, how long a removal of a lock file that another process has open is tried
#: again.
_UNLINK_RETRY_S = 0.5


# -- names and places ---------------------------------------------------------------------

def endpoint_name(harness: str, nonce: str) -> str:
    """An endpoint's name: `<harness>-<nonce>`, keyed by its launch."""
    return f"{harness}-{nonce}"


def address(name: str) -> str:
    """The caller address of endpoint `name`: `moxi.ipc.address("turns", name)`."""
    from moxi import ipc

    return ipc.address("turns", name)


def v2_root(runtime_dir: Path | str) -> Path:
    """Version 2's root under turns' runtime directory `runtime_dir`."""
    return Path(runtime_dir) / V2_ROOT


def read_hello(endpoint_dir: Path | str) -> dict[str, Any] | None:
    """The `hello.json` in `directory` as a dict, or None when it is missing or does not
    read as a JSON object (an endpoint starting, or one that is not a turns endpoint)."""
    try:
        hello = json.loads((Path(endpoint_dir) / HELLO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return hello if isinstance(hello, dict) else None


def v2_endpoint_dirs(runtime_dir: Path | str) -> list[Path]:
    """Every directory under version 2's root, sorted by name. A directory with no
    readable `hello.json` is an endpoint starting, or one that ended before it opened:
    the caller leaves it to `sweep_unopened`."""
    try:
        entries = list(os.scandir(v2_root(runtime_dir)))
    except OSError:
        return []
    return sorted(Path(e.path) for e in entries if _is_dir(e))


def v1_endpoint_dirs(runtime_dir: Path | str) -> list[Path]:
    """Every version 1 endpoint directory: a directory directly under turns' runtime
    directory, other than version 2's root, that holds a readable `hello.json`, whatever
    the file says. Sorted by name."""
    try:
        entries = list(os.scandir(runtime_dir))
    except OSError:
        return []
    return sorted(Path(e.path) for e in entries
                  if e.name != V2_ROOT and _is_dir(e) and read_hello(e.path) is not None)


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir(follow_symlinks=False)
    except OSError:
        return False


def endpoint_socket(endpoint_dir: Path | str, filename: str) -> str:
    """Where an endpoint's internal socket `filename` lives: in its directory, or, when
    that path is too long for a socket address (a long `MOXI_HOME` or runtime directory),
    `moxi.paths.socket_path`'s path for the name `<endpoint name>-<stem>`, which falls
    back to a short hashed path as the endpoint's own address does.

    On Windows, where the core has no socket paths, only `mod.sock` moves: past 107 bytes
    to `<local app data>\\moxi-s\\<h>.sock`, `h` the first 16 hex digits of the long
    path's SHA-256, its directory made by `private_real_dir`. When that is too long as
    well, `OSError` says why. Codex's sockets stay in the directory there, and keep their
    own refusal."""
    from moxi import paths

    endpoint_dir = Path(endpoint_dir)
    path = str(endpoint_dir / filename)
    if sys.platform == "win32":
        return _windows_socket(path, filename)
    if len(os.fsencode(path)) < paths.SOCKET_MAX:
        return path
    return paths.socket_path("turns", f"{endpoint_dir.name}-{Path(filename).stem}")


def _windows_socket(path: str, filename: str, *, make: bool = True) -> str:
    import hashlib

    from moxi import paths

    from . import unix_link

    if filename != MOD_SOCK or unix_link.refusal(path) is None:
        return path
    short_dir = Path(paths.windows_dirs()[1]) / SHORT_DIR
    short = str(short_dir / f"{hashlib.sha256(os.fsencode(path)).hexdigest()[:16]}.sock")
    if not make:
        return short
    if unix_link.refusal(short) is not None:
        raise OSError(errno.ENAMETOOLONG,
                      f"{unix_link.refusal(path, CLAUDE_SOCKET)}; its short path '{short}' "
                      f"is {len(os.fsencode(short))} bytes, too long as well")
    private_real_dir(short_dir)
    return short


def private_real_dir(path: Path | str) -> Path:
    """Make directory `path` with `moxi.files.private_dir`, refusing a symbolic link or a
    junction at `path` before and after: on Windows `private_dir` follows one and reads
    the link's own access list. `PermissionError` says which. Only `path` itself is
    asked; a parent reached through a link or a junction is used as it is."""
    from moxi import files

    path = Path(path)
    _refuse_link(path)
    files.private_dir(path)
    _refuse_link(path)
    return path


def _refuse_link(path: Path) -> None:
    if os.path.islink(path) or os.path.isjunction(path):
        raise PermissionError(f"{path} is a link or a junction; turns makes its sockets "
                              "only in a real directory")


def life_lock(endpoint_dir: Path | str) -> Path:
    """The lock an endpoint holds from before it makes its directory until it has
    removed it: `<name>.lock` beside the directory, under version 2's root."""
    endpoint_dir = Path(endpoint_dir)
    return endpoint_dir.with_name(endpoint_dir.name + ".lock")


# -- sweeping a version 2 directory -------------------------------------------------------

def sweep(endpoint_dir: Path | str, address: str) -> str:
    """Clear a version 2 endpoint's directory once its server is known to be gone.

    Call it when a connect to `address` failed. On Windows, where an endpoint holds its
    life lock (`life_lock`), that lock decides, as `sweep_unopened` reads it. Elsewhere,
    and for a Windows endpoint of a library that takes no life lock there, it asks
    `moxi.ipc.sweep(address)`, which decides by the server's lock and never by a probe.
    On `removed` or `absent` the directory's files go, then the directory, then the
    address's lock file and the life lock's file; on `live` nothing is touched. The
    verdict is returned.

    An internal socket that `endpoint_socket` moved out of the directory goes too: its
    path is worked out again from the directory's name, never read from a file.
    """
    from moxi import ipc

    if sys.platform == "win32" and os.path.lexists(life_lock(endpoint_dir)):
        return sweep_unopened(endpoint_dir)
    try:
        verdict = ipc.sweep(address)
    except NotImplementedError:
        return SWEPT_LIVE
    if verdict == SWEPT_LIVE:
        return verdict
    remove_moved_sockets(endpoint_dir)
    remove_endpoint_dir(endpoint_dir)
    remove_lock(address)
    if sys.platform == "win32":
        remove_lock(_hooks_address(endpoint_dir))
    if not os.path.lexists(endpoint_dir):
        remove_free_lock(str(life_lock(endpoint_dir)))
    return verdict


def sweep_unopened(endpoint_dir: Path | str) -> str:
    """Clear a version 2 directory once the endpoint that made it is gone, as its life
    lock says; a directory with no readable `hello.json` is swept only so.

    The endpoint holds `life_lock(endpoint_dir)` from before it makes the directory until
    it has removed it. When that lock is free, the directory's files go, then the
    directory, then the lock file, and this reports `removed`. On Windows the moved
    socket, and the pipe lock files of the endpoint's address and of its `-hooks`
    address, go before the directory, and the lock file goes last, once let go, since
    Windows removes no file a process holds open; a directory that won't go keeps it. A
    held lock, or no lock file (an endpoint of a library that takes none, or a directory
    no endpoint made), is an endpoint starting: nothing is touched and this reports
    `live`.
    """
    from moxi import files

    lock = life_lock(endpoint_dir)
    if not os.path.lexists(lock):
        return SWEPT_LIVE
    try:
        with files.lock(lock, timeout_s=0):
            remove_moved_sockets(endpoint_dir)
            if sys.platform == "win32":
                remove_lock(address(Path(endpoint_dir).name))
                remove_lock(_hooks_address(endpoint_dir))
            remove_endpoint_dir(endpoint_dir)
            gone = not os.path.lexists(endpoint_dir)
            if gone and sys.platform != "win32":
                os.unlink(lock)
    except (files.LockTimeout, RuntimeError, OSError):
        return SWEPT_LIVE
    if gone and sys.platform == "win32":
        _unlink_closed(str(lock))
    return SWEPT_REMOVED


def sweep_lone_locks(runtime_dir: Path | str) -> None:
    """On Windows, remove each life lock file under version 2's root that has no
    directory beside it, is free and is older than `LONE_LOCK_AGE_S`: a kill just before
    an endpoint made its directory, or just after it removed it, leaves one. Nothing
    elsewhere."""
    if sys.platform != "win32":
        return
    import time

    try:
        entries = list(os.scandir(v2_root(runtime_dir)))
    except OSError:
        return
    now = time.time()
    for entry in entries:
        if not entry.name.endswith(".lock") or _is_dir(entry):
            continue
        try:
            if now - entry.stat(follow_symlinks=False).st_mtime < LONE_LOCK_AGE_S:
                continue
        except OSError:
            continue
        if not os.path.lexists(entry.path[:-len(".lock")]):
            remove_free_lock(entry.path)


def _hooks_address(endpoint_dir: Path | str) -> str:
    """The caller address of an endpoint's second pipe, on which some hosts answer their
    harness's hooks (`codex_hooks.hooks_name`)."""
    from .codex_hooks import HOOKS_SUFFIX

    return address(Path(endpoint_dir).name + HOOKS_SUFFIX)


def remove_moved_sockets(endpoint_dir: Path | str) -> None:
    """Remove a dead endpoint's internal sockets that sit outside its directory (the
    short path). Only a path `endpoint_socket` gives for the directory, only outside it,
    and only a socket (on Windows, a file with a Unix socket's reparse tag); anything
    else, or a path that cannot be worked out, stays. On Windows the short path's
    directory is never made here."""
    endpoint_dir = Path(endpoint_dir)
    for name in INTERNAL_SOCKS:
        try:
            if sys.platform == "win32":
                path = Path(_windows_socket(str(endpoint_dir / name), name, make=False))
            else:
                path = Path(endpoint_socket(endpoint_dir, name))
            if path.parent == endpoint_dir or not _is_socket(path):
                continue
            os.unlink(path)
        except (OSError, ValueError, NotImplementedError):
            continue


def _is_socket(path: Path) -> bool:
    found = os.lstat(path)
    if sys.platform == "win32":
        return getattr(found, "st_reparse_tag", 0) == _AF_UNIX_TAG
    return stat.S_ISSOCK(found.st_mode)


def _live_acp_agent(endpoint_dir: Path) -> bool:
    """True when the directory's `agent.json` names an agent that is still running."""
    try:
        record = json.loads((endpoint_dir / ACP_AGENT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(record, dict):
        return False
    pid, started = record.get("pid"), record.get("started")
    if isinstance(pid, bool) or not isinstance(pid, int) \
            or isinstance(started, bool) or not isinstance(started, (int, float)):
        return False
    try:
        from moxi import proc

        return proc.alive(proc.ProcId(pid, float(started)))
    except Exception:  # noqa: BLE001 -- an unreadable identity keeps the record
        return True


def remove_endpoint_dir(endpoint_dir: Path | str) -> None:
    """Remove the files directly in an endpoint's directory, then the directory. A
    subdirectory, or a file that will not go, leaves the directory in place. An
    `agent.json` whose agent is still running stays, with its directory, so the
    doctor can report the orphaned agent."""
    endpoint_dir = Path(endpoint_dir)
    try:
        entries = list(os.scandir(endpoint_dir))
    except OSError:
        return
    keep_agent = _live_acp_agent(endpoint_dir)
    for entry in entries:
        if keep_agent and entry.name == ACP_AGENT:
            continue
        if not _is_dir(entry):
            with contextlib.suppress(OSError):
                os.unlink(entry.path)
    if not keep_agent:
        with contextlib.suppress(OSError):
            endpoint_dir.rmdir()


def remove_lock(address: str) -> None:
    """Remove the lock file `moxi.ipc` keeps for a dead server at `address`: beside its
    socket, or on Windows in turns' runtime directory, through `moxi.ipc.sweep`. An
    endpoint's name is minted per launch, so no server will take it again; the lock is
    taken first, so a holder still alive keeps its file."""
    if sys.platform != "win32":
        remove_free_lock(address + ".lock")
        return
    from moxi import ipc

    with contextlib.suppress(OSError, ValueError):
        ipc.sweep(address)


def remove_free_lock(path: str) -> None:
    """Remove the lock file `path` when no process holds it. The lock is taken first,
    so a holder still alive keeps its file. On Windows it is let go before its file is
    removed."""
    from moxi import files

    if not os.path.lexists(path):
        return
    try:
        with files.lock(path, timeout_s=0):
            if sys.platform != "win32":
                os.unlink(path)
    except (files.LockTimeout, RuntimeError, OSError):
        return
    if sys.platform == "win32":
        _unlink_closed(path)


def _unlink_closed(path: str) -> None:
    """Remove `path`, trying again for `_UNLINK_RETRY_S` while another process has it
    open (Windows refuses the removal then); a file that stays open stays."""
    import time

    deadline = time.monotonic() + _UNLINK_RETRY_S
    while True:
        try:
            os.unlink(path)
            return
        except FileNotFoundError:
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                return
            time.sleep(0.05)
        except OSError:
            return


# -- reading a version 1 directory --------------------------------------------------------

def v1_hello(endpoint_dir: Path | str, timeout: float = 1.0) -> dict[str, Any] | None:
    """Ask the version 1 endpoint in `directory` for its hello, with version 1's own line
    on its `sock`. Its hello (a dict naming its session) when a version 1 answer comes
    back; None when nothing answers, or the answer is not version 1's. Nothing under the
    directory is written, renamed or removed."""
    try:
        conn = connect(Path(endpoint_dir) / SOCK, timeout)
    except OSError:
        return None
    try:
        conn.send(V1_HELLO)
        answer = conn.recv(timeout)
    except (OSError, TimeoutError, ProtocolError):
        return None
    finally:
        conn.close()
    if (not isinstance(answer, dict) or answer.get("v") != 1 or answer.get("ok") is not True
            or not isinstance(answer.get("hello"), dict)):
        return None
    return answer["hello"]


# -- line framing: version 1's socket and the hosts' internal legs ------------------------

class ProtocolError(Exception):
    """A frame that is not one JSON object on one line, or a line that is too long."""


def probe(path: Path | str, timeout: float = 0.5) -> tuple[str, OSError | None]:
    """Is anything listening at the Unix socket `path`? `(LIVE | STALE | UNKNOWN, error)`.

    Only ECONNREFUSED and ENOENT are `STALE`. Anything else (a full backlog, a foreign
    owner, a path too long, a timeout) is `UNKNOWN` with its error. A host's internal leg
    uses it on its own socket; a version 2 endpoint's address is never judged by it.
    Where this Python has no Unix sockets (Windows) it is `UNKNOWN` with that error.
    """
    try:
        sock = _unix_socket()
    except OSError as exc:
        return UNKNOWN, exc
    sock.settimeout(timeout)
    try:
        sock.connect(str(path))
    except OSError as exc:
        if exc.errno in _STALE_ERRNOS:
            return STALE, None
        return UNKNOWN, exc
    else:
        return LIVE, None
    finally:
        sock.close()


def connect(path: Path | str, timeout: float = CONNECT_TIMEOUT) -> "LineConn":
    """A line connection to the Unix socket at `path`. Raises `OSError`, which says so
    where this Python has no Unix sockets (Windows)."""
    sock = _unix_socket()
    sock.settimeout(timeout)
    try:
        sock.connect(str(path))
    except OSError:
        sock.close()
        raise
    sock.settimeout(None)
    return LineConn(sock)


def _unix_socket() -> socket.socket:
    """A new Unix stream socket. Raises `OSError` where this Python has none."""
    family = getattr(socket, "AF_UNIX", None)
    if family is None:
        raise OSError("this Python has no Unix sockets (AF_UNIX), so nothing can be "
                      "reached at a socket path here")
    return socket.socket(family, socket.SOCK_STREAM)


class LineConn:
    """Newline-delimited JSON both ways, with a write lock."""

    def __init__(self, sock: socket.socket):
        self.sock = sock
        self._wlock = threading.Lock()
        self._buf = b""
        self._closed = False

    def send(self, obj: dict[str, Any]) -> None:
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode()
        with self._wlock:
            if self._closed:
                raise ProtocolError("connection closed")
            self.sock.sendall(data)

    def recv(self, timeout: float | None = None) -> dict[str, Any] | None:
        """The next frame, or None at end of stream. Raises `TimeoutError` past `timeout`
        and `ProtocolError` on a frame that does not parse."""
        try:
            self.sock.settimeout(timeout)
        except OSError:
            return None                      # closed under us: the end of the stream
        try:
            while b"\n" not in self._buf:
                try:
                    chunk = self.sock.recv(65536)
                except (TimeoutError, socket.timeout):
                    raise TimeoutError("no frame in time") from None
                except (OSError, ValueError):
                    return None
                if not chunk:
                    return None
                self._buf += chunk
                if len(self._buf) > MAX_LINE and b"\n" not in self._buf:
                    raise ProtocolError(f"a line longer than {MAX_LINE} bytes")
            line, _, self._buf = self._buf.partition(b"\n")
        finally:
            try:
                self.sock.settimeout(None)
            except OSError:
                pass
        if not line.strip():
            return self.recv(timeout)
        try:
            frame = json.loads(line)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ProtocolError(f"a frame that is not JSON: {exc}") from None
        if not isinstance(frame, dict):
            raise ProtocolError("a frame that is not a JSON object")
        return frame

    def close(self) -> None:
        with self._wlock:
            self._closed = True
        # shutdown() first: a thread blocked in recv() keeps the file open, so close()
        # alone neither wakes it nor sends the peer its end of stream.
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass

    def __enter__(self) -> "LineConn":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


__all__ = ["VERSION", "VERSIONS", "V2_ROOT", "SHORT_DIR", "HELLO", "MOD_SOCK", "CLAUDE_SOCKET", "CODEX_APP_SOCK",
           "CODEX_HOOKS_SOCK", "INTERNAL_SOCKS", "endpoint_socket", "remove_moved_sockets", "HELLO_TMP",
           "INSTRUCTIONS", "CLAUDE_SETTINGS", "ACP_AGENT", "ENDPOINT_FILES", "METHODS", "STOP_ASKED", "SOCK", "V1_HELLO",
           "MAX_LINE", "CONNECT_TIMEOUT", "LIVE", "STALE", "UNKNOWN", "SWEPT_LIVE",
           "SWEPT_REMOVED", "SWEPT_ABSENT", "endpoint_name", "address", "v2_root",
           "read_hello", "v2_endpoint_dirs", "v1_endpoint_dirs", "sweep", "remove_endpoint_dir",
           "remove_lock", "remove_free_lock", "life_lock", "sweep_unopened", "private_real_dir",
           "sweep_lone_locks", "LONE_LOCK_AGE_S",
           "v1_hello", "ProtocolError", "probe", "connect", "LineConn"]

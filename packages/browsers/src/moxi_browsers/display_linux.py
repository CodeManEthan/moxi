"""Linux's separate display: an X virtual framebuffer (Xvfb) of one open's own.

`start` finds Xvfb at the absolute path it is given or at one of `PROGRAM_PLACES`, never
on the PATH, and starts it tied to this process (`moxi.proc.tie`), so it ends when this
process ends by any death. The open's private folder under browsers' state folder
(`display.generation_dir`) holds:

- `Xauthority`, the display's private access file: one MIT-MAGIC-COOKIE-1 key of 16
  random bytes, for any host and display number, readable by this account alone. Xvfb is
  started with it (`-auth`), so a client without the key is refused;
- `Xvfb_screen0`, the screen's framebuffer, which Xvfb keeps in the file (`-fbdir`) and
  `capture` reads;
- `display.json`, the display's number and process, so a folder no open record keeps
  can be told in use or ended;
- `Xvfb.log`, what Xvfb wrote, whose last line a failed start quotes.

Xvfb picks a free display number itself and writes it once it is ready (`-displayfd`),
so two opens never race for one. It listens on no TCP port. The start is ready when, within
`display.READY_S`, Xvfb names its number, a client with the key is let in, and one
without it is refused; else Xvfb is ended, the folder removed and `Unavailable` raised.
The display the person's own session names (`DISPLAY`, `WAYLAND_DISPLAY`) is never read
or used.
"""

from __future__ import annotations

import json
import os
import secrets
import select
import shutil
import socket
import struct
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

from moxi import files, proc

from . import display
from .places import Places
from .records import Display

PROVIDER = "xvfb"
#: The usual places of the Xvfb program, in the order they are tried.
PROGRAM_PLACES = (
    "/usr/bin/Xvfb",
    "/usr/local/bin/Xvfb",
    "/usr/X11/bin/Xvfb",
    "/usr/X11R6/bin/Xvfb",
    "/run/current-system/sw/bin/Xvfb",
)
#: The folder an X server's local sockets are in.
SOCKET_DIR = "/tmp/.X11-unix"
#: The screen Xvfb gives the browser: width x height x depth.
SCREEN = "1920x1080x24"
AUTH_FILE = "Xauthority"
SCREEN_FILE = "Xvfb_screen0"
STATE_FILE = "display.json"
LOG_FILE = "Xvfb.log"
COOKIE_NAME = b"MIT-MAGIC-COOKIE-1"
#: The address family of an access-file entry that serves any host.
FAMILY_WILD = 0xFFFF
#: The longest wait for one reply of the X server, in seconds.
REPLY_S = 2.0
FIX_MISSING = ("install Xvfb, the X virtual framebuffer, from your system's packages, "
               "at one of its usual places")


def find_program(program: str | None = None) -> str:
    """Xvfb's absolute path: `program` when given, else the first of `PROGRAM_PLACES`
    that is an executable file. Raises `display.Unavailable`."""
    if program:
        if not os.path.isabs(program):
            raise display.Unavailable(f"the Xvfb path {program} is not absolute",
                                      "give its absolute path")
        if not _executable(program):
            raise display.Unavailable(f"no Xvfb program is at {program}",
                                      "give the path of an installed Xvfb")
        return program
    for place in PROGRAM_PLACES:
        if _executable(place):
            return place
    raise display.Unavailable("no Xvfb program is at " + ", ".join(PROGRAM_PLACES),
                              FIX_MISSING)


def status(places: Places | None = None, *, program: str | None = None) -> display.Status:
    try:
        found = find_program(program)
    except display.Unavailable as exc:
        return display.Status(PROVIDER, available=False, detail=exc.reason, fix=exc.fix)
    return display.Status(PROVIDER, available=True,
                          detail=f"Xvfb at {found} starts a separate display for each "
                                 "agent's browser")


def start(places: Places, generation: str, *,
          program: str | None = None) -> XvfbDisplay:
    found = find_program(program)
    gen_dir = display.generation_dir(places, generation)
    if gen_dir.exists():
        raise display.Unavailable(f"the display folder {gen_dir} is there already",
                                  "start each open's display under a new generation")
    files.private_dir(gen_dir)
    try:
        return _start(found, gen_dir, generation)
    except BaseException:
        shutil.rmtree(gen_dir, ignore_errors=True)
        raise


def _start(found: str, gen_dir: Path, generation: str) -> XvfbDisplay:
    cookie = secrets.token_bytes(16)
    auth = gen_dir / AUTH_FILE
    files.atomic_write(auth, authority_entry(cookie), mode=0o600)
    read_fd, write_fd = os.pipe()
    try:
        with open(gen_dir / LOG_FILE, "wb") as log_fh:
            try:
                child = proc.tie(
                    [found, "-displayfd", str(write_fd), "-auth", str(auth),
                     "-nolisten", "tcp", "-screen", "0", SCREEN, "-fbdir", str(gen_dir)],
                    pass_fds=(write_fd,), stdin=subprocess.DEVNULL, stdout=log_fh,
                    stderr=log_fh, start_new_session=True)
            except OSError as exc:
                raise display.Unavailable(f"Xvfb at {found} can't be started ({exc})",
                                          FIX_MISSING) from None
        os.close(write_fd)
        write_fd = -1
        try:
            number = _read_number(read_fd, found, gen_dir)
            _check_access(number, cookie, found)
        except BaseException:
            _end(child)
            raise
    finally:
        os.close(read_fd)
        if write_fd >= 0:
            os.close(write_fd)
    proc_id = proc.identity(child.pid)
    record = Display(provider=PROVIDER, proc=proc_id,
                     resources={"display": f":{number}", "auth": str(auth),
                                "generation": generation})
    files.atomic_write(gen_dir / STATE_FILE, json.dumps(
        {"display": number, "pid": child.pid,
         "started": proc_id.started if proc_id else 0.0}))
    return XvfbDisplay(record, child, gen_dir, cookie)


class XvfbDisplay:
    """One running Xvfb of an open's own."""

    def __init__(self, record: Display, child: subprocess.Popen, gen_dir: Path,
                 cookie: bytes):
        self.display = record
        self.gen_dir = gen_dir
        self.number = int(record.resources["display"][1:])
        self.env = {"DISPLAY": record.resources["display"],
                    "XAUTHORITY": record.resources["auth"]}
        self._child = child
        self._cookie = cookie

    def child_env(self, base: Mapping[str, str]) -> dict[str, str]:
        return display.child_env(base, self.env)

    def start_child(self, argv: Sequence[str], *, env: Mapping[str, str],
                    cwd: str | None = None) -> display.Child:
        """Start `argv` on this display with `child_env(env)`, tied to this process."""
        child = proc.tie(list(argv), env=self.child_env(env), cwd=cwd,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return display.Child(child.pid, proc.identity(child.pid), child.lifeline, child)

    def healthy(self) -> str:
        if self._child.poll() is not None:
            return f"the Xvfb of display :{self.number} ended"
        return _access_problem(self.number, self._cookie)

    def capture(self, child: display.Child | None = None) -> display.Frame:
        """The whole screen, as Xvfb's framebuffer file holds it now."""
        return read_frame(self.gen_dir / SCREEN_FILE)

    def close(self) -> None:
        _end(self._child)
        shutil.rmtree(self.gen_dir, ignore_errors=True)


def probe(record: Display) -> str:
    resources = record.resources
    if record.proc is None or not proc.alive(record.proc):
        return f"the Xvfb of display {resources.get('display', '?')} has ended"
    try:
        cookie = read_cookie(Path(resources["auth"]))
        number = int(resources["display"].lstrip(":"))
    except (KeyError, ValueError, OSError) as exc:
        return f"the display's access file can't be read ({exc})"
    return _access_problem(number, cookie)


def dir_in_use(gen_dir: Path) -> bool:
    """Whether the Xvfb `gen_dir`'s state file names still runs; a folder whose state
    can't be read is in use only while it is being made."""
    try:
        state = json.loads((gen_dir / STATE_FILE).read_text(encoding="utf-8"))
        found = proc.ProcId(int(state["pid"]), float(state["started"]))
    except (OSError, ValueError, KeyError, TypeError):
        return time.time() - _mtime(gen_dir) < display.READY_S
    return proc.alive(found)


# -- the access file -----------------------------------------------------------------------

def authority_entry(cookie: bytes) -> bytes:
    """One access-file entry giving `cookie` for any host and display number."""
    return (struct.pack(">H", FAMILY_WILD) + _counted(b"") + _counted(b"")
            + _counted(COOKIE_NAME) + _counted(cookie))


def read_cookie(path: Path) -> bytes:
    """The MIT-MAGIC-COOKIE-1 key of the first entry of access file `path`."""
    data = path.read_bytes()
    at = 2
    fields = []
    for _ in range(4):
        (size,) = struct.unpack(">H", data[at:at + 2])
        fields.append(data[at + 2:at + 2 + size])
        at += 2 + size
    if fields[2] != COOKIE_NAME or len(fields[3]) != 16:
        raise ValueError(f"{path} holds no MIT-MAGIC-COOKIE-1 key")
    return fields[3]


def _counted(value: bytes) -> bytes:
    return struct.pack(">H", len(value)) + value


# -- talking to the server -----------------------------------------------------------------

def setup_reply(number: int, cookie: bytes | None) -> int:
    """The X server's answer to a connection setup on display `number`'s local socket,
    with `cookie` or with no key: 1 let in, 0 refused, 2 asked for more. Raises
    `OSError` when the socket can't be reached."""
    name, data = (COOKIE_NAME, cookie) if cookie is not None else (b"", b"")
    request = (struct.pack("<BxHHHHxx", ord("l"), 11, 0, len(name), len(data))
               + _padded(name) + _padded(data))
    with _connect(number) as conn:
        conn.sendall(request)
        reply = b""
        while len(reply) < 8:
            chunk = conn.recv(8 - len(reply))
            if not chunk:
                raise ConnectionError(f"display :{number} closed the connection")
            reply += chunk
    return reply[0]


def _connect(number: int) -> socket.socket:
    """A connection to display `number`: its abstract socket, which a Linux X server
    also listens on, else its socket in `SOCKET_DIR`."""
    path = f"{SOCKET_DIR}/X{number}"
    abstract, last = "\0" + path, None
    for address in (abstract, path):
        conn = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        conn.settimeout(REPLY_S)
        try:
            conn.connect(address)
        except OSError as exc:
            conn.close()
            last = exc
            continue
        return conn
    raise last


def _padded(value: bytes) -> bytes:
    return value + b"\0" * (-len(value) % 4)


def _access_problem(number: int, cookie: bytes) -> str:
    try:
        let_in = setup_reply(number, cookie)
    except OSError as exc:
        return f"display :{number} can't be reached ({exc})"
    try:
        stranger = setup_reply(number, None)
    except ConnectionError:
        # The server may drop a client without the key rather than answer it.
        stranger = 0
    except OSError as exc:
        return f"display :{number} can't be reached ({exc})"
    if let_in != 1:
        return f"display :{number} refuses its own key"
    if stranger == 1:
        return f"display :{number} lets in a client without its private key"
    return ""


def _check_access(number: int, cookie: bytes, found: str) -> None:
    problem = _access_problem(number, cookie)
    if problem:
        raise display.Unavailable(f"the Xvfb at {found} is no private display: {problem}",
                                  "use an Xvfb that honours its -auth access file")


def _read_number(read_fd: int, found: str, gen_dir: Path) -> int:
    deadline = time.monotonic() + display.READY_S
    said = b""
    while b"\n" not in said:
        left = deadline - time.monotonic()
        if left <= 0:
            raise display.Unavailable(
                f"Xvfb at {found} was not ready within {display.READY_S:g} seconds",
                f"see what it wrote in {gen_dir / LOG_FILE} while it runs again")
        ready, _, _ = select.select([read_fd], [], [], left)
        if not ready:
            continue
        chunk = os.read(read_fd, 64)
        if not chunk:
            raise display.Unavailable(f"Xvfb at {found} ended before it was ready"
                                      f"{_last_line(gen_dir / LOG_FILE)}",
                                      "make it start: run it by hand to see why it fails")
        said += chunk
    try:
        return int(said.strip())
    except ValueError:
        raise display.Unavailable(f"Xvfb at {found} named no display number ({said!r})",
                                  "use an Xvfb that takes -displayfd") from None


def _last_line(path: Path) -> str:
    try:
        lines = [line for line in path.read_text(errors="replace").splitlines()
                 if line.strip()]
    except OSError:
        return ""
    return f": {lines[-1].strip()}" if lines else ""


def _end(child: subprocess.Popen) -> None:
    found = proc.identity(child.pid)
    if found is not None and child.poll() is None:
        proc.end_tree(found, grace_s=display.READY_S / 2)
    child.poll()
    child.lifeline.close()


def _executable(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


# -- the framebuffer -----------------------------------------------------------------------

#: The most pixels per row and per column a frame's colours are sampled at.
SAMPLES = 96


def read_frame(path: Path) -> display.Frame:
    """The frame an X window dump (XWD) file such as Xvfb's framebuffer holds. Raises
    `OSError` for a file that can't be read and `ValueError` for one that isn't a dump of
    24- or 32-bit pixels."""
    data = Path(path).read_bytes()
    if len(data) < 100:
        raise ValueError(f"{path} is no window dump")
    header = struct.unpack(">25I", data[:100])
    header_size, width, height = header[0], header[4], header[5]
    bits, line_bytes, colour_count = header[11], header[12], header[19]
    if bits not in (24, 32):
        raise ValueError(f"{path} holds {bits}-bit pixels")
    first = header_size + colour_count * 12
    if len(data) < first + line_bytes * height:
        raise ValueError(f"{path} is shorter than its {width}x{height} screen")
    step = bits // 8
    colours = set()
    for y in range(0, height, max(1, height // SAMPLES)):
        row = first + y * line_bytes
        for x in range(0, width, max(1, width // SAMPLES)):
            at = row + x * step
            colours.add(data[at:at + 3])
    return display.Frame(width, height, len(colours))


__all__ = [
    "AUTH_FILE",
    "PROGRAM_PLACES",
    "PROVIDER",
    "XvfbDisplay",
    "authority_entry",
    "dir_in_use",
    "find_program",
    "probe",
    "read_cookie",
    "read_frame",
    "setup_reply",
    "start",
    "status",
]

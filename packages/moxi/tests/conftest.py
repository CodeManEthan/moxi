"""Fixtures: a throwaway site directory that holds fake distributions for discovery tests."""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest

import moxi.modules

ANNOUNCEMENT_DEFAULTS = {
    "INTERFACES": "frozenset({1})",
    "API": "None",
    "CLI": "None",
    "SUMMARY": "'A module made for a test.'",
    "OPTIONAL": "{}",
    "GATED": "{}",
    "INTERNAL_ENV": "{}",
    "SETTINGS": "None",
    "SETUP": "None",
    "SEGMENT": "None",
}


def announcement(drop: tuple[str, ...] = (), **names: str) -> str:
    """The source of an announcement module; each keyword is a name's Python expression."""
    fields = {**ANNOUNCEMENT_DEFAULTS, **names}
    return "".join(f"{k} = {v}\n" for k, v in fields.items() if k not in drop)


class Site:
    """A directory on sys.path where a test installs fake distributions."""

    def __init__(self, root: Path):
        self.root = root
        self.packages: set[str] = set()

    def write(self, relpath: str, text: str) -> Path:
        path = self.root / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text))
        top = relpath.split("/")[0].removesuffix(".py")
        if not top.endswith(".dist-info") and top not in self.packages:
            self.packages.add(top)
            # An earlier test may have imported the real package of this name; the site's
            # own must be the one a later import finds.
            drop_modules({top})
        return path

    def distribution(self, name: str, version: str = "0.1.0", *,
                     entry_points: dict[str, str] | None = None,
                     requires: tuple[str, ...] = (),
                     extras: dict[str, list[str]] | None = None,
                     direct_url: dict | None = None) -> None:
        """Install distribution `name` at `version` as a `.dist-info` directory. As an
        installer does, it first removes every other metadata directory of the same
        distribution in the site, so the site holds one version of it."""
        info = f"{name.replace('-', '_')}-{version}.dist-info"
        self.remove_others(name, keep=info)
        self.write(f"{info}/METADATA",
                   metadata(name, version, requires=requires, extras=extras))
        if entry_points:
            lines = "".join(f"{k} = {v}\n" for k, v in entry_points.items())
            self.write(f"{info}/entry_points.txt", f"[moxi.modules]\n{lines}")
        if direct_url is not None:
            import json

            self.write(f"{info}/direct_url.json", json.dumps(direct_url))

    def remove_others(self, name: str, *, keep: str) -> None:
        """Remove each `.dist-info` or `.egg-info` directory in the site, but `keep`, whose
        name, normalized as `moxi.modules._DistInfo.find` normalizes it, is `name`'s."""
        import shutil

        wanted = moxi.modules._RUNS.sub("_", name).lower()
        for child in self.root.iterdir():
            low = child.name.lower()
            if child.name == keep or not low.endswith((".dist-info", ".egg-info")):
                continue
            dist = child.name[:low.rindex(".")].partition("-")[0]
            if moxi.modules._RUNS.sub("_", dist).lower() == wanted:
                shutil.rmtree(child)

    def module(self, name: str, *, dist: str | None = None, version: str = "0.1.0",
               package: str | None = None, drop: tuple[str, ...] = (),
               requires: tuple[str, ...] = (),
               extras: dict[str, list[str]] | None = None,
               direct_url: dict | None = None,
               **names: str) -> str:
        """A whole fake module: its distribution, package and announcement."""
        package = package or f"moxi_{name}"
        self.write(f"{package}/__init__.py", "")
        self.write(f"{package}/module.py", announcement(drop, **names))
        self.distribution(dist or f"moxi-{name}", version,
                          entry_points={name: f"{package}.module"},
                          requires=requires, extras=extras, direct_url=direct_url)
        return package


def metadata(name: str, version: str, *, requires: tuple[str, ...] = (),
             extras: dict[str, list[str]] | None = None) -> str:
    """A METADATA file's text, with Requires-Dist and Provides-Extra lines."""
    lines = ["Metadata-Version: 2.1", f"Name: {name}", f"Version: {version}"]
    lines += [f"Requires-Dist: {req}" for req in requires]
    for extra, reqs in (extras or {}).items():
        lines.append(f"Provides-Extra: {extra}")
        lines += [f'Requires-Dist: {req}; extra == "{extra}"' for req in reqs]
    return "\n".join(lines) + "\n"


def see_only(root: Path, monkeypatch) -> None:
    """Let `importlib.metadata` and `load` find only the distributions under `root`, and
    `moxi` itself.

    A test of discovery or install sees exactly the distributions its site installs. The
    environment may hold real modules and their dependencies (a workspace installs every
    module), so the rest is filtered out of `Distribution.discover`, which entry points,
    `distributions()` and `distribution(name)` all go through.
    """
    from importlib.metadata import Distribution

    discover = Distribution.discover

    def seen(dist) -> bool:
        return dist.name == "moxi" or Path(dist.locate_file("")) == root

    def filtered(cls, **kwargs):
        return (d for d in discover(**kwargs) if seen(d))

    monkeypatch.setattr(Distribution, "discover", classmethod(filtered))

    # `load` reads a distribution's .dist-info directly, without `importlib.metadata`, so
    # it is held to the same view: what it finds outside `root` reads as not found.
    find = moxi.modules._DistInfo.find.__func__

    def find_seen(cls, module):
        dist = find(cls, module)
        return dist if dist is not None and Path(dist.path).parent == root else None

    monkeypatch.setattr(moxi.modules._DistInfo, "find", classmethod(find_seen))


def released_catalogue_text() -> str:
    """The shipped catalogue as the core release after its modules' first releases ships
    it: one version higher, with no `unreleased` mark."""
    import re
    from importlib.resources import files

    text = (files("moxi") / "catalogue.toml").read_text(encoding="utf-8")
    text = text.replace("unreleased = true\n", "")
    return re.sub(r"(?m)^version = ([0-9]+)$",
                  lambda found: f"version = {int(found.group(1)) + 1}", text)


@pytest.fixture(autouse=True)
def _released_catalogue(monkeypatch):
    """Every listed module as released: the shipped catalogue marks the modules not on the
    index yet, and the install and uninstall tests install listed names from it. A test of
    the mark, or of the shipped copy itself, reads its own."""
    import moxi.catalogue as catalogue

    real = catalogue.load

    def load(env=None):
        found = real(env)
        return catalogue.Catalogue(found.version, tuple(
            catalogue.Entry(e.name, e.distribution, e.summary, requires=e.requires)
            for e in found.entries),
            found.source)

    monkeypatch.setattr(catalogue, "load", load)


@pytest.fixture(autouse=True)
def _no_real_core_roots(tmp_path_factory, monkeypatch):
    """The core's own roots, uv's tool directory and the user site point into tmp, so
    nothing the core reads or writes for itself (the catalogue's refreshed copy, the
    strays record) is the real one. A test that needs another root sets its own."""
    import moxi.strays

    home = tmp_path_factory.mktemp("core-home")
    monkeypatch.setenv("MOXI_HOME", str(home / "moxi"))
    monkeypatch.setenv("UV_TOOL_DIR", str(home / "uv-tools"))
    monkeypatch.setattr(moxi.strays, "_user_site", lambda: str(home / "user-site"))


@pytest.fixture
def default_home(_no_real_core_roots, monkeypatch) -> None:
    """The default home, whose unit names carry no tag: `MOXI_HOME` unset, and no
    module's own locator (`MOXI_<M>_HOME` and the rest, which the test fence sets and
    which would have `moxi.units.plan` refuse the module's units). The roots fall back to
    the XDG homes and Windows's folders, which the fence has put in the test's tmp."""
    import os

    import moxi.paths

    monkeypatch.delenv(moxi.paths.HOME_ENV, raising=False)
    for name in list(os.environ):
        if (name.startswith("MOXI_")
                and name != moxi.paths.ANCHOR_HOME_ENV
                and name.endswith(tuple(f"_{suffix}" for suffix in moxi.paths.LOCATORS))):
            monkeypatch.delenv(name)


@pytest.fixture
def work(tmp_path) -> Path:
    """An empty directory of the test's own. The fence keeps its HOME in `tmp_path`, so a
    test that lists what it wrote there lists this instead."""
    path = tmp_path / "work"
    path.mkdir()
    return path


@pytest.fixture
def site(tmp_path, monkeypatch):
    """A fresh site on `sys.path` for the test's fake distributions.

    While it is active, `importlib.metadata` finds only the site's distributions and `moxi`
    itself: every other real distribution in the environment is hidden, so a test that uses
    this fixture cannot look one up by name, entry point or listing. Each package the site
    takes is dropped from `sys.modules` when it is first written and again at teardown, so
    a real package an earlier test imported can't stand in for the fake, and the fake can't
    outlive the test.
    """
    root = tmp_path / "site"
    root.mkdir()
    see_only(root, monkeypatch)
    monkeypatch.syspath_prepend(str(root))
    moxi.modules.reset()
    s = Site(root)
    yield s
    moxi.modules.reset()
    drop_modules(s.packages)


def drop_modules(packages: set[str]) -> None:
    """Forget every imported module under `packages`, so the next import reads it anew."""
    for mod in list(sys.modules):
        if mod.split(".")[0] in packages:
            del sys.modules[mod]


# -- links on every system --------------------------------------------------------------------
#
# On Windows the placer links a skill folder as a directory junction (under `skills.form =
# link`; `auto` copies a folder there), and links a single file or a held item's folder
# only where this account can make symlinks (Developer Mode on, or an elevated shell),
# copying it otherwise. A junction needs no privilege, so a test that needs a folder
# reached through a link makes a junction there; a test that needs a symlink itself skips
# where the account can't make one (`moxi_dev.testing.need_symlinks`).

WINDOWS = sys.platform == "win32"

#: The form a skill folder takes under `skills.form = link`.
DIR_LINK = "junction" if WINDOWS else "link"


def link_dir(link: Path, target: Path) -> None:
    """Make `link` a link to the folder `target`: a symlink, or on Windows a directory
    junction, which needs no privilege there."""
    if WINDOWS:
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
    else:
        Path(link).symlink_to(target)


def link_text(path: Path) -> str:
    """What the link at `path` says, as the system spells a path (`moxi.paths.link_target`):
    on Windows without the `\\\\?\\` its target is kept with."""
    from moxi.paths import link_target

    return link_target(path)


def is_link(path: Path) -> bool:
    """Whether `path` is a symlink or a directory junction."""
    import os

    return os.path.islink(path) or os.path.isjunction(path)


# -- local wheels and an offline uv, for the uv tests ---------------------------------------

def build_wheel(out: Path, name: str, version: str, files: dict[str, str], *,
                requires: tuple[str, ...] = (), extras: dict[str, list[str]] | None = None,
                scripts: dict[str, str] | None = None,
                entry_points: dict[str, dict[str, str]] | None = None) -> Path:
    """Write a pure-Python wheel by hand: no build backend, no index."""
    import base64
    import hashlib
    import zipfile

    norm = name.replace("-", "_")
    info = f"{norm}-{version}.dist-info"
    files = dict(files)
    files[f"{info}/METADATA"] = metadata(name, version, requires=requires, extras=extras)
    files[f"{info}/WHEEL"] = ("Wheel-Version: 1.0\nGenerator: moxi-tests\n"
                              "Root-Is-Purelib: true\nTag: py3-none-any\n")
    groups = dict(entry_points or {})
    if scripts:
        groups["console_scripts"] = scripts
    if groups:
        files[f"{info}/entry_points.txt"] = "".join(
            f"[{group}]\n" + "".join(f"{k} = {v}\n" for k, v in items.items())
            for group, items in groups.items())
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{norm}-{version}-py3-none-any.whl"
    record = []
    with zipfile.ZipFile(path, "w") as whl:
        for rel, text in files.items():
            data = text.encode()
            whl.writestr(rel, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
            record.append(f"{rel},sha256={digest.decode()},{len(data)}")
        record.append(f"{info}/RECORD,,")
        whl.writestr(f"{info}/RECORD", "\n".join(record) + "\n")
    return path


def core_wheel(out: Path, version: str = "0.1.0") -> Path:
    """This checkout's `moxi` package as a wheel, with its console script: every file
    under `src/moxi`, its settings schema and vendored copies included."""
    src = Path(__file__).resolve().parents[1] / "src" / "moxi"
    files = {f"moxi/{p.relative_to(src).as_posix()}": p.read_text(encoding="utf-8")
             for p in sorted(src.rglob("*"))
             if p.is_file() and "__pycache__" not in p.parts}
    return build_wheel(out, "moxi", version, files, scripts={"moxi": "moxi.cli:main"})


@pytest.fixture
def offline_uv_env(tmp_path, uv_env):
    """Environment variables for an offline uv that writes nothing outside `tmp_path`.

    Its cache is a new one in tmp, so the tests that ask for it see only the wheels they
    build. The kit's `uv_env` is the other kind: the run's one uv cache, which its
    workers share. One thing is taken from it, the run's folder for uv's installed
    Pythons (`UV_PYTHON_INSTALL_DIR`). Downloads stay off, and the kit's seam adds
    `UV_PYTHON`, the suite's interpreter, which this environment drops, so uv builds with
    the suite's Python and installs none. On Windows it also sets `PYTHONPATH` to a copy
    of the suite's psutil: the core wheel lists no dependencies, and `moxi install`
    there imports psutil from the terminal view."""
    import os
    import shutil

    if shutil.which("uv") is None:
        pytest.skip("uv is not on PATH")
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("UV_", "VIRTUAL_ENV", "PYTHON"))}
    # No other moxi on PATH (the workspace's own), which the tool's moxi would tell as
    # holding strays, but uv's own folder stays (uv's installer and `uv tool install moxi`
    # can share one). `shutil.which` finds `moxi.exe` too on Windows.
    uv_dir = os.path.dirname(shutil.which("uv"))
    env["PATH"] = os.pathsep.join(
        p for p in env.get("PATH", "").split(os.pathsep)
        if p and (shutil.which("moxi", path=p) is None or _same_dir(p, uv_dir)))
    env.update(UV_TOOL_DIR=str(tmp_path / "tools"), UV_TOOL_BIN_DIR=str(tmp_path / "bin"),
               UV_CACHE_DIR=str(tmp_path / "uv-cache"), UV_OFFLINE="1",
               UV_PYTHON_INSTALL_DIR=uv_env["UV_PYTHON_INSTALL_DIR"],
               UV_PYTHON_DOWNLOADS="never", UV_NO_CONFIG="1", UV_NO_PROGRESS="1",
               MOXI_HOME=str(tmp_path / "moxi-home"))
    if sys.platform == "win32":
        # Added after the PYTHON* names are stripped above. The copy is the suite's
        # package, so the tool environment can import it.
        import psutil

        suite_site = tmp_path / "suite-site"
        suite_site.mkdir()
        shutil.copytree(Path(psutil.__file__).parent, suite_site / "psutil")
        env["PYTHONPATH"] = str(suite_site)
    return env


def _same_dir(a: str, b: str) -> bool:
    import os

    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def module_wheel(out: Path, name: str, *, requires: tuple[str, ...] = (),
                 extras: dict[str, list[str]] | None = None,
                 optional: dict[str, str] | None = None,
                 scripts: dict[str, str] | None = None, setup: str | None = None,
                 files: dict[str, str] | None = None, cli: str | None = None,
                 version: str = "0.1.0") -> Path:
    """A fake module's wheel: its package, a real announcement and its entry point."""
    pkg = f"moxi_{name}"
    fields = {"SUMMARY": repr(f"The {name} module."), "OPTIONAL": repr(optional or {}),
              "SETUP": repr(setup), "CLI": repr(cli)}
    body = {f"{pkg}/__init__.py": "", f"{pkg}/module.py": announcement(**fields)}
    body.update(files or {})
    return build_wheel(out, f"moxi-{name}", version, body, requires=requires,
                       extras=extras, scripts=scripts,
                       entry_points={"moxi.modules": {name: f"{pkg}.module"}})


@pytest.fixture
def wheels():
    """The wheel builders, for test files (which import nothing from this one)."""
    import types

    return types.SimpleNamespace(build=build_wheel, core=core_wheel, module=module_wheel)


# -- moxi.ipc on real Unix sockets ----------------------------------------------------------

#: A Unix socket path must stay under about 100 bytes, so IPC tests use short directories.
_SHORT_SOCKETS = 60


@pytest.fixture
def sock_dir(tmp_path_factory):
    """A short private directory for a test's Unix sockets, removed after the test."""
    import shutil
    import tempfile

    from moxi_dev.testing import short_root

    base = str(tmp_path_factory.getbasetemp())
    if len(base) > _SHORT_SOCKETS:
        base = short_root()
    path = Path(tempfile.mkdtemp(prefix="ipc", dir=base))
    yield path
    shutil.rmtree(path, ignore_errors=True)


class ServerThread:
    """An event loop on a thread of its own, running a `moxi.ipc` server, so a test's
    blocking code (the client, a raw socket) can talk to it from the main thread."""

    def __init__(self, address, handler, **options):
        import asyncio
        import threading

        self.address = str(address)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        from moxi import ipc

        try:
            self.server = self.run(ipc.serve(self.address, handler, **options))
        except BaseException:
            self._stop_loop()
            raise

    def run(self, coro, timeout: float = 10.0):
        """Run coroutine `coro` on the server's loop and return its result."""
        import asyncio

        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def call(self, fn, *args, timeout: float = 10.0):
        """Call `fn(*args)` on the loop's thread and return its result."""
        async def on_loop():
            return fn(*args)
        return self.run(on_loop(), timeout)

    def close(self) -> None:
        async def stop():
            self.server.close()
            await self.server.wait_closed()
        try:
            if not self.loop.is_closed():
                self.run(stop())
        finally:
            self._stop_loop()

    def _stop_loop(self) -> None:
        if self.loop.is_closed():
            return
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(10)
        self.loop.close()


@pytest.fixture
def serving(sock_dir):
    """`serving(handler, **options)` starts a server at `<sock_dir>/s/a.sock` on a loop
    thread and closes it after the test."""
    started = []

    def start(handler, *, address=None, **options):
        thread = ServerThread(address or sock_dir / "s" / "a.sock", handler, **options)
        started.append(thread)
        return thread

    yield start
    for thread in reversed(started):
        thread.close()


class Raw:
    """A plain blocking Unix socket to a server, reading whole lines with a deadline."""

    def __init__(self, address, timeout: float = 10.0):
        import socket

        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(timeout)
        self.sock.connect(str(address))
        self.timeout = timeout
        self.buffer = b""

    def send(self, data: bytes) -> None:
        self.sock.sendall(data)

    def line(self) -> bytes:
        """The next line, without its newline. AssertionError at the end of the stream."""
        import time

        deadline = time.monotonic() + self.timeout
        while b"\n" not in self.buffer:
            assert time.monotonic() < deadline, "no line in time"
            chunk = self.sock.recv(65536)
            assert chunk, f"the stream ended; unread: {self.buffer[:200]!r}"
            self.buffer += chunk
        line, _, self.buffer = self.buffer.partition(b"\n")
        return line

    def json(self) -> dict:
        import json

        return json.loads(self.line())

    def closed(self) -> bool:
        """Read to the end of the stream: True when the server closed it with nothing
        more sent (anything unread fails the test)."""
        while True:
            try:
                chunk = self.sock.recv(65536)
            except ConnectionResetError:
                break  # closed with our bytes unread: a reset, still the end
            if not chunk:
                break
            self.buffer += chunk
        assert self.buffer == b"", f"unread: {self.buffer[:200]!r}"
        return True

    def close(self) -> None:
        self.sock.close()


class PipeRaw:
    """`Raw` for a named pipe on Windows: a plain client handle, opened overlapped so a
    read or a write gives up at its deadline instead of blocking for ever."""

    _BUSY = 231  # ERROR_PIPE_BUSY: every instance is taken; another comes soon

    def __init__(self, address, timeout: float = 10.0):
        import _winapi
        import time

        deadline = time.monotonic() + timeout
        while True:
            try:
                self.handle = _winapi.CreateFile(
                    str(address), _winapi.GENERIC_READ | _winapi.GENERIC_WRITE, 0,
                    _winapi.NULL, _winapi.OPEN_EXISTING, _winapi.FILE_FLAG_OVERLAPPED,
                    _winapi.NULL)
                break
            except OSError as exc:
                if exc.winerror != self._BUSY or time.monotonic() >= deadline:
                    raise
                time.sleep(0.05)
        self.timeout = timeout
        self.buffer = b""

    def _finish(self, ov, err: int, timeout: float) -> tuple[int, bool]:
        """Wait for overlapped operation `ov`; cancel it at `timeout`. Returns the bytes
        moved and whether it was cancelled."""
        import _winapi

        if err == _winapi.ERROR_IO_PENDING:
            ms = max(0, int(timeout * 1000))
            if _winapi.WaitForMultipleObjects(
                    [ov.event], False, ms) != _winapi.WAIT_OBJECT_0:  # noqa: FBT003 -- Win32 API arguments are positional
                ov.cancel()
        n, err = ov.GetOverlappedResult(True)  # noqa: FBT003 -- Win32 API argument is positional
        return n, err == _winapi.ERROR_OPERATION_ABORTED

    def send(self, data: bytes) -> None:
        import _winapi

        ov, err = _winapi.WriteFile(self.handle, data, overlapped=True)
        n, cancelled = self._finish(ov, err, self.timeout)
        assert not cancelled and n == len(data), f"wrote {n} of {len(data)} bytes in time"

    def _recv(self, timeout: float) -> bytes:
        """The next bytes read, b"" at the end of the stream."""
        import _winapi

        try:
            ov, err = _winapi.ReadFile(self.handle, 65536, overlapped=True)
            _, cancelled = self._finish(ov, err, timeout)
        except (BrokenPipeError, OSError) as exc:
            if isinstance(exc, BrokenPipeError) or getattr(exc, "winerror", None) in (
                    109, 233):  # ERROR_BROKEN_PIPE, ERROR_PIPE_NOT_CONNECTED
                return b""
            raise
        data = ov.getbuffer()
        assert data or not cancelled, "no bytes in time"
        return bytes(data)

    def line(self) -> bytes:
        """The next line, without its newline. AssertionError at the end of the stream."""
        import time

        deadline = time.monotonic() + self.timeout
        while b"\n" not in self.buffer:
            left = deadline - time.monotonic()
            assert left > 0, "no line in time"
            chunk = self._recv(left)
            assert chunk, f"the stream ended; unread: {self.buffer[:200]!r}"
            self.buffer += chunk
        line, _, self.buffer = self.buffer.partition(b"\n")
        return line

    def json(self) -> dict:
        import json

        return json.loads(self.line())

    def closed(self) -> bool:
        """Read to the end of the stream: True when the server closed it with nothing
        more sent (anything unread fails the test)."""
        import time

        deadline = time.monotonic() + self.timeout
        while True:
            left = deadline - time.monotonic()
            assert left > 0, "the stream did not end in time"
            chunk = self._recv(left)
            if not chunk:
                break
            self.buffer += chunk
        assert self.buffer == b"", f"unread: {self.buffer[:200]!r}"
        return True

    def close(self) -> None:
        import _winapi

        if self.handle is not None:
            _winapi.CloseHandle(self.handle)
            self.handle = None
